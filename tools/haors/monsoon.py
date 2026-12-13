"""The census behind one sentence: how little of a Bengal monsoon is visible.

The chapter claims that an optical satellite cannot see a Bengal monsoon, and
gives numbers for it. Those numbers are a measurement like any other and are
cached here rather than typed into the prose, so ``build_page.py`` can assert
them and a later run can recompute them.

    python3 tools/haors/monsoon.py --build

Writes ``cache/monsoon.json``: every scene of this path/row in every calendar
year of the record, bucketed by season, with cloud-cover thresholds.
"""
import json
import os
import sys
import time
import urllib.request

import fetch

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "cache", "monsoon.json")

Y0, Y1 = 1988, 2026
BUCKETS = {"monsoon_jun_sep": (6, 9), "pre_monsoon_apr_may": (4, 5),
           "post_oct_nov": (10, 11), "dry_dec_mar": None}
CLOUDS = (5, 10, 20, 40)


def _year(y, retries=4):
    body = {"collections": ["landsat-c2-l2"], "limit": 200,
            "datetime": f"{y}-01-01/{y}-12-31",
            "intersects": {"type": "Point", "coordinates": [91.90, 24.55]}}
    last = None
    for _ in range(retries):
        try:
            fc = fetch._post(body)
            break
        except Exception as e:                                  # noqa: BLE001
            last = e
            time.sleep(3)
    else:
        raise RuntimeError(f"STAC search failed for {y}: {last}")
    out = []
    for f in fc.get("features", []):
        p = f["properties"]
        if (p.get("landsat:wrs_path"), p.get("landsat:wrs_row")) \
                != (fetch.WRS_PATH, fetch.WRS_ROW):
            continue
        out.append({"date": p.get("datetime", "")[:10],
                    "cloud": p.get("eo:cloud_cover"),
                    "platform": p.get("platform")})
    return out


def build():
    scenes = []
    for y in range(Y0, Y1 + 1):
        got = _year(y)
        scenes += got
        print(f"  {y}: {len(got)}", flush=True)
    scenes = sorted({s["date"]: s for s in scenes}.values(),
                    key=lambda s: s["date"])
    with_cloud = [s for s in scenes if s["cloud"] is not None]

    def bucket(s, rng):
        m = int(s["date"][5:7])
        return rng[0] <= m <= rng[1] if rng else (m == 12 or m <= 3)

    out = {"from": Y0, "to": Y1, "path": fetch.WRS_PATH, "row": fetch.WRS_ROW,
           "scenes_total": len(scenes), "with_cloud_metadata": len(with_cloud),
           "buckets": {}}
    for name, rng in BUCKETS.items():
        sub = [s for s in with_cloud if bucket(s, rng)]
        row = {"scenes": len(sub)}
        for cc in CLOUDS:
            row[f"cloud_le_{cc}"] = len([s for s in sub if s["cloud"] <= cc])
        # the longest run of five-year epochs with nothing at the 10% limit
        clear = [s for s in sub if s["cloud"] <= 10]
        epochs = {}
        for s in clear:
            epochs.setdefault((int(s["date"][:4]) - Y0) // 5, 0)
            epochs[(int(s["date"][:4]) - Y0) // 5] += 1
        row["per_5yr_epoch"] = [epochs.get(i, 0) for i in range(8)]
        row["empty_epochs"] = len([i for i in range(8) if epochs.get(i, 0) == 0])
        out["buckets"][name] = row
    json.dump(out, open(PATH, "w"), indent=1)
    return out


def load():
    if not os.path.exists(PATH):
        raise RuntimeError(f"{PATH} missing; run monsoon.py --build")
    return json.load(open(PATH))


if __name__ == "__main__":
    m = build() if "--build" in sys.argv else load()
    print(f"\n{m['scenes_total']} scenes {m['from']}-{m['to']} on "
          f"path {m['path']} row {m['row']}, "
          f"{m['with_cloud_metadata']} with cloud metadata")
    for name, row in m["buckets"].items():
        print(f"  {name:20s} n={row['scenes']:4d}  "
              + "  ".join(f"<={cc}%:{row[f'cloud_le_{cc}']:4d}" for cc in CLOUDS)
              + f"   epochs {row['per_5yr_epoch']}")

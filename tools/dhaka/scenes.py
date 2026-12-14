"""Scene selection for the Dhaka water series.

Two facts about this frame drive everything here.

**One Landsat scene does not cover it.** The frame straddles the boundary
between WRS-2 rows 43 and 44 of path 137. Measured against a real 2024 scene,
row 43 covers 71% of the frame and row 44 covers 89%; neither covers all of it.

**The two rows are the same orbit pass.** Consecutive rows of one path are
acquired about 24 seconds apart, by the same sensor, at the same sun angle, on
the same date. So a row-43 + row-44 mosaic is not a mosaic of two dates -- it is
one acquisition split across two delivered files, and joining them introduces
no temporal error at all. Mixing two *paths* would be a different matter and is
never done here.

The cost is that both halves must be usable in the same year, which is what
makes the usable-year list shorter than the Landsat archive.

**Landsat 7 after 31 May 2003 is excluded.** The ETM+ scan line corrector
failed on that date, leaving wedge-shaped gaps over roughly 22% of each scene.
A gap is not water and not land; it is absent. For a measurement that asks in
how many seasons a given cell held water, an absent season would be scored as
"not water" unless it is excluded, so the scene is excluded instead.
"""
import json
import pathlib
import sys
import urllib.request
from datetime import date

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas

from grid import FRAME_WGS84

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
COLLECTION = "landsat-c2-l2"

PATH = "137"
ROWS = ("043", "044")

SLC_OFF = date(2003, 6, 1)
DRY_FROM, DRY_TO = (1, 10), (3, 15)   # inclusive (month, day) window
TARGET = (2, 15)                      # tie-break: closest to mid-February
# Scene-level cloud is only a pre-filter. The binding test is the cloud and
# validity fraction measured inside the frame after the read, in fetch.py,
# because a scene can be 20% cloudy over Comilla and perfectly clear over Dhaka.
MAX_SCENE_CLOUD = 35.0

def sign(href, force=False):
    """Sign an asset href. See ``tools/pcsas.py`` for why ``force`` exists."""
    return pcsas.sign(href, COLLECTION, force=force)


def _post(body):
    r = urllib.request.Request(STAC, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=180))


def _rejection(p, d):
    if p.get("landsat:collection_category") != "T1":
        return "not tier 1"
    if p.get("platform") == "landsat-7" and d >= SLC_OFF:
        return "Landsat 7 SLC-off"
    if float(p.get("eo:cloud_cover", 100.0)) >= MAX_SCENE_CLOUD:
        return "scene cloud >= %.0f%%" % MAX_SCENE_CLOUD
    return None


def candidates(year):
    """Every path-137 dry season acquisition for one year, as date -> rows."""
    body = {"collections": ["landsat-c2-l2"], "bbox": list(FRAME_WGS84),
            "datetime": f"{year}-{DRY_FROM[0]:02d}-{DRY_FROM[1]:02d}T00:00:00Z/"
                        f"{year}-{DRY_TO[0]:02d}-{DRY_TO[1]:02d}T23:59:59Z",
            "limit": 200,
            "query": {"landsat:wrs_path": {"eq": PATH}}}
    by_date = {}
    for it in _post(body).get("features", []):
        p = it["properties"]
        row = p.get("landsat:wrs_row")
        if row not in ROWS:
            continue
        d = date.fromisoformat(p["datetime"][:10])
        rec = {"id": it["id"], "row": row, "date": d,
               "platform": p.get("platform"),
               "cloud": float(p.get("eo:cloud_cover", 100.0)),
               "why": _rejection(p, d), "item": it}
        by_date.setdefault(d, {})[row] = rec
    return by_date


def pairs(year):
    """Usable same-date row pairs for one year, best first, plus a full log."""
    by_date = candidates(year)
    tgt = date(year, *TARGET)
    ok, log = [], []
    for d in sorted(by_date):
        rows = by_date[d]
        got = [rows.get(r) for r in ROWS]
        if any(g is None for g in got):
            missing = [r for r in ROWS if r not in rows]
            log.append({"date": str(d), "why": f"row {'+'.join(missing)} not delivered",
                        "ids": [g["id"] for g in got if g]})
            continue
        bad = [f"{g['row']}: {g['why']}" for g in got if g["why"]]
        log.append({"date": str(d), "ids": [g["id"] for g in got],
                    "cloud": [round(g["cloud"], 1) for g in got],
                    "platform": got[0]["platform"],
                    "why": "; ".join(bad) if bad else None})
        if not bad:
            ok.append({"date": d, "rows": got,
                       "cloud": max(g["cloud"] for g in got),
                       "platform": got[0]["platform"]})
    # cloudiest-half first, then nearness to mid-February
    ok.sort(key=lambda c: (round(c["cloud"], 1), abs((c["date"] - tgt).days)))
    return ok, log


if __name__ == "__main__":
    import sys
    for y in [int(a) for a in sys.argv[1:]] or [1990, 2000, 2012, 2026]:
        ok, log = pairs(y)
        print(f"{y}: {len(ok)} usable pair(s) of {len(log)} date(s)")
        for c in ok[:3]:
            print(f"    {c['date']} {c['platform']} cloud<={c['cloud']:.1f}%")
        if not ok:
            for e in log:
                print(f"    x {e['date']} {e.get('why')}")

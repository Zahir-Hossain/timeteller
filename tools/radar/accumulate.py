"""The pass: every accepted acquisition, pooled into one occurrence map per month.

Writes two things to ``cache/``:

* ``pooled.npz`` -- per pixel, per calendar month: ``n`` (how many accepted
  acquisitions observed that pixel in that month) and ``w20``/``w18``/``w16``
  (how many of those put it below each decibel rung). Counts, not imagery, so a
  change to the analysis shows up as a diff instead of as a silent disagreement
  between a page and the pipeline that made it, and CI can recompute every
  published number from it without touching the network.
* ``series.json`` -- one row per acquisition: its date, platform, the fraction
  of the window it observed, and the area below each rung. This is what lets the
  page say *when* something happened rather than only what the average is.

Run as ``python3 -u accumulate.py [workers] [limit] [main|check]``. The
``check`` run pools relative orbit 77, descending, into ``pooled_check.npz``
and ``series_check.json`` -- a second geometry kept entirely separate from
the measurement series. Progress is written to
``cache/progress.json`` after every scene, because a run that is killed halfway
should be resumable and because polling an artefact beats polling a buffered log.
"""
import json
import multiprocessing as mp
import pathlib
import sys
import time

import numpy as np

DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))

from fetch import MIN_VALID, THRESHOLDS_DB, read_vv, to_db  # noqa: E402
from grid import PIXEL_KM2, assert_same_grid  # noqa: E402

CACHE = DIR / "cache"
DATA = DIR / "data"
KEYS = ("w20", "w18", "w16")


def passes(scenes):
    """Group an orbit's scenes into passes, one per acquisition date.

    Sentinel-1 slices a swath along-track, and this window sits across a slice
    boundary: on 1 November 2014 two scenes of one datatake observe 24.8% and
    75.2% of it, summing to exactly 1.000. Consecutive slices of one datatake are
    *seconds* apart on one orbit, so combining them adds no temporal error -- the
    same argument this project already made for consecutive WRS-2 rows of one
    Landsat path. Combining two *passes* would not be allowed.
    """
    out = {}
    for s in scenes:
        out.setdefault(s["date"], []).append(s)
    return [out[d] for d in sorted(out)]


def one(group):
    """Read one pass -- all slices of one date -- and summarise it."""
    t0 = time.time()
    acc, valid = None, None
    try:
        for s in group:
            a, v = read_vv(s["vv"])
            if acc is None:
                acc, valid = np.where(v, a, 0.0).astype(np.float32), v.copy()
                cnt = v.astype(np.uint8)
            else:
                acc = acc + np.where(v, a, 0.0).astype(np.float32)
                cnt = cnt + v.astype(np.uint8)
                valid = valid | v
        # Slices overlap by a few kilometres; a pixel seen by both is averaged
        # in linear power, which is what the overlap physically is.
        acc = np.divide(acc, np.maximum(cnt, 1), dtype=np.float32)
    except Exception as exc:                      # noqa: BLE001
        return {"id": group[0]["id"], "date": group[0]["date"], "ok": False,
                "slices": len(group),
                "error": f"{type(exc).__name__}: {exc}"[:300]}
    a = acc
    vf = float(valid.mean())
    row = {"id": group[0]["id"], "date": group[0]["date"],
           "datetime": group[0]["datetime"], "platform": group[0]["platform"],
           "slices": len(group),
           "valid_frac": round(vf, 6), "ok": True,
           "accepted": vf >= MIN_VALID, "secs": round(time.time() - t0, 1)}
    if not row["accepted"]:
        return row
    db = to_db(a, valid)
    masks = {}
    for key, thr in zip(KEYS, THRESHOLDS_DB):
        m = valid & (db < thr)
        row[f"km2_{key}"] = round(float(m.sum()) * PIXEL_KM2, 2)
        masks[key] = np.packbits(m)
    row["p5_db"] = round(float(np.nanpercentile(db[valid], 5)), 2)
    row["p50_db"] = round(float(np.nanpercentile(db[valid], 50)), 2)
    row["valid_packed"] = np.packbits(valid)
    for k, v in masks.items():
        row[f"packed_{k}"] = v
    return row


# Which orbit a run is pooling. "main" is relative orbit 41, ascending, the
# series every published figure of this chapter is measured from. "check" is
# relative orbit 77, descending -- a second, independent geometry over the same
# ground, pooled into its own files and never mixed into the main series,
# because backscatter depends on the incidence angle and two orbits are two
# instruments. See ``compare.py geometry``.
RUNS = {
    "main": {"scenes": "scenes.json", "pooled": "pooled.npz",
             "series": "series.json", "progress": "progress.json"},
    "check": {"scenes": "scenes_check.json", "pooled": "pooled_check.npz",
              "series": "series_check.json",
              "progress": "progress_check.json"},
}


def main(workers=5, limit=None, which="main"):
    if which not in RUNS:
        raise SystemExit(f"which must be one of {sorted(RUNS)}, not {which!r}")
    names = RUNS[which]
    tr, W, H = assert_same_grid()
    scenes = passes(json.loads((DATA / names["scenes"]).read_text()))
    if limit:
        scenes = scenes[:limit]
    CACHE.mkdir(exist_ok=True)
    n = {m: np.zeros((H, W), np.uint8) for m in range(1, 13)}
    wet = {k: {m: np.zeros((H, W), np.uint8) for m in range(1, 13)} for k in KEYS}
    rows, done, t0 = [], 0, time.time()
    with mp.Pool(workers) as pool:
        for row in pool.imap_unordered(one, scenes, chunksize=1):
            done += 1
            if row.get("ok") and row.get("accepted"):
                m = int(row["date"][5:7])
                v = np.unpackbits(row.pop("valid_packed"),
                                  count=H * W).reshape(H, W).astype(bool)
                n[m] += v
                for k in KEYS:
                    p = np.unpackbits(row.pop(f"packed_{k}"),
                                      count=H * W).reshape(H, W).astype(bool)
                    wet[k][m] += p
            rows.append(row)
            el = time.time() - t0
            (CACHE / names["progress"]).write_text(json.dumps({
                "done": done, "total": len(scenes), "elapsed_s": round(el),
                "rate_s_per_scene": round(el / done, 1),
                "eta_s": round(el / done * (len(scenes) - done)),
                "failed": sum(1 for r in rows if not r.get("ok")),
                "rejected": sum(1 for r in rows
                                if r.get("ok") and not r.get("accepted")),
            }))
            if done % 10 == 0:
                print(f"  {done}/{len(scenes)}  {el/done:.1f}s/scene  "
                      f"eta {el/done*(len(scenes)-done)/60:.0f} min", flush=True)
    rows.sort(key=lambda r: r["date"])
    (CACHE / names["series"]).write_text(json.dumps(rows, indent=1))
    np.savez_compressed(
        CACHE / names["pooled"],
        **{f"n{m:02d}": n[m] for m in range(1, 13)},
        **{f"{k}{m:02d}": wet[k][m] for k in KEYS for m in range(1, 13)},
    )
    ok = [r for r in rows if r.get("ok") and r.get("accepted")]
    print(f"\n{len(ok)} accepted of {len(scenes)}; "
          f"{sum(1 for r in rows if not r.get('ok'))} failed, "
          f"{sum(1 for r in rows if r.get('ok') and not r.get('accepted'))} "
          f"partly observed")
    print(f"{names['pooled']} "
          f"{(CACHE/names['pooled']).stat().st_size/1e6:.1f} MB")
    print(f"total {(time.time()-t0)/60:.1f} min")


if __name__ == "__main__":
    # accumulate.py [workers] [limit] [main|check]
    args = sys.argv[1:]
    which = "main"
    if args and args[-1] in RUNS:
        which = args.pop()
    main(int(args[0]) if len(args) > 0 else 5,
         int(args[1]) if len(args) > 1 else None,
         which)

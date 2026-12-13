"""The one pass over the series: a quality register, the curve, and the map.

Reads every usable scene of WRS-2 136/043 in a drawdown season exactly once and
produces three things:

* ``cache/quality.json`` -- for each scene, the two mistakes this chapter cannot
  tolerate, measured against ``reference.py``: the share of reference land the
  scene calls water, and the share of reference water it calls land. A scene over
  ``MAX_LAND_WET_PCT`` is refused and contributes to nothing else.

* ``cache/series.json`` -- for every accepted scene, the water area of the window
  at each of the three MNDWI cut-offs, with its date, its day-of-season, its
  platform and its observed fraction. **This is the curve**: the basin emptying,
  traced 40 times over.

* ``cache/pooled.npz`` -- per-pixel observation and water counts for each of the
  six stages of the drawdown, pooled over every accepted scene of the series, at
  each cut-off. **This is the map**: where the water comes and goes. Each stage
  is measured in its own right, so the page can step through the season without
  interpolating a picture for a month nobody observed.

Scenes are read gap-free first, then SLC-off, so that the pooled observation
count is as even as the catalogue allows.

    python3 tools/haors/analyse.py            # read anything not yet read
    python3 tools/haors/analyse.py --force    # read the whole series again
"""
import json
import os
import sys
import time

import numpy as np

import candidates
import fetch
import reference
from grid import PIXEL_KM2, grid

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
QPATH = os.path.join(CACHE, "quality.json")
SPATH = os.path.join(CACHE, "series.json")
PPATH = os.path.join(CACHE, "pooled.npz")

# A scene is refused if it calls this share of reference land water. The value is
# the same one the Sundarbans pipeline uses, and it is checked here against this
# window's own measured distribution rather than inherited: see
# ``docs/haors.md``. It is not tuned to any individual scene.
MAX_LAND_WET_PCT = 5.0

WINDOWS = fetch.STAGES


def _blank():
    _, w, h = grid()
    acc = {}
    for name, _win in WINDOWS:
        # uint8 is enough: the most-populated stage holds 70 scenes.
        acc[f"{name}_obs"] = np.zeros((h, w), dtype=np.uint8)
        for t in fetch.MNDWI_THRESHOLDS:
            acc[f"{name}_wet{t:+.2f}"] = np.zeros((h, w), dtype=np.uint8)
    return acc


def run(force=False, verbose=True):
    land, water = reference.load()
    cands = candidates.usable()
    todo = fetch.ordered(cands)
    quality = {} if force else (json.load(open(QPATH)) if os.path.exists(QPATH) else {})
    series = [] if force else (json.load(open(SPATH)) if os.path.exists(SPATH) else [])
    done = {r["id"] for r in series} | set(quality)
    acc = _blank()
    if not force and os.path.exists(PPATH):
        z = np.load(PPATH)
        for k in acc:
            acc[k] = z[k]
    pending = [c for c in todo if c["id"] not in done]
    if verbose:
        print(f"{len(todo)} usable scenes, {len(done)} already read, "
              f"{len(pending)} to read", flush=True)

    for i, c in enumerate(pending):
        t0 = time.time()
        item = candidates.item_for(c["id"])
        mndwi, valid = fetch.read_scene(item)
        wet0 = valid & (mndwi > 0.0)
        lv, wv = land & valid, water & valid
        rec = {"id": c["id"], "date": c["date"], "season": c["season"],
               "doy": c["doy"], "platform": c["platform"],
               "cloud": round(c["cloud"], 2), "slc_off": c["slc_off"],
               "valid_pct": round(float(valid.mean()) * 100, 2),
               "wet_pct": round(float(wet0[valid].mean()) * 100, 2),
               "land_wet_pct": round(float(wet0[lv].mean()) * 100, 3)
               if lv.any() else None,
               "water_dry_pct": round(float((~wet0[wv]).mean()) * 100, 3)
               if wv.any() else None}
        rec["refused"] = refusal(rec)
        quality[c["id"]] = rec

        if rec["refused"] is None:
            entry = {"id": c["id"], "date": c["date"], "season": c["season"],
                     "doy": c["doy"], "platform": c["platform"],
                     "slc_off": c["slc_off"], "cloud": rec["cloud"]}
            entry.update(fetch.areas_km2(mndwi, valid))
            series.append(entry)
            for name, win in WINDOWS:
                if not fetch.in_window(c["doy"], win):
                    continue
                acc[f"{name}_obs"] += valid.astype(np.uint8)
                for t in fetch.MNDWI_THRESHOLDS:
                    acc[f"{name}_wet{t:+.2f}"] += (valid & (mndwi > t)).astype(np.uint8)

        if verbose:
            lw = "n/a" if rec["land_wet_pct"] is None else f"{rec['land_wet_pct']:6.2f}%"
            print(f"[{i+1}/{len(pending)}] {c['id']} doy {c['doy']:3d} "
                  f"wet {rec['wet_pct']:5.1f}%  land-as-water {lw}"
                  f"{'  REFUSED' if rec['refused'] else ''}  "
                  f"{time.time()-t0:.1f}s", flush=True)
        if (i + 1) % 10 == 0 or i + 1 == len(pending):
            _save(quality, series, acc)
    _save(quality, series, acc)
    return quality, series, acc


def refusal(rec):
    """Why a scene is refused, or None."""
    if rec.get("land_wet_pct") is None:
        return None
    if rec["land_wet_pct"] > MAX_LAND_WET_PCT:
        # Three decimals, which is what the register stores: at one decimal a
        # scene at 5.001% printed "calls 5.0% ... (limit 5%)", a sentence that
        # reads as though it contradicted itself and that a reader could not
        # reproduce from the number shown.
        return (f"calls {rec['land_wet_pct']:.3f}% of reference land water "
                f"(limit {MAX_LAND_WET_PCT:.1f}%)")
    return None


def _save(quality, series, acc):
    json.dump(quality, open(QPATH, "w"), indent=1, sort_keys=True)
    json.dump(sorted(series, key=lambda r: r["date"]), open(SPATH, "w"), indent=1)
    np.savez_compressed(PPATH, **acc)


if __name__ == "__main__":
    q, s, a = run(force="--force" in sys.argv)
    bad = [k for k, r in q.items() if r["refused"]]
    vals = sorted(r["land_wet_pct"] for r in q.values()
                  if r["land_wet_pct"] is not None)
    print(f"\n{len(q)} scenes measured, {len(s)} accepted, {len(bad)} refused")
    if vals:
        print(f"land-as-water percentiles  p50={np.percentile(vals,50):.2f}  "
              f"p90={np.percentile(vals,90):.2f}  p99={np.percentile(vals,99):.2f}  "
              f"max={max(vals):.2f}")
    for k in sorted(bad):
        print(f"  refused {k}  {q[k]['refused']}")
    print(f"\npooled.npz {os.path.getsize(PPATH)/1e6:.1f} MB")

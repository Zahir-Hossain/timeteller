"""A quality register for every cloud-free dry-season scene in the series.

For each candidate scene this measures the two mistakes the chapter cannot
tolerate, against the reference masks in ``reference.py``:

* ``land_wet_pct``  -- the share of reference land the scene calls water
* ``water_dry_pct`` -- the share of reference water the scene calls land

A tide moves the coast; it does not turn the inside of a polder into water or
the open Bay of Bengal into ground. Both figures should therefore be small for
every usable scene, and a scene where either is large has an atmosphere or a
calibration problem rather than a high tide.

    python3 tools/sundarbans/quality.py            # measure anything not yet measured
    python3 tools/sundarbans/quality.py --force    # measure everything again

Writes ``cache/quality.json``. ``run.py`` reads it and refuses the scenes it
condemns, so the threshold is applied in one place and recorded in another.
"""
import json
import os
import sys
import time

import numpy as np

import fetch
import reference
from run import EPOCHS

HERE = os.path.dirname(os.path.abspath(__file__))
QPATH = os.path.join(HERE, "cache", "quality.json")

# A scene is refused if it calls this share of reference land water. The value
# is set from the measured distribution, which is bimodal with a wide empty gap;
# see ``docs/sundarbans.md``. It is not tuned to any individual scene.
MAX_LAND_WET_PCT = 5.0


def load():
    if os.path.exists(QPATH):
        return json.load(open(QPATH))
    return {}


def refused(rec):
    """Why a scene is refused, or None. ``rec`` is a quality register entry."""
    if rec is None:
        return None            # never measured: not a judgement either way
    if rec["land_wet_pct"] > MAX_LAND_WET_PCT:
        return (f"calls {rec['land_wet_pct']:.1f}% of reference land water "
                f"(limit {MAX_LAND_WET_PCT:.0f}%)")
    return None


def main(argv):
    force = "--force" in argv
    land, water = reference.load()
    reg = {} if force else load()
    todo = []
    for a, b in EPOCHS:
        for y in range(a, b + 1):
            for c in fetch.candidates(y):
                if fetch.unusable_because(c) is None and c["id"] not in reg:
                    todo.append((a, c))
    print(f"{len(todo)} scenes to measure, {len(reg)} already in the register", flush=True)
    for i, (a, c) in enumerate(todo):
        t0 = time.time()
        mndwi, valid = fetch.read_scene(c["item"])
        wet = valid & (mndwi > 0.0)
        lv, wv = land & valid, water & valid
        rec = {"epoch": a, "date": c["date"], "platform": c["platform"],
               "cloud": round(c["cloud"], 2),
               "slc_off": bool(fetch.is_slc_off(c)),
               "valid_pct": round(float(valid.mean()) * 100, 2),
               "wet_pct": round(float(wet[valid].mean()) * 100, 2),
               "land_wet_pct": round(float(wet[lv].mean()) * 100, 3),
               "water_dry_pct": round(float((~wet[wv]).mean()) * 100, 3)}
        reg[c["id"]] = rec
        print(f"[{i+1}/{len(todo)}] {c['id']}  wet {rec['wet_pct']:5.1f}%  "
              f"land-as-water {rec['land_wet_pct']:6.2f}%  "
              f"water-as-land {rec['water_dry_pct']:5.2f}%  "
              f"{time.time()-t0:.1f}s", flush=True)
        json.dump(reg, open(QPATH, "w"), indent=1, sort_keys=True)
    vals = sorted(r["land_wet_pct"] for r in reg.values())
    bad = [k for k, r in reg.items() if refused(r)]
    print(f"\n{len(reg)} scenes measured.  land-as-water percentiles "
          f"p50={np.percentile(vals,50):.2f} p90={np.percentile(vals,90):.2f} "
          f"max={max(vals):.2f}")
    print(f"refused: {len(bad)}")
    for k in sorted(bad):
        print(f"  {k}  {refused(reg[k])}")


if __name__ == "__main__":
    main(sys.argv[1:])

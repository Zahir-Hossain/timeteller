"""Fetch one epoch at a time and cache its water-occurrence accumulators.

For each epoch this reads several dry-season scenes and accumulates, per pixel:

* ``obs``   -- how many times the pixel was validly observed
* ``wet_k`` -- how many of those observations had MNDWI above cut-off k

Only the accumulators are cached, not the imagery, so ``analyse.py`` can be
re-run at any occurrence threshold and any of the three MNDWI cut-offs without
a byte being downloaded again. The accumulators are the whole scientific
content of the fetch: an occurrence is a count over a denominator, and both
numbers are kept.

The pipeline runs in three passes, in this order, because the guard that
refuses an unusable scene is built from the series itself:

    python3 tools/sundarbans/run.py --unfiltered   # pass 1: every clear scene
    python3 tools/sundarbans/reference.py          # reference land and water
    python3 tools/sundarbans/quality.py            # judge every candidate scene
    python3 tools/sundarbans/run.py --force        # pass 2: the clean scenes only
    python3 tools/sundarbans/analyse.py

``cache/reference.npz`` and ``cache/quality.json`` are committed, so passes 2
and 3 reproduce without pass 1 being run again. Pass 1 exists so that the
reference masks are never derived from a cache the guard has already pruned --
that circle is what ``reference.py`` bounds and documents.

    python3 tools/sundarbans/run.py            # every epoch, skipping cached ones
    python3 tools/sundarbans/run.py 1988 2003  # just those epochs
    python3 tools/sundarbans/run.py --force    # re-fetch even if cached
"""
import json
import os
import sys
import time

import numpy as np

import fetch
import quality
from grid import grid

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")

# Five-year epochs, except the last, which is the four years to the present.
EPOCHS = [(1988, 1992), (1993, 1997), (1998, 2002), (2003, 2007),
          (2008, 2012), (2013, 2017), (2018, 2022), (2023, 2026)]
# Seven, because 1993-1997 has exactly seven cloud-free dry-season scenes in
# this path/row and an epoch should not be given fewer looks than its
# neighbours without the tau ladder noticing; see ``analyse.py`` on why the
# number of looks has to be comparable between epochs.
SCENES_PER_EPOCH = 7


def epoch_path(a):
    return os.path.join(CACHE, f"occ_{a}.npz")


def build_epoch(a, b, unfiltered=False):
    years = range(a, b + 1)
    bad = {} if unfiltered else {k: quality.refused(r)
                                 for k, r in quality.load().items()
                                 if quality.refused(r)}
    chosen, rejected, n_usable = fetch.epoch_scenes(years, SCENES_PER_EPOCH,
                                                    refuse=bad)
    if not chosen:
        raise RuntimeError(f"epoch {a}-{b}: no usable scene")
    _, w, h = grid()
    obs = np.zeros((h, w), np.uint16)
    wet = [np.zeros((h, w), np.uint16) for _ in fetch.MNDWI_THRESHOLDS]
    scenes = []
    for c in chosen:
        t0 = time.time()
        mndwi, valid = fetch.read_scene(c["item"])
        obs += valid
        for k, thr in enumerate(fetch.MNDWI_THRESHOLDS):
            wet[k] += valid & (mndwi > thr)
        slc_off = fetch.is_slc_off(c)
        scenes.append({"id": c["id"], "date": c["date"], "platform": c["platform"],
                       "cloud": round(c["cloud"], 2),
                       "valid_pct": round(float(valid.mean()) * 100, 3),
                       "slc_off": bool(slc_off),
                       "wet_pct_at_0": round(float((valid & (mndwi > 0.0)).sum()
                                                   / max(int(valid.sum()), 1)) * 100, 2)})
        print(f"    {c['id']}  {c['date']}  cloud {c['cloud']:.1f}%  "
              f"valid {scenes[-1]['valid_pct']:.1f}%  "
              f"wet {scenes[-1]['wet_pct_at_0']:.1f}%  {time.time()-t0:.1f}s", flush=True)
    meta = {"epoch": [a, b], "scenes": scenes, "n_usable_candidates": n_usable,
            "unfiltered": bool(unfiltered),
            "rejected": rejected[:40], "n_rejected": len(rejected),
            "mndwi_thresholds": list(fetch.MNDWI_THRESHOLDS),
            "scenes_per_epoch_cap": SCENES_PER_EPOCH,
            "grid": {"width": w, "height": h, "res_m": 30.0, "epsg": 32646}}
    np.savez_compressed(epoch_path(a), obs=obs, wet0=wet[0], wet1=wet[1],
                        wet2=wet[2], meta=json.dumps(meta))
    return meta


def main(argv):
    os.makedirs(CACHE, exist_ok=True)
    force = "--force" in argv
    unfiltered = "--unfiltered" in argv
    want = [int(x) for x in argv if x.isdigit()]
    for a, b in EPOCHS:
        if want and a not in want:
            continue
        if os.path.exists(epoch_path(a)) and not force:
            print(f"  {a}-{b}: cached", flush=True)
            continue
        print(f"  {a}-{b}: fetching", flush=True)
        m = build_epoch(a, b, unfiltered=unfiltered)
        print(f"  {a}-{b}: {len(m['scenes'])} scenes of {m['n_usable_candidates']} usable",
              flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])

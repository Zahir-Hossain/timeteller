"""Reference land and water masks, used only to judge whether a scene is usable.

Haze raises green reflectance and lowers short-wave infrared, so it pushes MNDWI
up everywhere at once and a hazy scene reports a flood that is not there.
``eo:cloud_cover`` and the ``qa_pixel`` cloud bits do not catch it -- on the
Sundarbans coast a scene with **0.0% cloud in its own metadata** classified 83%
of the window as water. North-east Bangladesh has a winter haze season, so the
same guard is needed here, and it is stated the same way:

    **a scene that classifies known permanent land as water is not usable.**

The reference set has to come from the series itself, which is circular unless
the circle is bounded. It is bounded like this:

* It is built from a **fixed subset** of ``PER_BUCKET`` gap-free scenes in each
  of the eight epochs, in each of **three** season windows -- the lowest-cloud
  ones, chosen deterministically, so the subset is a function of the catalogue
  and not of anything measured later.
* A pixel joins reference **land** only if it is dry in at least ``AGREE`` of its
  observations in **all three** windows, and reference **water** only if it is
  wet in at least ``AGREE`` of all three. A pixel that is land in the dry season
  and water after the monsoon -- which is most of this window, and is the
  chapter's whole subject -- joins neither.

The third window, ``fetch.ONSET`` (October), is here because of a fault this
pipeline had and this file records. With the reference built only from the
November and February windows, "reference land" meant *ground that is dry by
November*, and the guard then read the **flood itself** as a defect: the first
three October scenes of the series were refused for calling 13.5%, 7.8% and 6.3%
of reference land water, and the figure fell monotonically with day-of-season --
2.1% by 10 November, 0.2% by 18 March. That is a basin draining, which is the
subject, not haze. Requiring dryness in October as well makes reference land mean
*ground that is dry even before the basin empties*, which is the thing a scene
must agree with whatever date it was taken.

With ``AGREE`` at 0.80, a hazy minority cannot move a pixel across the boundary
unless more than a fifth of the subset is hazy. The masks are a **test
instrument**, not a measurement, and nothing the chapter reports is derived from
them.
"""
import json
import os
import sys

import numpy as np

import candidates
import fetch

HERE = os.path.dirname(os.path.abspath(__file__))
REF_PATH = os.path.join(HERE, "cache", "reference.npz")

PER_BUCKET = 2          # gap-free scenes per epoch per seasonal window
AGREE = 0.80            # share of observations that must agree
MIN_OBS = 4             # minimum observations in each window


def subset(cands=None):
    """The fixed scenes the reference is built from, chosen from the catalogue."""
    ok = candidates.usable(cands)
    chosen = []
    for a, b in fetch.EPOCHS:
        for name, win in (("onset", fetch.ONSET), ("full", fetch.FULL),
                          ("empty", fetch.EMPTY)):
            bucket = [c for c in ok
                      if a <= c["season"] <= b and fetch.in_window(c["doy"], win)
                      and not c["slc_off"]]
            bucket.sort(key=lambda c: (c["cloud"], c["id"]))
            chosen += [dict(c, window=name) for c in bucket[:PER_BUCKET]]
    return chosen


def build(verbose=True):
    sub = subset()
    acc = {w: {"dry": None, "obs": None}
           for w in ("onset", "full", "empty")}
    for i, c in enumerate(sub):
        item = candidates.item_for(c["id"])
        mndwi, valid = fetch.read_scene(item)
        dry = valid & (mndwi <= 0.0)
        w = c["window"]
        for key, arr in (("dry", dry), ("obs", valid)):
            cur = acc[w][key]
            acc[w][key] = arr.astype(np.uint16) if cur is None \
                else cur + arr.astype(np.uint16)
        if verbose:
            print(f"[{i+1}/{len(sub)}] {c['id']} {w:5s} cloud {c['cloud']:.2f}",
                  flush=True)

    enough = None
    land = water = None
    for w in ("onset", "full", "empty"):
        obs = acc[w]["obs"].astype(np.int32)
        dry = acc[w]["dry"].astype(np.int32)
        have = obs >= MIN_OBS
        is_land = have & (dry >= np.ceil(AGREE * obs))
        is_water = have & ((obs - dry) >= np.ceil(AGREE * obs))
        land = is_land if land is None else (land & is_land)
        water = is_water if water is None else (water & is_water)
        enough = have if enough is None else (enough & have)

    meta = {"per_bucket": PER_BUCKET, "agree": AGREE, "min_obs": MIN_OBS,
            "n_scenes": len(sub), "scene_ids": [c["id"] for c in sub],
            "land_px": int(land.sum()), "water_px": int(water.sum()),
            "enough_px": int(enough.sum())}
    np.savez_compressed(REF_PATH, land=land, water=water,
                        meta=json.dumps(meta))
    return land, water


def load():
    if not os.path.exists(REF_PATH):
        return build()
    z = np.load(REF_PATH)
    return z["land"], z["water"]


def meta():
    return json.loads(str(np.load(REF_PATH)["meta"]))


if __name__ == "__main__":
    if "--list" in sys.argv:
        for c in subset():
            print(f"{c['id']}  {c['date']}  {c['window']:5s} doy {c['doy']:3d} "
                  f"cloud {c['cloud']:.2f}")
        raise SystemExit
    land, water = build()
    m = meta()
    px = 900 / 1e6
    print(f"\nbuilt from {m['n_scenes']} scenes")
    print(f"reference land  {int(land.sum()):>9,} px = {land.sum()*px:8.1f} km2")
    print(f"reference water {int(water.sum()):>9,} px = {water.sum()*px:8.1f} km2")
    print(f"neither (the seasonal ground and the thinly observed): "
          f"{int((~land & ~water).sum()):>9,} px")

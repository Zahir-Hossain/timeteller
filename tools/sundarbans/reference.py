"""Reference land and water masks, used only to judge whether a scene is usable.

Two scenes in the first pass of this pipeline reported 74% and 83% of the window
as water where every other scene of the series reports 40-52%, with cloud cover
in their own metadata of 3.0% and 0.0%. A water index that calls three quarters
of the Sundarbans water in February is not measuring a tide; it is measuring
haze, which raises green reflectance and lowers short-wave infrared and so
pushes MNDWI up everywhere at once. ``eo:cloud_cover`` and the ``qa_pixel``
cloud bits do not catch it.

The guard is a direct statement of the failure rather than an outlier rule:
**a scene that classifies known permanent land as water is not usable.**

The reference set has to come from the series itself, which is circular unless
the circle is bounded. It is bounded like this: a pixel joins the reference land
only if its water occurrence is below ``DRY`` in at least ``MIN_EPOCHS`` of the
eight epochs. One bad scene in an epoch of six raises that epoch's occurrence by
at most 1/6, so it can spoil at most the epochs it appears in -- and there are
three such scenes in eight epochs. Requiring six clean epochs out of eight
therefore cannot be swung by them, and the masks below are computed from the
first-pass cache deliberately, before any scene has been rejected.

The masks are a *test instrument*, not a measurement, and nothing the chapter
reports is derived from them.
"""
import glob
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")

DRY, WET = 0.10, 0.90      # occurrence bounds for "dry" and "wet" in one epoch
MIN_EPOCHS = 6             # how many of the eight epochs must agree
REF_PATH = os.path.join(CACHE, "reference.npz")


def build():
    files = sorted(glob.glob(os.path.join(CACHE, "occ_*.npz")))
    if len(files) < 8:
        raise RuntimeError(f"need all eight epochs cached, found {len(files)}")
    dry = wet = None
    for f in files:
        z = np.load(f)
        obs = z["obs"].astype(np.int32)
        occ = np.where(obs > 0, z["wet1"] / np.maximum(obs, 1), np.nan)
        d = (occ < DRY) & (obs > 0)
        w = (occ > WET) & (obs > 0)
        dry = d.astype(np.uint8) if dry is None else dry + d
        wet = w.astype(np.uint8) if wet is None else wet + w
    land = dry >= MIN_EPOCHS
    water = wet >= MIN_EPOCHS
    np.savez_compressed(REF_PATH, land=land, water=water,
                        meta=json.dumps({"dry": DRY, "wet": WET,
                                         "min_epochs": MIN_EPOCHS,
                                         "n_epochs": len(files),
                                         "land_px": int(land.sum()),
                                         "water_px": int(water.sum())}))
    return land, water


def load():
    if not os.path.exists(REF_PATH):
        return build()
    z = np.load(REF_PATH)
    return z["land"], z["water"]


if __name__ == "__main__":
    land, water = build()
    print(f"reference land  {int(land.sum()):>9,} px = {land.sum()*900/1e6:8.1f} km2")
    print(f"reference water {int(water.sum()):>9,} px = {water.sum()*900/1e6:8.1f} km2")
    print(f"neither         {int((~land & ~water).sum()):>9,} px")

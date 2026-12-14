"""The independent water reference: JRC Global Surface Water occurrence.

Pekel et al. 2016, *High-resolution mapping of global surface water and its
long-term changes*, Nature 540, delivered through the Planetary Computer as
collection ``jrc-gsw``. For every 30 m pixel the ``occurrence`` band reports the
percentage of Landsat observations between 1984 and 2021 in which that pixel was
water, by the JRC's own classifier -- not by this one.

It is used here for two things and not for a third.

**It separates permanent channel from everything else.** The Buriganga, Turag,
Balu, Dhaleshwari and Shitalakshya are water in most observations of most years;
boro paddy and a filled wetland are not. Occurrence >= 75% picks out the former,
which is the conventional "permanent water" cut in the JRC's own documentation.
That matters because a river that never went anywhere, counted inside the
boundary, can hide a wetland loss behind it -- and whether a published figure
includes the rivers is one of the reasons published figures disagree.

**It is a registration check.** Shifting this chapter's own water mask against
the JRC layer and finding agreement peaks at zero offset is evidence the epochs
are where they claim to be.

**It is not ground truth for a single February.** JRC counts every season across
37 years; a February measurement of a monsoon-flooded field legitimately
disagrees with it. That confusion wasted a day on the Jamuna chapter and is
recorded in ``timeteller/jamuna-chapter.md``.
"""
import json
import os
import pathlib
import sys
import urllib.request

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from scipy import ndimage

import scenes

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas

from grid import EPSG, FRAME_WGS84, grid

JRC_COLLECTION = "jrc-gsw"
PERMANENT_PCT = 75
EVER_PCT = 5
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "cache", "jrc.npz")


def _fetch():
    body = {"collections": ["jrc-gsw"], "bbox": list(FRAME_WGS84), "limit": 10}
    r = urllib.request.Request(scenes.STAC, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    feats = json.load(urllib.request.urlopen(r, timeout=180))["features"]
    if not feats:
        raise RuntimeError("no jrc-gsw item covers the Dhaka frame")
    transform, w, h = grid()
    acc = np.zeros((h, w), np.int16) - 1
    used = []
    for f in feats:
        href = f["assets"]["occurrence"]["href"]

        def read(force, href=href):
            with rasterio.open(
                    pcsas.sign(href, JRC_COLLECTION, force=force)) as src:
                with WarpedVRT(src, crs=f"EPSG:{EPSG}", transform=transform,
                               width=w, height=h,
                               resampling=Resampling.nearest) as vrt:
                    return vrt.read(1, masked=True)

        occ = pcsas.with_retry(read)
        take = (~occ.mask) & (acc < 0) if np.ma.is_masked(occ) else (acc < 0)
        acc[take] = np.asarray(occ)[take]
        used.append(f["id"])
        if (acc >= 0).all():
            break
    if not (acc >= 0).all():
        raise RuntimeError(f"jrc-gsw covers only {float((acc>=0).mean()):.4f} "
                           f"of the frame from items {used}")
    return acc.astype(np.uint8), used


def build():
    occ, used = _fetch()
    perm = occ >= PERMANENT_PCT
    # The river *channels*: the connected bodies of permanent water, excluding
    # isolated permanent ponds, which are water bodies but not channel.
    lab, n = ndimage.label(perm, ndimage.generate_binary_structure(2, 2))
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    keep = np.flatnonzero(sizes >= 1000)        # >= 90 ha
    channels = np.isin(lab, keep)
    meta = {"items": used, "permanent_pct": PERMANENT_PCT,
            "permanent_km2": round(float(perm.sum()) * 900 / 1e6, 2),
            "channel_km2": round(float(channels.sum()) * 900 / 1e6, 2),
            "channel_components": int(len(keep)),
            "ever_pct": EVER_PCT,
            "ever_km2": round(float((occ >= EVER_PCT).sum()) * 900 / 1e6, 2)}
    np.savez_compressed(PATH, occurrence=occ, channels=np.packbits(channels),
                        meta=json.dumps(meta))
    return occ, channels, meta


def load():
    _, w, h = grid()
    if not os.path.exists(PATH):
        return build()
    z = np.load(PATH)
    ch = np.unpackbits(z["channels"])[: h * w].reshape(h, w).astype(bool)
    return z["occurrence"], ch, json.loads(str(z["meta"]))


if __name__ == "__main__":
    occ, ch, meta = load()
    print(json.dumps(meta, indent=1))

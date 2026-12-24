"""The river corridor, from an independent dataset.

February in Bangladesh is boro rice season. Hundreds of square kilometres of
paddy are deliberately flooded, and flooded paddy is water by any index. In
most years the paddy stays separate from the channel, but in some years it
connects to it through an irrigation canal or a wet bund one or two pixels
wide -- and then "the largest connected body of water" stops meaning the river
and starts meaning the river plus the floodplain. Measured on this reach that
failure takes the February channel from a normal 150-190 km2 to 1,176 km2.

The fix is geographic rather than a tuned number. The channel is measured only
inside the corridor that the river has occupied at some point in the satellite
record, and that corridor comes from somebody else's data: the JRC Global
Surface Water occurrence layer, Pekel et al. 2016, which reports for every
30 m pixel the percentage of Landsat observations between 1984 and 2021 in
which it was water.

Paddy and the river separate cleanly on that layer, because paddy is water for
a few weeks in some years (low occurrence) while a braided channel bed is water
for much of most years (high occurrence). The corridor is the largest connected
body of pixels above 10% occurrence, then buffered outward by 600 m to allow
for migration after 2021, which the corridor cannot know about.

What this does *not* do: it cannot rescue a year in which the real channel left
the corridor, and it does not make a contaminated scene good. It makes the
contamination visible and measurable, which is what the diagnostics report.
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
from rasterio.windows import from_bounds
from scipy import ndimage

import fetch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas

from grid import EPSG, REACH_WGS84, grid, reach_utm

JRC_COLLECTION = "jrc-gsw"
OCCURRENCE_PCT = 10
BUFFER_M = 600.0
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
PATH = os.path.join(CACHE, "corridor.npz")


def _fetch_occurrence():
    body = {"collections": ["jrc-gsw"], "bbox": list(REACH_WGS84), "limit": 5}
    r = urllib.request.Request(fetch.STAC, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    feats = json.load(urllib.request.urlopen(r, timeout=120))["features"]
    if not feats:
        raise RuntimeError("no jrc-gsw item covers the reach")
    href = feats[0]["assets"]["occurrence"]["href"]
    transform, w, h = grid()
    l, b, r_, t = reach_utm()

    def read(force):
        with rasterio.open(pcsas.sign(href, JRC_COLLECTION, force=force)) as src:
            with WarpedVRT(src, crs=f"EPSG:{EPSG}", transform=transform,
                           width=w, height=h,
                           resampling=Resampling.nearest) as vrt:
                return vrt.read(1)

    return pcsas.with_retry(read), feats[0]["id"]


def build():
    occ, item_id = _fetch_occurrence()
    wet = occ >= OCCURRENCE_PCT
    lab, n = ndimage.label(wet, structure=ndimage.generate_binary_structure(2, 2))
    if n == 0:
        raise RuntimeError("JRC occurrence has no water in the reach")
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    belt = lab == sizes.argmax()
    r_px = int(round(BUFFER_M / 30.0))
    yy, xx = np.ogrid[-r_px:r_px + 1, -r_px:r_px + 1]
    disk = (yy * yy + xx * xx) <= r_px * r_px
    corridor = ndimage.binary_dilation(belt, structure=disk)
    meta = {"jrc_item": item_id, "occurrence_pct": OCCURRENCE_PCT,
            "buffer_m": BUFFER_M,
            "belt_km2": round(float(belt.sum()) * 900 / 1e6, 2),
            "corridor_km2": round(float(corridor.sum()) * 900 / 1e6, 2),
            "corridor_share_of_window": round(float(corridor.mean()), 4)}
    np.savez_compressed(PATH, corridor=np.packbits(corridor),
                        belt=np.packbits(belt),
                        meta=json.dumps(meta))
    return corridor, meta


def load(build_if_missing=False):
    """Read the committed corridor. By default REFUSE to build it.

    Building fetches the JRC occurrence layer from Planetary Computer. Two CI
    jobs call this while claiming to run from the committed cache with no
    network at all -- the chars chapter and the Jamuna "when" chapter -- and
    with a silent fallback that claim is conditional on a file being present:
    delete ``cache/corridor.npz`` and an "offline" recompute quietly rebuilds
    the corridor from a live service, gets a possibly different answer, and
    passes. So the default raises, and ``__main__`` opts in.
    """
    _, w, h = grid()
    if not os.path.exists(PATH):
        if not build_if_missing:
            raise FileNotFoundError(
                f"{PATH} is missing and load() will not fetch it. "
                "Rebuild it deliberately with: python3 tools/chars/corridor.py")
        return build()
    z = np.load(PATH)
    c = np.unpackbits(z["corridor"])[: h * w].reshape(h, w).astype(bool)
    return c, json.loads(str(z["meta"]))


if __name__ == "__main__":
    # The one caller allowed to fetch: running this module IS the rebuild.
    c, meta = load(build_if_missing=True)
    print(json.dumps(meta, indent=1))

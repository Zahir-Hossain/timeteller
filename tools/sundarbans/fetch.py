"""Scene selection and windowed reads from Landsat Collection 2 Level-2.

Source: Microsoft Planetary Computer, collection ``landsat-c2-l2``, carrying
USGS Landsat Collection 2 Level-2 surface reflectance. Asset hrefs are signed
with a short-lived SAS token from ``/api/sas/v1/token/{collection}``. No key.

Three choices here are scientific rather than conveniences:

* **One path/row for the whole series.** Every scene is WRS-2 path 137,
  row 045. See ``grid.py``.

* **Many scenes per epoch, not one.** On a tidal coast a single image gives the
  shoreline at one unknown tide stage, and in the Sundarbans the intertidal
  flats are hundreds of metres to kilometres wide. Landsat crosses at a fixed
  local solar time, but the semi-diurnal tide advances about 50 minutes a day,
  so the tide phase at overpass cycles through completely every fortnight.
  Several scenes spread over an epoch therefore sample tide phase, and what
  this pipeline measures is **how often a pixel is water**, not where the line
  was on one morning.

* **Landsat 7 SLC-off scenes are kept, but taken last.** The chars pipeline
  excludes them outright, because a wedge-shaped gap breaks the ring of water
  that defines an island. Here nothing depends on connectivity: a gap is simply
  an unobserved pixel, carried in the validity mask and divided out of the
  occurrence. But the SLC gaps are **fixed in scene geometry**, so six SLC-off
  scenes of one path/row have very nearly the same gaps, and an epoch built
  only from them leaves about a quarter of the window with no observations at
  all. Selection therefore takes every gap-free scene an epoch has before it
  takes any SLC-off one. What gaps still cost is observation count, so every
  pixel carries how many valid observations it got, and pixels under the floor
  are reported as unmeasured rather than as land or water.
"""
import json
import pathlib
import sys
import urllib.request
from datetime import date

import numpy as np
import rasterio
from rasterio.windows import from_bounds

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas

from grid import EPSG, WINDOW_WGS84, grid, window_utm

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
COLLECTION = "landsat-c2-l2"

# Landsat Collection 2 Level-2 surface reflectance scaling (USGS DN -> reflectance)
SR_SCALE, SR_OFFSET = 0.0000275, -0.2

WRS_PATH, WRS_ROW = "137", "045"
DRY_FROM, DRY_TO = (1, 1), (3, 15)    # (month, day) inclusive dry-season window
MAX_CLOUD = 10.0

# The three MNDWI cut-offs the occurrence grids are accumulated at, so the
# reader can move the water definition without the imagery being read again.
MNDWI_THRESHOLDS = (-0.10, 0.00, 0.10)

def sign(href, force=False):
    """Sign an asset href. See ``tools/pcsas.py`` for why ``force`` exists."""
    return pcsas.sign(href, COLLECTION, force=force)


def _post(body):
    r = urllib.request.Request(STAC, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=180))


def candidates(year):
    """Every path-137/row-045 dry season scene for one year, usable or not."""
    body = {"collections": ["landsat-c2-l2"], "bbox": list(WINDOW_WGS84),
            "datetime": f"{year}-{DRY_FROM[0]:02d}-{DRY_FROM[1]:02d}T00:00:00Z/"
                        f"{year}-{DRY_TO[0]:02d}-{DRY_TO[1]:02d}T23:59:59Z",
            "limit": 100,
            "query": {"landsat:wrs_path": {"eq": WRS_PATH},
                      "landsat:wrs_row": {"eq": WRS_ROW}}}
    out = []
    for it in _post(body).get("features", []):
        p = it["properties"]
        out.append({"id": it["id"], "date": p["datetime"][:10],
                    "platform": p.get("platform"),
                    "cloud": float(p.get("eo:cloud_cover", 100.0)),
                    "tier": "T1" if it["id"].endswith("_T1") else "T2",
                    "item": it})
    return out


SLC_OFF_FROM = "2003-06-01"


def is_slc_off(c):
    """True for a Landsat 7 scene after the scan line corrector failed."""
    return c["platform"] == "landsat-7" and c["date"] >= SLC_OFF_FROM


def unusable_because(c):
    if c["cloud"] >= MAX_CLOUD:
        return "cloud >= %.0f%%" % MAX_CLOUD
    if c["tier"] != "T1":
        return "not tier 1"
    return None


def epoch_scenes(years, cap, refuse=None):
    """Up to ``cap`` usable scenes for an epoch, with the full audit trail.

    ``refuse`` maps a scene id to the reason it may not be used, and comes from
    the quality register in ``quality.py``: a scene that classifies known
    permanent land as water is excluded here and recorded in ``rejected``
    alongside the ones the metadata already ruled out.

    Selection is by gap-free before SLC-off, then lowest cloud cover, then
    date, and at most one scene per calendar year is taken before any year is
    given a second -- so an epoch cannot end up with four images from one
    February and nothing from the other four years, which would defeat the
    point of spreading over tide phases.
    """
    refuse = refuse or {}
    seen, rejected = [], []
    for y in years:
        for c in candidates(y):
            why = unusable_because(c) or refuse.get(c["id"])
            if why is None:
                c["year"] = y
                seen.append(c)
            else:
                rejected.append({"id": c["id"], "cloud": c["cloud"], "why": why})
    seen.sort(key=lambda c: (is_slc_off(c), round(c["cloud"], 1), c["date"]))
    chosen, used_years = [], set()
    for rounds in range(1, 6):
        for c in seen:
            if len(chosen) >= cap:
                break
            if c in chosen:
                continue
            if sum(1 for x in chosen if x["year"] == c["year"]) < rounds:
                chosen.append(c)
                used_years.add(c["year"])
        if len(chosen) >= cap:
            break
    chosen.sort(key=lambda c: c["date"])
    return chosen, rejected, len(seen)


def _band(href, w, h, force=False):
    """Read one band onto the fixed grid. Returns (values, valid).

    Every scene of this path/row is already EPSG:32646 at 30 m, which is the
    measurement grid, so this is a windowed read and not a reprojection: no
    interpolation touches the data. If a scene ever arrives in another
    projection or at another pixel size the read fails loudly rather than
    silently resampling, because a resampled epoch is not comparable with an
    unresampled one.
    """
    l, b, r, t = window_utm()
    with rasterio.open(sign(href, force=force)) as src:
        if src.crs.to_epsg() != EPSG:
            raise RuntimeError(f"{href}: EPSG {src.crs.to_epsg()}, expected {EPSG}")
        if abs(src.res[0] - 30.0) > 1e-6 or abs(src.res[1] - 30.0) > 1e-6:
            raise RuntimeError(f"{href}: pixel {src.res}, expected 30 m")
        win = from_bounds(l, b, r, t, src.transform)
        off = (abs(win.col_off - round(win.col_off)),
               abs(win.row_off - round(win.row_off)))
        if max(off) > 0.01:
            raise RuntimeError(f"{href}: grid misaligned by {off} px")
        win = win.round_offsets().round_lengths()
        a = src.read(1, window=win, boundless=True, fill_value=0)
        nod = src.nodata
    if a.shape != (h, w):
        raise RuntimeError(f"{href}: read {a.shape}, expected {(h, w)}")
    a = a.astype(np.int32)
    # Zero is the Collection 2 fill value for the reflectance bands. Validity is
    # its own mask so that fill can never be mistaken for a dark, and therefore
    # wet-looking, surface.
    valid = a != 0 if nod in (None, 0) else a != nod
    return a, valid


def read_scene(item):
    """MNDWI and a validity mask for one scene, on the fixed grid.

    All three bands are read under one ``with_retry``, so that a signature that
    expires mid-scene costs a re-read of the whole scene rather than leaving two
    bands signed by a dead token and one by a live one.
    """
    _, w, h = grid()
    a = item["assets"]

    def read3(force):
        return (_band(a["green"]["href"], w, h, force=force),
                _band(a["swir16"]["href"], w, h, force=force),
                _band(a["qa_pixel"]["href"], w, h, force=force))

    (g, gv), (s, sv), (qa, _) = pcsas.with_retry(read3)
    green = g * SR_SCALE + SR_OFFSET
    swir = s * SR_SCALE + SR_OFFSET
    # qa_pixel bit 0 = fill, bit 1 = dilated cloud, bit 3 = cloud, bit 4 = shadow
    fill = (qa & 1) != 0
    dilated = (qa & (1 << 1)) != 0
    cloudy = (qa & (1 << 3)) != 0
    shadow = (qa & (1 << 4)) != 0
    valid = gv & sv & ~fill & ~dilated & ~cloudy & ~shadow
    denom = green + swir
    with np.errstate(invalid="ignore", divide="ignore"):
        mndwi = np.where(denom != 0, (green - swir) / denom, 0.0)
    # A pixel whose two bands sum to zero has no index; it is not water.
    valid &= denom != 0
    return mndwi.astype(np.float32), valid

"""Scene selection and windowed reads from Landsat Collection 2 Level-2.

Source: Microsoft Planetary Computer, collection ``landsat-c2-l2``, which
carries USGS Landsat Collection 2 Level-2 surface reflectance. Asset hrefs are
signed with a short-lived SAS token from ``/api/sas/v1/token/{collection}``.

Two choices here are scientific, not conveniences:

* **One path/row for the whole series.** Every epoch is WRS-2 path 138, row 43.
  A mosaic of two paths would put a seam through the reach and would mix two
  acquisition dates, which for a river that moves in a season is a real error.

* **Landsat 7 is excluded after 31 May 2003.** The ETM+ scan line corrector
  failed on that date, leaving wedge-shaped gaps covering roughly 22% of each
  scene. A gap crossing a sand island either splits it in two or breaks the
  ring of water around it, so an SLC-off scene cannot be used to count islands
  that are defined by being fully enclosed. Years whose only cloud-free dry
  season scene is SLC-off are therefore left out of the series rather than
  measured badly.
"""
import json
import pathlib
import sys
import urllib.request
from datetime import date

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas

from grid import EPSG, REACH_WGS84, grid, reach_utm

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
COLLECTION = "landsat-c2-l2"

# Landsat Collection 2 Level-2 surface reflectance scaling (USGS DN -> reflectance)
SR_SCALE, SR_OFFSET = 0.0000275, -0.2

SLC_OFF = date(2003, 6, 1)
DRY_FROM, DRY_TO = (1, 20), (3, 10)   # (month, day) inclusive window
TARGET = (2, 15)                      # tie-break: closest to mid-February
MAX_CLOUD = 10.0

def sign(href, force=False):
    """Sign an asset href. See ``tools/pcsas.py`` for why ``force`` exists."""
    return pcsas.sign(href, COLLECTION, force=force)


def _post(body):
    r = urllib.request.Request(STAC, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=120))


def candidates(year):
    """Every path-138/row-43 dry season scene for one year, usable or not."""
    body = {"collections": ["landsat-c2-l2"], "bbox": list(REACH_WGS84),
            "datetime": f"{year}-{DRY_FROM[0]:02d}-{DRY_FROM[1]:02d}T00:00:00Z/"
                        f"{year}-{DRY_TO[0]:02d}-{DRY_TO[1]:02d}T23:59:59Z",
            "limit": 100,
            "query": {"landsat:wrs_path": {"eq": "138"},
                      "landsat:wrs_row": {"eq": "043"}}}
    out = []
    for it in _post(body).get("features", []):
        p = it["properties"]
        d = date.fromisoformat(p["datetime"][:10])
        out.append({"id": it["id"], "date": d, "platform": p.get("platform"),
                    "cloud": float(p.get("eo:cloud_cover", 100.0)),
                    "tier": "T1" if it["id"].endswith("_T1") else "T2",
                    "item": it})
    return out


def usable(c):
    if c["cloud"] >= MAX_CLOUD:
        return "cloud >= %.0f%%" % MAX_CLOUD
    if c["tier"] != "T1":
        return "not tier 1"
    if c["platform"] == "landsat-7" and c["date"] >= SLC_OFF:
        return "Landsat 7 SLC-off"
    return None


def pick(year):
    """One scene for the year, or (None, reasons) if nothing is usable."""
    cs = candidates(year)
    ok = [c for c in cs if usable(c) is None]
    if not ok:
        return None, [(c["id"], c["cloud"], usable(c)) for c in cs]
    tgt = date(year, *TARGET)
    ok.sort(key=lambda c: (round(c["cloud"], 1), abs((c["date"] - tgt).days)))
    return ok[0], [(c["id"], c["cloud"], usable(c)) for c in cs]


def _band(href, transform, w, h, force=False):
    """Read one band onto the fixed grid. Returns (values, valid).

    Every scene in this series is already EPSG:32645 at 30 m, which is the
    measurement grid, so this is a windowed read and not a reprojection: no
    interpolation touches the data at all. If a scene ever arrives in another
    projection or at another pixel size the read fails loudly rather than
    silently resampling, because a resampled epoch is not comparable with an
    unresampled one.
    """
    l, b, r, t = reach_utm()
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
    # carried as its own mask so that fill can never be mistaken for a dark, and
    # therefore wet-looking, surface.
    valid = a != 0 if nod in (None, 0) else a != nod
    return a, valid


def read_scene(item):
    """Green, SWIR1 and QA for one scene on the fixed grid.

    All three bands are read under one ``with_retry``, so that a signature that
    expires mid-scene costs a re-read of the whole scene rather than leaving two
    bands signed by a dead token and one by a live one.
    """
    transform, w, h = grid()
    a = item["assets"]

    def read3(force):
        return (_band(a["green"]["href"], transform, w, h, force=force),
                _band(a["swir16"]["href"], transform, w, h, force=force),
                _band(a["qa_pixel"]["href"], transform, w, h, force=force))

    (g, gv), (s, sv), (qa, _) = pcsas.with_retry(read3)
    green = g * SR_SCALE + SR_OFFSET
    swir = s * SR_SCALE + SR_OFFSET
    # qa_pixel bit 0 = fill, bit 3 = cloud, bit 4 = cloud shadow, bit 1 = dilated cloud
    fill = (qa & 1) != 0
    cloudy = (qa & (1 << 3)) != 0
    shadow = (qa & (1 << 4)) != 0
    dilated = (qa & (1 << 1)) != 0
    valid = gv & sv & ~fill
    return {"green": green, "swir": swir, "valid": valid,
            "cloudy": cloudy | shadow | dilated}

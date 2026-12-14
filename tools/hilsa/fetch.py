"""Read the two Landsat scenes into the measurement frame. Cached on disk.

Both scenes are WRS-2 path 137, rows 044 and 045, Landsat 9, 1 March 2024 --
the first day of the March-April closed season. Reported cloud cover 0.07% and
0.18%. Path 137 alone covers 100% of the frame, checked against the scene
footprint polygons, so there is no second path, no second day and no second
platform in this mosaic.

Two traps this pipeline is built around, both learned the hard way in this
repository:

1. `qa_pixel` marks absent pixels with the FILL BIT SET, not with zero, while
   the reflectance bands fill with 0. So a footprint taken from "the QA value
   is non-zero" treats one scene's empty margin as real QA and overwrites its
   neighbour. The footprint here is taken from the reflectance bands and the
   QA fill bit TOGETHER, one footprint per scene.

2. Collection 2 fill is DN 0, and the Level-2 scaling maps DN 0 to -0.2 in
   every band, hence to an MNDWI of exactly 0.0 -- not water at a `> 0`
   threshold by a hair, and water at any negative one. Validity is therefore
   carried as its own mask and never inferred from a value.
"""
import json
import os
import pathlib
import sys
import urllib.request

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas

import grid

# rasterio is imported lazily, inside the one function that reads a raster.
# The unit suite imports measure -> fetch for the MNDWI helper and the module
# constants and never opens a scene, so importing a 50 MB geospatial stack at
# module scope made the whole suite refuse to start on a runner that had no
# reason to install it. That is exactly how this job failed its first CI run.

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
COLLECTION = "landsat-c2-l2"
SCENES = ["LC09_L2SP_137044_20240301_02_T1", "LC09_L2SP_137045_20240301_02_T1"]
CACHE = os.path.join(os.path.dirname(__file__), "cache")

# Landsat Collection 2 Level-2 surface reflectance
SCALE, OFFSET = 0.0000275, -0.2
QA_FILL = 1 << 0
QA_CLOUD = (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4)   # dilated, cirrus, cloud, shadow


def sign(href, force=False):
    """Sign an asset href. See ``tools/pcsas.py`` for why ``force`` exists."""
    return pcsas.sign(href, COLLECTION, force=force)


def _items(ids):
    q = {"collections": ["landsat-c2-l2"], "ids": ids}
    req = urllib.request.Request(STAC, json.dumps(q).encode(),
                                 {"Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=180))
    return {f["id"]: f for f in d["features"]}


def _read_into(href, x0, y1, ncol, nrow, out, got):
    """Copy the frame window out of one asset. No resampling: the scene and the
    frame share the Collection 2 grid phase, so this is an integer offset."""
    import rasterio
    from rasterio.windows import Window
    with rasterio.open(href) as s:
        assert s.crs.to_string() == grid.CRS, f"{s.crs} != {grid.CRS}"
        assert s.res == (grid.RES, grid.RES), s.res
        # integer offset of the frame's top-left inside the scene
        c0 = (x0 - s.bounds.left) / grid.RES
        r0 = (s.bounds.top - y1) / grid.RES
        assert abs(c0 - round(c0)) < 1e-6 and abs(r0 - round(r0)) < 1e-6, \
            f"frame is not on the scene grid: {c0}, {r0}"
        c0, r0 = int(round(c0)), int(round(r0))
        # intersect the frame with the scene
        sc0, sr0 = max(c0, 0), max(r0, 0)
        sc1, sr1 = min(c0 + ncol, s.width), min(r0 + nrow, s.height)
        if sc1 <= sc0 or sr1 <= sr0:
            return None
        a = s.read(1, window=Window(sc0, sr0, sc1 - sc0, sr1 - sr0))
        dc, dr = sc0 - c0, sr0 - r0
        sl = (slice(dr, dr + a.shape[0]), slice(dc, dc + a.shape[1]))
        out[sl] = np.where(got[sl], out[sl], a)
        return sl


def load(verbose=True):
    """Return dict with green, swir, valid, cloud on the frame grid."""
    path = os.path.join(CACHE, "frame.npz")
    if os.path.exists(path):
        z = np.load(path)
        if verbose:
            print(f"  cache hit {path}")
        return {k: z[k] for k in z.files}

    x0, y0, x1, y1, ncol, nrow = grid.frame()
    green = np.zeros((nrow, ncol), np.uint16)
    swir = np.zeros((nrow, ncol), np.uint16)
    qa = np.zeros((nrow, ncol), np.uint16)
    got = np.zeros((nrow, ncol), bool)      # a scene has already filled this cell

    items = _items(SCENES)
    log = []
    for sid in SCENES:
        f = items[sid]
        p = f["properties"]
        # one footprint per scene, from the reflectance bands and the QA fill
        # bit together -- see the module docstring
        g = np.zeros((nrow, ncol), np.uint16)
        w = np.zeros((nrow, ncol), np.uint16)
        q = np.zeros((nrow, ncol), np.uint16)
        blank = np.zeros((nrow, ncol), bool)
        def read3(force, f=f, g=g, w=w, q=q, blank=blank):
            """The scene's three bands, all signed by the same token.

            Grouped so that a signature expiring part-way through a scene costs
            a re-read of that scene rather than leaving two bands signed by a
            dead token and one by a live one.
            """
            last = None
            for asset, dst in (("green", g), ("swir16", w), ("qa_pixel", q)):
                href = sign(f["assets"][asset]["href"], force=force)
                last = _read_into(href, x0, y1, ncol, nrow, dst, blank)
            return last

        sl = pcsas.with_retry(read3)
        here = np.zeros((nrow, ncol), bool)
        if sl is not None:
            here[sl] = True
        foot = here & (g > 0) & (w > 0) & ((q & QA_FILL) == 0)
        take = foot & ~got
        green[take] = g[take]
        swir[take] = w[take]
        qa[take] = q[take]
        got |= take
        log.append(dict(id=sid, platform=p.get("platform"),
                        datetime=p["datetime"],
                        path=p.get("landsat:wrs_path"), row=p.get("landsat:wrs_row"),
                        cloud_cover=p.get("eo:cloud_cover"),
                        footprint_cells=int(foot.sum()),
                        contributed_cells=int(take.sum())))
        if verbose:
            print(f"  {sid}  cloud {p.get('eo:cloud_cover')}%  "
                  f"footprint {foot.sum():,}  contributed {take.sum():,}")

    out = dict(green=green, swir=swir, valid=got,
               cloud=got & ((qa & QA_CLOUD) != 0))
    os.makedirs(CACHE, exist_ok=True)
    np.savez_compressed(path, **out)
    with open(os.path.join(CACHE, "fetch-log.json"), "w") as fh:
        json.dump(dict(scenes=log, frame=dict(
            crs=grid.CRS, res=grid.RES, ncol=ncol, nrow=nrow,
            x0=x0, y0=y0, x1=x1, y1=y1, lonlat=grid.FRAME_LONLAT)), fh, indent=1)
    return out


def mndwi(d):
    """(green - swir) / (green + swir), Xu (2006). NaN where invalid.

    Chosen over NDWI because the sediment load of these channels defeats NDWI
    against bright sand -- the same reason chapter one uses it.
    """
    g = d["green"].astype(np.float32) * SCALE + OFFSET
    s = d["swir"].astype(np.float32) * SCALE + OFFSET
    den = g + s
    out = np.full(g.shape, np.nan, np.float32)
    ok = d["valid"] & (np.abs(den) > 1e-9)
    out[ok] = (g[ok] - s[ok]) / den[ok]
    return out


if __name__ == "__main__":
    d = load()
    x0, y0, x1, y1, ncol, nrow = grid.frame()
    print(f"frame {ncol} x {nrow}, valid {d['valid'].mean()*100:.2f}%, "
          f"cloud {d['cloud'].sum()/max(d['valid'].sum(),1)*100:.3f}% of valid")
    m = mndwi(d)
    for t in (-0.10, 0.0, 0.10):
        w = np.nansum(m > t)
        print(f"  MNDWI > {t:+.2f}: {w:,} cells = {w*0.0009:,.0f} km2 "
              f"({w/max(d['valid'].sum(),1)*100:.1f}% of valid)")

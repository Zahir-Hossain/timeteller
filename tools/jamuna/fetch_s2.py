"""Fetches the two Sentinel-2 scenes chapter one used, and caches the masks.

WHY THIS EXISTS. Chapter one's 2026 image is Sentinel-2, not Landsat: scenes
``S2C_45RYH_20260217_0_L2A`` and ``S2C_45QYG_20260217_0_L2A``, named on the
page. The 35-season series in ``analyse.py`` is Landsat throughout, and when it
disagreed with chapter one about the geometry of 2026 the only way to find out
which of us was wrong was to read chapter one's own input. This does that.

WHAT IT CACHES, AND WHY A MASK RATHER THAN THE BANDS. Three channel masks of
the same image, differing only in how the finer sensor is put onto the 30 m
decision grid, because that choice turned out to change the answer more than
the river did:

  avg30     the bands averaged to 30 m, then thresholded. This is what
            "resampled to a common 30 m grid" normally means and it reproduces
            chapter one's published numbers.
  any9      thresholded at 10 m, then a 30 m cell is channel if any of its nine
            subpixels is. This is the rule closest to what a 30 m sensor
            physically does to a thread narrower than its pixel.
  maj9      thresholded at 10 m, then majority of nine.

Masks, not bands, because they are what the chapter asserts things about and
because three packed masks are 180 kB where the bands are 40 MB. The bands are
public and this file names them, so anyone can redo the step.

NETWORK NOTE, worth more than it looks. ``earth-search.aws.element84.com``
returns **403 at its root** and was recorded as unreachable on 5, 6 and 8
December on that basis. The root serves nothing; ``/v1/search`` answers
normally and the COGs on ``sentinel-cogs.s3.us-west-2.amazonaws.com`` fetch
fine. Probe the path you intend to read, not the host root -- the same lesson
the night-lights chapter learned in the opposite direction, where a host
answered 200 and redirected every data path to a login.
"""
import json
import os
import sys
import urllib.request

import numpy as np

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")

import measure as M  # noqa: E402

STAC = "https://earth-search.aws.element84.com/v1/search"
COGS = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs"
# The two scenes named on chapter one's page, with their MGRS path components.
SCENES = {"45RYH": "45/R/YH", "45QYG": "45/Q/YG"}
DATE = "20260217"
OUT = os.path.join(M.DATA, "s2-2026.npz")


def confirm_scenes():
    """Check the two named scenes exist with the cloud cover the page claims."""
    body = json.dumps({"collections": ["sentinel-2-l2a"],
                       "bbox": list(M.REACH_WGS84),
                       "datetime": "2026-02-17T00:00:00Z/2026-02-18T00:00:00Z",
                       "limit": 20}).encode()
    req = urllib.request.Request(STAC, data=body,
                                 headers={"Content-Type": "application/json"})
    feats = json.load(urllib.request.urlopen(req, timeout=120))["features"]
    found = {}
    for f in feats:
        if DATE in f["id"]:
            p = f["properties"]
            found[f["id"]] = {"cloud_pct": p.get("eo:cloud_cover"),
                              "epsg": p.get("proj:epsg"),
                              "boa_offset_applied": p.get("earthsearch:boa_offset_applied"),
                              "baseline": p.get("s2:processing_baseline")}
    return found


def _read(tile, band, ow, oh, resampling):
    import rasterio
    from rasterio.windows import from_bounds
    x0, x1, y0, y1 = M.window()
    gl, _, _, gt = (lambda b: (b[0], b[1], b[2], b[3]))(M.chars_grid.reach_utm())
    left = gl + x0 * M.RES
    right = gl + x1 * M.RES
    top = gt - y0 * M.RES
    bottom = gt - y1 * M.RES
    url = f"/vsicurl/{COGS}/{SCENES[tile]}/2026/2/S2C_{tile}_{DATE}_0_L2A/{band}.tif"
    with rasterio.open(url) as ds:
        win = from_bounds(left, bottom, right, top, transform=ds.transform)
        return ds.read(1, window=win, out_shape=(oh, ow), resampling=resampling,
                       boundless=True, fill_value=0).astype(np.float32)


def mndwi(green, swir):
    den = green + swir
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(np.abs(den) > 1e-6, (green - swir) / den, np.nan)


def main():
    from rasterio.enums import Resampling
    from scipy import ndimage

    scenes = confirm_scenes()
    for sid, meta in sorted(scenes.items()):
        print(f"  {sid}: cloud {meta['cloud_pct']}%, EPSG {meta['epsg']}, "
              f"BOA offset applied {meta['boa_offset_applied']}, baseline {meta['baseline']}")
    if len(scenes) != 2:
        raise SystemExit(f"expected the 2 scenes chapter one names, found {len(scenes)}")
    # The BOA offset being already applied matters: MNDWI is a ratio of a
    # difference to a sum, and an additive offset does not cancel in it. Both
    # scenes report it applied, so the DNs are used as they come.
    if not all(m["boa_offset_applied"] for m in scenes.values()):
        raise SystemExit("BOA offset NOT applied; MNDWI would be wrong, see the data notes")

    x0, x1, y0, y1 = M.window()
    w30, h30 = x1 - x0, y1 - y0
    w10, h10 = w30 * 3, h30 * 3

    # 10 m. B03 is native 10 m; B11 is 20 m and is repeated, not interpolated,
    # so no value is invented -- a 10 m MNDWI has to do something of the kind.
    g10 = np.zeros((h10, w10), np.float32)
    s10 = np.zeros((h10, w10), np.float32)
    for tile in ("45RYH", "45QYG"):
        g = _read(tile, "B03", w10, h10, Resampling.nearest)
        s = _read(tile, "B11", w10, h10, Resampling.nearest)
        take = (g10 <= 0) & (g > 0) & (s > 0)
        g10[take] = g[take]
        s10[take] = s[take]
    v10 = (g10 > 0) & (s10 > 0)
    print(f"  10 m coverage {v10.mean()*100:.2f}% of the window")
    m10 = mndwi(g10, s10)
    w_10 = (m10 > M.WATER_T) & v10 & np.isfinite(m10)

    conn = ndimage.generate_binary_structure(2, 2)

    def largest(mask):
        lab, n = ndimage.label(mask, structure=conn)
        if n == 0:
            return np.zeros_like(mask)
        sz = np.bincount(lab.ravel())
        sz[0] = 0
        return lab == sz.argmax()

    blk = w_10.reshape(h30, 3, w30, 3)
    any9 = largest(blk.any(axis=(1, 3)))
    maj9 = largest(blk.sum(axis=(1, 3)) >= 5)

    g30 = g10.reshape(h30, 3, w30, 3).mean(axis=(1, 3))
    s30 = s10.reshape(h30, 3, w30, 3).mean(axis=(1, 3))
    m30 = mndwi(g30, s30)
    avg30 = largest((m30 > M.WATER_T) & (g30 > 0) & (s30 > 0) & np.isfinite(m30))

    os.makedirs(M.DATA, exist_ok=True)
    np.savez_compressed(
        OUT,
        avg30=np.packbits(avg30), any9=np.packbits(any9), maj9=np.packbits(maj9),
        shape=np.array([h30, w30]),
        meta=np.array(json.dumps({
            "scenes": scenes, "date": "2026-02-17",
            "assets": {t: f"{COGS}/{SCENES[t]}/2026/2/S2C_{t}_{DATE}_0_L2A/"
                       for t in SCENES},
            "bands": {"green": "B03 (10 m)", "swir16": "B11 (20 m, repeated to 10 m)"},
            "water_threshold": M.WATER_T,
            "coverage_frac": round(float(v10.mean()), 5),
            "rules": {"avg30": "bands averaged to 30 m, then thresholded",
                      "any9": "thresholded at 10 m, 30 m cell wet if any of 9",
                      "maj9": "thresholded at 10 m, 30 m cell wet if 5 of 9"},
        })))
    print(f"wrote {OUT} ({os.path.getsize(OUT)/1024:.0f} kB)")
    for name, mask in (("avg30", avg30), ("any9", any9), ("maj9", maj9)):
        bk = M.banks(mask)
        e = np.median([b[2] for b in bk])
        print(f"  {name}: {mask.sum()*M.PIXEL_KM2:.1f} km2, median east bank {e/1000:.2f} km")


def load():
    """The three cached Sentinel-2 masks, or None if the cache is absent."""
    if not os.path.exists(OUT):
        return None, None
    z = np.load(OUT, allow_pickle=False)
    h, w = (int(v) for v in z["shape"])
    out = {k: np.unpackbits(z[k])[: h * w].reshape(h, w).astype(bool)
           for k in ("avg30", "any9", "maj9")}
    return out, json.loads(str(z["meta"]))


if __name__ == "__main__":
    sys.exit(main())

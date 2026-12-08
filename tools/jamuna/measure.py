"""Measuring where the Jamuna's banks were, once a dry season, for 35 seasons.

Chapter one compares two February images of the same reach, 38 years apart, and
says plainly in its own words: "The river did not travel smoothly from one to
the other, and nothing here says when it moved." This module is the answer to
that sentence.

It needs no new imagery. The chars pipeline (``tools/chars``) already caches one
cloud-free dry-season water index per year from 1988 to 2026 for Landsat WRS-2
scene 138/043, and chapter one's reach is a sub-window of that scene -- the same
window, read on the same grid, from the same pixels. So the series below is a
plain windowed copy of data already in this repository, with no fetching and no
resampling anywhere.

DEFINITIONS, taken from chapter one so the series can be compared with it

  water     MNDWI = (green - SWIR1) / (green + SWIR1) above a threshold,
            Xu (2006). Chosen over NDWI because the Jamuna's sediment load
            defeats NDWI against bright sand.
  river     the largest connected body of water in the reach.
  bank      on each east-west transect, the first and last river pixel.
  transects every 900 m down the window, which gives 38 of them -- the same
            count chapter one reports.

ONE DEPARTURE FROM CHAPTER ONE, AND WHY

The river is seeded inside the historical corridor (JRC Global Surface Water
occurrence >= 10%, buffered 600 m; see ``tools/chars/corridor.py``). Chapter one
did not do this because it only ever looked at two seasons. Over 35 seasons it
is necessary: February in Bengal is boro rice season, and in four of the
thirty-five dry seasons the largest connected component leaks out of the channel
through a wet bund one pixel wide and swallows several hundred square kilometres
of flooded paddy. The corridor stops that propagating. In the two seasons
chapter one uses it barely matters, which is what makes the comparison with
chapter one fair: measured with and against it, 2026 is identical to the pixel,
and 1988 differs by 46 pixels of 93,000 -- 0.04 km2, 0.05% of the channel --
with every bank statistic in both years unchanged. (An earlier draft of this
note claimed it changed nothing at all in either year. A negative control in
tools/jamuna/test_jamuna.py disagreed, and the control was right.)

WHAT A BANK POSITION IS NOT

"The first river pixel on this line" is a fragile statistic on a braided river:
a single anabranch a pixel wide moves it as much as the main channel does. Two
things are therefore reported alongside it and must be read with it -- the
area-weighted centroid of the channel, which no single thread can move, and the
channel area lying beyond the other epoch's bank, which is an area and not an
edge. Where those three disagree, the disagreement is the finding.
"""
import os
import sys
import numpy as np
from scipy import ndimage

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHARS = os.path.join(_HERE, os.pardir, "chars")
if _CHARS not in sys.path:
    sys.path.insert(0, _CHARS)

import grid as chars_grid                      # noqa: E402
import corridor as chars_corridor               # noqa: E402

CACHE = os.path.join(_CHARS, "cache")
DATA = os.path.join(_HERE, "data")

# Chapter one's stated reach, copied from the page: "Reach 24.28-24.58 N,
# 89.62-89.92 E / Extent 31.1 x 33.9 km". Snapping it to the same Landsat
# Collection 2 grid phase the chars window uses gives 31.14 x 33.87 km, which is
# that extent to the nearest 40 m.
REACH_WGS84 = (89.62, 24.28, 89.92, 24.58)

WATER_T = 0.0
TRANSECT_M = 900.0
RES = 30.0
PIXEL_KM2 = (RES * RES) / 1e6
WATER_CONN = ndimage.generate_binary_structure(2, 2)   # 8-connectivity
THRESHOLDS = (-0.10, -0.05, 0.0, 0.05, 0.10)


def window():
    """Chapter one's window as (col0, col1, row0, row1) in the chars grid.

    Both windows are snapped to the same phase, so this is an integer pixel
    offset and the two grids are registered to each other by construction.
    """
    from rasterio.warp import transform_bounds
    _, gw, gh = chars_grid.grid()
    gl, gb, gr, gt = chars_grid.reach_utm()
    l, b, r, t = transform_bounds("EPSG:4326", f"EPSG:{chars_grid.EPSG}",
                                  *REACH_WGS84, densify_pts=64)
    l = chars_grid._snap(l, False)
    b = chars_grid._snap(b, False)
    r = chars_grid._snap(r, True)
    t = chars_grid._snap(t, True)
    x0 = int(round((l - gl) / RES))
    x1 = int(round((r - gl) / RES))
    y0 = int(round((gt - t) / RES))
    y1 = int(round((gt - b) / RES))
    if not (0 <= x0 < x1 <= gw and 0 <= y0 < y1 <= gh):
        raise ValueError("chapter one's reach is not inside the chars grid")
    return x0, x1, y0, y1


def load(year, win=None):
    """The cached water index and validity mask for one season, windowed."""
    x0, x1, y0, y1 = win or window()
    _, gw, gh = chars_grid.grid()
    z = np.load(os.path.join(CACHE, f"{year}.npz"))
    m = z["mndwi"][y0:y1, x0:x1].astype(np.float32) / 10000.0
    valid = np.unpackbits(z["valid"])[: gh * gw].reshape(gh, gw)[y0:y1, x0:x1]
    return m, valid.astype(bool)


def corridor(win=None):
    x0, x1, y0, y1 = win or window()
    c, meta = chars_corridor.load()
    return c[y0:y1, x0:x1], meta


def river(m, valid, threshold=WATER_T, corr=None):
    """The largest connected water body, seeded inside the corridor."""
    water = (m > threshold) & valid & ~np.isnan(m)
    seedable = water if corr is None else (water & corr)
    lab, n = ndimage.label(seedable, structure=WATER_CONN)
    if n == 0:
        return np.zeros_like(water), water
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    return lab == sizes.argmax(), water


def transect_rows(height):
    """Row indices of the east-west transects, 900 m apart."""
    return np.arange(0, height, int(round(TRANSECT_M / RES)))


def banks(riv):
    """(west, east) bank position in metres from the window's west edge.

    One pair per transect that carries any river at all; a transect with none is
    omitted rather than recorded as zero, because a missing bank is a failure to
    measure and not a bank at the window edge.
    """
    out = []
    for y in transect_rows(riv.shape[0]):
        xs = np.nonzero(riv[y])[0]
        if xs.size == 0:
            continue
        out.append((int(y), float(xs[0] * RES), float(xs[-1] * RES)))
    return out


def centroid_m(riv):
    """Area-weighted centroid of the channel, in metres east of the window edge.

    Unlike a bank position this cannot be moved by one thread of a braid, which
    is why it is reported alongside them.
    """
    mass = riv.sum(axis=0).astype(float)
    total = mass.sum()
    if total == 0:
        return float("nan")
    return float((np.arange(riv.shape[1]) * RES * mass).sum() / total)


def area_beyond(riv, x_m):
    """Channel area, km2, lying east of a given easting."""
    cols = np.arange(riv.shape[1]) * RES > x_m
    return float(riv[:, cols].sum()) * PIXEL_KM2


def edge_contact(riv):
    """Share of the channel sitting on the window's west and east edge.

    If either is above zero the window is clipping a real channel and every bank
    statistic on that side is a lower bound rather than a measurement.
    """
    n = max(int(riv.sum()), 1)
    return (float(riv[:, 0].sum()) / n, float(riv[:, -1].sum()) / n)


def season(year, win=None, corr=None, threshold=WATER_T):
    """Every measurement this chapter makes, for one dry season."""
    win = win or window()
    if corr is None:
        corr, _ = corridor(win)
    m, valid = load(year, win)
    riv, water = river(m, valid, threshold, corr)
    bk = banks(riv)
    west = np.array([b[1] for b in bk])
    east = np.array([b[2] for b in bk])
    wid = east - west
    tw, te = edge_contact(riv)
    return {
        "year": int(year),
        "river_km2": round(float(riv.sum()) * PIXEL_KM2, 2),
        "water_km2": round(float(water.sum()) * PIXEL_KM2, 2),
        "n_transects": len(bk),
        "west_m": [round(v, 1) for v in west.tolist()],
        "east_m": [round(v, 1) for v in east.tolist()],
        "med_west_m": round(float(np.median(west)), 1),
        "med_east_m": round(float(np.median(east)), 1),
        "med_width_m": round(float(np.median(wid)), 1),
        "p10_east_m": round(float(np.percentile(east, 10)), 1),
        "p90_east_m": round(float(np.percentile(east, 90)), 1),
        "centroid_m": round(centroid_m(riv), 1),
        "touch_west_frac": round(tw, 5),
        "touch_east_frac": round(te, 5),
    }, riv

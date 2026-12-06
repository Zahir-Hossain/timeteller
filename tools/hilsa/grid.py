"""The measurement grid, and why it needs no resampling.

Landsat Collection 2 lays every scene on one global 30 m grid per UTM zone,
with pixel edges congruent to 15 mod 30. Both scenes used here -- WRS-2 path
137 rows 044 and 045, 1 March 2024 -- are EPSG:32646 at that phase, verified
by reading their headers. So a window cut on that phase is a plain copy out of
each scene: the two rows are registered to each other by construction, with no
reprojection and no interpolation anywhere in this pipeline.

Snapping to plain multiples of 30 instead would miss by half a pixel and force
a resample, which is how this studio learned the rule.
"""
from pyproj import Transformer

CRS = "EPSG:32646"          # UTM 46N, the native grid of both scenes
RES = 30.0
PHASE = 15.0                # pixel edges are congruent to 15 mod 30

# The frame: every mapped sanctuary endpoint, with room around them.
# Endpoint extremes are lon 90.065..90.822, lat 21.824..23.470.
FRAME_LONLAT = (89.98, 21.70, 90.92, 23.55)

_fwd = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
_inv = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)


def to_utm(lon, lat):
    return _fwd.transform(lon, lat)


def to_lonlat(x, y):
    return _inv.transform(x, y)


def _snap_down(v):
    """Largest grid edge <= v."""
    return PHASE + RES * ((v - PHASE) // RES)


def _snap_up(v):
    """Smallest grid edge >= v."""
    import math
    return PHASE + RES * math.ceil((v - PHASE) / RES)


def frame():
    """The measurement window, snapped outward onto the Collection 2 phase.

    Returns (x0, y0, x1, y1, ncol, nrow) with x0,y0 the left/bottom edge.
    """
    lon0, lat0, lon1, lat1 = FRAME_LONLAT
    xs, ys = [], []
    # all four corners, because the projection is not axis-aligned in lon/lat
    for lon in (lon0, lon1):
        for lat in (lat0, lat1):
            x, y = to_utm(lon, lat)
            xs.append(x); ys.append(y)
    x0 = _snap_down(min(xs)); x1 = _snap_up(max(xs))
    y0 = _snap_down(min(ys)); y1 = _snap_up(max(ys))
    ncol = int(round((x1 - x0) / RES))
    nrow = int(round((y1 - y0) / RES))
    return x0, y0, x1, y1, ncol, nrow


def cell_centres_lonlat(cols, rows):
    """Lon/lat of the centres of the given grid cells (row 0 is the TOP row)."""
    x0, y0, x1, y1, ncol, nrow = frame()
    x = x0 + (cols + 0.5) * RES
    y = y1 - (rows + 0.5) * RES
    return _inv.transform(x, y)


def lonlat_to_cell(lon, lat):
    """Grid (row, col) containing a lon/lat. Row 0 is the TOP row."""
    x0, y0, x1, y1, ncol, nrow = frame()
    x, y = to_utm(lon, lat)
    col = int((x - x0) // RES)
    row = int((y1 - y) // RES)
    return row, col

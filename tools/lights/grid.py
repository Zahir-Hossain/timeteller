"""The GIBS EPSG:4326 "500m" level-7 pixel grid, and the Bangladesh frame.

Every epoch in this chapter is read off ONE grid, so epochs are registered to
each other by construction: no reprojection, no resampling, nothing
interpolated anywhere in the pipeline.  That is possible because GIBS serves
a fixed global WMTS pyramid, and level 7 of its "500m" tile matrix set is a
plain geographic grid:

    origin            top-left, (-180, +90)
    tile              512 x 512 pixels
    matrix            160 x 80 tiles
    pixel             360 / (160 * 512) = 0.00439453125 degrees

so pixel (x, y) spans longitude [-180 + x*DEG, -180 + (x+1)*DEG) and
latitude (90 - (y+1)*DEG, 90 - y*DEG].

The grid is geographic, so a pixel's ground area shrinks with latitude.  Over
Bangladesh (20.6N to 26.6N) one pixel is 489 m tall throughout and between
437 m and 457 m wide, a 4.4% spread across the frame.  `cell_area_km2` returns
the real area per grid row rather than pretending a pixel is square; summing
areas with a single nominal figure would overstate the north by about 2%.
"""

from __future__ import annotations

import math

LEVEL = 7
TILE = 512
MATRIX_W, MATRIX_H = 160, 80
DEG = 360.0 / (MATRIX_W * TILE)          # 0.00439453125
# The two satellites that carry the same product.  SNPP is the long record;
# NOAA-20 starts in 2018 and exists here only as an INDEPENDENT INSTRUMENT to
# check SNPP's trend against, because an ageing sensor's drift and a country's
# electrification look alike in one time series and cannot look alike in two.
LAYERS = {
    "snpp": "VIIRS_SNPP_GapFilled_BRDF_Corrected_DayNightBand_Radiance",
    "noaa20": "VIIRS_NOAA20_GapFilled_BRDF_Corrected_DayNightBand_Radiance",
}
LAYER = LAYERS["snpp"]
NOAA20_FIRST_YEAR = 2019   # first year with a full January window served
TILE_MATRIX_SET = "500m"

# WGS84, for a proper area rather than a flat approximation.
_A = 6378137.0
_F = 1.0 / 298.257223563
_E2 = _F * (2 - _F)

# The frame: the smallest whole-pixel window of the level-7 grid that contains
# the geoBoundaries Bangladesh ADM0 outline.  Hard-coded as integers so the
# frame cannot drift if the boundary file is ever replaced; `test_lights.py`
# asserts that the current boundary still fits inside it.
X0, X1 = 60989, 62053          # pixel columns, X1 exclusive
Y0, Y1 = 14422, 15788          # pixel rows, Y1 exclusive

WIDTH = X1 - X0
HEIGHT = Y1 - Y0

# How many level-7 pixels are averaged into one drawn mark on the page.  The
# measurement is at level 7; only the drawing is blocked.
BLOCK = 3


def pixel_to_lon(x: float) -> float:
    """Longitude of the left edge of pixel column `x`."""
    return -180.0 + x * DEG


def pixel_to_lat(y: float) -> float:
    """Latitude of the top edge of pixel row `y`."""
    return 90.0 - y * DEG


def lon_to_pixel(lon: float) -> float:
    return (lon + 180.0) / DEG


def lat_to_pixel(lat: float) -> float:
    return (90.0 - lat) / DEG


def frame_bounds() -> tuple[float, float, float, float]:
    """(west, south, east, north) of the frame, in degrees."""
    return (pixel_to_lon(X0), pixel_to_lat(Y1), pixel_to_lon(X1), pixel_to_lat(Y0))


def tiles_needed() -> tuple[range, range]:
    """(columns, rows) of the level-7 tiles the frame touches."""
    c0, c1 = X0 // TILE, (X1 - 1) // TILE
    r0, r1 = Y0 // TILE, (Y1 - 1) // TILE
    return range(c0, c1 + 1), range(r0, r1 + 1)


def tile_url(date: str, row: int, col: int,
             base: str = "https://gibs.earthdata.nasa.gov",
             sat: str = "snpp") -> str:
    return (f"{base}/wmts/epsg4326/best/{LAYERS[sat]}/default/{date}"
            f"/{TILE_MATRIX_SET}/{LEVEL}/{row}/{col}.png")


def _meridional(lat_rad: float) -> float:
    """Distance from the equator to `lat_rad` along a meridian, in metres."""
    # Series good to well under a metre at these latitudes.
    e2 = _E2
    return _A * (
        (1 - e2 / 4 - 3 * e2 * e2 / 64) * lat_rad
        - (3 * e2 / 8 + 3 * e2 * e2 / 32) * math.sin(2 * lat_rad)
        + (15 * e2 * e2 / 256) * math.sin(4 * lat_rad)
    )


def cell_area_km2(y: int) -> float:
    """Ground area of one level-7 pixel in grid row `y`, in km^2."""
    north = math.radians(pixel_to_lat(y))
    south = math.radians(pixel_to_lat(y + 1))
    height_m = _meridional(north) - _meridional(south)
    mid = 0.5 * (north + south)
    # Radius of the parallel through the row's middle.
    n = _A / math.sqrt(1 - _E2 * math.sin(mid) ** 2)
    width_m = math.radians(DEG) * n * math.cos(mid)
    return height_m * width_m / 1e6


def row_areas_km2():
    """Per-row cell area for every row of the frame, as a numpy array."""
    import numpy as np
    return np.array([cell_area_km2(Y0 + j) for j in range(HEIGHT)], dtype=np.float64)


if __name__ == "__main__":
    w, s, e, n = frame_bounds()
    cols, rows = tiles_needed()
    print(f"level {LEVEL}, pixel {DEG:.11f} deg")
    print(f"frame  x {X0}..{X1} ({WIDTH} px)   y {Y0}..{Y1} ({HEIGHT} px)"
          f"   = {WIDTH * HEIGHT:,} cells")
    print(f"bounds lon {w:.5f}..{e:.5f}   lat {s:.5f}..{n:.5f}")
    print(f"tiles  cols {list(cols)}  rows {list(rows)}  = "
          f"{len(cols) * len(rows)} per night")
    print(f"cell   north edge {cell_area_km2(Y0):.5f} km2, "
          f"south edge {cell_area_km2(Y1 - 1):.5f} km2")
    print(f"frame area {sum(cell_area_km2(Y0 + j) for j in range(HEIGHT)) * WIDTH:,.0f} km2")

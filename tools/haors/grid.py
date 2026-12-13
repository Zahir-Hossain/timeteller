"""The fixed measurement grid for the eastern Sylhet haor basin.

A *haor* is a bowl-shaped floodplain depression in north-east Bangladesh. In the
monsoon the bowls join into a shallow inland sea; through the dry season they
drain to a scatter of permanent ponds (*beels*) and the floor is sown with boro
rice. The subject of this chapter is that annual filling and emptying, which is
why the time axis here is the **season** and not the decade.

The window is inside WRS-2 path 136, row 043, which is the single path/row that
covers **Hakaluki Haor** -- the largest haor in Bangladesh -- together with
**Hail Haor** and the Kushiyara floodplain between them. One path/row for the
whole series means no mosaic seam and no mixing of acquisition dates, which
matters here for the same reason it mattered on the Sundarbans coast: the thing
being measured moves within the season, so two dates stitched into one picture
would be two different states of the basin.

The window was not taken from a scene's ``bbox``. A WRS-2 footprint is a rotated
parallelogram, so a bbox-derived rectangle can have a corner outside the actual
coverage. Six scenes spanning the series -- Landsat 5 in 1988, 1996 and 2010,
Landsat 7 in 2001, Landsat 8 in 2016 and Landsat 9 in 2026 -- were read over a
deliberately wider probe rectangle and their ``qa_pixel`` present-pixel masks
intersected. The window below is **100% observed by all six**; see
``test_haors.py::T2``. Every pixel still carries its own observation count, so
Landsat 7 SLC-off gaps and any edge clipping are divided out rather than assumed
away.
"""
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

# (west, south, east, north) in WGS84 degrees.
WINDOW_WGS84 = (91.55, 24.25, 92.25, 24.85)
EPSG = 32646
RES = 30.0

# Landsat Collection 2 lays every scene on one global 30 m grid per UTM zone,
# with pixel edges at eastings and northings congruent to 15 mod 30. Snapping the
# measurement grid to that phase makes every scene a plain windowed copy: no
# reprojection, no resampling, and every date registered to every other by
# construction.
PHASE = 15.0


def _snap(v, up):
    k = (v - PHASE) / RES
    k = -(-k // 1) if up else k // 1
    return PHASE + RES * k


def window_utm():
    """UTM bounds of the window, snapped to the Landsat Collection 2 grid."""
    l, b, r, t = transform_bounds("EPSG:4326", f"EPSG:{EPSG}", *WINDOW_WGS84,
                                  densify_pts=64)
    return (_snap(l, False), _snap(b, False), _snap(r, True), _snap(t, True))


def grid():
    """(transform, width, height) of the measurement grid."""
    l, b, r, t = window_utm()
    w = int(round((r - l) / RES))
    h = int(round((t - b) / RES))
    return from_origin(l, t, RES, RES), w, h


PIXEL_M2 = RES * RES
PIXEL_KM2 = PIXEL_M2 / 1e6

if __name__ == "__main__":
    tr, w, h = grid()
    l, b, r, t = window_utm()
    print(f"EPSG:{EPSG}  {w} x {h} px at {RES:.0f} m = {w*h/1e6:.2f} Mpx")
    print(f"  easting  {l:.0f} .. {r:.0f}  ({(r-l)/1000:.2f} km)")
    print(f"  northing {b:.0f} .. {t:.0f}  ({(t-b)/1000:.2f} km)")
    print(f"  window area {w*h*PIXEL_KM2:,.0f} km2")

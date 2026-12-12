"""The fixed measurement grid for the Sundarbans coast.

Every epoch is read onto one grid, in the projection the Landsat scenes of this
path/row already use (UTM zone 46N, EPSG:32646), at Landsat's own 30 m pixel.
Nothing is resampled to a finer grid than the sensor delivered.

The window is WRS-2 path 137, row 045, whose footprint spans roughly
88.89..91.16 E and 20.58..22.75 N and therefore contains the whole Bangladesh
Sundarbans in a single scene. One path/row for the whole series means no mosaic
seam and no mixing of acquisition dates -- which for a tidal coast, where the
shoreline moves by hundreds of metres within a few hours, would be a real error
rather than a tidiness problem.

East and west: no single WRS-2 path/row contains the whole Bangladesh
Sundarbans -- 137/045 covers reliably from about 89.36 E eastward, and
138/045 stops at about 89.58 E -- so the subject is the **eastern Sundarbans**
rather than all of it. The alternative is a two-path mosaic, which on a tidal
coast would stitch two tide stages into one shoreline. A smaller honest window
is worth more than a larger one with a seam through it. The west edge was
measured, not guessed: it is the easternmost column that every non-SLC-off
scene tried (Landsat 5 in 1988, 1996 and 2010, Landsat 8 in 2016, Landsat 9
in 2026) observes over the whole height of the window.

North and south: the window reaches from the open Bay of Bengal up past the
northern boundary of the Sundarbans Reserved Forest into the embanked, settled
polder country beyond it. Both edges of the forest are inside the frame on
purpose: the question the chapter asks is whether the two edges move the same way.
"""
from rasterio.warp import transform_bounds
from rasterio.transform import from_origin

# (west, south, east, north) in WGS84 degrees.
WINDOW_WGS84 = (89.36, 21.62, 89.92, 22.40)
EPSG = 32646
RES = 30.0

# Landsat Collection 2 lays every scene on one global 30 m grid per UTM zone,
# with pixel edges at eastings and northings congruent to 15 mod 30. Snapping
# the measurement grid to that phase makes every scene a plain windowed copy:
# no reprojection, no resampling, and every epoch registered to every other by
# construction. Checked directly against four scenes of this path/row; see
# test_sundarbans.py::T1.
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

if __name__ == "__main__":
    tr, w, h = grid()
    l, b, r, t = window_utm()
    print(f"EPSG:{EPSG}  {w} x {h} px at {RES:.0f} m  = {w*h/1e6:.2f} Mpx")
    print(f"  easting  {l:.0f} .. {r:.0f}  ({(r-l)/1000:.2f} km)")
    print(f"  northing {b:.0f} .. {t:.0f}  ({(t-b)/1000:.2f} km)")
    print(f"  pixel area {PIXEL_M2:.0f} m2 = {PIXEL_M2/1e4:.2f} ha")

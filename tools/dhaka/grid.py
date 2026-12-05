"""The fixed measurement grid for the Dhaka water frame.

The frame is deliberately **the same frame as the Dhaka built-surface chapter**
(90.15-90.66 E, 23.56-24.06 N), so the two chapters of this city can be laid
over one another without reprojecting either.

Everything is measured in the projection the Landsat scenes already use over
Dhaka -- UTM zone 46N, EPSG:32646 -- at Landsat's own 30 m pixel. Nothing is
resampled to a finer grid than the sensor delivered.
"""
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

FRAME_WGS84 = (90.15, 23.56, 90.66, 24.06)
EPSG = 32646
RES = 30.0

# Landsat Collection 2 lays every scene on one global 30 m grid per UTM zone,
# with pixel edges at eastings and northings congruent to 15 mod 30. Snapping
# the measurement grid to that phase makes every epoch a plain windowed copy:
# no reprojection, no resampling, and the epochs are registered to each other
# by construction. ``check_phase.py`` verifies the claim against real scenes
# from Landsat 5, 7, 8 and 9 rather than taking it on trust.
PHASE = 15.0


def _snap(v, up):
    k = (v - PHASE) / RES
    k = -(-k // 1) if up else k // 1
    return PHASE + RES * k


def frame_utm():
    l, b, r, t = transform_bounds("EPSG:4326", f"EPSG:{EPSG}", *FRAME_WGS84,
                                  densify_pts=64)
    return (_snap(l, False), _snap(b, False), _snap(r, True), _snap(t, True))


def grid():
    """(transform, width, height) of the measurement grid."""
    l, b, r, t = frame_utm()
    w = int(round((r - l) / RES))
    h = int(round((t - b) / RES))
    return from_origin(l, t, RES, RES), w, h


PIXEL_M2 = RES * RES

if __name__ == "__main__":
    tr, w, h = grid()
    l, b, r, t = frame_utm()
    print(f"EPSG:{EPSG}  {w} x {h} px at {RES:.0f} m  = {w*h/1e6:.2f} M cells")
    print(f"  easting  {l:.0f} .. {r:.0f}  ({(r-l)/1000:.2f} km)")
    print(f"  northing {b:.0f} .. {t:.0f}  ({(t-b)/1000:.2f} km)")
    print(f"  frame area {w*h*PIXEL_M2/1e6:.0f} km2, pixel {PIXEL_M2/1e4:.2f} ha")

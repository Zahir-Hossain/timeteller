"""The fixed measurement grid for the Jamuna chars reach.

Every epoch is read onto one grid, in the projection the Landsat scenes already
use (UTM zone 45N, EPSG:32645), at Landsat's own 30 m pixel. Nothing is
resampled to a finer grid than the sensor delivered, so no detail is invented.
"""
from rasterio.warp import transform_bounds
from rasterio.transform import from_origin

# The reach: the Jamuna from a little north of Sirajganj down to the Sirajganj
# bridge corridor. Chosen so the braided belt sits well inside the window
# laterally -- land parcels clipped by the window edge cannot be judged
# "fully enclosed" and are excluded by construction, which is why the window
# is wider than the belt.
REACH_WGS84 = (89.55, 24.15, 89.95, 24.70)
EPSG = 32645
RES = 30.0


# Landsat Collection 2 lays every scene on one global 30 m grid per UTM zone,
# whose pixel edges fall at eastings and northings congruent to 15 mod 30. This
# was checked directly against four scenes of this path/row -- Landsat 5 in
# 1988, Landsat 7 in 2002, Landsat 8 in 2016 and Landsat 9 in 2026 -- and all
# four agree. Snapping the measurement grid to that same phase means every
# epoch is read as a plain windowed copy: no reprojection, no resampling, and
# the epochs are registered to each other by construction rather than by a
# correlation measured afterwards.
PHASE = 15.0


def _snap(v, up):
    k = (v - PHASE) / RES
    k = -(-k // 1) if up else k // 1
    return PHASE + RES * k


def reach_utm():
    """UTM bounds of the reach, snapped to the Landsat Collection 2 grid."""
    l, b, r, t = transform_bounds("EPSG:4326", f"EPSG:{EPSG}", *REACH_WGS84,
                                  densify_pts=64)
    return (_snap(l, False), _snap(b, False), _snap(r, True), _snap(t, True))


def grid():
    """(transform, width, height) of the measurement grid."""
    l, b, r, t = reach_utm()
    w = int(round((r - l) / RES))
    h = int(round((t - b) / RES))
    return from_origin(l, t, RES, RES), w, h


PIXEL_M2 = RES * RES

if __name__ == "__main__":
    tr, w, h = grid()
    l, b, r, t = reach_utm()
    print(f"EPSG:{EPSG}  {w} x {h} px at {RES:.0f} m")
    print(f"  easting  {l:.0f} .. {r:.0f}  ({(r-l)/1000:.2f} km)")
    print(f"  northing {b:.0f} .. {t:.0f}  ({(t-b)/1000:.2f} km)")
    print(f"  pixel area {PIXEL_M2:.0f} m2 = {PIXEL_M2/1e4:.2f} ha")

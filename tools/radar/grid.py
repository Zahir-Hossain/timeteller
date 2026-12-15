"""Chapter ten measures the same ground as chapter nine, on the same pixels.

The whole argument of this chapter is a comparison between two instruments, so
the grid is not re-derived here: it is **imported** from ``tools/haors/grid.py``
and then checked. If the haor chapter's window or resolution ever moves, the
import makes this chapter move with it, and :func:`assert_same_grid` makes the
agreement a tested fact rather than a pair of constants that happen to match.

Why the same 30 m grid, when the radar is 10 m: putting a finer sensor onto a
coarser grid is a scientific choice and not a formatting step. Sentinel-1 RTC
gamma-nought is **linear power**, so the 3x3 average onto a Landsat pixel is an
average of power, which is the physically meaningful quantity -- averaging
decibels would average logarithms and bias the result low. The averaging is done
by GDAL at read time with ``Resampling.average`` over the linear float32 band,
before anything is converted to dB. See ``fetch.py::read_vv``.
"""
import importlib.util
import pathlib

_HAORS = pathlib.Path(__file__).resolve().parent.parent / "haors"

# Loaded by path, under a distinct module name. A plain ``from grid import ...``
# resolves to *this* file, because both chapters call their grid module grid.py.
_spec = importlib.util.spec_from_file_location("haors_grid", _HAORS / "grid.py")
_hg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_hg)

EPSG = _hg.EPSG
PHASE = _hg.PHASE
PIXEL_KM2 = _hg.PIXEL_KM2
PIXEL_M2 = _hg.PIXEL_M2
RES = _hg.RES
WINDOW_WGS84 = _hg.WINDOW_WGS84
grid = _hg.grid
window_utm = _hg.window_utm

__all__ = ["EPSG", "PHASE", "PIXEL_KM2", "PIXEL_M2", "RES", "WINDOW_WGS84",
           "grid", "window_utm", "assert_same_grid", "HAORS_DIR"]

HAORS_DIR = _HAORS


def assert_same_grid():
    """Raise unless this chapter's grid is byte-for-byte chapter nine's."""
    tr, w, h = grid()
    if (EPSG, RES) != (32646, 30.0):
        raise AssertionError(f"grid moved: EPSG:{EPSG} at {RES} m")
    if (w, h) != (2382, 2234):
        raise AssertionError(f"grid size moved: {w} x {h}, expected 2382 x 2234")
    if WINDOW_WGS84 != (91.55, 24.25, 92.25, 24.85):
        raise AssertionError(f"window moved: {WINDOW_WGS84}")
    return tr, w, h


if __name__ == "__main__":
    tr, w, h = assert_same_grid()
    print(f"chapter ten grid == chapter nine grid: {w} x {h} at {RES:.0f} m, "
          f"EPSG:{EPSG}, {w*h*PIXEL_KM2:,.0f} km2")

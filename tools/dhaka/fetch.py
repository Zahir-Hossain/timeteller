"""Windowed reads, two-row mosaicking, and MNDWI for one dry season.

MNDWI = (green - SWIR1) / (green + SWIR1), Xu 2006. Chosen over NDWI because
Dhaka's water is turbid and sediment-laden -- the Buriganga, the Turag and the
Balu carry heavy suspended loads, and NDWI (green vs NIR) loses turbid water
against bright built surfaces, while SWIR1 is absorbed by water almost
regardless of what is suspended in it.

Landsat Collection 2 Level-2 surface reflectance is ``DN * 0.0000275 - 0.2``.
DN 0 is the fill value, which maps to -0.2 in *every* band and therefore to an
MNDWI of exactly 0.0 -- not water at a ``> 0`` threshold by a hair, and water at
any negative one. Fill is therefore carried as its own validity mask and never
allowed to reach the index.
"""
import pathlib
import sys

import numpy as np
import rasterio
from rasterio.windows import from_bounds

import scenes

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas
from grid import EPSG, RES, frame_utm, grid

SR_SCALE, SR_OFFSET = 0.0000275, -0.2

# Binding per-epoch acceptance, measured inside the frame rather than taken
# from the scene header. A season that fails these is not measured.
MIN_VALID_FRAC = 0.995     # fraction of the frame with real pixels in both rows
# Cloud is handled per cell, not per season: a cloudy or shadowed cell is marked
# unmeasured and simply does not vote, and the epoch logic in measure.py shrinks
# the denominator instead of scoring it dry. So a partly cloudy season is still
# a real measurement everywhere it is clear, and rejecting one outright throws
# away good pixels. The frame-level limit is therefore loose, and exists only to
# refuse a season that is mostly cloud -- where what is left is too small and
# too oddly shaped to compare with a clear one. The per-season cloudy fraction
# is carried through to the page rather than hidden.
MAX_CLOUD_FRAC = 0.300
MIN_MEASURED_FRAC = 0.700


def _band(href, w, h, force=False):
    """Read one band of one scene onto the fixed grid. Returns (DN, valid)."""
    l, b, r, t = frame_utm()
    with rasterio.open(scenes.sign(href, force=force)) as src:
        if src.crs.to_epsg() != EPSG:
            raise RuntimeError(f"{href}: EPSG {src.crs.to_epsg()}, expected {EPSG}")
        if abs(src.res[0] - RES) > 1e-6 or abs(src.res[1] - RES) > 1e-6:
            raise RuntimeError(f"{href}: pixel {src.res}, expected {RES} m")
        win = from_bounds(l, b, r, t, src.transform)
        off = max(abs(win.col_off - round(win.col_off)),
                  abs(win.row_off - round(win.row_off)))
        if off > 0.01:
            # A non-integer window offset would mean this scene does not sit on
            # the Collection 2 grid phase, and reading it would require
            # resampling. Fail rather than resample silently.
            raise RuntimeError(f"{href}: grid misaligned by {off:.3f} px")
        win = win.round_offsets().round_lengths()
        a = src.read(1, window=win, boundless=True, fill_value=0)
        nod = src.nodata
    if a.shape != (h, w):
        raise RuntimeError(f"{href}: read {a.shape}, expected {(h, w)}")
    a = a.astype(np.int32)
    valid = a != 0 if nod in (None, 0) else a != nod
    return a, valid


def merge_rows(rows, w, h):
    """Mosaic same-date rows, each inside its own footprint.

    ``rows`` is a list of ``(name, green, green_valid, swir, swir_valid, qa)``
    in the order they should be laid down; a later row wins where footprints
    overlap. Returns ``(bands, covered, footprint_fractions)``.

    Kept separate from the network so the footprint rule can be tested on
    synthetic arrays, which is what ``test_dhaka.py`` does to the bug described
    in ``read_pair`` below.
    """
    acc = {k: np.zeros((h, w), np.int32) for k in ("green", "swir", "qa")}
    covered = np.zeros((h, w), bool)
    foots = {}
    for name, g, gv, s, sv, q in rows:
        foot = gv & sv & ((q & 1) == 0)               # bit 0 of qa_pixel is fill
        acc["green"][foot] = g[foot]
        acc["swir"][foot] = s[foot]
        acc["qa"][foot] = q[foot]
        covered |= foot
        foots[name] = float(foot.mean())
    return acc, covered, foots


def read_pair(pair):
    """Green, SWIR1 and QA for one same-date row pair, mosaicked on the grid.

    Each row contributes only inside **its own footprint**, computed once per
    row and applied to all three bands together. Getting that wrong is how this
    function failed the first time it ran: ``qa_pixel`` marks absent pixels with
    value 1 (the fill *bit*) rather than 0, so a "non-zero means real" test
    called row 44's empty margin real, and it overwrote row 43's good QA across
    the 10% of the frame that only row 43 covers. Every one of those cells then
    read as fill and the whole season was rejected. One footprint per row, taken
    from the reflectance bands *and* the QA fill bit, cannot make that mistake.

    Where the two footprints overlap -- 60% of this frame -- row 44 wins. Both
    halves are the same acquisition seconds apart, so the choice is arbitrary
    rather than scientific; it is fixed so the result is deterministic.
    """
    _, w, h = grid()
    rows = []
    for rec in pair["rows"]:                          # row 043 then row 044
        a = rec["item"]["assets"]

        def read3(force, a=a):
            """One row's three bands, all signed by the same token.

            Grouped so that a signature expiring part-way through a row costs a
            re-read of that row rather than leaving two bands signed by a dead
            token and one by a live one.
            """
            return (_band(a["green"]["href"], w, h, force=force),
                    _band(a["swir16"]["href"], w, h, force=force),
                    _band(a["qa_pixel"]["href"], w, h, force=force))

        (g, gv), (s, sv), (q, _) = pcsas.with_retry(read3)
        rows.append((rec["row"], g, gv, s, sv, q))
    acc, covered, foots = merge_rows(rows, w, h)
    green = acc["green"] * SR_SCALE + SR_OFFSET
    swir = acc["swir"] * SR_SCALE + SR_OFFSET
    qa = acc["qa"]
    # qa_pixel: bit1 dilated cloud, bit3 cloud, bit4 cloud shadow, bit7 water
    cloudy = (qa & ((1 << 1) | (1 << 3) | (1 << 4))) != 0
    qa_water = (qa & (1 << 7)) != 0
    return {"green": green, "swir": swir, "valid": covered,
            "cloudy": cloudy & covered, "qa_water": qa_water & covered,
            "footprints": foots}


def mndwi(green, swir):
    den = green + swir
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den == 0, np.nan, (green - swir) / den)


def season(pair):
    """MNDWI and masks for one accepted season, or raise with the reason."""
    s = read_pair(pair)
    vf = float(s["valid"].mean())
    cf = float((s["cloudy"] & s["valid"]).mean())
    if vf < MIN_VALID_FRAC:
        raise ValueError(f"frame only {vf:.4f} covered (need {MIN_VALID_FRAC})")
    if cf > MAX_CLOUD_FRAC:
        raise ValueError(f"frame {cf:.4f} cloudy (allow {MAX_CLOUD_FRAC})")
    m = mndwi(s["green"], s["swir"])
    bad = ~np.isfinite(m)
    m = np.where(bad, 0.0, m)
    # Cloud and shadow are not measurements of the surface. They are removed
    # from validity, not scored as dry.
    valid = s["valid"] & ~bad & ~s["cloudy"]
    mf = float(valid.mean())
    if mf < MIN_MEASURED_FRAC:
        raise ValueError(f"only {mf:.4f} of the frame measured "
                         f"(need {MIN_MEASURED_FRAC})")
    return m, valid, s["qa_water"], {
        "valid_frac": round(vf, 5), "cloudy_frac": round(cf, 5),
        "measured_frac": round(float(valid.mean()), 5),
        "footprints": {k: round(v, 4) for k, v in s["footprints"].items()}}

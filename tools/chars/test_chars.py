#!/usr/bin/env python3
"""Tests for the char measurement, on synthetic rasters whose answer is known.

Run:  python3 tools/chars/test_chars.py
      python3 tools/chars/test_chars.py --controls

Every case here is built by hand, so the expected count and the expected area
are arithmetic rather than another run of the same code. ``--controls`` then
breaks the measurement in four specific ways and reports which checks catch
each break -- and, just as importantly, which checks do not, because a check
that passes against a broken pipeline is not evidence that the pipeline works.
"""
import io
import os
import sys
import urllib.request

import numpy as np
from scipy import ndimage


class NetworkUsed(RuntimeError):
    """Raised instead of reaching the network. See the note below."""


def _no_network(*a, **k):
    raise NetworkUsed(
        "this suite must not touch the network; it reads synthetic rasters and "
        "the committed corridor cache")


# THE STUB LIVES HERE, NOT IN THE TEST THAT NEEDS IT. A suite that CAN reach
# the network will, given one missing cache file, and then somebody else's bad
# afternoon is a red build -- or worse, a check that claims to read a committed
# cache quietly reads a live service instead. Replacing ``urlopen`` turns "these
# checks do not need the network" from an intention into a check. It is
# installed before ``corridor`` is imported, because importing that module is
# what makes a fetch reachable at all.
#
# WHAT THIS DOES NOT COVER, said plainly: GDAL reads a COG through libcurl in C,
# which does not go through Python's socket or urllib at all. So this stub
# catches the STAC search that precedes every raster read here, and would not
# catch a bare ``rasterio.open`` on a remote href. The CI recompute step blocks
# HTTP at the proxy for that reason.
urllib.request.urlopen = _no_network

import corridor
import measure
from grid import PIXEL_M2, grid

HA = PIXEL_M2 / 1e4  # hectares per pixel = 0.09

FAILS = []
PASSES = []


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}{('  -- ' + detail) if detail else ''}")
    return cond


def blank(h=200, w=200):
    return np.zeros((h, w), bool)


def ring(h=200, w=200, box=(40, 40, 160, 160), hole=(70, 70, 130, 130)):
    """A rectangular annulus of water with a rectangular hole of land."""
    a = blank(h, w)
    a[box[0]:box[2], box[1]:box[3]] = True
    a[hole[0]:hole[2], hole[1]:hole[3]] = False
    return a


def spectrum_of(water, valid=None):
    g, s = water_to_bands(water)
    v = np.ones_like(water) if valid is None else valid
    river, _ = measure.river_mask(g, s, v)
    return river


def water_to_bands(water):
    """Synthesise green and SWIR1 so that MNDWI > 0 exactly on ``water``.

    Water: green 0.08, SWIR1 0.02 -> MNDWI = +0.6. Land: green 0.10,
    SWIR1 0.25 -> MNDWI = -0.43. Both are inside the range the real scenes
    show, so this exercises the same arithmetic the real data does.
    """
    green = np.where(water, 0.08, 0.10)
    swir = np.where(water, 0.02, 0.25)
    return green, swir


# ---------------------------------------------------------------- the checks

def t_mndwi_sign():
    g, s = water_to_bands(ring())
    m = measure.mndwi(g, s)
    w = ring()
    check("T1 MNDWI is positive on water and negative on land",
          bool((m[w] > 0).all() and (m[~w] < 0).all()),
          f"water median {np.median(m[w]):+.2f}, land median {np.median(m[~w]):+.2f}")


def t_mndwi_zero_denominator():
    g = np.array([[0.0, 0.1]]); s = np.array([[0.0, -0.1]])
    m = measure.mndwi(g, s)
    check("T2 a zero denominator gives NaN, not an enormous index",
          bool(np.isnan(m[0, 0]) and np.isnan(m[0, 1])),
          "this is the trap that produced MNDWI of 1e7 in chapter one")


def t_one_island():
    river = spectrum_of(ring())
    lab, recs = measure.chars(river, min_ha=1.0)
    want = 60 * 60 * HA
    check("T3 one ring of water encloses exactly one island",
          len(recs) == 1, f"got {len(recs)}")
    check("T4 its area is the arithmetic area of the hole",
          bool(recs and abs(recs[0]["ha"] - want) < 1e-6),
          f"got {recs[0]['ha'] if recs else None} ha, expected {want:.2f} ha")


def t_border_land_is_not_an_island():
    """Land reaching the frame edge is not known to be enclosed."""
    a = blank()
    a[40:160, 40:160] = True
    a[70:130, 70:200] = False   # hole opened out to the right-hand edge
    river = spectrum_of(a)
    lab, recs = measure.chars(river, min_ha=1.0)
    check("T5 land that reaches the window edge is not counted",
          len(recs) == 0, f"got {len(recs)}")


def t_ponds_are_not_the_river():
    a = ring()
    a[5:9, 5:9] = True          # an isolated pond, 16 px
    river = spectrum_of(a)
    check("T6 an isolated pond is excluded from the river",
          not river[5:9, 5:9].any(),
          "the river is the largest connected water body, so ponds drop out")
    check("T7 excluding the pond does not change the island count",
          len(measure.chars(river, min_ha=1.0)[1]) == 1)


def t_pond_inside_an_island_stays_with_it():
    a = ring()
    a[95:100, 95:100] = True    # a pond on the island
    river = spectrum_of(a)
    lab, recs = measure.chars(river, min_ha=1.0)
    want = 60 * 60 * HA
    check("T8 a pond on an island is part of that island's footprint",
          bool(len(recs) == 1 and abs(recs[0]["ha"] - want) < 1e-6),
          f"got {len(recs)} island(s), {recs[0]['ha'] if recs else None} ha")


def t_size_threshold():
    """A hole of known size crosses the threshold at the right place."""
    side = 20                                   # 400 px = 36.00 ha
    a = blank()
    a[40:160, 40:160] = True
    a[80:80 + side, 80:80 + side] = False
    river = spectrum_of(a)
    area = side * side * HA
    n_lo = len(measure.chars(river, min_ha=area - 0.01)[1])
    n_hi = len(measure.chars(river, min_ha=area + 0.01)[1])
    check("T9 the size threshold admits an island just above it",
          n_lo == 1, f"got {n_lo} at min_ha={area - 0.01:.2f}")
    check("T10 the size threshold rejects the same island just below it",
          n_hi == 0, f"got {n_hi} at min_ha={area + 0.01:.2f}")


def t_corner_touch_is_two_islands():
    a = blank()
    a[40:160, 40:160] = True
    a[70:90, 70:90] = False
    a[90:110, 90:110] = False   # touches the first only at a corner
    river = spectrum_of(a)
    lab, recs = measure.chars(river, min_ha=1.0)
    check("T11 two parcels touching only at a corner are two islands",
          len(recs) == 2, f"got {len(recs)} -- land uses 4-connectivity")


def t_diagonal_water_keeps_the_river_whole():
    """Water uses 8-connectivity, so a diagonal thread still joins the river."""
    a = blank()
    a[40:100, 40:100] = True
    a[100:160, 100:160] = True  # meets the first block only at a corner
    river = spectrum_of(a)
    check("T12 a diagonal water thread keeps the river one body",
          int(river.sum()) == int(a.sum()),
          f"river {int(river.sum())} px of {int(a.sum())} px of water")


def t_survival_identical():
    river = spectrum_of(ring())
    lab, recs = measure.chars(river, min_ha=1.0)
    s = measure.survival(lab, recs, lab)
    check("T13 an unchanged island survives", s["rate"] == 1.0 and s["survived"] == 1)


def t_survival_disjoint():
    r1 = spectrum_of(ring(hole=(60, 60, 90, 90)))
    r2 = spectrum_of(ring(hole=(120, 120, 150, 150)))
    l1, c1 = measure.chars(r1, min_ha=1.0)
    l2, _ = measure.chars(r2, min_ha=1.0)
    s = measure.survival(l1, c1, l2)
    check("T14 an island replaced by one elsewhere does not survive",
          s["rate"] == 0.0 and s["chars"][0]["overlap"] == 0.0)


def t_survival_threshold():
    """An island that keeps exactly 60% of its ground survives at 50%, not 75%."""
    a = blank(); a[40:160, 40:160] = True; a[70:120, 70:120] = False
    b = blank(); b[40:160, 40:160] = True; b[70:100, 70:120] = False
    l1, c1 = measure.chars(spectrum_of(a), min_ha=1.0)
    l2, _ = measure.chars(spectrum_of(b), min_ha=1.0)
    ov = measure.survival(l1, c1, l2)["chars"][0]["overlap"]
    check("T15 partial overlap is measured as the area fraction retained",
          abs(ov - 0.6) < 1e-9, f"overlap {ov}")
    check("T16 that island survives at 50% and not at 75%",
          measure.survival(l1, c1, l2, frac=0.5)["rate"] == 1.0
          and measure.survival(l1, c1, l2, frac=0.75)["rate"] == 0.0)


def t_invalid_pixels_are_not_water():
    """A fill value must never read as a dark, wet-looking surface.

    Collection 2 fill is DN = 0 in every reflectance band, which the Level-2
    scaling maps to -0.2 reflectance in both green and SWIR1, and so to an
    MNDWI of exactly 0.0. At the default threshold of ``> 0`` that is not
    water by a hair, which is luck and not a safeguard: the threshold
    sensitivity in this chapter runs down to -0.10, and at any threshold below
    zero every fill pixel in the scene becomes water unless validity is
    honoured separately. So this is tested at -0.05, where the difference
    shows, rather than at the default, where it does not.
    """
    w = ring()
    g, s = water_to_bands(w)
    fill = np.zeros_like(w); fill[10:30, 10:30] = True
    g[fill] = -0.2                     # the value DN = 0 maps to
    s[fill] = -0.2
    valid = ~fill
    m = measure.mndwi(g, s)
    check("T17 fill maps to an MNDWI of exactly zero",
          bool(abs(float(m[fill].max())) < 1e-12),
          "so the default threshold excludes it only by a hair")
    river, water = measure.river_mask(g, s, valid, threshold=-0.05)
    check("T18 at a negative threshold, invalid pixels are still not water",
          not water[fill].any(),
          "validity is its own mask and is never inferred from brightness")


def t_no_water_at_all():
    """The empty control: no water must read as no river and no islands."""
    g, s = water_to_bands(blank())
    river, water = measure.river_mask(g, s, np.ones((200, 200), bool))
    lab, recs = measure.chars(river, min_ha=1.0)
    check("T19 an image with no water has no river and no islands",
          int(river.sum()) == 0 and len(recs) == 0)


def t_edge_diagnostic_fires():
    a = blank()
    a[0:160, 40:160] = True     # river runs off the north edge
    a[0:60, 70:130] = False     # land cut by that edge, bordering the river
    river = spectrum_of(a)
    d = measure.edge_touching(river)
    check("T20 the edge diagnostic counts land the frame cut",
          d["n"] == 1, f"got {d}")


def t_edge_diagnostic_quiet_when_clean():
    d = measure.edge_touching(spectrum_of(ring()))
    check("T21 the edge diagnostic is silent when nothing is cut",
          d["n"] == 0, f"got {d}")


def _paddy_scene():
    """A channel, a paddy block, and a one-pixel canal joining them.

    This is the geometry that broke four of the thirty-five real epochs: the
    paddy is far larger than the channel, so once the canal joins them the
    "largest connected water body" is the paddy, not the river.
    """
    a = blank(200, 200)
    a[20:180, 95:105] = True      # the channel: 160 x 10 px, runs top to bottom
    a[60:160, 120:190] = True     # the paddy block: 100 x 70 px, much larger
    a[100:101, 105:120] = True    # the canal: one pixel tall
    corridor = blank(200, 200)
    corridor[0:200, 80:118] = True   # the river's historical corridor
    return a, corridor


def t_paddy_leaks_without_a_corridor():
    water, corr = _paddy_scene()
    g, s = water_to_bands(water)
    v = np.ones_like(water)
    river, _ = measure.river_mask(g, s, v)
    check("T22 without a corridor a one-pixel canal hands the river to the paddy",
          bool(river[60:160, 120:190].any()),
          "this is the real failure mode, reproduced on purpose")


def t_corridor_stops_the_leak():
    water, corr = _paddy_scene()
    g, s = water_to_bands(water)
    v = np.ones_like(water)
    river, w = measure.river_mask(g, s, v, corridor=corr)
    check("T23 a corridor keeps the paddy out of the river",
          not river[60:160, 120:190].any())
    check("T24 and keeps the whole channel in it",
          int(river[20:180, 95:105].sum()) == 160 * 10,
          f"channel {int(river[20:180, 95:105].sum())} of {160*10} px")


def t_leakage_diagnostic():
    water, corr = _paddy_scene()
    g, s = water_to_bands(water)
    v = np.ones_like(water)
    river, w = measure.river_mask(g, s, v, corridor=corr)
    d = measure.leakage(river, w, corr)
    outside = float((w & ~corr).sum()) / float(w.sum())
    check("T25 the leakage diagnostic reports the water outside the corridor",
          abs(d["outside_frac"] - outside) < 1e-4,   # reported value is rounded to 4 dp
          f"{d['outside_frac']} vs {outside:.6f} computed directly")
    check("T26 and reports that none of the channel is outside it",
          d["river_outside_frac"] == 0.0, f"got {d['river_outside_frac']}")



# ------------------------------- the committed corridor, and the offline rule
#
# WHY THESE EXIST. Every number chapter four publishes is measured from
# ``cache/*.npz`` and masked by ``cache/corridor.npz``, and CI now recomputes
# the whole of ``data/`` from exactly those files with HTTP blocked. That step
# is only worth its runner minutes if the corridor really does come off disk --
# until tonight ``corridor.load()`` fell back to fetching the JRC occurrence
# layer whenever the file was absent, so "recomputed offline from the committed
# cache" was conditional on a file nobody asserted was there.


def _corridor():
    """Read the committed corridor THROUGH the module, so a control can reach it."""
    return corridor.load()


def t_corridor_refuses_to_fetch():
    """The default must raise, not build."""
    orig = corridor.PATH
    corridor.PATH = os.path.join(os.path.dirname(orig), "no-such-corridor.npz")
    try:
        try:
            corridor.load()
            raised = None
        except Exception as e:                      # noqa: BLE001 - the type is the point
            raised = e
    finally:
        corridor.PATH = orig
    check("T27 load() refuses to fetch a missing corridor instead of building it",
          isinstance(raised, FileNotFoundError),
          f"got {type(raised).__name__ if raised else 'no exception'}: {raised}")
    check("T28 and the refusal names the command that rebuilds it",
          raised is not None and "tools/chars/corridor.py" in str(raised),
          f"message was {str(raised)!r}")


def t_corridor_build_is_still_reachable():
    """The refusal is a default, not a removal: __main__ still opts in."""
    orig_path, orig_build = corridor.PATH, corridor.build
    corridor.PATH = os.path.join(os.path.dirname(orig_path), "no-such-corridor.npz")
    called = []
    corridor.build = lambda: (called.append(1), (np.zeros((2, 2), bool), {}))[1]
    try:
        corridor.load(build_if_missing=True)
    finally:
        corridor.PATH, corridor.build = orig_path, orig_build
    check("T29 build_if_missing=True still reaches build(), so the capability is intact",
          called == [1], f"build called {len(called)} times")


def t_corridor_cache_agrees_with_its_own_metadata():
    """A transcription check on the committed file, and nothing more than that.

    ``corridor_km2`` and ``belt_km2`` were written into the cache beside the
    arrays, so recomputing them from the arrays catches a truncated, corrupted
    or swapped cache. It does NOT check that the corridor was built correctly:
    both sides come from the same build. The independent evidence for the build
    is T22-T26, which exercise the same masking on a scene whose answer is known.
    """
    c, meta = _corridor()
    _, w, h = grid()
    check("T30 the committed corridor array reproduces its recorded area",
          abs(float(c.sum()) * PIXEL_M2 / 1e6 - meta["corridor_km2"]) < 0.01,
          f"array {float(c.sum()) * PIXEL_M2 / 1e6:.2f} km2 vs "
          f"recorded {meta['corridor_km2']} km2")
    check("T31 and it is the shape of the chapter's own grid",
          c.shape == (h, w), f"{c.shape} vs {(h, w)}")


def t_corridor_contains_its_belt():
    """Dilation only adds, so the unbuffered belt must be inside the corridor."""
    c, meta = _corridor()
    _, w, h = grid()
    z = np.load(corridor.PATH)
    belt = np.unpackbits(z["belt"])[: h * w].reshape(h, w).astype(bool)
    check("T32 the committed belt reproduces its recorded area",
          abs(float(belt.sum()) * PIXEL_M2 / 1e6 - meta["belt_km2"]) < 0.01,
          f"array {float(belt.sum()) * PIXEL_M2 / 1e6:.2f} km2 vs "
          f"recorded {meta['belt_km2']} km2")
    check("T33 and the belt lies entirely inside the buffered corridor",
          int((belt & ~c).sum()) == 0,
          f"{int((belt & ~c).sum())} belt pixels outside the corridor")
    check("T34 the buffer adds area rather than removing it",
          meta["corridor_km2"] > meta["belt_km2"],
          f"corridor {meta['corridor_km2']} vs belt {meta['belt_km2']}")


def t_corridor_cache_was_built_with_the_settings_the_code_claims():
    """A cache built under other settings is a different mask with the same name."""
    _c, meta = _corridor()
    check("T35 the cache records this module's occurrence threshold",
          meta["occurrence_pct"] == corridor.OCCURRENCE_PCT,
          f"cache {meta['occurrence_pct']} vs code {corridor.OCCURRENCE_PCT}")
    check("T36 and this module's buffer distance",
          float(meta["buffer_m"]) == float(corridor.BUFFER_M),
          f"cache {meta['buffer_m']} vs code {corridor.BUFFER_M}")


def t_the_suite_cannot_reach_the_network():
    """The guard installed at import, asserted rather than assumed."""
    try:
        urllib.request.urlopen("https://planetarycomputer.microsoft.com/api/stac/v1")
        raised = None
    except Exception as e:                          # noqa: BLE001
        raised = e
    check("T37 urlopen raises in this suite, so an offline check cannot go online",
          isinstance(raised, NetworkUsed),
          f"got {type(raised).__name__ if raised else 'no exception'}")



CHECKS = [t_mndwi_sign, t_mndwi_zero_denominator, t_one_island,
          t_border_land_is_not_an_island, t_ponds_are_not_the_river,
          t_pond_inside_an_island_stays_with_it, t_size_threshold,
          t_corner_touch_is_two_islands, t_diagonal_water_keeps_the_river_whole,
          t_survival_identical, t_survival_disjoint, t_survival_threshold,
          t_invalid_pixels_are_not_water, t_no_water_at_all,
          t_edge_diagnostic_fires, t_edge_diagnostic_quiet_when_clean,
          t_paddy_leaks_without_a_corridor, t_corridor_stops_the_leak,
          t_leakage_diagnostic,
          t_corridor_refuses_to_fetch, t_corridor_build_is_still_reachable,
          t_corridor_cache_agrees_with_its_own_metadata,
          t_corridor_contains_its_belt,
          t_corridor_cache_was_built_with_the_settings_the_code_claims,
          t_the_suite_cannot_reach_the_network]


def run():
    del FAILS[:], PASSES[:]
    for fn in CHECKS:
        try:
            fn()
        except Exception as e:
            check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
    return list(PASSES), list(FAILS)


# ------------------------------------------------------------- the controls

CONTROLS = {
    "largest-component step removed (every pond counts as river)":
        lambda: _patch_river_all_water(),
    "hole filling replaced by 'not water' (any land counts as an island)":
        lambda: _patch_chars_no_fill(),
    "land connectivity widened to 8 (corner-touching parcels merge)":
        lambda: _patch_land_conn(),
    "validity mask ignored (fill can read as water)":
        lambda: _patch_ignore_valid(),
    "MNDWI sign flipped (land and water swapped)":
        lambda: _patch_flip_mndwi(),
    "corridor argument ignored (paddy can capture the river)":
        lambda: _patch_ignore_corridor(),
    "corridor.load() silently fetches a missing cache again (the old behaviour)":
        lambda: _patch_corridor_fetches_again(),
    "the committed corridor loses its outer buffer (belt served as corridor)":
        lambda: _patch_corridor_is_its_belt(),
    "the cache was built at an occurrence threshold the code no longer uses":
        lambda: _patch_occurrence_pct(),
    "the stored belt is dilated past the corridor it is supposed to sit inside":
        lambda: _patch_belt_escapes(),
    "the cache was built at a buffer distance the code no longer uses":
        lambda: _patch_buffer_m(),
    "the no-network guard is lifted (urlopen answers instead of raising)":
        lambda: _patch_network_allowed(),
}


def _patch_river_all_water():
    orig = measure.river_mask
    def broken(green, swir, valid, threshold=measure.WATER_T):
        _, water = orig(green, swir, valid, threshold)
        return water, water
    measure.river_mask = broken
    return lambda: setattr(measure, "river_mask", orig)


def _patch_chars_no_fill():
    orig = measure.chars
    def broken(river, min_ha=measure.MIN_HA):
        lab, n = ndimage.label(~river, structure=measure.LAND_CONN)
        if n == 0:
            return np.zeros_like(lab), []
        sizes = np.bincount(lab.ravel()); sizes[0] = 0
        keep = np.where(sizes * PIXEL_M2 / 1e4 >= min_ha)[0]
        out = np.zeros_like(lab); recs = []
        for new, old in enumerate(keep, start=1):
            sel = lab == old; out[sel] = new
            ys, xs = np.nonzero(sel)
            recs.append({"id": int(new), "px": int(sel.sum()),
                         "ha": round(float(sel.sum() * PIXEL_M2 / 1e4), 2),
                         "cy": float(ys.mean()), "cx": float(xs.mean()),
                         "y0": int(ys.min()), "y1": int(ys.max()),
                         "x0": int(xs.min()), "x1": int(xs.max())})
        return out, recs
    measure.chars = broken
    return lambda: setattr(measure, "chars", orig)


def _patch_land_conn():
    orig = measure.LAND_CONN
    measure.LAND_CONN = ndimage.generate_binary_structure(2, 2)
    return lambda: setattr(measure, "LAND_CONN", orig)


def _patch_ignore_valid():
    orig = measure.river_mask
    def broken(green, swir, valid, threshold=measure.WATER_T):
        return orig(green, swir, np.ones_like(valid), threshold)
    measure.river_mask = broken
    return lambda: setattr(measure, "river_mask", orig)


def _patch_flip_mndwi():
    orig = measure.mndwi
    measure.mndwi = lambda g, s: -orig(g, s)
    return lambda: setattr(measure, "mndwi", orig)


def _patch_ignore_corridor():
    orig = measure.river_mask
    def broken(green, swir, valid, threshold=measure.WATER_T, corridor=None):
        return orig(green, swir, valid, threshold, corridor=None)
    measure.river_mask = broken
    return lambda: setattr(measure, "river_mask", orig)


def _patch_corridor_fetches_again():
    """Restore the silent fallback this night removed."""
    orig = corridor.load
    def broken(build_if_missing=False):
        _, w, h = grid()
        if not os.path.exists(corridor.PATH):
            return corridor.build()
        return orig(build_if_missing=build_if_missing)
    corridor.load = broken
    return lambda: setattr(corridor, "load", orig)


def _patch_corridor_is_its_belt():
    """Serve the unbuffered belt where the corridor is expected."""
    orig = corridor.load
    def broken(build_if_missing=False):
        c, meta = orig(build_if_missing=build_if_missing)
        if not os.path.exists(corridor.PATH):
            return c, meta     # T29 points PATH at nothing; do not crash it
        _, w, h = grid()
        z = np.load(corridor.PATH)
        belt = np.unpackbits(z["belt"])[: h * w].reshape(h, w).astype(bool)
        return belt, meta
    corridor.load = broken
    return lambda: setattr(corridor, "load", orig)


def _patch_occurrence_pct():
    orig = corridor.OCCURRENCE_PCT
    corridor.OCCURRENCE_PCT = 25
    return lambda: setattr(corridor, "OCCURRENCE_PCT", orig)


def _patch_belt_escapes():
    """Grow ONLY the stored belt, so it stops lying inside the corridor.

    An earlier version of this control grew whatever ``np.unpackbits`` returned,
    which grew the corridor and the belt together and left ``belt & ~corridor``
    empty -- a mutation as wide as both sides of the check it was aimed at, and
    so invisible to it. One side only is the whole point.
    """
    orig = np.load
    def broken(path, *a, **k):
        z = orig(path, *a, **k)
        if os.path.basename(str(path)) != "corridor.npz":
            return z
        _, w, h = grid()
        belt = np.unpackbits(z["belt"])[: h * w].reshape(h, w).astype(bool)
        grown = ndimage.binary_dilation(belt, iterations=40)
        return {"corridor": z["corridor"], "belt": np.packbits(grown),
                "meta": z["meta"]}
    np.load = broken
    return lambda: setattr(np, "load", orig)


def _patch_buffer_m():
    orig = corridor.BUFFER_M
    corridor.BUFFER_M = 300.0
    return lambda: setattr(corridor, "BUFFER_M", orig)



def _patch_network_allowed():
    """Defeat the guard WITHOUT going online: a stub that answers quietly.

    Restoring the real ``urlopen`` would make this control reach a live service,
    which is the thing the guard exists to prevent. The point is only that
    something notices the guard is gone.
    """
    orig = urllib.request.urlopen
    urllib.request.urlopen = lambda *a, **k: io.BytesIO(b"{}")
    return lambda: setattr(urllib.request, "urlopen", orig)



def controls():
    base_pass, base_fail = run()
    print(f"\nbaseline: {len(base_pass)} passed, {len(base_fail)} failed\n")
    if base_fail:
        print("baseline is not clean; controls are meaningless until it is")
        return 2
    rows = []
    for name, patch in CONTROLS.items():
        print(f"--- control: {name}")
        undo = patch()
        try:
            p, f = run()
        finally:
            undo()
        print(f"    caught by {len(f)} of {len(base_pass)} checks; "
              f"{len(p)} still pass\n")
        rows.append((name, f, p))
    print("=" * 72)
    print("WHICH CHECKS EACH BREAK DOES *NOT* FAIL")
    print("=" * 72)
    worst = 0
    for name, f, p in rows:
        print(f"\n{name}")
        print(f"  caught by: {', '.join(x.split()[0] for x in f) or 'NOTHING'}")
        print(f"  blind to : {', '.join(x.split()[0] for x in p)}")
        if not f:
            worst = 1
            print("  ^ no check catches this break")
    never = set(base_pass)
    for _, f, _p in rows:
        never -= set(f)
    print("\n" + "=" * 72)
    print("Checks that pass under every one of these breaks, and so prove")
    print("nothing about them (they may still guard against other regressions):")
    for c in sorted(never):
        print(f"  {c}")
    print("=" * 72)
    return worst


if __name__ == "__main__":
    if "--controls" in sys.argv:
        sys.exit(controls())
    p, f = run()
    print(f"\n{len(p)} passed, {len(f)} failed")
    sys.exit(1 if f else 0)

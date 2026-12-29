"""Negative controls for the radar pipeline's unit suite.

Each control breaks the pipeline in one specific way, re-runs every check, and
reports which checks the break does **not** fail -- because a check that passes
against a broken pipeline is not evidence that the pipeline works.

Each patch returns an undo, the baseline is re-run at the end and compared, and
every file this harness rewrites on disk is verified by **SHA-256** before the
report is printed. A control harness that cannot restore what it mutated
reports the wrong answer confidently for everything after it.

    python3 tools/radar/test_radar.py --controls
"""
import hashlib
import os
import pathlib

import numpy as np

import chart
import fetch
import grid
import palette
import summarise
import test_radar as T

HERE = pathlib.Path(__file__).resolve().parent


def _sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


# --------------------------------------------------------------- the grid

def _c_grid_detached():
    """The window stops being chapter nine's, so the comparison is of two places."""
    orig = grid.WINDOW_WGS84
    grid.WINDOW_WGS84 = (91.0, 24.0, 91.7, 24.6)
    T_grid = __import__("grid")
    T_grid.WINDOW_WGS84 = grid.WINDOW_WGS84

    def undo():
        grid.WINDOW_WGS84 = orig
        T_grid.WINDOW_WGS84 = orig
    return undo


def _c_grid_phase_lost():
    """Half a pixel off the Landsat Collection 2 grid."""
    orig = grid.PHASE
    grid.PHASE = 0.0
    import importlib
    hg = grid._hg if hasattr(grid, "_hg") else None
    if hg is not None:
        hg.PHASE = 0.0
    return lambda: (setattr(grid, "PHASE", orig),
                    setattr(hg, "PHASE", orig) if hg else None)


def _c_resolution_changed():
    """The grid stops being 30 m, so radar and optical pixels stop lining up."""
    orig = grid.RES
    grid.RES = 20.0
    return lambda: setattr(grid, "RES", orig)


# ------------------------------------------------------------ the decibels

def _c_decibels_before_averaging():
    """to_db stops being a log, which is the averaging-order claim inverted."""
    orig = fetch.to_db

    def bad(a, valid):
        out = np.full(a.shape, np.nan, np.float32)
        out[valid] = a[valid] * 10.0 - 20.0
        return out
    fetch.to_db = bad
    T.fetch.to_db = bad
    return lambda: (setattr(fetch, "to_db", orig),
                    setattr(T.fetch, "to_db", orig))


def _c_rungs_moved():
    """The decibel ladder moves off the literature range."""
    orig = fetch.THRESHOLDS_DB
    fetch.THRESHOLDS_DB = (-30.0, -25.0, -5.0)
    return lambda: setattr(fetch, "THRESHOLDS_DB", orig)


def _c_default_rung_is_the_best_fitting_one():
    """The page opens on the rung that agrees best with the optical record.

    This is the control for the chapter's most important restraint: the default
    is the middle of the literature range, NOT the rung tuned to reproduce the
    other instrument.
    """
    orig = fetch.PRIMARY_DB
    fetch.PRIMARY_DB = -16.0
    return lambda: setattr(fetch, "PRIMARY_DB", orig)


def _c_validity_floor_removed():
    """A pass that saw a quarter of the window is accepted as a whole look."""
    orig = fetch.MIN_VALID
    fetch.MIN_VALID = 0.0
    return lambda: setattr(fetch, "MIN_VALID", orig)


def _c_one_orbit_abandoned():
    """The check orbit is folded into the series, mixing two geometries."""
    orig = (fetch.CHECK_ORBIT, fetch.CHECK_ORBIT_STATE)
    fetch.CHECK_ORBIT, fetch.CHECK_ORBIT_STATE = fetch.ORBIT, fetch.ORBIT_STATE

    def undo():
        fetch.CHECK_ORBIT, fetch.CHECK_ORBIT_STATE = orig
    return undo


# ----------------------------------------------------------- the summary

def _c_slices_split_into_passes():
    """Two slices of one datatake become two separate looks at the basin."""
    import accumulate
    orig = accumulate.passes
    accumulate.passes = lambda scenes: [[s] for s in scenes]
    return lambda: setattr(accumulate, "passes", orig)


def _c_unmeasured_becomes_dry():
    """A cell with too few looks is drawn as dry instead of as a third answer."""
    orig = summarise.UNMEASURED
    summarise.UNMEASURED = 0
    return lambda: setattr(summarise, "UNMEASURED", orig)


def _c_cell_obs_floor_removed():
    """One look is enough to colour a 240 m cell."""
    orig = summarise.MIN_CELL_OBS
    summarise.MIN_CELL_OBS = 0
    return lambda: setattr(summarise, "MIN_CELL_OBS", orig)


def _c_occurrence_thresholded():
    """Area becomes a count of majority-wet pixels instead of a sum of occurrences."""
    orig = summarise.month_areas

    def bad(pooled, key):
        out = {}
        for m in summarise.MONTHS:
            obs = pooled[f"n{m:02d}"].astype(np.int64)
            wet = pooled[f"{key}{m:02d}"].astype(np.int64)
            seen = obs > 0
            occ = np.zeros(obs.shape, np.float64)
            np.divide(wet, obs, out=occ, where=seen)
            out[m] = {"dark_km2": round(float((occ >= 0.5).sum())
                                        * grid.PIXEL_KM2, 1),
                      "observed_km2": round(float(seen.sum())
                                            * grid.PIXEL_KM2, 1),
                      "unobserved_km2": round(float((~seen).sum())
                                              * grid.PIXEL_KM2, 1),
                      "mean_obs": 0.0}
        return out
    summarise.month_areas = bad
    return lambda: setattr(summarise, "month_areas", orig)


def _c_gross_collapsed_to_net():
    """Only the net move is reported, so a basin that trades looks still."""
    orig = summarise.gross

    def bad(pooled, key, hi, lo):
        g = orig(pooled, key, hi, lo)
        g["wets_km2"] = 0.0
        g["gross_km2"] = g["dries_km2"]
        return g
    summarise.gross = bad
    return lambda: setattr(summarise, "gross", orig)


def _c_unpaired_counted_as_dry():
    """A month-pair a pixel was not seen in both of is counted as "did not move"."""
    orig = summarise.gross

    def bad(pooled, key, hi, lo):
        g = orig(pooled, key, hi, lo)
        g["unpaired_km2"] = 0.0
        return g
    summarise.gross = bad
    return lambda: setattr(summarise, "gross", orig)


# ------------------------------------------------------------- the palette

def _c_palette_floor_removed():
    """Every separation floor drops to zero, so the audit cannot fail."""
    orig = list(palette.REQUIRED_PAIRS)
    palette.REQUIRED_PAIRS = [(a, b, 0.0) for a, b, _ in orig]
    return lambda: setattr(palette, "REQUIRED_PAIRS", orig)


def _c_palette_contrast_floor_removed():
    """The 3:1 contrast floor drops to 1:1."""
    orig = palette.MIN_CONTRAST
    palette.MIN_CONTRAST = 1.0
    return lambda: setattr(palette, "MIN_CONTRAST", orig)


def _c_palette_exempts_everything():
    """Every mark is exempted from contrast, which is the audit giving up."""
    orig = palette.CONTRAST_EXEMPT
    palette.CONTRAST_EXEMPT = tuple(palette.MARKS)
    return lambda: setattr(palette, "CONTRAST_EXEMPT", orig)


def _c_shader_colour_drift():
    """The shader's pale green drifts away from the audited literal, ON DISK.

    This is the control that must touch a file, because the defect it models is
    a page and an audit that no longer describe the same colour. The file is
    restored and its SHA-256 compared before the report is printed.
    """
    p = HERE / "page" / "shader.js"
    before = p.read_text()
    p.write_text(before.replace("vec3(0.769, 0.902, 0.839)",
                                "vec3(0.775, 0.908, 0.845)"))
    return lambda: p.write_text(before)


def _c_shader_ramp_regains_a_third_stop():
    """The ramp goes back to three stops, including the gold that fails 3:1."""
    p = HERE / "page" / "shader.js"
    before = p.read_text()
    p.write_text(before.replace(
        "  return mix(SLATE, FOAM, clamp(t, 0.0, 1.0));",
        "  const vec3 GOLD = vec3(0.871, 0.737, 0.408);\n"
        "  float u = clamp(t, 0.0, 1.0);\n"
        "  return u < 0.5 ? mix(SLATE, FOAM, u / 0.5)\n"
        "                 : mix(FOAM, GOLD, (u - 0.5) / 0.5);"))
    return lambda: p.write_text(before)


# --------------------------------------------------------------- the chart

def _c_chart_labels_dropped():
    """Series stop being labelled directly, leaving colour alone to say which."""
    orig = chart.cycle

    def bad(curves, wide=True):
        out = orig(curves, wide)
        for name in curves:
            out = out.replace(f">{name}<", "><")
        return out
    chart.cycle = bad
    return lambda: setattr(chart, "cycle", orig)


def _c_chart_band_unlabelled():
    """The monsoon band becomes decoration with nothing saying what it is."""
    orig = chart.cycle
    chart.cycle = lambda c, w=True: orig(c, w).replace("NO OPTICAL RECORD", "")
    return lambda: setattr(chart, "cycle", orig)


def _c_scatter_loses_its_reference_line():
    """The 1:1 line goes, so the scatter stops saying how far from parity it is."""
    orig = chart.agreement
    chart.agreement = lambda p, r, w=True: orig(p, r, w).replace(">1:1<", "><")
    return lambda: setattr(chart, "agreement", orig)


# ----------------------------------------------------------- the committed

def _c_committed_payload_truncated():
    """The page's payload stops matching the metadata that describes it."""
    p = HERE / "data" / "cells.u8"
    before = p.read_bytes()
    p.write_bytes(before[:-4096])
    return lambda: p.write_bytes(before)


def _c_network_allowed():
    """The network stub is lifted, so a test that reaches out can do so."""
    import urllib.request
    orig = urllib.request.urlopen

    def permissive(*a, **k):
        raise RuntimeError("stub lifted (no real request made)")
    urllib.request.urlopen = permissive
    return lambda: setattr(urllib.request, "urlopen", orig)


# -------------------------------------------------- the second geometry

def _c_check_orbit_is_the_main_orbit():
    """The held-out geometry turns out to be the same orbit after all.

    The strongest possible failure of this chapter's new section: a "second
    geometry" that is the first one under another filename would agree with
    itself perfectly and the page would report that agreement as evidence.
    """
    import json
    p = HERE / "data" / "scenes_check.json"
    before = p.read_bytes()
    p.write_bytes((HERE / "data" / "scenes.json").read_bytes())
    return lambda: p.write_bytes(before)


def _c_check_pooled_is_the_main_pooled():
    """The check orbit's pooled counts are quietly the main orbit's."""
    import compare
    orig = compare._pooled
    compare._pooled = lambda which: orig("main")
    return lambda: setattr(compare, "_pooled", orig)


def _c_geometry_trough_disagrees():
    """The two geometries stop agreeing on the driest month (committed data)."""
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    for k in ("w20", "w18", "w16"):
        d["geometry"]["curves"]["shape_agreement"][k]["same_trough_month"] = False
    d["geometry"]["curves"]["check"]["w18"]["trough_month"] = 7
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_geometry_levels_diverge():
    """One geometry reports twice the other's area and nothing objects."""
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    ck = d["geometry"]["curves"]["check"]["w18"]
    ck["month_km2"] = {k: v * 2 for k, v in ck["month_km2"].items()}
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_geometry_pair_window_widened():
    """The cross-orbit pair window is widened past the orbits' own offset.

    At twelve days a "near-simultaneous pair" spans a whole repeat cycle, and
    the basin can have filled or drained between the two looks, so the residual
    stops being the look direction.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    d["geometry"]["pairs"]["max_days"] = 12
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_geometry_pairs_reuse_a_pass():
    """One check pass is allowed to carry several pairs, inflating the count."""
    import compare
    orig = compare.geometry_pairs

    def permissive(max_days=compare.GEOM_PAIR_DAYS):
        a, b = compare._series("main"), compare._series("check")
        out = []
        for r in sorted(a, key=lambda r: r["date"]):
            best = min(b, key=lambda x: abs(
                (compare._d(x["date"]) - compare._d(r["date"])).days))
            gap = abs((compare._d(best["date"])
                       - compare._d(r["date"])).days)
            if gap > max_days:
                continue
            out.append({"main_date": r["date"], "check_date": best["date"],
                        "gap_days": gap, "month": int(r["date"][5:7]),
                        "main_km2": {k: r[f"km2_{k}"] for k in compare.KEYS},
                        "check_km2": {k: best[f"km2_{k}"] for k in compare.KEYS},
                        "main_p50_db": r.get("p50_db"),
                        "check_p50_db": best.get("p50_db")})
        return {"max_days": max_days, "n_pairs": len(out), "pairs": out}
    compare.geometry_pairs = permissive
    return lambda: setattr(compare, "geometry_pairs", orig)


def _c_geometry_chart_one_ink():
    """Both geometries drawn in one colour, so only the labels tell them apart."""
    orig = chart.DESC_INK
    chart.DESC_INK = chart.ASC_INK
    return lambda: setattr(chart, "DESC_INK", orig)


def _c_scatter_ratio_line_overruns():
    """The scatter's ratio line runs off the top again, taking its label."""
    orig = chart.agreement

    def overrun(pairs, ratio, wide=True, **kw):
        out = orig(pairs, ratio, wide, **kw)
        if ratio > 1:
            # put the label back where it was before the fix: at the far end of
            # an unclipped ratio line, which is above the top of the viewBox.
            out = out.replace('class="mono" text-anchor="end">'
                              f'{ratio:.2f}:1<',
                              'class="mono" text-anchor="start" '
                              f'y="-18">{ratio:.2f}:1<')
        return out
    chart.agreement = overrun
    return lambda: setattr(chart, "agreement", orig)


# -------------------------------------------------- the second polarization

def _c_copol_depol_swapped():
    """The ratio's sign convention is inverted.

    The section's entire physical argument is that a double bounce is
    co-polarized and raises VV/VH while volume scattering depolarizes and
    lowers it. Invert that and every area in the section becomes the other
    class's, the page's prose is exactly wrong, and no area check anywhere
    would see a thing: the two classes would simply trade sizes.
    """
    import vegetation as V
    orig = V.classify

    def swapped(pool, gain_db=V.PRIMARY_GAIN, db=V.PRIMARY_DB,
                base_month=V.BASE_MONTH):
        out = orig(pool, gain_db, db, base_month)
        for m in out:
            out[m]["copol"], out[m]["depol"] = out[m]["depol"], out[m]["copol"]
        return out
    V.classify = swapped
    return lambda: setattr(V, "classify", orig)


def _c_ratio_condition_dropped():
    """Brightening alone is enough, with no test on the ratio at all.

    This is the control for the cheap version of the measurement: counting
    everything that got brighter and calling it flooded vegetation. It would
    inflate the class with every field whose crop grew.
    """
    import vegetation as V
    orig = V.classify

    def loose(pool, gain_db=V.PRIMARY_GAIN, db=V.PRIMARY_DB,
              base_month=V.BASE_MONTH):
        out = orig(pool, gain_db, db, base_month)
        g = int(round(gain_db * 100))
        b = pool[base_month]
        for m in out:
            dvv = pool[m]["vv"] - b["vv"]
            out[m]["copol"] = out[m]["ok"] & ~out[m]["dark"] & (dvv >= g)
        return out
    V.classify = loose
    return lambda: setattr(V, "classify", orig)


def _c_copol_includes_dark_ground():
    """The class stops excluding ground the dark test already counts.

    Counting it in both places is how a "total flood extent" figure that
    neither instrument measured gets onto a page.
    """
    import vegetation as V
    orig = V.classify

    def overlapping(pool, gain_db=V.PRIMARY_GAIN, db=V.PRIMARY_DB,
                    base_month=V.BASE_MONTH):
        out = orig(pool, gain_db, db, base_month)
        g = int(round(gain_db * 100))
        b = pool[base_month]
        bratio = b["vv"] - b["vh"]
        for m in out:
            dvv = pool[m]["vv"] - b["vv"]
            dr = (pool[m]["vv"] - pool[m]["vh"]) - bratio
            out[m]["copol"] = out[m]["ok"] & (dvv >= g) & (dr >= g)
        return out
    V.classify = overlapping
    return lambda: setattr(V, "classify", orig)


def _c_gain_ladder_default_moved():
    """The default enhancement threshold is set to the end of the ladder.

    The chapter's standing rule is that a default sits in the middle of a
    stated range and is never chosen for the answer it gives.
    """
    import vegetation as V
    orig = V.PRIMARY_GAIN
    V.PRIMARY_GAIN = 1.0
    return lambda: setattr(V, "PRIMARY_GAIN", orig)


def _c_baseline_month_moved():
    """The dry baseline moves off the month both geometries measured as driest."""
    import vegetation as V
    orig = V.BASE_MONTH
    V.BASE_MONTH = 8
    return lambda: setattr(V, "BASE_MONTH", orig)


def _c_pol_gate_admits_single_pol():
    """The pass gate stops excluding the single-polarization era.

    Fifty-two passes of this orbit carry no VH at all. Letting them through
    would turn a fifth of the record's VH figures into something else, and the
    only guard is the gate itself.
    """
    import pol
    orig = pol.dual_passes

    def loose(scenes):
        out = {}
        for sc in scenes:
            out.setdefault(sc["date"], []).append(sc)
        return [out[d] for d in sorted(out)]
    pol.dual_passes = loose
    return lambda: setattr(pol, "dual_passes", orig)


def _c_pol_validation_control_share_faked():
    """The validation's control share is overwritten with the one it is the
    control for (on disk).

    The section's claim is a *difference* between two shares: the signature on
    the pixels the two instruments disagree about, against the signature on the
    ground they agree is dry. Make the second equal the first and the claim
    becomes "the signature is no commoner on the disagreement than anywhere
    else" -- which is the finding's negation, written in the same numbers.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    ag = d.get("polarization", {}).get("agreement")
    if ag:
        for cell, rec in ag["by_cell"].items():
            if rec.get("median_copol_share_of_miss") is not None:
                rec["median_copol_share_of_agreed_dry"] = rec[
                    "median_copol_share_of_miss"]
                rec["median_share_difference"] = 0.0
                rec["pairs_with_miss_share_above_dry_share"] = 0
        ag["headline"] = ag["by_cell"]["w18@+0.00"]
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_pol_subset_cost_hidden():
    """The dual-polarization subset stops reproducing the chapter's own cycle
    (on disk).

    Every figure in this section comes from a ten-year subset of a twelve-year
    series. If that subset did not reproduce the chapter's cycle, the two
    halves of the page would be about different records, and the only thing
    that would notice is the check on this number.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    sc = d.get("polarization", {}).get("subset_cost", {}).get("w18")
    if sc:
        sc["pearson_r"] = 0.42
        sc["subset_trough_month"] = 9
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)



# ------------------------------------------------- the optical-side section

def _c_opt_naive_negative_control():
    """The negative control sweeps in every unobserved pixel.

    ``confusion`` exists because of this bug and nothing else. Written the
    naive way -- "every pixel neither rule selected" -- the agreed-dry control
    collects cloud, scan gaps and everything outside the scene footprint, all
    of which have no reflectance to contribute and would be counted as though
    they did. The whole section is a comparison against that control.
    """
    import optical as O
    orig = O.confusion

    def naive(mndwi, db, both, mndwi_t, db_thr):
        ow = both & (mndwi > mndwi_t)
        rw = both & (db < db_thr)
        return {"D": ow & ~rw, "B": ow & rw, "N": ~ow & ~rw}
    O.confusion = naive
    return lambda: setattr(O, "confusion", orig)


def _c_opt_ndvi_denominator_merged():
    """The two-test share is taken over the population instead of over the
    pixels where NDVI is defined.

    This is the subtler half of the same mistake: it does not change who is in
    the sample, it silently counts a pixel whose NDVI cannot be computed as a
    pixel that FAILED the sign test. "Cannot evaluate" becomes "no", which is
    the error this portfolio has now found in four separate places.
    """
    import optical as O
    orig = O._population

    def merged(nir, ndvi, green, mndwi, mask, ndvi_ok=None):
        return orig(nir, ndvi, green, mndwi, mask, None)
    O._population = merged
    return lambda: setattr(O, "_population", orig)


def _c_opt_ceiling_off_the_bin_edges():
    """The open-water ceiling stops being a histogram bin edge.

    The figure marks the ceiling with a dot on each curve, read straight out
    of the cumulative array at the bin whose edge equals the ceiling. Move the
    ceiling half a bin and there is no such edge: the dot is drawn at whatever
    the lookup last matched, or not at all, and the number beside it stops
    being the number the rule points at.
    """
    import optical as O
    orig = O.NIR_CEILINGS, O.PRIMARY_NIR
    O.NIR_CEILINGS = (0.055, 0.105, 0.155)
    O.PRIMARY_NIR = 0.105

    def undo():
        O.NIR_CEILINGS, O.PRIMARY_NIR = orig
    return undo


def _c_opt_failed_pair_counted_as_a_result():
    """A pair that failed to read is folded into the count (on disk).

    A failed measurement recorded as a result is the one thing this project
    has said it will never do. Here it would turn 31 measured pairs into 32,
    with the thirty-second contributing nothing at all.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    op = d.get("optical")
    if op:
        op["n_pairs"] = op["n_pairs_attempted"]
        op["failed"] = []
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_opt_disagreement_matches_the_water():
    """The disagreement's near-infrared shares are overwritten with the agreed
    water's (on disk).

    The section's finding is a *difference* between two populations. Make them
    equal and the finding becomes its own negation -- the disputed ground
    looks exactly like ground an independent instrument corroborates -- in the
    same fields and with the same shape.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    op = d.get("optical")
    if op:
        for sset in op["settings"].values():
            for k2 in list(sset["D"]):
                if k2.startswith("median_"):
                    sset["D"][k2] = sset["B"][k2]
            for k2 in list(sset):
                if k2.startswith("pairs_D_below_B_"):
                    sset[k2] = 0
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_opt_cross_module_check_defeated():
    """One population's area drifts from the confusion matrix compare.py
    published (on disk, in the per-pair cache).

    Two modules read the same scenes and report the same two cells. If they
    ever stop agreeing, one of them is not measuring what it says it is -- and
    nothing else on the page would show it, because each module is internally
    consistent.
    """
    import json
    p = HERE / "cache" / "optical_pairs.json"
    before = p.read_bytes()
    d = json.loads(before)
    for r in d:
        if r.get("ok"):
            r["cells"]["w18@+0.00"]["D"]["km2"] += 5.0
            break
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


# ----------------------------------------------- why the corroboration fades

def _c_mix_erosion_eight_connected():
    """The erosion starts counting diagonal neighbours.

    Eight-connectivity erodes faster, so the interior class shrinks and the
    section's "these pixels cannot be edge-mixed" population becomes a
    different set of pixels than the one the prose describes. Caught on the
    fixtures rather than on the committed data, which is the point of having
    fixtures with hand-computed answers.
    """
    import mixing
    orig = mixing.depth_map

    def eight(water, land, outside=False):
        cap = max(mixing.DEPTHS)
        out = np.zeros(water.shape, np.uint8)
        cur = water.copy()
        for d in range(1, cap + 1):
            if not cur.any():
                break
            stop = land | ((out != 0) & ~cur)
            nb = np.zeros(water.shape, bool)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == 0 and dx == 0:
                        continue
                    sy = slice(max(dy, 0), water.shape[0] + min(dy, 0))
                    sx = slice(max(dx, 0), water.shape[1] + min(dx, 0))
                    ty = slice(max(-dy, 0), water.shape[0] + min(-dy, 0))
                    tx = slice(max(-dx, 0), water.shape[1] + min(-dx, 0))
                    nb[sy, sx] |= stop[ty, tx]
            if outside:
                nb[0, :] = nb[-1, :] = True
                nb[:, 0] = nb[:, -1] = True
            edge = cur & nb
            if d == cap:
                edge = cur
            out[edge] = d
            cur = cur & ~edge
        return out

    mixing.depth_map = eight
    return lambda: setattr(mixing, "depth_map", orig)


def _c_mix_interior_starts_at_two():
    """The interior class starts one cell further out.

    At depth 2 a pixel's own 30 m footprint can still touch the mapped edge, so
    the class stops meaning what the section says it means while every number
    on the page stays plausible.
    """
    import mixing
    orig = mixing.INTERIOR_FROM
    mixing.INTERIOR_FROM = 2
    return lambda: setattr(mixing, "INTERIOR_FROM", orig)


def _c_mix_interior_share_matches_the_pooled():
    """The deep interior's corroborated share is overwritten with the pooled
    one (on disk).

    This is the control for the section's headline. If the interior and the
    pooled share were the same number, the mixing test would be incapable of
    distinguishing its two outcomes, and the decomposition would report that
    composition explains none of the fall whatever the geometry did.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    mx = d.get("mixing")
    if mx:
        for t in mx["thirds"]:
            for pop in ("D", "B"):
                t[f"{pop}_share_interior"] = t[f"{pop}_share_all"]
                t[f"{pop}_share_edge"] = t[f"{pop}_share_all"]
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_mix_decomposition_halves_stop_adding_up():
    """The counterfactual share drifts from the two it sits between (on disk).

    The arithmetic the section's "82% of the fall survives" rests on. Nothing
    on the page looks different; the two shares simply stop adding to the
    whole.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    mx = d.get("mixing")
    if mx:
        mx["decomposition"]["B"]["pooled_counterfactual"] += 3.0
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_mix_solar_elevation_made_monotone():
    """Solar elevation is replaced by something that tracks the season (on disk).

    The illumination argument is *arithmetic*: a monotone effect cannot be
    driven by a U-shaped cause. Make the cause monotone and the argument has to
    stop being available, which is what T16.21 exists to notice.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    mx = d.get("mixing")
    if mx:
        mx["correlations"]["sun_elevation_vs_season_day"]["spearman"] = -0.95
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_mix_depth_populations_drift():
    """The depth decomposition's area stops matching the optical section's
    confusion matrix (on disk, in the data file).

    Two modules build the same three populations from the same scenes. If the
    depth module's D and B ever stop being the optical module's D and B, the
    section is decomposing a different measurement from the one it claims to
    refine -- and every internal consistency check in either module still
    passes, because each is internally consistent.

    The first version of this control added the same offset to ``all`` and to
    ``interior`` in the per-pair cache, which left ``interior + edge == all``
    intact and was caught by NOTHING. The cross-module check reads the data
    file, so the mutation has to land there.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    mx = d.get("mixing")
    if mx:
        mx["per_pair"][0]["D_km2"] += 7.0
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_mix_depth_classes_stop_exhausting():
    """The interior class gains area the edge class does not lose (on disk, in
    the per-pair cache).

    Every pixel of a population carries exactly one depth, so interior and edge
    must add to the whole. If they stop adding up, some of the population is
    being counted twice or not at all, and the section's two shares no longer
    describe one partition of one set of pixels.
    """
    import json
    p = HERE / "cache" / "mixing_pairs.json"
    before = p.read_bytes()
    d = json.loads(before)
    for r in d:
        if r.get("ok"):
            r["depth"]["B"]["interior"]["km2"] += 7.0
            break
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_mix_cohort_control_shrinks_to_the_sample():
    """The dry control cohort is cut to the size of the water cohort (on disk).

    The cohort test's force comes from a control two orders of magnitude larger
    than the sample. A control the same size as the thing it controls is a
    second sample.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    mx = d.get("mixing")
    if mx and mx.get("cohorts"):
        cs = mx["cohorts"]["summary"]
        cs["dry"]["median_km2"] = cs["water_interior"]["median_km2"]
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_mix_december_clause_double_counts():
    """A season is counted in both halves of the December clause (on disk).

    The clause names a split of the seasons, and a split that does not
    partition them is a sentence a reader cannot reproduce.
    """
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    mx = d.get("mixing")
    if mx and mx.get("cohorts"):
        mx["cohorts"]["by_late_month"]["december"]["n"] += 1
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_mix_cohort_leaves_its_season():
    """A cohort's later look is moved before its earlier one (on disk)."""
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    mx = d.get("mixing")
    if mx and mx.get("cohorts"):
        mx["cohorts"]["seasons"][0]["days_apart"] = -30
        p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)



# ------------------------------------------- what kind of brightening it is


def _c_turbidity_bands_transposed():
    """``_spectrum`` reads red where it should read near-infrared.

    The module's entire output is differences between per-band medians, so a
    band read from the wrong array produces a complete, plausible table with
    the wrong shape in it. Nothing downstream would look odd: the numbers stay
    in range and the signs stay sensible.
    """
    import turbidity as tb
    orig = tb._spectrum

    def swapped(b, mask):
        rec = orig(b, mask)
        if rec["n"]:
            rec["nir"], rec["red"] = rec["red"], rec["nir"]
        return rec
    tb._spectrum = swapped
    return lambda: setattr(tb, "_spectrum", orig)


def _c_turbidity_ndvi_guard_shrinks_population():
    """The NDVI denominator guard decides who is in the population.

    ``optical.py``'s rule, and the reason for it is that the pixels the guard
    drops are concentrated on the darkest water -- the thing being measured.
    A guard that selects the sample is a guard that moves the answer.
    """
    import turbidity as tb
    orig = tb._spectrum

    def guarded(b, mask):
        return orig(b, mask & b["ndvi_ok"])
    tb._spectrum = guarded
    return lambda: setattr(tb, "_spectrum", orig)


def _c_turbidity_delta_reversed():
    """A delta is computed as early minus late.

    Every sign on the page flips, and the section's two eliminations are
    arguments about signs and orderings.
    """
    import turbidity as tb
    orig = tb.deltas

    def flipped(rec):
        out = orig(rec)
        for pop in out.values():
            for k, v in pop.items():
                if v is not None:
                    pop[k] = -v
        return out
    tb.deltas = flipped
    return lambda: setattr(tb, "deltas", orig)


def _c_turbidity_vegetation_vector_faked():
    """The conversion control's slope is replaced by the cohort's own (on disk).

    This is the control that matters most, because the whole growth
    elimination is a comparison between two slopes measured in the same
    scenes. Make them equal and the elimination evaporates -- the page should
    then say the two slopes are not distinguishable, and T17.16-T17.18 should
    fail rather than quietly reporting a multiple of 1.
    """
    import json
    p = HERE / "cache" / "turbidity.json"
    before = p.read_bytes()
    d = json.loads(before)
    for rec in d["per_season"]:
        rec["d"]["to_veg"] = dict(rec["d"]["cohort"])
    import turbidity as tb
    recs, ok = tb.load()
    for r in ok:
        for tag in ("early", "late"):
            r["pops"][tag]["to_veg"] = dict(r["pops"][tag]["cohort"])
    fresh = tb.summarise(recs, ok)
    p.write_text(json.dumps(fresh, indent=1))
    return lambda: p.write_bytes(before)


def _c_turbidity_shallowing_ordering_faked():
    """Green is made to rise more than near-infrared (on disk).

    The shallowing elimination is a statement about the ORDER of three
    numbers. This control reverses that order in the committed record, so a
    check asserting the elimination rather than the page's agreement with the
    data has something to catch it on.
    """
    import json
    p = HERE / "cache" / "turbidity.json"
    before = p.read_bytes()
    d = json.loads(before)
    for rec in d["per_season"]:
        c = rec["d"]["cohort"]
        if c["green"] is not None and c["nir"] is not None:
            c["green"], c["nir"] = abs(c["nir"]) + 0.01, abs(c["green"])
    import turbidity as tb
    recs, ok = tb.load()
    for r in ok:
        e, l = r["pops"]["early"]["cohort"], r["pops"]["late"]["cohort"]
        if e["green"] is not None:
            l["green"] = e["green"] + 0.2
            l["nir"] = e["nir"] + 0.001
    fresh = tb.summarise(recs, ok)
    p.write_text(json.dumps(fresh, indent=1))
    return lambda: p.write_bytes(before)


def _c_turbidity_cohort_drifts_from_mixing():
    """The turbidity cohort stops being the one ``mixing.py`` measured (on disk).

    Two modules naming the same pixels is what lets this section extend the
    one above it. If they drift, the page is comparing a slope measured on one
    population against a brightening measured on another.
    """
    import json
    p = HERE / "cache" / "turbidity_pairs.json"
    before = p.read_bytes()
    recs = json.loads(before)
    for r in recs:
        if r.get("ok"):
            for tag in ("early", "late"):
                r["pops"][tag]["cohort"]["km2"] += 5.0
    p.write_text(json.dumps(recs, indent=1))
    return lambda: p.write_bytes(before)


def _c_turbidity_vegetated_separates_from_dry():
    """The vegetation reference is made to differ from the dry control (on disk).

    The page states that the two are the same population because this
    floodplain's dry ground IS cropland. That sentence is a claim about the
    data and needs something to fail if the data stops supporting it.
    """
    import json
    p = HERE / "cache" / "turbidity.json"
    before = p.read_bytes()
    import turbidity as tb
    recs, ok = tb.load()
    for r in ok:
        for tag in ("early", "late"):
            v = r["pops"][tag]["vegetated"]
            if v["nir"] is not None:
                v["nir"] = v["nir"] + 0.15
    fresh = tb.summarise(recs, ok)
    p.write_text(json.dumps(fresh, indent=1))
    return lambda: p.write_bytes(before)


def _c_turbidity_record_dropped_from_data():
    """The section's record never reaches the page's data file (on disk)."""
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    d.pop("turbidity", None)
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_depth_strata_overlap():
    """Two strata claim the same class, so the cohort is double-counted.

    The strata exist to partition the cohort. If one reaches a class its
    neighbour already holds, every pixel in that class is in two medians and
    the per-season areas stop adding to the cohort -- which is the quiet
    version of this defect, because each stratum's median still looks sane.
    """
    import depth as dp
    orig = dp.STRATA
    dp.STRATA = (("near", 3, 5), ("mid", 5, 8), ("far", 9, 14),
                 ("deep", 15, dp.CAP))
    return lambda: setattr(dp, "STRATA", orig)


def _c_depth_strata_gap():
    """A class belongs to no stratum, so part of the cohort is never counted."""
    import depth as dp
    orig = dp.STRATA
    dp.STRATA = (("near", 3, 4), ("mid", 6, 8), ("far", 9, 14),
                 ("deep", 15, dp.CAP))
    return lambda: setattr(dp, "STRATA", orig)


def _c_depth_cap_changes_the_default():
    """The deeper cap leaks into the DEFAULT map every other module uses.

    This is the one way adding ``cap`` could have moved a published figure:
    the cohort, the mixing decomposition and the turbidity record are all
    selected on the capped map. A default that quietly erodes further is a
    silent change to three sections at once.
    """
    import mixing
    orig = mixing.DEPTHS
    mixing.DEPTHS = (1, 2, 3, 4, 5, 6, 7, 8)
    return lambda: setattr(mixing, "DEPTHS", orig)


def _c_depth_verdict_ordering_inverted():
    """``shallowing_order`` answers the question backwards.

    The verdict is what the prose is written from, so an inverted test puts
    the sentence the data did not support on the page while every number
    beside it stays right.
    """
    import depth as dp
    orig = dp.shallowing_order
    dp.shallowing_order = lambda g, r, n: (None if None in (g, r, n)
                                           else bool(n > r > g))
    return lambda: setattr(dp, "shallowing_order", orig)


def _c_depth_ratio_divides_by_zero():
    """The NIR-to-green ratio stops guarding its denominator.

    A ratio against a structural zero passes any check and says nothing --
    18 December's lesson, which this module inherited deliberately.
    """
    import depth as dp
    orig = dp.nir_over_green
    dp.nir_over_green = lambda g, n: (None if g is None or n is None
                                      else round(n / (g or 1e-18), 3))
    return lambda: setattr(dp, "nir_over_green", orig)


def _c_depth_stratum_floor_removed():
    """The small-sample floor stops excluding a stratum with too few pixels.

    Without it a median over a handful of pixels enters the pooled figures
    and the page's deepest band is carried by noise.
    """
    import depth as dp
    orig = dp.MIN_STRATUM_PX
    dp.MIN_STRATUM_PX = 0
    return lambda: setattr(dp, "MIN_STRATUM_PX", orig)


def _c_depth_cohort_drifts_from_turbidity():
    """The depth cohort stops being the one turbidity measured (on disk).

    The whole section is "the same cohort, stratified". If the two drift,
    the page is stratifying one population and quoting eliminations computed
    on another.
    """
    import json
    p = HERE / "cache" / "depth.json"
    before = p.read_bytes()
    d = json.loads(before)
    for row in d["per_season"]:
        row["cohort_km2"] += 3.0
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_depth_deep_band_faked_flat():
    """The deepest band is made to stop brightening (on disk).

    This is the band the argument rests on: it is the one where no reflecting
    bed can contribute. If it stopped rising, the section's conclusion would
    have to change, and something must say so.
    """
    import json
    p = HERE / "cache" / "depth.json"
    before = p.read_bytes()
    d = json.loads(before)
    d["cohort"]["deep"]["median_d_nir"] = -0.001
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_depth_control_made_smaller_than_the_gradient():
    """The boundary control stops being larger than what it bounds (on disk).

    The control's only job is to be bigger than the water side's residual
    gradient. If it is not, the section cannot say the little that is left
    need not be depth -- and that sentence is on the page.
    """
    import json
    p = HERE / "cache" / "depth.json"
    before = p.read_bytes()
    d = json.loads(before)
    d["gradient"]["dry"]["nir"] = d["gradient"]["cohort"]["nir"] / 2
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_depth_record_dropped_from_data():
    """The section's record never reaches the page's data file (on disk)."""
    import json
    p = HERE / "data" / "radar.json"
    before = p.read_bytes()
    d = json.loads(before)
    d.pop("depth", None)
    p.write_text(json.dumps(d, indent=1))
    return lambda: p.write_bytes(before)


def _c_depth_chart_one_ink():
    """The profile chart draws its control in the cohort's ink."""
    import chart as C
    orig = C.NEUTRAL
    C.NEUTRAL = C.OPTICAL_INK
    return lambda: setattr(C, "NEUTRAL", orig)


def _c_turbidity_chart_one_ink():
    """The spectral chart draws its vegetation ray in the cohort's ink."""
    import chart as C
    orig = C.CONVERT_INK
    C.CONVERT_INK = C.OPTICAL_INK
    return lambda: setattr(C, "CONVERT_INK", orig)

# ------------------------------------- the national water-quality record


def _c_mon_inside_station_measures_ss():
    """A station inside the window starts publishing suspended solids.

    The chapter's whole claim about this record is that the programme measures
    suspended solids and does not do it anywhere inside this window. This is the
    break that claim exists to exclude.
    """
    import monitoring as mon
    before = mon.STATIONS
    mon.STATIONS = tuple(
        dict(st, params=tuple(st["params"]) + (mon.SS,))
        if st["river"] == "Kushiyara" else st for st in before)

    def undo():
        mon.STATIONS = before
    return undo


def _c_mon_nobody_measures_ss():
    """No station anywhere measures suspended solids.

    This makes the finding vacuous rather than false: "none inside the window"
    is trivially true of a record that measures none at all, which is a much
    weaker statement than the page makes. T19.7 exists for this break alone.
    """
    import monitoring as mon
    before = mon.STATIONS
    mon.STATIONS = tuple(
        dict(st, params=tuple(x for x in st["params"] if x != mon.SS))
        for st in before)

    def undo():
        mon.STATIONS = before
    return undo


def _c_mon_station_leaves_the_window():
    """Fenchuganj is moved north, out of the window.

    If the two inside stations are not in fact inside, the paragraph's "Place"
    reason is about nothing.
    """
    import monitoring as mon
    before = mon.STATIONS
    mon.STATIONS = tuple(
        dict(st, lat=25.4) if st["river"] == "Kushiyara" else st
        for st in before)

    def undo():
        mon.STATIONS = before
    return undo


def _c_mon_record_gains_october():
    """The record starts sampling October.

    October is this chapter's commonest early look, so a record that sampled it
    could in principle be paired with the chapter's own and the "Season" reason
    would fall. The break must be caught.
    """
    import monitoring as mon
    before = dict(mon.MONTHS_SAMPLED)
    mon.MONTHS_SAMPLED = {2023: {"Surma": ("March", "June", "October"),
                                 "Kushiyara": ("March", "July")}}

    def undo():
        mon.MONTHS_SAMPLED = before
    return undo


def _c_mon_narrative_drifts_from_the_annex():
    """The transcribed narrative range stops matching the annex table.

    The 2023 report states a suspended-solids range in prose and tabulates the
    same readings station by station. They were transcribed separately, so a
    disagreement means one of the two transcriptions is wrong -- which is the
    only evidence available here that either is right.
    """
    import monitoring as mon
    before = dict(mon.SURMA_SS_MG_L)
    mon.SURMA_SS_MG_L = {**before, 2023: (40, 90)}

    def undo():
        mon.SURMA_SS_MG_L = before
    return undo


def _c_mon_window_widened():
    """The measurement window is widened past the Surma stations.

    Every "inside" and "outside" claim in the paragraph is relative to the
    window, so the window is a constant the prose depends on.
    """
    import grid
    import monitoring as mon
    before = grid.WINDOW_WGS84
    before_mon = mon.WINDOW_WGS84
    grid.WINDOW_WGS84 = (91.55, 24.25, 92.25, 25.20)
    mon.WINDOW_WGS84 = grid.WINDOW_WGS84

    def undo():
        grid.WINDOW_WGS84 = before
        mon.WINDOW_WGS84 = before_mon
    return undo


def _c_mon_chapter_season_count_drifts():
    """The transcribed season count drifts from the chapter's own record.

    The module carries chapter-side figures as constants so the page can quote
    them; they are only safe while something checks them against the data.
    """
    import monitoring as mon
    before = mon.CHAPTER_SEASONS, mon.CHAPTER_LATE_MARCH_SEASONS
    mon.CHAPTER_SEASONS = 11
    mon.CHAPTER_LATE_MARCH_SEASONS = 5

    def undo():
        mon.CHAPTER_SEASONS, mon.CHAPTER_LATE_MARCH_SEASONS = before
    return undo


CONTROLS = {
    "the window moved off chapter nine's": _c_grid_detached,
    "grid phase set to 0 (half a pixel off the Landsat grid)": _c_grid_phase_lost,
    "the resolution changed from 30 m": _c_resolution_changed,
    "to_db stops being a logarithm": _c_decibels_before_averaging,
    "the decibel rungs moved off the literature range": _c_rungs_moved,
    "the default rung set to the best-agreeing one":
        _c_default_rung_is_the_best_fitting_one,
    "the pass validity floor removed": _c_validity_floor_removed,
    "the check orbit folded into the series": _c_one_orbit_abandoned,
    "slices of one datatake split into separate passes":
        _c_slices_split_into_passes,
    "unmeasured cells drawn as dry": _c_unmeasured_becomes_dry,
    "the cell observation floor removed": _c_cell_obs_floor_removed,
    "area thresholded on occurrence instead of summed": _c_occurrence_thresholded,
    "the gross collapsed into the net": _c_gross_collapsed_to_net,
    "unpaired pixels counted as not having moved": _c_unpaired_counted_as_dry,
    "the palette separation floors removed": _c_palette_floor_removed,
    "the palette contrast floor removed": _c_palette_contrast_floor_removed,
    "every mark exempted from contrast": _c_palette_exempts_everything,
    "the shader's pale green drifts from the audited literal (on disk)":
        _c_shader_colour_drift,
    "the ramp regains the third stop that fails 3:1 (on disk)":
        _c_shader_ramp_regains_a_third_stop,
    "chart series lose their direct labels": _c_chart_labels_dropped,
    "the monsoon band loses its caption": _c_chart_band_unlabelled,
    "the scatter loses its 1:1 line": _c_scatter_loses_its_reference_line,
    "the committed payload truncated (on disk)": _c_committed_payload_truncated,
    "the no-network stub lifted": _c_network_allowed,
    "the held-out geometry is the same orbit under another name (on disk)":
        _c_check_orbit_is_the_main_orbit,
    "the check orbit's pooled counts are the main orbit's":
        _c_check_pooled_is_the_main_pooled,
    "the two geometries stop agreeing on the driest month (on disk)":
        _c_geometry_trough_disagrees,
    "one geometry's level doubled (on disk)": _c_geometry_levels_diverge,
    "the cross-orbit pair window widened past the orbit offset (on disk)":
        _c_geometry_pair_window_widened,
    "a cross-orbit pass reused by several pairs":
        _c_geometry_pairs_reuse_a_pass,
    "both geometries drawn in one ink": _c_geometry_chart_one_ink,
    "the scatter's ratio line overruns the top of the plot":
        _c_scatter_ratio_line_overruns,
    "the co-polarized and depolarized classes swapped": _c_copol_depol_swapped,
    "brightening counted with no test on the ratio": _c_ratio_condition_dropped,
    "the co-polarized class stops excluding dark ground":
        _c_copol_includes_dark_ground,
    "the enhancement default moved to the end of its ladder":
        _c_gain_ladder_default_moved,
    "the dry baseline moved off the driest month": _c_baseline_month_moved,
    "the pass gate admits single-polarization passes":
        _c_pol_gate_admits_single_pol,
    "the validation's dry-ground control share faked (on disk)":
        _c_pol_validation_control_share_faked,
    "turbidity's bands transposed": _c_turbidity_bands_transposed,
    "the NDVI guard decides the turbidity population":
        _c_turbidity_ndvi_guard_shrinks_population,
    "a turbidity delta computed backwards": _c_turbidity_delta_reversed,
    "the vegetation vector faked to equal the cohort's (on disk)":
        _c_turbidity_vegetation_vector_faked,
    "the shallowing ordering reversed in the record (on disk)":
        _c_turbidity_shallowing_ordering_faked,
    "the depth strata overlap": _c_depth_strata_overlap,
    "the depth strata leave a gap": _c_depth_strata_gap,
    "the deeper erosion cap leaks into the default":
        _c_depth_cap_changes_the_default,
    "the depth ordering verdict inverted": _c_depth_verdict_ordering_inverted,
    "the depth ratio divides by a structural zero":
        _c_depth_ratio_divides_by_zero,
    "the depth stratum pixel floor removed": _c_depth_stratum_floor_removed,
    "the depth cohort drifts from turbidity's (on disk)":
        _c_depth_cohort_drifts_from_turbidity,
    "the deepest band faked flat (on disk)": _c_depth_deep_band_faked_flat,
    "the boundary control made smaller than the gradient (on disk)":
        _c_depth_control_made_smaller_than_the_gradient,
    "the depth record dropped from the data file (on disk)":
        _c_depth_record_dropped_from_data,
    "the profile chart drawn in one ink": _c_depth_chart_one_ink,
    "the turbidity cohort drifts from mixing's (on disk)":
        _c_turbidity_cohort_drifts_from_mixing,
    "the vegetation reference separates from the dry control (on disk)":
        _c_turbidity_vegetated_separates_from_dry,
    "the turbidity record dropped from the data file (on disk)":
        _c_turbidity_record_dropped_from_data,
    "the spectral chart drawn in one ink": _c_turbidity_chart_one_ink,
    "the dual-pol subset stops reproducing the cycle (on disk)":
        _c_pol_subset_cost_hidden,
    "the negative control sweeps in unobserved pixels":
        _c_opt_naive_negative_control,
    "the two-test share counts an undefined NDVI as a failure":
        _c_opt_ndvi_denominator_merged,
    "the open-water ceiling stops being a histogram bin edge":
        _c_opt_ceiling_off_the_bin_edges,
    "a pair that failed to read is counted as a result":
        _c_opt_failed_pair_counted_as_a_result,
    "the disagreement is made to look like the agreed water":
        _c_opt_disagreement_matches_the_water,
    "one population's area drifts from compare.py's confusion matrix":
        _c_opt_cross_module_check_defeated,
    "the erosion starts counting diagonal neighbours":
        _c_mix_erosion_eight_connected,
    "the interior class starts one cell further out":
        _c_mix_interior_starts_at_two,
    "the deep interior's share is overwritten with the pooled one":
        _c_mix_interior_share_matches_the_pooled,
    "the composition decomposition stops adding up":
        _c_mix_decomposition_halves_stop_adding_up,
    "solar elevation is made monotone across the season":
        _c_mix_solar_elevation_made_monotone,
    "the depth populations drift from the confusion matrix":
        _c_mix_depth_populations_drift,
    "the depth classes stop exhausting their population":
        _c_mix_depth_classes_stop_exhausting,
    "the dry cohort shrinks to the size of the water cohort":
        _c_mix_cohort_control_shrinks_to_the_sample,
    "the December clause double-counts a season":
        _c_mix_december_clause_double_counts,
    "a cohort's later look is moved before its earlier one":
        _c_mix_cohort_leaves_its_season,
    "a station inside the window starts measuring suspended solids":
        _c_mon_inside_station_measures_ss,
    "no station anywhere measures suspended solids (the vacuous version)":
        _c_mon_nobody_measures_ss,
    "the Kushiyara stations are moved out of the window":
        _c_mon_station_leaves_the_window,
    "the monitoring record gains an October sample":
        _c_mon_record_gains_october,
    "the transcribed narrative range drifts from the annex table":
        _c_mon_narrative_drifts_from_the_annex,
    "the window is widened past the Surma stations":
        _c_mon_window_widened,
    "the transcribed season count drifts from the chapter's record":
        _c_mon_chapter_season_count_drifts,
}

# Every file any control rewrites on disk. The module docstring promises that
# each is verified by SHA-256 before the report is printed, and three of them
# were missing from this list: `turbidity.json` and `turbidity_pairs.json` have
# been rewritten by controls since 22 December, and `depth.json` since the
# profile section landed. A restore nobody verifies is the half of this harness
# that matters -- a control that fails to put a cache back reports the wrong
# answer confidently for every control after it.
TOUCHED = [HERE / "cache" / "mixing_pairs.json",
           HERE / "page" / "shader.js", HERE / "data" / "cells.u8",
           HERE / "data" / "radar.json", HERE / "data" / "scenes_check.json",
           HERE / "cache" / "optical_pairs.json",
           HERE / "cache" / "turbidity.json",
           HERE / "cache" / "turbidity_pairs.json",
           HERE / "cache" / "depth.json"]


def run():
    sha_before = {p: _sha(p) for p in TOUCHED}
    base_pass, base_fail = T.run_all()
    print(f"\nbaseline: {len(base_pass)} passed, {len(base_fail)} failed\n")
    if base_fail:
        print("baseline is not clean; controls are meaningless until it is")
        return 2
    rows = []
    for name, patch in CONTROLS.items():
        print(f"--- control: {name}")
        undo = patch()
        try:
            p, f = T.run_all()
        finally:
            undo()
        print(f"    caught by {len(f)} of {len(base_pass)} checks\n")
        rows.append((name, f, p))

    after_pass, after_fail = T.run_all()
    restored = not after_fail and len(after_pass) == len(base_pass)
    sha_ok = all(_sha(p) == sha_before[p] for p in TOUCHED)

    print("=" * 74)
    print("WHICH CHECKS EACH BREAK DOES *NOT* FAIL")
    print("=" * 74)
    worst = 0
    for name, f, p in rows:
        print(f"\n{name}")
        print(f"  caught by: {', '.join(x.split()[0] for x in f) or 'NOTHING'}")
        if not f:
            worst = 1
            print("  ^ NO CHECK CATCHES THIS BREAK")
    never = set(base_pass)
    for _n, f, _p in rows:
        never -= set(f)
    print("\n" + "=" * 74)
    print("Checks that pass under every one of these breaks, and so prove")
    print("nothing about them (they may still guard other regressions):")
    for c in sorted(never):
        print(f"  {c}")
    print(f"\nbaseline restored after every control: {restored}")
    print(f"every mutated file restored byte-for-byte (SHA-256): {sha_ok}")
    print("=" * 74)
    return worst if (restored and sha_ok) else 1

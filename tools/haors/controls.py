"""Negative controls for the haor pipeline's unit suite.

Each control breaks the pipeline in one specific way, re-runs every check, and
reports which checks the break does **not** fail -- because a check that passes
against a broken pipeline is not evidence that the pipeline works.

Each patch returns an undo, and the baseline is re-run at the end and compared,
so a control that fails to restore what it mutated is reported rather than
quietly poisoning everything after it.

    python3 tools/haors/test_haors.py --controls
"""
import urllib.request

import numpy as np

import analyse
import fetch
import grid
import reference
import changepoint
import test_haors as T
import timing
import trend


def _c_season_boundary_lost():
    """October stops belonging to the season it opens."""
    orig = fetch.SEASON_START
    fetch.SEASON_START = (1, 1)
    return lambda: setattr(fetch, "SEASON_START", orig)


def _c_stages_overlap():
    """Two stages claim the same days, so a scene is counted twice."""
    orig = fetch.STAGES
    fetch.STAGES = (("october", (0, 40)), ("november", (31, 60)),
                    ("december", (61, 91)), ("january", (92, 122)),
                    ("february", (123, 150)), ("march", (151, 181)))
    return lambda: setattr(fetch, "STAGES", orig)


def _c_stages_leave_a_gap():
    """A week of the season belongs to no stage at all."""
    orig = fetch.STAGES
    fetch.STAGES = (("october", (0, 30)), ("november", (38, 60)),
                    ("december", (61, 91)), ("january", (92, 122)),
                    ("february", (123, 150)), ("march", (151, 181)))
    return lambda: setattr(fetch, "STAGES", orig)


def _c_key_stages_detached():
    """The ledger's two stages stop being stages of the series."""
    orig = (fetch.FULL, fetch.EMPTY)
    fetch.FULL, fetch.EMPTY = (20, 50), (160, 175)
    def undo():
        fetch.FULL, fetch.EMPTY = orig
    return undo


def _c_cloud_limit_removed():
    """Every scene becomes usable, however cloudy."""
    orig = fetch.MAX_CLOUD
    fetch.MAX_CLOUD = 100.0
    return lambda: setattr(fetch, "MAX_CLOUD", orig)


def _c_season_bound_removed():
    """A monsoon scene stops being outside the drawdown season."""
    orig = fetch.SEASON_DAYS
    fetch.SEASON_DAYS = 366
    return lambda: setattr(fetch, "SEASON_DAYS", orig)


def _c_slc_boundary_moved():
    """Landsat 7 is treated as gap-free for two more years."""
    orig = fetch.is_slc_off
    fetch.is_slc_off = lambda c: (c["platform"] == "landsat-7"
                                  and c["date"] > "2005-05-31")
    return lambda: setattr(fetch, "is_slc_off", orig)


def _c_slc_preference_removed():
    """Gap-free scenes stop being read before SLC-off ones."""
    orig = fetch.ordered
    fetch.ordered = lambda cands: sorted(cands, key=lambda c: c["date"])
    return lambda: setattr(fetch, "ordered", orig)


def _c_qa_bits_ignored():
    """Cloud, shadow and fill are read as ground."""
    orig = fetch.read_scene

    def patched(item):
        mndwi, valid = orig(item)
        return mndwi, np.ones_like(valid)
    fetch.read_scene = patched
    return lambda: setattr(fetch, "read_scene", orig)


def _c_fill_bit_inverted():
    """A present pixel is read as absent and an absent one as present."""
    import rasterio
    orig = fetch.read_scene

    def patched(item):
        bnd = grid.window_utm()
        a = item["assets"]

        def band(name):
            with rasterio.open(fetch.sign(a[name]["href"])) as ds:
                from rasterio.windows import from_bounds
                w = from_bounds(*bnd, transform=ds.transform)
                return ds.read(1, window=w.round_offsets().round_lengths())
        green = band("green").astype(np.float32) * fetch.SR_SCALE + fetch.SR_OFFSET
        swir = band("swir16").astype(np.float32) * fetch.SR_SCALE + fetch.SR_OFFSET
        qa = band("qa_pixel").astype(np.uint16)
        bad = ((qa & 1) == 0)          # inverted: 0 now means absent
        den = green + swir
        valid = (~bad) & (np.abs(den) > 1e-6)
        mndwi = np.zeros(green.shape, dtype=np.float32)
        np.divide(green - swir, den, out=mndwi, where=valid)
        return mndwi, valid
    fetch.read_scene = patched
    return lambda: setattr(fetch, "read_scene", orig)


def _c_reflectance_scaled_twice():
    """The Collection 2 offset is applied a second time."""
    orig = fetch.SR_OFFSET
    fetch.SR_OFFSET = orig * 2
    return lambda: setattr(fetch, "SR_OFFSET", orig)


def _c_grid_phase_lost():
    """The measurement grid is half a pixel off the Landsat grid."""
    orig = grid.PHASE
    grid.PHASE = 0.0
    return lambda: setattr(grid, "PHASE", orig)


def _c_window_moved_off_the_subject():
    """The window slides away from the haors it is named for."""
    orig = grid.WINDOW_WGS84
    grid.WINDOW_WGS84 = (90.95, 24.25, 91.50, 24.85)
    return lambda: setattr(grid, "WINDOW_WGS84", orig)


def _c_guard_disabled():
    """A hazy scene that calls permanent land water is accepted."""
    orig = analyse.MAX_LAND_WET_PCT
    analyse.MAX_LAND_WET_PCT = 100.0
    return lambda: setattr(analyse, "MAX_LAND_WET_PCT", orig)


def _c_guard_message_imprecise():
    """The refusal prints a number a reader cannot tell from the limit."""
    orig = analyse.refusal

    def patched(rec):
        if rec.get("land_wet_pct") is None:
            return None
        if rec["land_wet_pct"] > analyse.MAX_LAND_WET_PCT:
            return (f"calls {rec['land_wet_pct']:.1f}% of reference land water "
                    f"(limit {analyse.MAX_LAND_WET_PCT:.0f}%)")
        return None
    analyse.refusal = patched
    return lambda: setattr(analyse, "refusal", orig)


def _c_reference_agreement_unanimous():
    """Reference land requires unanimity, which one hazy look can deny."""
    orig = reference.AGREE
    reference.AGREE = 1.0
    return lambda: setattr(reference, "AGREE", orig)


def _c_reference_obs_floor_removed():
    """A single look is enough to call a pixel permanent land."""
    orig = reference.MIN_OBS
    reference.MIN_OBS = 1
    return lambda: setattr(reference, "MIN_OBS", orig)


def _c_accumulators_too_narrow():
    """The accumulators become a type the biggest stage can overflow."""
    orig = analyse._blank

    def patched():
        acc = orig()
        return {k: v.astype(np.uint16) for k, v in acc.items()}
    analyse._blank = patched
    return lambda: setattr(analyse, "_blank", patched and orig)


def _c_stage_accumulators_merged():
    """Two of the six stages share one accumulator."""
    orig = analyse.WINDOWS
    analyse.WINDOWS = tuple(list(fetch.STAGES)[:5])
    return lambda: setattr(analyse, "WINDOWS", orig)


def _c_area_rounding_coarsened():
    """Areas are rounded so coarsely that the arithmetic stops being checkable."""
    orig = fetch.AREA_DP
    fetch.AREA_DP = -2
    return lambda: setattr(fetch, "AREA_DP", orig)


def _c_network_allowed():
    """Real href signing is restored, so the suite can reach the network.

    The stub this fights lives in ``test_haors.run_all`` and not in any single
    test, because a control that fires into a place the code under test
    immediately overwrites is not a control.
    """
    orig = T.run_all

    def patched():
        T.FAILS.clear(); T.PASSES.clear()
        for fn in T.TESTS:
            try:
                fn()
            except Exception as e:                              # noqa: BLE001
                T.check(f"{fn.__name__} raised", False,
                        f"{type(e).__name__}: {e}")
        return list(T.PASSES), list(T.FAILS)
    T.run_all = patched
    return lambda: setattr(T, "run_all", orig)


# ----------------------------------------------------- trend controls
#
# Aimed at tools/haors/trend.py. Each one breaks a specific claim the trend
# section makes; several are deliberately narrow, because a control as wide as
# the whole module tells you only that something broke.

def _c_trend_stage_windows_detached():
    """trend.py's own copy of the stage windows drifts from fetch.py's."""
    orig = trend.STAGES
    trend.STAGES = tuple((n, (lo, hi + 5)) for n, (lo, hi) in orig)
    return lambda: setattr(trend, "STAGES", orig)


def _c_trend_sen_uses_the_mean():
    """Sen's slope becomes the MEAN pairwise slope, losing its robustness.

    Narrow on purpose: on an exactly linear series every pairwise slope is
    equal, so the mean and the median agree and the hand-arithmetic check cannot
    see this. Only the comparison against an independent implementation can.
    """
    orig = trend.sen_slope
    import statistics

    def mean_slope(xs, ts):
        sl = [(xs[j] - xs[i]) / (ts[j] - ts[i])
              for i in range(len(xs)) for j in range(i + 1, len(xs))
              if ts[j] != ts[i]]
        if not sl:
            raise ValueError("no pair of distinct seasons to take a slope over")
        return statistics.fmean(sl)

    trend.sen_slope = mean_slope
    return lambda: setattr(trend, "sen_slope", orig)


def _c_trend_continuity_correction_dropped():
    """Mann-Kendall loses the continuity correction, making p slightly looser."""
    orig = trend.mann_kendall
    import collections
    import math

    def uncorrected(xs):
        n = len(xs)
        st = 0
        for i in range(n):
            for j in range(i + 1, n):
                d = xs[j] - xs[i]
                st += (d > 0) - (d < 0)
        tied = sum(t * (t - 1) * (2 * t + 5)
                   for t in collections.Counter(xs).values() if t > 1)
        var = (n * (n - 1) * (2 * n + 5) - tied) / 18.0
        if var <= 0:
            return st, 0.0, 1.0
        z = st / math.sqrt(var)
        return st, z, math.erfc(abs(z) / math.sqrt(2))

    trend.mann_kendall = uncorrected
    return lambda: setattr(trend, "mann_kendall", orig)


def _c_trend_common_seasons_union():
    """The common season set becomes the union, so nothing is actually held."""
    orig = trend.common_seasons
    trend.common_seasons = lambda series: sorted(trend.by_season(series))
    return lambda: setattr(trend, "common_seasons", orig)


def _c_trend_eligible_ignores_the_stage():
    """The month restriction stops restricting anything."""
    orig = trend.eligible

    def all_scenes(series, threshold, stage=None, seasons=None):
        return orig(series, threshold, None, seasons)

    trend.eligible = all_scenes
    return lambda: setattr(trend, "eligible", orig)


def _c_trend_eligible_falls_back_to_all_scenes():
    """A season with no scene in the month quietly contributes its others.

    This is the subtle one: the season set stops shrinking when the month is
    fixed, so the third sampling choice becomes invisible while every month
    still appears to be measured on its own scenes.
    """
    orig = trend.eligible

    def with_fallback(series, threshold, stage=None, seasons=None):
        out = dict(orig(series, threshold, stage, seasons))
        for season, rows in trend.by_season(series).items():
            if seasons is not None and season not in seasons:
                continue
            out.setdefault(season, rows)
        return out

    trend.eligible = with_fallback
    return lambda: setattr(trend, "eligible", orig)


def _c_trend_draw_pins_the_first_scene():
    """Every season contributes its first scene, so the draw stops drawing."""
    orig = trend._Rand.choice
    trend._Rand.choice = lambda self, seq: seq[0]
    return lambda: setattr(trend._Rand, "choice", orig)


def _c_trend_rand_is_not_reproducible():
    """The generator stops being a function of its seed."""
    orig = trend._Rand.below
    import random as _r
    trend._Rand.below = lambda self, n: _r.randrange(n)
    return lambda: setattr(trend._Rand, "below", orig)


def _c_trend_zero_band_papers_over_the_flip():
    """A wide 'near zero' band in the sign pattern hides the cut-off disagreement.

    The temptation this guards against is real: call anything under 100 ha/yr
    zero and all three cut-offs report the same pattern, and the section's
    honesty about which months flip disappears.
    """
    orig = trend.sign_pattern

    def banded(table):
        out = ""
        for row in table:
            r = row["result"]
            if r is None:
                out += "."
            elif abs(r["slope_ha_yr"]) < 100:
                out += "0"
            else:
                out += "+" if r["slope_ha_yr"] > 0 else "-"
        return out

    trend.sign_pattern = banded
    return lambda: setattr(trend, "sign_pattern", orig)


def _c_trend_load_improvises():
    """load() returns an empty record instead of raising when the cache is gone."""
    orig = trend.load
    trend.load = lambda path=trend.SERIES: (
        orig(path) if __import__("os").path.exists(path) else [])
    return lambda: setattr(trend, "load", orig)


def _c_trend_load_message_loses_its_instruction():
    """load() still raises, but stops telling you how to get the file back.

    Written because the control above it -- load() returning an empty record --
    is caught by T76 and cannot reach T77, which lives inside T76's except
    branch. Without this, T77 would be a check no control had ever exercised.
    """
    orig = trend.load

    def terse(path=trend.SERIES):
        import os
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        return orig(path)

    trend.load = terse
    return lambda: setattr(trend, "load", orig)


def _c_trend_draw_floor_removed():
    """A slope over a handful of seasons is reported as a forty-year statement."""
    orig = trend.draw

    def no_floor(series, threshold=trend.DEFAULT_THRESHOLD, stage=None,
                 seasons=None, draws=trend.DRAWS, seed=trend.SEED):
        elig = trend.eligible(series, threshold, stage, seasons)
        if 2 <= len(elig) < 8:
            ss = sorted(elig)
            key = trend.area_key(threshold)
            rnd = trend._Rand(seed)
            pick = [rnd.choice(elig[s]) for s in ss]
            xs = [r[key] for r in pick]
            return {"seasons": len(ss), "first_season": ss[0],
                    "last_season": ss[-1], "draws": 1,
                    "slope_ha_yr": round(
                        trend.sen_slope(xs, ss) * trend.HA_PER_KM2, 1),
                    "lo95_ha_yr": 0.0, "hi95_ha_yr": 0.0,
                    "straddles_zero": False, "pct_significant": 0.0,
                    "pct_positive": 0.0, "median_p": 1.0,
                    "rho_slope_vs_timing": 0.0}
        return orig(series, threshold, stage, seasons, draws, seed)

    trend.draw = no_floor
    return lambda: setattr(trend, "draw", orig)


# ---------------------------------------------- the change-point question

def _c_cp_rank_identity_loses_its_factor_of_two():
    """U(t) becomes sum(ranks[:t]) - t(n+1)/1, dropping the 2.

    The identity's commonest arithmetic slip. It still peaks in roughly the
    right place on a monotone series, which is why the cross-checks compare
    every split rather than only the argmax.
    """
    orig = changepoint.pettitt_u

    def half(xs):
        n = len(xs)
        if n < 2:
            raise ValueError("Pettitt's test needs at least two values")
        r = changepoint.ranks(xs)
        out, run = [], 0.0
        for t in range(1, n):
            run += r[t - 1]
            out.append(run - t * (n + 1))
        return out

    changepoint.pettitt_u = half
    return lambda: setattr(changepoint, "pettitt_u", orig)


def _c_cp_ties_get_ordinal_ranks():
    """Tied values get consecutive ranks instead of sharing a midrank.

    Aimed squarely at the tie handling, which is the half of a rank identity
    that a check on tie-free data cannot see.
    """
    orig = changepoint.ranks

    def ordinal(xs):
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        out = [0.0] * len(xs)
        for pos, i in enumerate(order):
            out[i] = pos + 1.0
        return out

    changepoint.ranks = ordinal
    return lambda: setattr(changepoint, "ranks", orig)


def _c_cp_p_is_not_clamped():
    """The approximation is allowed to report a probability above 1."""
    orig = changepoint.P_MAX
    changepoint.P_MAX = 99.0
    return lambda: setattr(changepoint, "P_MAX", orig)


def _c_cp_coarse_stage_boundary_moved():
    """A coarse window opens a day early, so it is no longer a union.

    One day, which reclassifies scenes and quietly turns the coarse/fine
    comparison into a comparison of two different questions.
    """
    orig = changepoint.COARSE_STAGES
    changepoint.COARSE_STAGES = (("early", (0, 60)), ("mid", (60, 122)),
                                 ("late", (123, 181)))
    return lambda: setattr(changepoint, "COARSE_STAGES", orig)


def _c_cp_coarse_stages_stop_covering_the_season():
    """Three 30-day windows instead of three 60-day ones.

    Still three stages, still ordered, still inside the season -- and half the
    season now belongs to no stage, so the "coarser" set is narrower rather
    than coarser.
    """
    orig = changepoint.COARSE_STAGES
    changepoint.COARSE_STAGES = (("early", (0, 30)), ("mid", (61, 91)),
                                 ("late", (123, 150)))
    return lambda: setattr(changepoint, "COARSE_STAGES", orig)


def _c_cp_common_seasons_becomes_the_union():
    """A season counts as commonly observed if ANY stage saw it."""
    orig = changepoint.common_seasons

    def union(series, stages=changepoint.COARSE_STAGES):
        bys = trend.by_season(series)
        out = set()
        for _n, w in stages:
            out |= {s for s, rows in bys.items()
                    if any(w[0] <= r["doy"] <= w[1] for r in rows)}
        return sorted(out)

    changepoint.common_seasons = union
    return lambda: setattr(changepoint, "common_seasons", orig)


def _c_cp_timing_control_reads_the_water_again():
    """The timing control stops being a control: it tests the water area.

    This is the one control the whole timing argument rests on. If the control
    series were accidentally wired to the same quantity as the measurement, it
    would agree with it perfectly and be reported as a clean result.
    """
    orig = changepoint.summary
    key = trend.area_key(trend.DEFAULT_THRESHOLD)

    def wired_wrong(series=None):
        real = changepoint.stress

        def same(*a, **k):
            if k.get("field") == "doy":
                k["field"] = key
            return real(*a, **k)

        changepoint.stress = same
        try:
            return orig(series)
        finally:
            changepoint.stress = real

    changepoint.summary = wired_wrong
    return lambda: setattr(changepoint, "summary", orig)


def _c_cp_platform_control_drops_nothing():
    """Every platform variant keeps the whole record, so none is a real drop."""
    orig = changepoint.platform_control

    def hollow(series, stage, threshold=trend.DEFAULT_THRESHOLD,
               draws=changepoint.STAGE_DRAWS):
        rows = orig(series, stage, threshold, draws)
        base = next(r for r in rows if r["variant"] == "all platforms")
        return [dict(r, scenes_dropped=0, seasons_lost=0, no_op=True,
                     result=base["result"]) for r in rows]

    changepoint.platform_control = hollow
    return lambda: setattr(changepoint, "platform_control", orig)


def _c_cp_no_op_flag_never_fires():
    """A drop that removes nothing stops saying so."""
    orig = changepoint.platform_control

    def unflagged(*a, **k):
        return [dict(r, no_op=False) for r in orig(*a, **k)]

    changepoint.platform_control = unflagged
    return lambda: setattr(changepoint, "platform_control", orig)


def _c_cp_step_direction_inverted():
    """The step is reported as before-minus-after.

    Every direction claim on the page -- 91% down, October 100% down, the
    early season falling -- reverses, and none of the locations or p-values
    move at all, which is what makes this a one-sided control.
    """
    orig = changepoint.step
    changepoint.step = lambda xs, split: -orig(xs, split)
    return lambda: setattr(changepoint, "step", orig)


def _c_cp_segmented_splits_at_the_middle():
    """The second test is run on halves chosen by position, not by the first
    break -- which is a defensible thing to do and is NOT what the page says."""
    orig = changepoint.pettitt
    calls = {"n": 0}

    def middling(xs):
        calls["n"] += 1
        if calls["n"] == 1:
            return orig(xs)[0], len(xs) // 2, orig(xs)[2]
        return orig(xs)

    def patched(series=None, threshold=trend.DEFAULT_THRESHOLD, min_seasons=8):
        calls["n"] = 0
        changepoint.pettitt = middling
        try:
            return _SEGMENTED(series, threshold, min_seasons)
        finally:
            changepoint.pettitt = orig

    _SEGMENTED = changepoint.segmented
    changepoint.segmented = patched
    return lambda: setattr(changepoint, "segmented", _SEGMENTED)


def _c_cp_significance_relaxed_tenfold():
    """Alpha goes from 0.05 to 0.5, so almost everything is 'significant'.

    The point is the timing control: if a near-worthless alpha left the claim
    'no month shows a significant timing break' standing, that claim would be
    about the threshold and not about the timing.
    """
    orig = changepoint.ALPHA
    changepoint.ALPHA = 0.5
    return lambda: setattr(changepoint, "ALPHA", orig)


def _c_cp_stress_ignores_the_stage():
    """The month restriction stops restricting, so every stage sees every
    scene and the month can no longer move anything."""
    orig = trend.eligible

    def unrestricted(series, threshold, stage=None, seasons=None):
        return orig(series, threshold, None, seasons)

    trend.eligible = unrestricted
    return lambda: setattr(trend, "eligible", orig)


def _c_cp_sign_stability_always_reports_stable():
    """The coarse sign comparison stops being able to find an unstable stage."""
    orig = changepoint.summary

    def always(series=None):
        out = orig(series)
        out["coarse_stages_sign_stable"] = [r["stage"]
                                            for r in out["by_stage_coarse"]]
        out["coarse_stages_sign_unstable"] = []
        out["unstable_coarse_max_abs_ha_yr"] = 0.0
        return out

    changepoint.summary = always
    return lambda: setattr(changepoint, "summary", orig)


# ------------------------------------------------- the coarse stages' clock


def _c_timing_rate_pooled_instead_of_within_season():
    """The exchange rate is taken across seasons instead of inside them.

    This is the confound the module exists to separate, reintroduced in the
    instrument that measures it: a pooled rate mixes the within-season drawdown
    with between-season variation, and on the early stage the two differ by 43%.
    """
    orig = timing.rate_per_day

    def pooled(series, stage, threshold=trend.DEFAULT_THRESHOLD, seasons=None,
               min_days=timing.MIN_DISTINCT_DAYS):
        out = orig(series, stage, threshold, seasons, min_days)
        if out is None:
            return None
        out = dict(out)
        out["ha_per_day"] = out["pooled_ha_per_day"]
        return out

    timing.rate_per_day = pooled
    return lambda: setattr(timing, "rate_per_day", orig)


def _c_timing_rate_sign_flipped():
    """The clock is paid in the wrong direction, so the correction adds.

    A sign error here is the most dangerous single mistake the module can make:
    it would turn a manufactured rise into a manufactured fall and report the
    late stage as surviving a correction that had doubled it.
    """
    orig = timing.rate_per_day

    def flipped(*a, **k):
        out = orig(*a, **k)
        if out is None:
            return None
        out = dict(out)
        out["ha_per_day"] = -out["ha_per_day"]
        return out

    timing.rate_per_day = flipped
    return lambda: setattr(timing, "rate_per_day", orig)


def _c_timing_adjustment_removed():
    """The budget is computed and then not subtracted.

    The observed figures stay correct, so every literal about them still
    passes. Only a check that compares adjusted against observed can see this.
    """
    orig = timing.budget

    def unadjusted(*a, **k):
        out = orig(*a, **k)
        if out is None:
            return None
        out = dict(out)
        out["median_adjusted_ha_yr"] = out["median_observed_ha_yr"]
        out["pct_adjusted_down"] = out["pct_observed_down"]
        out["sign_survives"] = True
        return out

    timing.budget = unadjusted
    return lambda: setattr(timing, "budget", orig)


def _c_timing_drift_from_the_seasonal_mean():
    """Drift is read from each season's mean day rather than from the draw.

    What biases a draw is the timing of the scenes that draw chose, not the
    season's average. Measured on the early stage, the mean-of-season drift is
    0.0000 day/yr against the drawn +0.0976 -- so this control replaces a real
    correction with none at all on the stage where the correction is smallest,
    and is the subtler of the two drift controls.
    """
    orig = timing.budget

    def from_means(series, stage, threshold=trend.DEFAULT_THRESHOLD,
                   seasons=None, draws=timing.DRAWS, seed=timing.SEED,
                   rate=None):
        out = orig(series, stage, threshold, seasons, draws, seed, rate)
        if out is None:
            return None
        import statistics as _st
        elig = trend.eligible(series, threshold, stage, seasons)
        ss = sorted(elig)
        means = [_st.mean(r["doy"] for r in elig[s]) for s in ss]
        out = dict(out)
        out["median_drift_day_per_yr"] = round(
            trend.sen_slope(means, ss), timing.DRIFT_DP)
        out["manufactured_ha_yr"] = round(
            out["rate_ha_per_day"] * out["median_drift_day_per_yr"],
            timing.SLOPE_DP)
        return out

    timing.budget = from_means
    return lambda: setattr(timing, "budget", orig)


def _c_timing_min_distinct_days_dropped_to_one():
    """One scene a season is allowed to set an exchange rate.

    With the floor at one, a season holding a single scene contributes a slope
    taken over no interval at all -- ``sen_slope`` raises on it -- so this
    control asks whether anything notices that the refusal has been disabled.
    """
    orig = timing.MIN_DISTINCT_DAYS
    timing.MIN_DISTINCT_DAYS = 1
    return lambda: setattr(timing, "MIN_DISTINCT_DAYS", orig)


def _c_timing_mostly_clock_threshold_raised_past_the_result():
    """The bar for "the clock accounts for most of it" is put above 147%.

    The late stage's share is 1.468, so a threshold of 2.0 reports it as
    surviving the clock. The verdict lists are built from this constant, and a
    threshold that decides how loudly a result speaks belongs to a control.
    """
    orig = timing.MOSTLY_CLOCK
    timing.MOSTLY_CLOCK = 2.0
    return lambda: setattr(timing, "MOSTLY_CLOCK", orig)


def _c_timing_share_against_zero_returns_a_number():
    """A ratio against a zero observed slope is reported instead of refused.

    The guard returns None where the denominator is zero. Removed, a stage with
    nothing happening in it reports a large share and a confident verdict that
    the clock explains everything -- when the truth is that there is nothing to
    explain.
    """
    orig = timing.budget

    def no_guard(*a, **k):
        out = orig(*a, **k)
        if out is None:
            return None
        out = dict(out)
        if out["clock_share_of_observed"] is None:
            out["clock_share_of_observed"] = 999.0
            out["mostly_clock"] = True
        return out

    timing.budget = no_guard
    return lambda: setattr(timing, "budget", orig)


def _c_timing_coarse_windows_moved():
    """The budget is computed over windows that are not the chapter's.

    A correction measured over different days from the slopes it corrects is a
    correction for a different question. The boundaries move by a week, which
    keeps three stages and reclassifies scenes between them.
    """
    orig = changepoint.COARSE_STAGES
    changepoint.COARSE_STAGES = (("early", (0, 53)), ("mid", (54, 115)),
                                 ("late", (116, 181)))
    return lambda: setattr(changepoint, "COARSE_STAGES", orig)


def _c_timing_synthetic_record_gains_a_real_trend():
    """The positive control's record stops being clock-only.

    ``synthetic_clock`` must contain no trend but the clock, or the checks that
    assert "observed equals manufactured, and nothing is left" are asserting it
    of a record that has a basin trend in it too. A drift of one hectare a
    season is enough.
    """
    orig = timing.synthetic_clock

    def with_trend(seasons, stage, rate_ha_day, drift_day_yr, base_km2=500.0,
                   day0=None, per_season=1, spacing=8):
        rows = orig(seasons, stage, rate_ha_day, drift_day_yr, base_km2, day0,
                    per_season, spacing)
        first = min(r["season"] for r in rows)
        for r in rows:
            for th in trend.MNDWI_THRESHOLDS:
                r[trend.area_key(th)] += 0.01 * (r["season"] - first)
        return rows

    timing.synthetic_clock = with_trend
    return lambda: setattr(timing, "synthetic_clock", orig)


def _c_timing_shard_drops_a_control():
    """A shard that silently omits one control from the set.

    The shard mechanism exists so CI can split a 47-control run across jobs. A
    partition that loses a control would mean that control never runs anywhere,
    which is the vacuous-check trap with a workflow on top, so the union of the
    shards is asserted rather than assumed.
    """
    orig = shard_of

    def lossy(names, index, count):
        got = orig(names, index, count)
        return got[:-1] if len(got) > 1 else got

    globals()["shard_of"] = lossy
    return lambda: globals().__setitem__("shard_of", orig)


# ---- the section that answers the chapter's own question (29 December) -----


def _c_changed_verdict_boundary_at_a_half():
    """The undetermined boundary moves to a half, so nothing is ever
    "collapsed".

    At 0.50 every stage whose draws are not unanimous is called undetermined,
    which would have the page say the late stage never had a direction rather
    than that the clock took it away. Two different claims about the data.
    """
    import changed
    orig = changed.UNDETERMINED_DOWN_SHARE
    changed.UNDETERMINED_DOWN_SHARE = 0.50
    return lambda: setattr(changed, "UNDETERMINED_DOWN_SHARE", orig)


def _c_changed_verdict_ignores_the_adjustment():
    """The verdict is computed from the observed slope instead of the adjusted
    one.

    The sharpest control here, because it is the way this section could be
    wrong while every number on the page stayed correct: the budget is
    computed, printed in the table, and then not used for the verdict. The
    late stage would be reported as keeping its direction.
    """
    import changed
    orig = changed.verdict

    def observed_only(tm, stage, season_set):
        out = orig(tm, stage, season_set)
        s = changed._stage(tm, stage, season_set)
        down = s["pct_observed_down"] / 100.0
        undet = min(down, 1.0 - down) > changed.UNDETERMINED_DOWN_SHARE
        out["kind"] = "undetermined" if undet else "survives"
        return out

    changed.verdict = observed_only
    return lambda: setattr(changed, "verdict", orig)


def _c_changed_counts_typed_rather_than_counted():
    """A count in the prose stops being len() of the list it describes."""
    import changed
    orig = changed.summary

    def miscounted():
        out = orig()
        out["n_flipped"] = 2
        out["n_sig_water_breaks"] = 2
        return out

    changed.summary = miscounted
    return lambda: setattr(changed, "summary", orig)


def _c_changed_minus_becomes_a_hyphen():
    """Signed numbers go back to the ASCII hyphen the page never uses."""
    import changed
    orig_s, orig_p = changed.signed, changed.plain
    changed.signed = lambda v, dp=1, unit="": (
        f"{v:+,.{dp}f}" + (changed.NBSP + unit if unit else ""))
    changed.plain = lambda v, dp=1, unit="": (
        f"{v:,.{dp}f}" + (changed.NBSP + unit if unit else ""))

    def undo():
        changed.signed, changed.plain = orig_s, orig_p
    return undo


def _c_changed_small_counts_stay_numerals():
    """`word()` stops spelling small counts, so the prose reads "1 reaches"."""
    import changed
    orig = changed.word
    changed.word = lambda n: str(n)
    return lambda: setattr(changed, "word", orig)


def _c_changed_month_list_loses_its_conjunction():
    """A list of months renders as a bare join with no "and"."""
    import changed
    orig = changed._months
    changed._months = lambda keys: ", ".join(k.capitalize() for k in keys)
    return lambda: setattr(changed, "_months", orig)


def _c_changed_loader_falls_back_to_an_empty_record():
    """A missing record returns {} instead of raising.

    25 December's defect in a new place: a loader that answers rather than
    refusing makes every claim downstream conditional on a file nobody
    asserted exists.
    """
    import changed
    orig = changed.load

    def quiet(name):
        try:
            return orig(name)
        except FileNotFoundError:
            return {}

    changed.load = quiet
    return lambda: setattr(changed, "load", orig)


def _c_timing_interval_collapses_to_the_median():
    """The draws' interval is reported as the median twice over.

    The figure would then draw three bare dots against a zero rule with their
    uncertainty removed, and the page's own point -- that one stage's interval
    is clear of zero and another's is centred on it -- would be unsupported by
    the picture that is supposed to show it.
    """
    orig = trend.percentile
    trend.percentile = lambda values, f: sorted(values)[len(values) // 2]
    return lambda: setattr(trend, "percentile", orig)


def _c_timing_interval_ends_swapped():
    """The 2.5 and 97.5 percentiles are returned the wrong way round."""
    orig = trend.percentile
    trend.percentile = lambda values, f: orig(values, 1.0 - f)
    return lambda: setattr(trend, "percentile", orig)


def _c_stage_chart_label_ignores_the_window():
    """A stage is labelled by position rather than by the months it covers.

    The coarse windows are exact unions of the fine ones; a label that does
    not read the window would survive a window that is not, and the figure
    would then describe a different question in the right words.
    """
    import stage_chart
    orig = stage_chart.label_for
    names = {0: "Oct\u2013Nov", 1: "Dec\u2013Jan", 2: "Feb\u2013Mar"}
    seen = {"n": -1}

    def by_position(window):
        seen["n"] += 1
        return names.get(seen["n"] % 3, "Oct")

    stage_chart.label_for = by_position
    return lambda: setattr(stage_chart, "label_for", orig)


def _c_stage_chart_drops_the_observed_series():
    """The figure draws only the adjusted slope, losing the comparison.

    The chart would still look like a chart: three dots, a zero rule, an axis
    and a legend. Only a count of the marks can see this.
    """
    import stage_chart
    orig = stage_chart.rows_from

    def adjusted_only(record, season_set="common_seasons"):
        return [(lab, adj, adj, st, n)
                for lab, _obs, adj, st, n in orig(record, season_set)]

    stage_chart.rows_from = adjusted_only
    return lambda: setattr(stage_chart, "rows_from", orig)


def _c_stage_chart_control_ink_fails_its_ground():
    """The neutral ink goes back to the one that fails against the panel.

    #8e8b81 clears 3:1 against the PAGE and not against the PANEL the marks
    are drawn on. This is the exact defect the suite found on 29 December in a
    figure that had never been published.
    """
    import stage_chart
    import trend_chart
    orig_s, orig_t = stage_chart.CONTROL, trend_chart.CONTROL
    stage_chart.CONTROL = trend_chart.CONTROL = "#8e8b81"

    def undo():
        stage_chart.CONTROL, trend_chart.CONTROL = orig_s, orig_t
    return undo


def _c_stage_chart_inks_drift_apart():
    """One figure's ink is changed and the other's is not.

    Nothing visual would say so: each figure would be internally consistent
    and the page's colour grammar -- coloured is the claim, neutral is the
    comparison -- would mean two different things in two figures.
    """
    import stage_chart
    orig = stage_chart.MEASURED
    stage_chart.MEASURED = "#2f6f9e"
    return lambda: setattr(stage_chart, "MEASURED", orig)


CONTROLS = {
    "the verdict boundary moved to a half (nothing ever collapses)":
        _c_changed_verdict_boundary_at_a_half,
    "the verdict ignores the adjustment it just computed":
        _c_changed_verdict_ignores_the_adjustment,
    "a count in the prose stops counting its own list":
        _c_changed_counts_typed_rather_than_counted,
    "signed numbers go back to the ASCII hyphen":
        _c_changed_minus_becomes_a_hyphen,
    "small counts stay numerals in the prose":
        _c_changed_small_counts_stay_numerals,
    "a month list loses its conjunction":
        _c_changed_month_list_loses_its_conjunction,
    "the record loader falls back to an empty record":
        _c_changed_loader_falls_back_to_an_empty_record,
    "the draws' interval collapses to the median":
        _c_timing_interval_collapses_to_the_median,
    "the interval's two ends are swapped": _c_timing_interval_ends_swapped,
    "a stage is labelled by position, not by its window":
        _c_stage_chart_label_ignores_the_window,
    "the stage figure drops the observed series":
        _c_stage_chart_drops_the_observed_series,
    "the neutral ink goes back to one that fails against the panel":
        _c_stage_chart_control_ink_fails_its_ground,
    "the two figures' inks drift apart": _c_stage_chart_inks_drift_apart,
    "the season boundary moved to 1 January": _c_season_boundary_lost,
    "two stages overlap (a scene counted twice)": _c_stages_overlap,
    "the stages leave a week of the season unclaimed": _c_stages_leave_a_gap,
    "the ledger's two months detached from the stage list": _c_key_stages_detached,
    "the cloud limit removed (every scene usable)": _c_cloud_limit_removed,
    "the season bound removed (a monsoon scene becomes usable)":
        _c_season_bound_removed,
    "the SLC-off boundary moved two years late": _c_slc_boundary_moved,
    "the gap-free-first preference removed": _c_slc_preference_removed,
    "QA bits ignored (cloud and fill read as ground)": _c_qa_bits_ignored,
    "the fill bit inverted (present and absent swapped)": _c_fill_bit_inverted,
    "the reflectance offset applied twice": _c_reflectance_scaled_twice,
    "grid phase set to 0 (half a pixel off the Landsat grid)": _c_grid_phase_lost,
    "the window moved off the haors it is named for":
        _c_window_moved_off_the_subject,
    "the land guard disabled (a hazy scene accepted)": _c_guard_disabled,
    "the refusal message rounded to one decimal": _c_guard_message_imprecise,
    "reference agreement raised to unanimity": _c_reference_agreement_unanimous,
    "the reference observation floor lowered to one look":
        _c_reference_obs_floor_removed,
    "the accumulators widened past what uint8 would allow":
        _c_accumulators_too_narrow,
    "one stage dropped from the accumulation": _c_stage_accumulators_merged,
    "area rounding coarsened to hundreds of km2": _c_area_rounding_coarsened,
    "href signing restored (the suite can reach the network)": _c_network_allowed,
    "trend.py's stage windows drift from fetch.py's":
        _c_trend_stage_windows_detached,
    "Sen's slope becomes the mean pairwise slope": _c_trend_sen_uses_the_mean,
    "Mann-Kendall loses its continuity correction":
        _c_trend_continuity_correction_dropped,
    "the common season set becomes the union": _c_trend_common_seasons_union,
    "the month restriction stops restricting": _c_trend_eligible_ignores_the_stage,
    "a season unobserved in a month contributes its other scenes":
        _c_trend_eligible_falls_back_to_all_scenes,
    "every season contributes its first scene (the draw stops drawing)":
        _c_trend_draw_pins_the_first_scene,
    "the draw's generator stops being a function of its seed":
        _c_trend_rand_is_not_reproducible,
    "a wide near-zero band hides the cut-off disagreement":
        _c_trend_zero_band_papers_over_the_flip,
    "trend.load() returns an empty record instead of raising":
        _c_trend_load_improvises,
    "trend.load()'s error stops naming a way to restore the file":
        _c_trend_load_message_loses_its_instruction,
    "the draw's eight-season floor removed": _c_trend_draw_floor_removed,
    "Pettitt's rank identity loses its factor of two":
        _c_cp_rank_identity_loses_its_factor_of_two,
    "tied values get ordinal ranks instead of midranks":
        _c_cp_ties_get_ordinal_ranks,
    "Pettitt's p is allowed above 1": _c_cp_p_is_not_clamped,
    "a coarse stage boundary moved by one day":
        _c_cp_coarse_stage_boundary_moved,
    "the coarse stages stop covering the season":
        _c_cp_coarse_stages_stop_covering_the_season,
    "the coarse common season set becomes the union":
        _c_cp_common_seasons_becomes_the_union,
    "the timing control is wired to the water area":
        _c_cp_timing_control_reads_the_water_again,
    "the platform control drops no platform": _c_cp_platform_control_drops_nothing,
    "a drop that removes nothing stops saying so": _c_cp_no_op_flag_never_fires,
    "the step direction is inverted": _c_cp_step_direction_inverted,
    "the second break is sought at the middle, not at the first break":
        _c_cp_segmented_splits_at_the_middle,
    "the significance level relaxed from 0.05 to 0.5":
        _c_cp_significance_relaxed_tenfold,
    "the stage restriction stops restricting (change point)":
        _c_cp_stress_ignores_the_stage,
    "the coarse sign comparison always reports stable":
        _c_cp_sign_stability_always_reports_stable,
    "the clock's exchange rate pooled instead of within-season":
        _c_timing_rate_pooled_instead_of_within_season,
    "the clock's exchange rate sign flipped":
        _c_timing_rate_sign_flipped,
    "the clock is budgeted and then not subtracted":
        _c_timing_adjustment_removed,
    "the drift read from the seasonal mean, not the draw":
        _c_timing_drift_from_the_seasonal_mean,
    "one scene a season may set an exchange rate":
        _c_timing_min_distinct_days_dropped_to_one,
    "the mostly-clock bar raised above the result":
        _c_timing_mostly_clock_threshold_raised_past_the_result,
    "a share against a zero slope is reported, not refused":
        _c_timing_share_against_zero_returns_a_number,
    "the coarse windows the clock is budgeted over are moved":
        _c_timing_coarse_windows_moved,
    "the positive control's record gains a real trend":
        _c_timing_synthetic_record_gains_a_real_trend,
    "a shard silently drops a control":
        _c_timing_shard_drops_a_control,
}


def shard_of(names, index, count):
    """The ``index``-th of ``count`` deterministic slices of ``names``.

    Round-robin over the names in their declared order, so adding a control
    moves at most one control between shards and every shard keeps a mixture of
    old and new sections rather than one shard owning the slowest.

    The partition is derived from the control registry itself. A workflow that
    named its shards by control name instead would be a count in prose: it would
    go stale the first time a control was added, and the controls it stopped
    naming would silently never run.
    """
    if not 1 <= index <= count:
        raise ValueError(f"shard {index} of {count} is not a shard")
    return [n for i, n in enumerate(names) if i % count == index - 1]


def main(only=None, shard=None):
    """``only`` is a comma-separated list of substrings; a control is run if any
    of them appears in its name. ``shard`` is ``i/n`` for CI.

    A run of the whole set costs about eleven minutes, and a new section's
    controls rarely share a word, so the filter takes a list. Selecting NOTHING
    exits 2 rather than 0: a run that proves nothing while reporting success is
    the vacuous-check trap wearing a shell script.

    ``--shard=1/2`` exists because 27 December raised this job's timeout from 45
    minutes to 60 and said the next addition must split the controls across jobs
    rather than buy more minutes. This is that split. **A sharded run's
    "proves nothing about them" list is about that shard's controls only**,
    which is weaker than the whole set's and is printed as such, so two shards'
    reports are not read as one.
    """
    import sys as _sys
    if only is None:
        for arg in _sys.argv[1:]:
            if arg.startswith("--only="):
                only = arg.split("=", 1)[1]
    if shard is None:
        for arg in _sys.argv[1:]:
            if arg.startswith("--shard="):
                shard = arg.split("=", 1)[1]
    base_pass, base_fail = T.run_all()
    print(f"\nbaseline: {len(base_pass)} passed, {len(base_fail)} failed\n")
    if base_fail:
        print("baseline is not clean; controls are meaningless until it is")
        return 2
    wanted = CONTROLS
    if only:
        terms = [t.strip() for t in only.split(",") if t.strip()]
        wanted = {n: p for n, p in CONTROLS.items()
                  if any(t in n for t in terms)}
        if not wanted:
            print(f"--only={only!r} selected none of the {len(CONTROLS)} "
                  f"controls; refusing to report success on an empty run")
            return 2
        print(f"--only={only!r} selected {len(wanted)} of {len(CONTROLS)} "
              f"controls\n")
    sharded = False
    if shard:
        try:
            i_s, n_s = (int(x) for x in shard.split("/", 1))
            names = shard_of(list(wanted), i_s, n_s)
        except (ValueError, TypeError) as e:
            print(f"--shard={shard!r} is not i/n: {e}")
            return 2
        wanted = {n: p for n, p in wanted.items() if n in names}
        if not wanted:
            print(f"--shard={shard} selected none of the {len(CONTROLS)} "
                  f"controls; refusing to report success on an empty run")
            return 2
        sharded = True
        print(f"--shard={shard} selected {len(wanted)} of {len(CONTROLS)} "
              f"controls\n")
    rows = []
    for name, patch in wanted.items():
        print(f"--- control: {name}")
        undo = patch()
        try:
            p, f = T.run_all()
        finally:
            undo()
        print(f"    caught by {len(f)} of {len(base_pass)} checks; "
              f"{len(p)} still pass\n")
        rows.append((name, f, p))

    after_pass, after_fail = T.run_all()
    restored = not after_fail and len(after_pass) == len(base_pass)

    print("=" * 74)
    print("WHICH CHECKS EACH BREAK DOES *NOT* FAIL")
    print("=" * 74)
    worst = 0
    for name, f, p in rows:
        print(f"\n{name}")
        print(f"  caught by: {', '.join(x.split()[0] for x in f) or 'NOTHING'}")
        print(f"  blind to : {', '.join(x.split()[0] for x in p)}")
        if not f:
            worst = 1
            print("  ^ NO CHECK CATCHES THIS BREAK")
    never = set(base_pass)
    for _n, f, _p in rows:
        never -= set(f)
    print("\n" + "=" * 74)
    if sharded or only:
        print("THIS IS A SUBSET OF THE CONTROLS. The list below is about the")
        print(f"{len(rows)} controls this run selected and says nothing about")
        print("the others, so it must not be read as the whole set's.")
    print("Checks that pass under every one of these breaks, and so prove")
    print("nothing about them (they may still guard other regressions):")
    for c in sorted(never):
        print(f"  {c}")
    print(f"\nbaseline restored after every control: {restored}")
    print("=" * 74)
    return worst if restored else 1

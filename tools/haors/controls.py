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
import test_haors as T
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


CONTROLS = {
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
}


def main(only=None):
    """``only`` is a comma-separated list of substrings; a control is run if any
    of them appears in its name.

    A run of the whole set costs about eleven minutes, and a new section's
    controls rarely share a word, so the filter takes a list. Selecting NOTHING
    exits 2 rather than 0: a run that proves nothing while reporting success is
    the vacuous-check trap wearing a shell script.
    """
    import sys as _sys
    if only is None:
        for arg in _sys.argv[1:]:
            if arg.startswith("--only="):
                only = arg.split("=", 1)[1]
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
    print("Checks that pass under every one of these breaks, and so prove")
    print("nothing about them (they may still guard other regressions):")
    for c in sorted(never):
        print(f"  {c}")
    print(f"\nbaseline restored after every control: {restored}")
    print("=" * 74)
    return worst if restored else 1

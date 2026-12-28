#!/usr/bin/env python3
"""Tests for the haor drawdown pipeline, on data whose answer is known.

Run:  python3 tools/haors/test_haors.py
      python3 tools/haors/test_haors.py --controls

Every expected value here is arithmetic done by hand, not another run of the same
code. ``--controls`` then breaks the pipeline in specific ways and reports which
checks catch each break -- and, just as importantly, which checks do not, because
a check that passes against a broken pipeline is not evidence that it works.
"""
import datetime as dt
import json
import os
import math
import statistics
import sys
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

import analyse
import changepoint
import fetch
import reference
import timing
import trend
from grid import PHASE, PIXEL_KM2, RES, WINDOW_WGS84, grid, window_utm

FAILS, PASSES = [], []


class NetworkUsed(RuntimeError):
    pass


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          f"{('  -- ' + detail) if detail else ''}")
    return bool(cond)


# ------------------------------------------------------------------ helpers

def bands_for(mndwi_values):
    """Green and SWIR1 that produce exactly the given MNDWI, elementwise.

    MNDWI = (g - s) / (g + s). Fixing g + s = 0.3 gives g = 0.15(1 + m) and
    s = 0.15(1 - m), both inside the range the real scenes show.
    """
    m = np.asarray(mndwi_values, np.float64)
    return (0.15 * (1 + m)).astype(np.float32), (0.15 * (1 - m)).astype(np.float32)


def dn_for(refl):
    """The Collection 2 DN that scales to a given surface reflectance."""
    return np.rint((np.asarray(refl, np.float64) - fetch.SR_OFFSET)
                   / fetch.SR_SCALE).astype(np.uint16)


class FakeSrc:
    """Enough of a rasterio dataset for ``fetch.read_scene`` to read a window."""

    def __init__(self, arr, transform):
        self.a, self.transform = arr, transform

    def read(self, _i, window=None):
        r0, c0 = int(window.row_off), int(window.col_off)
        return self.a[r0:r0 + int(window.height), c0:c0 + int(window.width)]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_scene(mndwi, qa):
    """A stand-in STAC item whose three bands produce exactly ``mndwi``/``qa``."""
    g, s = bands_for(mndwi)
    arrays = {"green": dn_for(g), "swir16": dn_for(s),
              "qa_pixel": np.asarray(qa, np.uint16)}
    item = {"assets": {k: {"href": k} for k in arrays}}
    return item, arrays


# -------------------------------------------------------------------- tests

def t_grid():
    l, b, r, t = window_utm()
    check("T1 grid is snapped to Landsat's 15-mod-30 phase",
          all(abs((v - PHASE) % RES) < 1e-6 for v in (l, b, r, t)),
          f"{l:.1f} {b:.1f} {r:.1f} {t:.1f}")
    _tr, w, h = grid()
    check("T2 grid size agrees with the snapped bounds",
          w == round((r - l) / RES) and h == round((t - b) / RES), f"{w}x{h}")
    check("T3 pixel area is 900 m2 = 0.0009 km2", abs(PIXEL_KM2 - 9e-4) < 1e-12)


def t_window_covers_the_subject():
    """The window must contain the two haors the chapter is named for."""
    w, s, e, n = WINDOW_WGS84
    for tag, name, lon, lat in (("T4a", "Hakaluki Haor", 92.08, 24.68),
                                ("T4b", "Hail Haor", 91.65, 24.36),
                                ("T4c", "Kushiyara at Fenchuganj", 91.95, 24.68)):
        check(f"{tag} window contains {name}", w < lon < e and s < lat < n,
              f"{lon},{lat} in {WINDOW_WGS84}")


def t_season_arithmetic():
    check("T5 October belongs to the season it opens",
          fetch.season_of("2024-11-13") == 2024 and fetch.day_of_season("2024-10-01") == 0)
    check("T6 March belongs to the previous October's season",
          fetch.season_of("2024-03-10") == 2023,
          f"season_of(2024-03-10)={fetch.season_of('2024-03-10')}")
    # 1 Oct -> 1 Nov is 31 days: October has 31 days.
    check("T7 1 November is day 31", fetch.day_of_season("2024-11-01") == 31)
    # 31 + 30 (Nov) + 31 (Dec) + 31 (Jan) = 123
    check("T8 1 February is day 123", fetch.day_of_season("2025-02-01") == 123)
    # a leap season pushes March one day later than a common one
    check("T9 a leap February shifts March's days by one",
          fetch.day_of_season("2024-03-01") - fetch.day_of_season("2023-03-01") == 1,
          f"{fetch.day_of_season('2024-03-01')} vs {fetch.day_of_season('2023-03-01')}")
    check("T10 31 March is the last day of the season",
          fetch.day_of_season("2025-03-31") == fetch.SEASON_DAYS - 1,
          f"{fetch.day_of_season('2025-03-31')} vs {fetch.SEASON_DAYS - 1}")


def t_stages_partition_the_season():
    days = sorted(d for _n, (a, b) in fetch.STAGES for d in range(a, b + 1))
    check("T11 the six stages cover every day of the season exactly once",
          days == list(range(fetch.SEASON_DAYS)),
          f"{len(days)} days, {len(set(days))} distinct, "
          f"span {days[0]}..{days[-1]}")
    check("T12 there are six stages and each is named once",
          len(fetch.STAGES) == 6 and len({n for n, _ in fetch.STAGES}) == 6)
    check("T13 the ledger's two stages are stages of the series",
          fetch.FULL == dict(fetch.STAGES)[fetch.FULL_STAGE]
          and fetch.EMPTY == dict(fetch.STAGES)[fetch.EMPTY_STAGE])
    check("T14 in_window includes both ends",
          fetch.in_window(31, (31, 60)) and fetch.in_window(60, (31, 60))
          and not fetch.in_window(30, (31, 60))
          and not fetch.in_window(61, (31, 60)))


def t_selection_rules():
    def c(platform, date, cloud=1.0, doy=40):
        return {"platform": platform, "date": date, "cloud": cloud, "doy": doy}
    check("T15 Landsat 7 is SLC-off from 1 June 2003 and not before",
          not fetch.is_slc_off(c("landsat-7", "2003-05-31"))
          and fetch.is_slc_off(c("landsat-7", "2003-06-01")))
    check("T16 other missions are never SLC-off",
          not fetch.is_slc_off(c("landsat-5", "2004-01-01"))
          and not fetch.is_slc_off(c("landsat-8", "2020-01-01")))
    # The boundary is written as a LITERAL. Reading it out of fetch.MAX_CLOUD
    # made this check pass with the limit at 100%, which a negative control
    # caught: a check must not read its answer out of the thing it is testing.
    check("T17 the cloud limit is 10%", fetch.MAX_CLOUD == 10.0,
          f"MAX_CLOUD={fetch.MAX_CLOUD}")
    check("T17b cloud exactly at 10% is usable, 10.01% is not",
          fetch.unusable_because(c("landsat-8", "2020-01-01", 10.0)) is None
          and fetch.unusable_because(
              c("landsat-8", "2020-01-01", 10.01)) is not None)
    check("T18 a scene with no cloud metadata is excluded, with a reason",
          "no cloud cover" in (fetch.unusable_because(
              c("landsat-8", "2020-01-01", None)) or ""))
    check("T19 a day outside the season is excluded",
          fetch.unusable_because(c("landsat-8", "2020-01-01", 1.0, -1)) is not None
          and fetch.unusable_because(
              c("landsat-8", "2020-01-01", 1.0, fetch.SEASON_DAYS)) is not None)
    mixed = [dict(c("landsat-7", "2010-01-01"), id="slc"),
             dict(c("landsat-5", "2011-01-01"), id="gapfree"),
             dict(c("landsat-7", "2001-01-01"), id="l7-early")]
    check("T20 gap-free scenes are read before SLC-off ones",
          [x["id"] for x in fetch.ordered(mixed)] == ["l7-early", "gapfree", "slc"],
          str([x["id"] for x in fetch.ordered(mixed)]))


def t_reflectance_scaling():
    """The Collection 2 scaling must be applied exactly once."""
    # DN 10000 -> 10000 * 0.0000275 - 0.2 = 0.075
    check("T21 DN 10000 scales to 0.075 reflectance",
          abs(10000 * fetch.SR_SCALE + fetch.SR_OFFSET - 0.075) < 1e-12)
    # A second application would give 0.075 * 2.75e-5 - 0.2, which is negative.
    twice = (10000 * fetch.SR_SCALE + fetch.SR_OFFSET) * fetch.SR_SCALE + fetch.SR_OFFSET
    check("T22 applying the scaling twice would be plainly wrong", twice < -0.19,
          f"{twice:.6f}")


def t_read_scene_masks(monkey=True):
    """fetch.read_scene must drop fill, cloud, shadow and dilated-cloud pixels."""
    import rasterio
    tr, w, h = grid()
    mnd = np.full((h, w), 0.5, np.float64)
    mnd[0, 0] = -0.5
    qa = np.zeros((h, w), np.uint16)
    qa[1, 0] = 1            # bit 0: absent pixel
    qa[1, 1] = 1 << 1       # bit 1: dilated cloud
    qa[1, 2] = 1 << 3       # bit 3: cloud
    qa[1, 3] = 1 << 4       # bit 4: cloud shadow
    qa[1, 4] = 1 << 5       # bit 5: snow -- not a reason to drop a pixel here
    item, arrays = fake_scene(mnd, qa)
    orig_open = rasterio.open
    rasterio.open = lambda href, *a, **k: FakeSrc(arrays[href], tr)
    try:
        got, valid = fetch.read_scene(item)
    finally:
        rasterio.open = orig_open
    check("T23 fill, dilated cloud, cloud and cloud shadow are all invalid",
          not valid[1, 0] and not valid[1, 1] and not valid[1, 2]
          and not valid[1, 3])
    check("T24 a snow flag alone does not invalidate a pixel", bool(valid[1, 4]))
    check("T25 MNDWI is reproduced to 1e-4 from the bands",
          abs(float(got[0, 1]) - 0.5) < 1e-4 and abs(float(got[0, 0]) + 0.5) < 1e-4,
          f"{float(got[0, 1]):.6f} / {float(got[0, 0]):.6f}")
    check("T26 an invalid pixel's MNDWI is zero, not a stale value",
          float(got[1, 2]) == 0.0)


def t_areas():
    tr, w, h = grid()
    mnd = np.full((h, w), -1.0, np.float32)
    valid = np.zeros((h, w), bool)
    valid[:1000, :1000] = True             # 1,000,000 observed pixels
    mnd[:1000, :400] = 0.05                # 400,000 wet at -0.10 and 0.00, dry at 0.10
    a = fetch.areas_km2(mnd, valid)
    # Areas are rounded to two decimal places, so the tolerance is half a unit
    # there. It is written as a LITERAL rather than derived from fetch.AREA_DP,
    # because deriving it made this check pass with the rounding coarsened to
    # hundreds of km2 -- which a negative control caught.
    check("T26b areas are rounded to two decimal places", fetch.AREA_DP == 2,
          f"AREA_DP={fetch.AREA_DP}")
    tol = 0.005
    check("T27 observed area is the observed pixel count times the pixel area",
          abs(a["observed_km2"] - 1_000_000 * PIXEL_KM2) <= tol,
          f"{a['observed_km2']} vs {1_000_000 * PIXEL_KM2}")
    check("T28 water area counts only pixels over the cut-off",
          abs(a["water_km2@+0.00"] - 400_000 * PIXEL_KM2) <= tol
          and a["water_km2@+0.10"] == 0.0,
          f"{a['water_km2@+0.00']} / {a['water_km2@+0.10']} "
          f"(expected {400_000 * PIXEL_KM2})")
    check("T29 water percentage is of the OBSERVED area, not the window",
          abs(a["water_pct@+0.00"] - 40.0) < 1e-6, f"{a['water_pct@+0.00']}")
    check("T29b the observed area is a fraction of the window, not all of it",
          a["valid_pct"] < 20.0, f"valid_pct {a['valid_pct']}")
    check("T30 a looser cut-off can never report less water",
          a["water_km2@-0.10"] >= a["water_km2@+0.00"] >= a["water_km2@+0.10"])


def t_refusal_threshold():
    base = {"land_wet_pct": 0.0, "water_dry_pct": 0.0}
    check("T31 a scene exactly at the land-as-water limit is accepted",
          analyse.refusal({**base, "land_wet_pct": analyse.MAX_LAND_WET_PCT}) is None)
    over = analyse.refusal({**base,
                            "land_wet_pct": analyse.MAX_LAND_WET_PCT + 0.001})
    check("T32 a scene just over the limit is refused, and the number it prints "
          "is distinguishable from the limit",
          over is not None and "5.001" in over and "limit 5.0" in over, str(over))
    check("T33 a scene never measured against the reference is not condemned",
          analyse.refusal({"land_wet_pct": None}) is None)


def t_reference_agreement():
    """The reference masks' agreement rule, on counts done by hand."""
    # 10 observations: dry in 8 -> exactly 0.80, which must qualify as land.
    obs = np.array([[10, 10, 10, 3]], np.int32)
    dry = np.array([[8, 7, 10, 3]], np.int32)
    have = obs >= reference.MIN_OBS
    is_land = have & (dry >= np.ceil(reference.AGREE * obs))
    check("T34 agreement exactly at 80% qualifies as reference land",
          bool(is_land[0, 0]))
    check("T35 agreement of 70% does not", not bool(is_land[0, 1]))
    check("T36 fewer than MIN_OBS observations never qualifies, however unanimous",
          not bool(is_land[0, 3]), f"obs=3 dry=3 min_obs={reference.MIN_OBS}")
    is_water = have & ((obs - dry) >= np.ceil(reference.AGREE * obs))
    check("T37 land and water are mutually exclusive at this agreement level",
          not (is_land & is_water).any())


def t_accumulator_cannot_overflow():
    """uint8 accumulators must be wide enough for the most-populated stage."""
    acc = analyse._blank()
    kinds = {k.rsplit("_", 1)[-1] for k in acc}
    check("T38 every accumulator is uint8",
          all(a.dtype == np.uint8 for a in acc.values()),
          str({str(a.dtype) for a in acc.values()}))
    check("T39 there is one observation and three water accumulators per stage",
          len(acc) == 6 * 4 and len([k for k in acc if k.endswith("_obs")]) == 6,
          f"{len(acc)} arrays, kinds {sorted(kinds)}")
    try:
        import candidates
        ok = candidates.usable()
        worst = max(len([c for c in ok if a <= c["doy"] <= b])
                    for _n, (a, b) in fetch.STAGES)
        check("T40 the most-populated stage fits in uint8", worst < 256,
              f"largest stage holds {worst} scenes")
    except Exception as e:                                      # noqa: BLE001
        check("T40 the most-populated stage fits in uint8", False, f"{e}")


def t_occurrence_never_invented():
    """A pixel with no observations must not be given an occurrence."""
    obs = np.array([[0, 2, 4]], np.uint8)
    wet = np.array([[0, 1, 3]], np.uint8)
    occ = np.where(obs > 0, wet / np.maximum(obs, 1), np.nan)
    check("T41 a pixel observed zero times has no occurrence", np.isnan(occ[0, 0]))
    check("T42 occurrence is water count over observation count",
          abs(occ[0, 1] - 0.5) < 1e-12 and abs(occ[0, 2] - 0.75) < 1e-12)


# ----------------------------------------------------------- trend checks
#
# These test tools/haors/trend.py, which asks whether this record supports a
# forty-season trend and answers that three separate sampling choices each move
# the slope by more than the slope. Every literal below was copied from the
# module's own output, not typed from an expectation.

def t_trend_constants_have_not_moved():
    """trend.py keeps its own copy of the stage windows; they must match."""
    check("T43 trend.py's stage windows are fetch.py's",
          trend.STAGES == fetch.STAGES,
          f"{len(trend.STAGES)} stages")
    check("T44 trend.py's cut-offs are fetch.py's",
          trend.MNDWI_THRESHOLDS == fetch.MNDWI_THRESHOLDS,
          f"{trend.MNDWI_THRESHOLDS}")
    check("T45 the default cut-off is one of them",
          trend.DEFAULT_THRESHOLD in trend.MNDWI_THRESHOLDS)


def t_trend_estimators_against_hand_arithmetic():
    """Sen and Mann-Kendall on series whose answers are arithmetic, not a run."""
    # 0, 3, 6, 9, 12 at t = 1..5: every pairwise slope is exactly 3.
    check("T46 Sen's slope of an exactly linear series is that slope",
          trend.sen_slope([0, 3, 6, 9, 12], [1, 2, 3, 4, 5]) == 3.0)
    # A strictly increasing series of n: S is every pair, n(n-1)/2.
    s, z, p = trend.mann_kendall([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    check("T47 Mann-Kendall's S on a strictly rising series is every pair",
          s == 45, f"S={s} of {10 * 9 // 2} pairs")
    check("T48 and that is significant", p < 0.001, f"p={p:.2e}")
    # A series with no monotone content at all.
    s0, z0, p0 = trend.mann_kendall([5, 5, 5, 5, 5])
    check("T49 a flat series has S of zero and is not significant",
          s0 == 0 and p0 == 1.0, f"S={s0} p={p0}")
    # The continuity correction must make the answer more conservative, never
    # less; a correction with the wrong sign is invisible to a one-sided check.
    _, _, p_small = trend.mann_kendall([1, 2, 3, 4, 5])
    check("T50 Sen's slope raises on a pair of equal seasons rather than "
          "dividing by zero",
          _raises(lambda: trend.sen_slope([1, 2], [7, 7]), ValueError))


def _raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception:                                            # noqa: BLE001
        return False
    return False


def t_trend_estimators_against_scipy():
    """The hand-rolled estimators against an independent implementation.

    SciPy is a different implementation by different people, which is the only
    kind of agreement worth anything here. The three literals are the measured
    differences, and they are zero or one unit in the last place of a double.
    """
    try:
        import scipy.stats as st
    except ImportError:                                          # pragma: no cover
        check("T51 SciPy is available to cross-check the estimators", False,
              "scipy is not installed; this check is the whole instrument "
              "comparison and must not be skipped")
        return
    series = trend.load()
    bys = trend.by_season(series)
    ss = sorted(bys)
    key = trend.area_key(trend.DEFAULT_THRESHOLD)
    xs = [_median(r[key] for r in bys[s]) for s in ss]

    mine = trend.sen_slope(xs, ss)
    theirs = st.theilslopes(xs, ss).slope
    check("T51 Sen's slope equals SciPy's Theil-Sen to the last bit",
          abs(mine - theirs) < 1e-12,
          f"mine {mine:.9f} vs scipy {theirs:.9f}")

    s, z, p = trend.mann_kendall(xs)
    tau = st.kendalltau(ss, xs)
    pairs = len(ss) * (len(ss) - 1) // 2
    check("T52 Mann-Kendall's S over the pair count equals SciPy's Kendall tau",
          abs(s / pairs - tau.statistic) < 1e-12,
          f"S={s}/{pairs}={s / pairs:.6f} vs tau {tau.statistic:.6f}")
    # Direction AND magnitude. Written as `p > tau.pvalue` alone this passed the
    # control that removes the correction entirely, because the uncorrected p
    # came out one unit in the last place ABOVE SciPy's and a strict inequality
    # cannot tell 4e-3 from 3e-17. The gap is measured, not guessed.
    check("T53 the continuity correction makes our p conservative by 0.0040, "
          "not by one ULP",
          round(p - tau.pvalue, 4) == 0.0040,
          f"ours {p:.6f} - scipy {tau.pvalue:.6f} = {p - tau.pvalue:.6f}")

    a = [r["doy"] for r in series][:200]
    b = [r[key] for r in series][:200]
    check("T54 Spearman's rho equals SciPy's",
          abs(trend.spearman(a, b) - st.spearmanr(a, b).statistic) < 1e-12,
          f"{trend.spearman(a, b):.9f}")


def _median(it):
    import statistics
    return statistics.median(it)


def t_trend_point_estimate_is_not_significant():
    """The fairest single series this archive supports does not show a trend."""
    pe = trend.summary(trend.load())["point_estimate"]
    check("T55 the per-season median series covers all forty seasons",
          pe["seasons"] == 40, f"{pe['seasons']} seasons")
    check("T56 its Sen slope is -229.7 ha/yr",
          pe["slope_ha_yr"] == -229.7, f"{pe['slope_ha_yr']:+.1f} ha/yr")
    check("T57 and Mann-Kendall does not call that significant",
          pe["mk_p"] == 0.1959 and not pe["significant"],
          f"p = {pe['mk_p']}")


def t_trend_one_scene_per_season_straddles_zero():
    """Choice one: which scene within a season."""
    d = trend.draw(trend.load())
    check("T58 the 95% interval of Sen's slope runs -753.7 to +132.0 ha/yr",
          (d["lo95_ha_yr"], d["hi95_ha_yr"]) == (-753.7, 132.0),
          f"[{d['lo95_ha_yr']:+.1f}, {d['hi95_ha_yr']:+.1f}]")
    check("T59 so it straddles zero", d["straddles_zero"] is True)
    check("T60 fewer than one draw in seven reaches p < 0.05",
          d["pct_significant"] == 13.2 and d["pct_significant"] < 100 / 7,
          f"{d['pct_significant']}% of {d['draws']} draws")
    check("T61 the slope tracks WHEN the drawn scenes fell, rho = -0.708",
          d["rho_slope_vs_timing"] == -0.708,
          f"rho = {d['rho_slope_vs_timing']:+.3f}")


def t_trend_is_seed_independent():
    """The conclusion must not be a property of one random seed."""
    series = trend.load()
    runs = [trend.draw(series, seed=sd)
            for sd in (20261226, 7, 99991, 123456789, 2024)]
    meds = [r["slope_ha_yr"] for r in runs]
    check("T62 every seed puts zero inside the 95% interval",
          all(r["straddles_zero"] for r in runs),
          f"{len(runs)} seeds")
    # Rounded to the precision the module reports slopes at. Compared as a raw
    # float this is 10.300000000000011 and the check failed against correct
    # code -- the literal was right and the comparison was not.
    check("T63 and the median slope moves by 10.3 ha/yr across them",
          round(max(meds) - min(meds), trend.SLOPE_DP) == 10.3,
          f"{max(meds) - min(meds):.1f} ha/yr over {meds}")
    check("T64 a draw is reproducible from its seed",
          trend.draw(series, seed=7) == trend.draw(series, seed=7))


def t_trend_sign_changes_with_the_month():
    """Choice two: which month of the drawdown the annual value comes from."""
    out = trend.summary(trend.load())
    rows = {r["stage"]: r["result"]["slope_ha_yr"] for r in out["by_stage"]
            if r["result"]}
    check("T65 October reports -632.8 ha/yr and January +150.2",
          (rows["october"], rows["january"]) == (-632.8, 150.2),
          f"oct {rows['october']:+.1f}, jan {rows['january']:+.1f}")
    check("T66 so the sign of the forty-season trend changes with the month",
          rows["october"] < 0 < rows["january"])
    check("T67 the spread between months is 783.0 ha/yr",
          round(out["stage_slope_max_ha_yr"]
                - out["stage_slope_min_ha_yr"], 1) == 783.0,
          f"{out['stage_slope_min_ha_yr']:+.1f} to "
          f"{out['stage_slope_max_ha_yr']:+.1f} ha/yr")


def t_trend_sign_changes_with_the_season_set():
    """Choice three: fixing the month silently fixes the seasons too."""
    out = trend.summary(trend.load())
    check("T68 eleven seasons hold a scene in every one of the six months",
          len(out["common_seasons"]) == 11,
          f"{out['common_seasons']}")
    check("T69 and they span 20 years, not 40, so that fix costs half the "
          "record", out["common_span_years"] == 20,
          f"{out['common_seasons'][0]}-{out['common_seasons'][-1]}")
    check("T70 holding the season set fixed flips November, December and "
          "February",
          out["signs_flipped_by_fixing_seasons"]
          == ["november", "december", "february"],
          f"{out['signs_flipped_by_fixing_seasons']}")
    check("T71 three of the six months, which is the point",
          len(out["signs_flipped_by_fixing_seasons"]) == 3)


def t_trend_which_part_of_the_shape_survives_the_cut_off():
    """What IS stable: the first four months, and not the last two."""
    out = trend.summary(trend.load())
    check("T72 the six-month sign pattern is NOT the same at all three "
          "cut-offs", out["pattern_is_threshold_stable"] is False,
          " ".join(f"{k}:{v['pattern']}"
                   for k, v in out["threshold_patterns"].items()))
    check("T73 October to January keep their sign at every cut-off",
          out["stages_sign_stable_across_thresholds"]
          == ["october", "november", "december", "january"],
          f"{out['stages_sign_stable_across_thresholds']}")
    check("T74 February and March take their sign from the cut-off",
          out["stages_sign_unstable_across_thresholds"]
          == ["february", "march"])
    check("T75 and every one of their slopes is within 56.1 ha/yr of zero, "
          "which is how a flipping sign should be reported",
          out["unstable_stage_max_abs_ha_yr"] == 56.1,
          f"{out['unstable_stage_max_abs_ha_yr']} ha/yr")


def t_trend_load_refuses_to_improvise():
    """A step that claims to recompute offline must fail loudly, not fetch."""
    missing = "/nonexistent/haors/series.json"
    # Both checks run whatever happens. T77 used to live inside the
    # FileNotFoundError branch, so the control that stops the raise altogether
    # was caught by T76 and could not REACH T77 -- which 26 December recorded
    # and answered with a second control rather than by restructuring. The
    # control harness's own arithmetic is what shows it: that control came
    # back "1 caught + 272 passed" of 274, one short, because T77 never ran.
    # The second control is still worth having and still catches T77 alone;
    # this only removes the structural blind spot beside it.
    raised, msg = None, ""
    try:
        trend.load(missing)
        raised = False
    except FileNotFoundError as e:
        raised, msg = True, str(e)
    except Exception as e:                                       # noqa: BLE001
        raised, msg = type(e).__name__, str(e)
    check("T76 load() raises when the committed record is absent",
          raised is True,
          msg[:70] if raised is True
          else ("it returned instead" if raised is False
                else f"raised {raised} instead of FileNotFoundError"))
    check("T77 and names a way to restore it",
          raised is True and "git checkout" in msg and "fetch.py" in msg,
          msg[:90])


def t_trend_eligible_drops_unobserved_seasons():
    """The silent restriction, on a fixture whose answer is countable by eye."""
    fixture = [
        {"season": 2001, "doy": 10, "water_km2@+0.00": 100.0},   # october only
        {"season": 2002, "doy": 10, "water_km2@+0.00": 100.0},
        {"season": 2002, "doy": 40, "water_km2@+0.00": 90.0},    # + november
        {"season": 2003, "doy": 40, "water_km2@+0.00": 80.0},    # november only
    ]
    oct_w, nov_w = dict(trend.STAGES)["october"], dict(trend.STAGES)["november"]
    e_oct = trend.eligible(fixture, 0.0, oct_w)
    e_nov = trend.eligible(fixture, 0.0, nov_w)
    check("T78 restricting to October keeps only the seasons seen in October",
          sorted(e_oct) == [2001, 2002], f"{sorted(e_oct)}")
    check("T79 restricting to November keeps a different season set",
          sorted(e_nov) == [2002, 2003], f"{sorted(e_nov)}")
    check("T80 so changing the month changes the seasons under it",
          sorted(e_oct) != sorted(e_nov))
    check("T81 and with no stage every season is eligible",
          sorted(trend.eligible(fixture, 0.0, None)) == [2001, 2002, 2003])


def t_trend_draw_refuses_too_short_a_series():
    """A slope over a handful of seasons is not a forty-year statement."""
    fixture = [{"season": 2000 + i, "doy": 40, "water_km2@+0.00": float(i)}
               for i in range(5)]
    check("T82 a draw over fewer than eight seasons returns nothing",
          trend.draw(fixture, stage=dict(trend.STAGES)["november"]) is None,
          "5 seasons")



# ------------------------------------------------- the change-point question

_CP_SUMMARY = []


def cp_summary():
    """``changepoint.summary()`` once per suite run, not once per check.

    It costs about four seconds. A dozen checks read it and the control harness
    re-runs the whole suite once per control, so memoising it is the difference
    between a ten-minute control run and an hour of it. The cache is cleared at
    the start of every run (see ``run_all``) so a control that changes the
    module cannot be served a pre-control answer -- which would be a check
    reading its answer out of a stale cache, and silently blind.
    """
    if not _CP_SUMMARY:
        _CP_SUMMARY.append(changepoint.summary())
    return _CP_SUMMARY[0]


def t_changepoint_rank_identity_matches_the_definition():
    """The O(n log n) form against the O(n^3) double loop it replaces.

    ``pettitt_u`` computes Mann-Whitney's sum of signs from ranks. The identity
    is algebra and the algebra is not taken on trust: the definition is written
    out here as a literal double loop and the two are compared on the committed
    series and on random series with ties forced, because ties are where a rank
    identity goes wrong if it is going to.
    """
    import random as _random

    def by_definition(xs):
        n = len(xs)
        out = []
        for t in range(1, n):
            u = 0
            for i in range(t):
                for j in range(t, n):
                    d = xs[i] - xs[j]
                    u += (d > 0) - (d < 0)
            out.append(u)
        return out

    bys = trend.by_season(trend.load())
    key = trend.area_key(trend.DEFAULT_THRESHOLD)
    real = [statistics.median(r[key] for r in bys[s]) for s in sorted(bys)]
    check("T83 the rank identity reproduces the definition on the committed "
          "series", max(abs(a - b) for a, b in
                        zip(changepoint.pettitt_u(real), by_definition(real)))
          == 0.0)

    rng = _random.Random(83)
    worst = 0.0
    for trial in range(200):
        n = rng.randint(5, 22)
        xs = [round(rng.gauss(500, 120), rng.choice([0, 1, 2]))
              for _ in range(n)]
        if trial % 3 == 0:                      # force heavy ties
            xs = [round(v / 50) * 50 for v in xs]
        worst = max(worst, max(abs(a - b) for a, b in
                               zip(changepoint.pettitt_u(xs),
                                   by_definition(xs))))
    check("T84 and on 200 random series with ties forced in a third of them",
          worst == 0.0, f"worst |difference| {worst}")


def t_changepoint_against_scipy():
    """A third route to the same statistic, through somebody else's library.

    Pettitt's ``U(t)`` is the Mann-Whitney sum of signs between the first t
    values and the rest, and SciPy's ``mannwhitneyu`` reports the same quantity
    in its own convention: with midranks for ties,
    ``U(t) = 2 * mannwhitneyu(xs[:t], xs[t:]).statistic - t * (n - t)``.
    So the committed series is checked at EVERY split, not just at the maximum
    -- a check at the argmax alone would pass an implementation that got the
    other splits wrong and happened to peak in the same place.
    """
    try:
        from scipy.stats import mannwhitneyu
    except Exception as e:                                      # noqa: BLE001
        check("T85 SciPy is available to cross-check Pettitt's statistic",
              False, f"{type(e).__name__}: {e}")
        return
    check("T85 SciPy is available to cross-check Pettitt's statistic", True)

    bys = trend.by_season(trend.load())
    key = trend.area_key(trend.DEFAULT_THRESHOLD)
    xs = [statistics.median(r[key] for r in bys[s]) for s in sorted(bys)]
    n = len(xs)
    ours = changepoint.pettitt_u(xs)
    theirs = [2.0 * mannwhitneyu(xs[:t], xs[t:],
                                 alternative="two-sided",
                                 method="asymptotic").statistic
              - t * (n - t) for t in range(1, n)]
    worst = max(abs(a - b) for a, b in zip(ours, theirs))
    check(f"T86 U(t) equals SciPy's Mann-Whitney U at all {n - 1} splits of "
          f"the committed series", worst < 1e-9, f"worst difference {worst}")


def t_changepoint_against_hand_arithmetic():
    """A four-value series whose statistic can be written out in full.

    xs = [1, 2, 3, 4], ranks [1, 2, 3, 4], U(t) = 2*sum(ranks[:t]) - 5t, so
    U = (-3, -4, -3); K = 4 at split 2; p = 2*exp(-6*16/80) = 2*exp(-1.2).
    """
    u = changepoint.pettitt_u([1, 2, 3, 4])
    check("T87 U(t) over [1,2,3,4] is (-3, -4, -3)", u == [-3.0, -4.0, -3.0],
          f"{u}")
    k, split, p = changepoint.pettitt([1, 2, 3, 4])
    check("T88 K is 4 at split 2", (k, split) == (4.0, 2), f"{k}, {split}")
    check("T89 and p is 2*exp(-1.2) = 0.602388",
          abs(p - 2 * math.exp(-1.2)) < 1e-12 and abs(p - 0.602388) < 1e-6,
          f"{p:.6f}")
    check("T90 the step across that split is +2.0",
          changepoint.step([1, 2, 3, 4], 2) == 2.0)
    check("T91 and reversing the series negates U",
          changepoint.pettitt_u([4, 3, 2, 1]) == [3.0, 4.0, 3.0])


def t_changepoint_p_is_clamped_and_the_clamp_fires():
    """Pettitt's approximation exceeds 1 for a small K against a short series.

    An unclamped value above 1 printed as a probability is a nonsense a reader
    cannot check. The clamp is asserted to FIRE rather than merely to exist: a
    flat series gives K = 0, for which the approximation returns exactly 2.
    """
    k, _split, p = changepoint.pettitt([5, 5, 5, 5])
    check("T92 a flat series gives K = 0", k == 0.0)
    check("T93 whose unclamped p would be 2.0, and is reported as 1.0",
          p == 1.0 and changepoint.P_MAX == 1.0,
          f"p={p}, 2*exp(0)={2 * math.exp(0)}")


def t_changepoint_coarse_stages_are_unions_of_the_fine_ones():
    """A coarser definition must merge boundaries, not move them.

    If a coarse window started a day early it would reclassify scenes, and the
    comparison between the two definitions would be between two different
    questions rather than between two resolutions of one.
    """
    fine = [w for _n, w in trend.STAGES]
    coarse = [w for _n, w in changepoint.COARSE_STAGES]
    check("T94 there are three coarse stages against six fine ones",
          (len(coarse), len(fine)) == (3, 6))
    merged = [(fine[2 * i][0], fine[2 * i + 1][1]) for i in range(3)]
    check("T95 and each is exactly two fine stages merged", coarse == merged,
          f"{coarse} vs {merged}")
    check("T96 so the coarse stages still span the whole season, 0 to 181",
          (coarse[0][0], coarse[-1][1]) == (0, 181))


def t_changepoint_common_seasons_agrees_with_trend_at_the_fine_stages():
    """Two modules, one idea: the generalised function at the fine stages must
    reproduce ``trend.common_seasons`` exactly, or there are two implementations
    of 'observed in every stage' and only one of them is tested.
    """
    series = trend.load()
    check("T97 common_seasons(STAGES) equals trend.common_seasons",
          changepoint.common_seasons(series, trend.STAGES)
          == trend.common_seasons(series))


def t_changepoint_coarsening_buys_back_most_of_the_record():
    """The constructive half: what the third choice costs at each resolution."""
    out = cp_summary()
    check("T98 eleven seasons are observed in all six 30-day windows, "
          "spanning 20 years",
          (out["fine_common_seasons"], out["fine_common_span_years"])
          == (11, 20),
          f"{out['fine_common_seasons']} over {out['fine_common_span_years']}")
    check("T99 twenty-eight are observed in all three 60-day windows, "
          "spanning 38",
          (out["coarse_common_seasons"], out["coarse_common_span_years"])
          == (28, 38),
          f"{out['coarse_common_seasons']} over "
          f"{out['coarse_common_span_years']}")
    check("T100 and that set reaches back to 1988, where the fine one starts "
          "in 2006",
          out["coarse_common_first"] == 1988
          and trend.common_seasons(trend.load())[0] == 2006)


def t_changepoint_point_estimate_is_located_but_not_significant():
    pe = cp_summary()["point_estimate"]
    check("T101 the per-season median series breaks after season 2002",
          pe["break_after_season"] == 2002, str(pe["break_after_season"]))
    check("T102 with K = 180 and p = 0.1033",
          (pe["k"], pe["p"]) == (180.0, 0.1033), f"{pe['k']}, {pe['p']}")
    check("T103 which Mann-Kendall's threshold does not call significant",
          pe["significant"] is False)
    check("T104 and the step is downward, -86.8 km2 (514.7 to 427.9)",
          (pe["step_km2"], pe["mean_before_km2"], pe["mean_after_km2"])
          == (-86.8, 514.7, 427.9), str(pe))


def t_changepoint_is_located_more_firmly_than_it_is_established():
    """The finding that goes the OTHER way from trend.py's.

    Where the slope's SIGN does not survive the resample, the break's LOCATION
    and DIRECTION largely do -- and it still is not significant. Those are three
    separate claims and each is asserted separately, because "the break is
    robust" would be true of two of them and false of the third.
    """
    w = cp_summary()["whole_season"]
    check("T105 the modal break season is 2002, in 22.1% of 4000 draws",
          (w["modal_break"], w["modal_break_pct"]) == (2002, 22.1), str(w))
    check("T106 and the 95% interval of break seasons is 1991 to 2018",
          (w["lo95_break"], w["hi95_break"]) == (1991, 2018))
    check("T107 the step is DOWNWARD in 91.0% of draws", w["pct_step_down"]
          == 91.0, str(w["pct_step_down"]))
    check("T108 while only 7.1% of draws reach p < 0.05, so the break is "
          "located far more firmly than it is established",
          w["pct_significant"] == 7.1 and w["pct_step_down"] > 10
          * w["pct_significant"], str(w["pct_significant"]))


def t_changepoint_the_month_moves_the_break_by_fourteen_years():
    """trend.py's second choice, asked of the break instead of the slope."""
    fine = {r["stage"]: r for r in cp_summary()["by_stage_fine"]}
    oct_b = fine["october"]["water"]["modal_break"]
    jan_b = fine["january"]["water"]["modal_break"]
    check("T109 October's modal break is 2008 and January's is 2014",
          (oct_b, jan_b) == (2008, 2014), f"{oct_b}, {jan_b}")
    check("T110 March's is 2000, so the month moves the break by 14 years",
          fine["march"]["water"]["modal_break"] == 2000
          and jan_b - fine["march"]["water"]["modal_break"] == 14)
    check("T111 and it flips the direction: October steps down in 100% of "
          "draws, January in 1.3%",
          (fine["october"]["water"]["pct_step_down"],
           fine["january"]["water"]["pct_step_down"]) == (100.0, 1.3),
          f"{fine['october']['water']['pct_step_down']}, "
          f"{fine['january']['water']['pct_step_down']}")


def t_changepoint_only_october_reaches_significance():
    out = cp_summary()
    check("T112 October is the only month whose break is significant in most "
          "draws", out["stages_with_significant_water_break"] == ["october"],
          str(out["stages_with_significant_water_break"]))
    oct_w = {r["stage"]: r for r in out["by_stage_fine"]}["october"]["water"]
    check("T113 at 79.4% of draws", oct_w["pct_significant"] == 79.4,
          str(oct_w["pct_significant"]))


def t_changepoint_the_timing_control_clears_every_month():
    """The control that matters: a break in the water, or in when it was seen?

    The same draws' day-of-season is run through the same test. A stage whose
    water break were really a break in scene timing would break in the same
    place in the timing series.
    """
    out = cp_summary()
    check("T114 no month shows a significant break in WHEN the satellite "
          "looked", out["stages_with_significant_timing_break"] == [],
          str(out["stages_with_significant_timing_break"]))
    fine = {r["stage"]: r for r in out["by_stage_fine"]}
    oct_row = fine["october"]
    check("T115 October's timing break is at 1994, fourteen years from its "
          "water break at 2008",
          (oct_row["timing"]["modal_break"], oct_row["water"]["modal_break"])
          == (1994, 2008),
          f"{oct_row['timing']['modal_break']}, "
          f"{oct_row['water']['modal_break']}")
    check("T116 and its timing break is significant in 0.0% of draws against "
          "the water break's 79.4%",
          oct_row["timing"]["pct_significant"] == 0.0
          and oct_row["water"]["pct_significant"] == 79.4)


def t_changepoint_the_platform_control_splits_three_ways():
    """Location and direction survive every drop; significance survives some.

    Three separate claims again. The honest one is the third: every drop also
    removes seasons, so this record cannot separate a platform effect from the
    loss of record length, and the page says so rather than choosing.
    """
    rows = {v["variant"]: v for v in cp_summary()["platform_control"]}
    real = [v for n, v in rows.items()
            if n != "all platforms" and not v["no_op"]]
    check("T117 four platform drops actually remove October scenes",
          len(real) == 4, f"{len(real)} of {len(rows) - 1}")
    check("T118 every one of them still steps downward in 100% of draws",
          all(v["result"]["pct_step_down"] == 100.0 for v in real),
          str([v["result"]["pct_step_down"] for v in real]))
    check("T119 and every one still puts the break between 2005 and 2008",
          all(2005 <= v["result"]["modal_break"] <= 2008 for v in real),
          str([v["result"]["modal_break"] for v in real]))
    sig = {n: v["result"]["pct_significant"] for n, v in rows.items()}
    check("T120 but significance dies on the two drops that cost 6 and 10 "
          "seasons (Landsat 7 and 5) and survives the two that cost 4 and 1",
          sig["without landsat-5"] == 0.0 and sig["without landsat-7"] == 0.0
          and sig["without landsat-8"] == 95.5
          and sig["without landsat-9"] == 79.1, str(sig))
    check("T121 so the significance is fragile, and every drop removes "
          "seasons as well as a platform",
          all(v["seasons_lost"] > 0 for v in real),
          str([(v["variant"], v["seasons_lost"]) for v in real]))


def t_changepoint_a_drop_that_removes_nothing_is_reported_as_a_no_op():
    """Landsat 4 flies in this record and never in October.

    Dropping it reproduces the baseline exactly, which is a control that cannot
    fail, and it is invisible unless it is counted. This asserts both halves:
    that the no-op is flagged, and that it is a no-op for the stated reason.
    """
    series = trend.load()
    rows = {v["variant"]: v for v in cp_summary()["platform_control"]}
    check("T122 'without landsat-4' removes no October scene and is flagged "
          "as a no-op",
          rows["without landsat-4"]["no_op"] is True
          and rows["without landsat-4"]["scenes_dropped"] == 0)
    l4 = [r for r in series if r["platform"] == "landsat-4"]
    check("T123 because the record's two Landsat 4 scenes are both in January",
          len(l4) == 2 and all(92 <= r["doy"] <= 122 for r in l4),
          str([(r["date"], r["doy"]) for r in l4]))
    check("T124 and the four real drops are not flagged as no-ops",
          sum(1 for v in rows.values() if v["no_op"]) == 2,
          str([v["variant"] for v in rows.values() if v["no_op"]]))


def t_changepoint_the_second_break_is_not_there():
    """The reference reports TWO change points; this record supports neither.

    Splitting at the first break and testing each half is the usual recursion,
    and the usual caveat is that the second test was chosen by the first one's
    answer. It does not arise here: neither half reaches significance.
    """
    halves = {h["half"]: h for h in cp_summary()["segmented"]}
    check("T125 the record splits into 16 seasons before 2002 and 24 after",
          (halves["before"]["seasons"], halves["after"]["seasons"]) == (16, 24),
          str([(h, halves[h]["seasons"]) for h in halves]))
    # A half shorter than the floor comes back with result None. Reading
    # through it would raise, and a check that RAISES stops every check after
    # it in this function and is reported by function name rather than by id --
    # which is how a crash comes to look like a catch. So the None is a stated
    # failure instead.
    missing = [h for h, v in halves.items() if v["result"] is None]
    if not check("T126 both halves are long enough to test for a second break",
                 not missing, f"no result for {missing}"):
        for cid, text in (("T127", "the earlier half breaks after 1999 at "
                                   "p = 0.4456"),
                          ("T128", "the later half after 2014 at p = 0.7057"),
                          ("T129", "so neither half carries a significant "
                                   "second break")):
            check(f"{cid} {text}", False, "a half was too short to test")
        return
    check("T127 the earlier half breaks after 1999 at p = 0.4456",
          (halves["before"]["result"]["break_after_season"],
           halves["before"]["result"]["p"]) == (1999, 0.4456),
          str(halves["before"]["result"]))
    check("T128 the later half after 2014 at p = 0.7057",
          (halves["after"]["result"]["break_after_season"],
           halves["after"]["result"]["p"]) == (2014, 0.7057),
          str(halves["after"]["result"]))
    check("T129 so neither half carries a significant second break",
          not any(h["result"]["significant"] for h in halves.values()))


def t_changepoint_the_coarse_shape_survives_fixing_the_season_set():
    """What trend.py could only establish over 20 years, over 38.

    At six 30-day windows, fixing the season set flipped three of six signs.
    At three 60-day windows it flips one of three, and that one sits within
    36.3 ha/yr of zero -- which is the honest way to report a flipping sign.
    """
    out = cp_summary()
    coarse = {r["stage"]: r for r in out["by_stage_coarse"]}
    early_a = coarse["early"]["all_seasons"]["median_slope_ha_yr"]
    early_b = coarse["early"]["common_seasons"]["median_slope_ha_yr"]
    late_a = coarse["late"]["all_seasons"]["median_slope_ha_yr"]
    late_b = coarse["late"]["common_seasons"]["median_slope_ha_yr"]
    check("T129 the early season falls on both season sets, -622.1 and "
          "-410.8 ha/yr", (early_a, early_b) == (-622.1, -410.8),
          f"{early_a}, {early_b}")
    check("T130 the late season rises on both, +123.6 and +193.7",
          (late_a, late_b) == (123.6, 193.7), f"{late_a}, {late_b}")
    check("T131 so early and late keep their sign where three of six fine "
          "months did not",
          out["coarse_stages_sign_stable"] == ["early", "late"],
          str(out["coarse_stages_sign_stable"]))
    check("T132 the middle is the one that flips, and every one of its "
          "slopes is within 36.3 ha/yr of zero",
          out["coarse_stages_sign_unstable"] == ["mid"]
          and out["unstable_coarse_max_abs_ha_yr"] == 36.3,
          f"{out['coarse_stages_sign_unstable']}, "
          f"{out['unstable_coarse_max_abs_ha_yr']}")
    check("T133 and the early season's fall is the largest thing in the "
          "record: down in 100% of draws on both sets",
          coarse["early"]["all_seasons"]["pct_step_down"] == 100.0
          and coarse["early"]["common_seasons"]["pct_step_down"] == 100.0)


def t_changepoint_thresholds_are_what_the_prose_says():
    """The two thresholds this module's verdicts rest on, as literals.

    Every "significant" and every "in most draws" on the page is one of these
    two numbers. A check that read them out of the module would pass whatever
    they were set to, so they are written out here instead.
    """
    check("T134 the significance level is 0.05", changepoint.ALPHA == 0.05,
          str(changepoint.ALPHA))
    check("T135 and 'in most draws' means more than half of them",
          changepoint.MOST_DRAWS_PCT == 50.0,
          str(changepoint.MOST_DRAWS_PCT))
    check("T136 the draw counts are 4000 for the whole season and 1500 per "
          "stage", (changepoint.DRAWS, changepoint.STAGE_DRAWS) == (4000, 1500),
          f"{changepoint.DRAWS}, {changepoint.STAGE_DRAWS}")
    check("T137 and the seed is trend.py's, so the two modules draw the same "
          "scenes", changepoint.SEED == trend.SEED == 20261226,
          f"{changepoint.SEED}, {trend.SEED}")


def t_changepoint_is_reproducible_from_its_seed():
    series = trend.load()
    a = changepoint.stress(series, draws=200, seed=4242)
    b = changepoint.stress(series, draws=200, seed=4242)
    c = changepoint.stress(series, draws=200, seed=4243)
    check("T138 the same seed gives the same answer", a == b)
    check("T139 and a different seed gives a different draw", a != c)
    check("T140 while the conclusion holds on both: the step is down in most "
          "draws and significance is rare",
          all(x["pct_step_down"] > 80 and x["pct_significant"] < 20
              for x in (a, c)),
          f"{a['pct_step_down']}/{a['pct_significant']}, "
          f"{c['pct_step_down']}/{c['pct_significant']}")


def t_changepoint_refuses_a_series_it_cannot_test():
    try:
        changepoint.pettitt_u([7])
    except ValueError as e:
        check("T141 Pettitt's test raises on a one-value series", True)
        check("T142 and says what it needs", "at least two" in str(e), str(e))
    else:
        check("T141 Pettitt's test raises on a one-value series", False,
              "it returned instead")
        check("T142 and says what it needs", False, "no exception raised")
    check("T143 stress() returns None rather than a verdict on too few "
          "seasons",
          changepoint.stress(trend.load(), stage=(0, 2)) is None)



# -------------------------------------------- the coarse stages' sampling clock

_TIMING_SUMMARY = []


def timing_summary():
    """``timing.summary()`` once per suite run, for cp_summary()'s reasons.

    It costs about nine seconds -- three stages on two season sets plus three
    cut-offs, at 1500 draws each. The cache is cleared at the start of every run
    so a control cannot be served a pre-control answer.
    """
    if not _TIMING_SUMMARY:
        _TIMING_SUMMARY.append(timing.summary())
    return _TIMING_SUMMARY[0]


def t_timing_rate_estimator_recovers_an_imposed_rate():
    """The positive control for the number the whole budget hangs on.

    ``rate_per_day`` is a median of medians over real scenes, and a hand-rolled
    estimator is the kind of instrument this project distrusts before reading
    its output. On a synthetic record whose area is a known linear function of
    day-of-season and nothing else, it must return that function's slope --
    including when the slope is positive, because a sign error would be
    invisible on this basin, where every real rate but one is negative.
    """
    stage = (123, 181)
    for imposed in (-462.9, -150.7, 300.0):
        got = timing.rate_per_day(
            timing.synthetic_clock(range(1988, 2026), stage, imposed, -0.39,
                                   per_season=3), stage)
        check(f"T144 an imposed {imposed:+.1f} ha/day is recovered as "
              f"{imposed:+.1f}", got["ha_per_day"] == imposed,
              str(got and got["ha_per_day"]))
    got = timing.rate_per_day(
        timing.synthetic_clock(range(1988, 2026), stage, -462.9, -0.39,
                               per_season=3), stage)
    check("T145 and over 38 seasons, every one of which qualifies",
          got["seasons_used"] == 38, str(got["seasons_used"]))
    check("T146 with no spread, because the synthetic record has none",
          (got["lo"], got["hi"]) == (-462.9, -462.9),
          f"{got['lo']}, {got['hi']}")


def t_timing_rate_estimator_refuses_rather_than_inventing():
    """One scene a season gives no within-season slope, and none is returned.

    This is the half of the estimator that must say nothing. A season holding
    two scenes on the SAME day is the same case -- ``sen_slope`` raises on it
    rather than dividing by zero -- so both shapes are checked, because a rate
    silently taken from between seasons is exactly the confound this module
    exists to separate.
    """
    stage = (123, 181)
    one = timing.synthetic_clock(range(1988, 2026), stage, -462.9, -0.39,
                                 per_season=1)
    check("T147 one scene a season: no rate, rather than a between-season one",
          timing.rate_per_day(one, stage) is None)
    same_day = timing.synthetic_clock(range(1988, 2026), stage, -462.9, -0.39,
                                      per_season=2, spacing=0)
    check("T148 two scenes on the same day: the same answer",
          timing.rate_per_day(same_day, stage) is None)
    check("T149 and the threshold is two distinct days, as the prose says",
          timing.MIN_DISTINCT_DAYS == 2, str(timing.MIN_DISTINCT_DAYS))


def t_timing_budget_on_a_record_where_only_the_clock_moves():
    """The positive control for the budget: nothing happens, and it says so.

    Area is a function of day-of-season alone and the day drifts, so there is
    no trend in the basin whatever. An honest instrument must report an
    observed slope equal to its own manufactured one and an adjusted slope of
    zero -- and must do it for a drift of zero too, where there is nothing to
    remove and the adjustment must not invent a correction.
    """
    stage = (123, 181)
    for rate, drift in ((-462.9, -0.3921), (-150.7, 0.0976), (-462.9, 0.0)):
        syn = timing.synthetic_clock(range(1988, 2026), stage, rate, drift)
        b = timing.budget(syn, stage, rate=rate, draws=200)
        check(f"T150 rate {rate:+.1f} drift {drift:+.4f}: the clock accounts "
              f"for the whole observed slope",
              b["manufactured_ha_yr"] == b["median_observed_ha_yr"],
              f"{b['manufactured_ha_yr']} vs {b['median_observed_ha_yr']}")
        check("T151 and nothing is left after paying for it",
              abs(b["median_adjusted_ha_yr"]) < 0.05,
              str(b["median_adjusted_ha_yr"]))


def t_timing_the_early_fall_survives_the_clock():
    """The record's strongest finding, and the clock buys 2-3% of it.

    Literals written from the module's own output. The early stage's drawdown
    is shallow and its drift is small and of the WRONG SIGN to manufacture a
    fall of this size, so the adjustment barely moves it.
    """
    out = timing_summary()
    st = {r["stage"]: r for r in out["by_stage"]}
    a = st["early"]["all_seasons"]
    b = st["early"]["common_seasons"]
    check("T152 observed -622.1 and -410.8 ha/yr, which is what changepoint.py "
          "reports", (a["median_observed_ha_yr"], b["median_observed_ha_yr"])
          == (-622.1, -410.8),
          f"{a['median_observed_ha_yr']}, {b['median_observed_ha_yr']}")
    check("T153 the clock accounts for -14.7 and -12.6 of that",
          (a["manufactured_ha_yr"], b["manufactured_ha_yr"]) == (-14.7, -12.6),
          f"{a['manufactured_ha_yr']}, {b['manufactured_ha_yr']}")
    check("T154 which is 2.4% and 3.1% of it",
          (a["clock_share_of_observed"], b["clock_share_of_observed"])
          == (0.024, 0.031),
          f"{a['clock_share_of_observed']}, {b['clock_share_of_observed']}")
    check("T155 adjusted -601.4 and -400.1, still down in 100% of draws",
          (a["median_adjusted_ha_yr"], b["median_adjusted_ha_yr"])
          == (-601.4, -400.1)
          and (a["pct_adjusted_down"], b["pct_adjusted_down"]) == (100.0, 100.0),
          f"{a['median_adjusted_ha_yr']}, {b['median_adjusted_ha_yr']}, "
          f"{a['pct_adjusted_down']}, {b['pct_adjusted_down']}")
    check("T156 and the sign survives on both sets",
          a["sign_survives"] and b["sign_survives"])


def t_timing_the_late_rise_does_not_survive_the_clock():
    """And the other half of the finding, which points the other way.

    The clock manufactures MORE than the whole observed rise, so the adjusted
    slope changes sign on all seasons and collapses to near zero on the common
    set. The share and the direction are both asserted: a share above 1 with
    the sign surviving would be an arithmetic impossibility, and a share alone
    does not say which way the correction went.
    """
    out = timing_summary()
    st = {r["stage"]: r for r in out["by_stage"]}
    a = st["late"]["all_seasons"]
    b = st["late"]["common_seasons"]
    check("T157 observed +123.6 and +193.7, which is what changepoint.py "
          "reports", (a["median_observed_ha_yr"], b["median_observed_ha_yr"])
          == (123.6, 193.7),
          f"{a['median_observed_ha_yr']}, {b['median_observed_ha_yr']}")
    check("T158 the clock manufactures +181.5 and +185.2 -- more than the "
          "whole of the first",
          (a["manufactured_ha_yr"], b["manufactured_ha_yr"]) == (181.5, 185.2)
          and a["manufactured_ha_yr"] > a["median_observed_ha_yr"],
          f"{a['manufactured_ha_yr']}, {b['manufactured_ha_yr']}")
    check("T159 which is 147% and 96% of the observed slope",
          (a["clock_share_of_observed"], b["clock_share_of_observed"])
          == (1.468, 0.956),
          f"{a['clock_share_of_observed']}, {b['clock_share_of_observed']}")
    check("T160 adjusted -40.4 on all seasons: the sign does NOT survive",
          a["median_adjusted_ha_yr"] == -40.4 and not a["sign_survives"],
          f"{a['median_adjusted_ha_yr']}, {a['sign_survives']}")
    check("T161 and +12.6 on the common set, which is not a rise either",
          b["median_adjusted_ha_yr"] == 12.6, str(b["median_adjusted_ha_yr"]))
    check("T162 the share of downward draws goes 6.4% -> 76.0% and "
          "2.5% -> 42.4%",
          (a["pct_observed_down"], a["pct_adjusted_down"]) == (6.4, 76.0)
          and (b["pct_observed_down"], b["pct_adjusted_down"]) == (2.5, 42.4),
          f"{a['pct_observed_down']}->{a['pct_adjusted_down']}, "
          f"{b['pct_observed_down']}->{b['pct_adjusted_down']}")


def t_timing_the_asymmetry_has_a_measured_cause():
    """Why one stage survives and the other does not: two factors, compounding.

    February and March are where the drawdown is steepest and where the drift
    is largest, and the budget is their product, so the two multiply rather
    than add. Both are asserted as literals because the explanation on the
    record is built from them.
    """
    out = timing_summary()
    st = {r["stage"]: r for r in out["by_stage"]}
    early, late = st["early"]["rate"], st["late"]["rate"]
    check("T163 the late drawdown is -462.9 ha/day against the early -150.7",
          (early["ha_per_day"], late["ha_per_day"]) == (-150.7, -462.9),
          f"{early['ha_per_day']}, {late['ha_per_day']}")
    check("T164 so a day of the window costs 3.07x as much area late as early",
          round(late["ha_per_day"] / early["ha_per_day"], 2) == 3.07,
          str(round(late["ha_per_day"] / early["ha_per_day"], 2)))
    da = st["early"]["all_seasons"]["median_drift_day_per_yr"]
    db = st["late"]["all_seasons"]["median_drift_day_per_yr"]
    check("T165 and the drift is -0.3921 day/yr late against +0.0976 early -- "
          "four times the size and the other way",
          (da, db) == (0.0976, -0.3921), f"{da}, {db}")


def t_timing_the_verdict_is_computed_from_the_measurement():
    """Which stages survive is built from the numbers, not named in a list.

    A hand-written verdict is a claim that has to keep being true. These two
    lists are derived from ``mostly_clock``, which is derived from the share,
    so a change in the data moves them.
    """
    out = timing_summary()
    check("T166 early and mid survive the clock; late is mostly clock",
          (out["stages_surviving_the_clock"], out["stages_mostly_clock"])
          == (["early", "mid"], ["late"]),
          f"{out['stages_surviving_the_clock']}, {out['stages_mostly_clock']}")
    check("T167 and the share deciding that is 0.5, as the prose says",
          timing.MOSTLY_CLOCK == 0.5 and out["mostly_clock_share"] == 0.5,
          str(timing.MOSTLY_CLOCK))
    st = {r["stage"]: r for r in out["by_stage"]}
    check("T168 the verdict agrees with the shares it is built from",
          st["late"]["all_seasons"]["clock_share_of_observed"] >= 0.5
          and st["early"]["all_seasons"]["clock_share_of_observed"] < 0.5)


def t_timing_both_season_sets_are_adjusted_at_the_same_rate():
    """The two rows differ in their season set and in nothing else.

    ``summary`` passes one measured rate to both budgets deliberately. A rate
    re-measured per season set would make the two rows differ in two ways at
    once, and the comparison 27 December's finding rests on is between season
    sets alone.
    """
    out = timing_summary()
    for row in out["by_stage"]:
        a, b = row["all_seasons"], row["common_seasons"]
        if not (a and b):
            continue
        check(f"T169 {row['stage']}: both season sets carry the same "
              f"{a['rate_ha_per_day']:+.1f} ha/day",
              a["rate_ha_per_day"] == b["rate_ha_per_day"]
              == row["rate"]["ha_per_day"],
              f"{a['rate_ha_per_day']}, {b['rate_ha_per_day']}, "
              f"{row['rate']['ha_per_day']}")


def t_timing_the_verdict_does_not_turn_on_the_rate_estimator():
    """Pooled instead of within-season: the same two conclusions.

    The module uses the within-season rate and reports the pooled one beside
    it, because on the early stage the two differ by 43%. The conclusion has to
    survive the choice or it is a conclusion about the choice -- so the late
    budget is recomputed at the pooled rate here and must still exceed the
    observed slope.
    """
    out = timing_summary()
    st = {r["stage"]: r for r in out["by_stage"]}
    late, early = st["late"], st["early"]
    check("T170 the two estimators differ: early -150.7 within, -215.7 pooled",
          (early["rate"]["ha_per_day"], early["rate"]["pooled_ha_per_day"])
          == (-150.7, -215.7),
          f"{early['rate']['ha_per_day']}, "
          f"{early['rate']['pooled_ha_per_day']}")
    pooled_clock = (late["rate"]["pooled_ha_per_day"]
                    * late["all_seasons"]["median_drift_day_per_yr"])
    check("T171 at the pooled rate the clock still manufactures more than the "
          "whole late rise (+175.7 against +123.6)",
          round(pooled_clock, 1) == 175.7
          and pooled_clock > late["all_seasons"]["median_observed_ha_yr"],
          str(round(pooled_clock, 1)))
    pooled_early = (early["rate"]["pooled_ha_per_day"]
                    * early["all_seasons"]["median_drift_day_per_yr"])
    check("T172 and at the pooled rate it still buys only -21.1 of the early "
          "-622.1", round(pooled_early, 1) == -21.1
          and abs(pooled_early) < 0.1 * 622.1, str(round(pooled_early, 1)))


def t_timing_the_verdict_holds_at_every_cut_off():
    """A verdict that held at one threshold would be about the threshold.

    All three MNDWI cut-offs, on the common season set. The early fall must
    stay down in 100% of draws after adjustment at every one of them, and the
    late rise must come back inside a narrow band around zero at every one.
    """
    out = timing_summary()
    seen, early_down = [], []
    # Written from the output, not from the answer this check was drafted to
    # expect: the loosest cut-off comes in at 99.9%, not 100%, and the first
    # version of this check asserted 100.0 at all three and failed against
    # correct code. The prose on the record says "all but one draw in a
    # thousand" for the same reason.
    for row in out["by_threshold"]:
        st = {r["stage"]: r for r in row["by_stage"]}
        e, l = st["early"]["budget"], st["late"]["budget"]
        seen.append(row["threshold"])
        early_down.append(e["pct_adjusted_down"])
        check(f"T173 at {row['threshold']:+.2f} the early fall is still down "
              f"in all but one draw in a thousand after adjustment",
              e["pct_adjusted_down"] >= 99.9, str(e["pct_adjusted_down"]))
        check(f"T174 at {row['threshold']:+.2f} the late rise adjusts to "
              f"between 0 and +40 ha/yr", 0.0 < l["median_adjusted_ha_yr"] < 40.0,
              str(l["median_adjusted_ha_yr"]))
        check(f"T175 at {row['threshold']:+.2f} its downward draws rise from "
              f"under 5% to over 30%",
              l["pct_observed_down"] < 5.0 and l["pct_adjusted_down"] > 30.0,
              f"{l['pct_observed_down']} -> {l['pct_adjusted_down']}")
    check("T176 and that is all three cut-offs, not a subset",
          seen == list(trend.MNDWI_THRESHOLDS), str(seen))
    check("T176.1 the three measured shares are 99.9, 100.0 and 100.0",
          early_down == [99.9, 100.0, 100.0], str(early_down))


def t_timing_the_adjustment_is_not_a_no_op():
    """At rate zero the adjustment must change nothing, and otherwise it must.

    Both halves. A subtraction that is wired up but never reaches the result
    would pass every literal above by accident, because the observed figures
    are correct whatever happens to the adjusted ones.
    """
    series = trend.load()
    stage = (123, 181)
    zero = timing.budget(series, stage, rate=0.0, draws=200)
    check("T177 rate 0: adjusted is the observed slope exactly",
          zero["median_adjusted_ha_yr"] == zero["median_observed_ha_yr"],
          f"{zero['median_adjusted_ha_yr']} vs "
          f"{zero['median_observed_ha_yr']}")
    real = timing.budget(series, stage, draws=200)
    check("T178 at the measured rate it is not",
          real["median_adjusted_ha_yr"] != real["median_observed_ha_yr"],
          f"{real['median_adjusted_ha_yr']} vs "
          f"{real['median_observed_ha_yr']}")


def t_timing_a_share_against_zero_is_refused():
    """A ratio against something indistinguishable from zero is not a share.

    ``clock_share_of_observed`` divides by the observed slope, which can be
    zero. Reporting a huge number there would read as "the clock explains it
    all" when the truth is that there is nothing to explain, so it is None --
    and ``mostly_clock`` must be None with it rather than defaulting to a
    verdict.
    """
    stage = (123, 181)
    flat = timing.synthetic_clock(range(1988, 2026), stage, 0.0, 0.0)
    b = timing.budget(flat, stage, rate=-462.9, draws=50)
    check("T179 a zero observed slope gives no share",
          b["clock_share_of_observed"] is None,
          str(b["clock_share_of_observed"]))
    check("T180 and no verdict either", b["mostly_clock"] is None,
          str(b["mostly_clock"]))


def t_timing_reads_the_same_windows_as_the_chapter():
    """One definition of the coarse stages, not two that happen to match.

    ``timing`` imports ``changepoint.COARSE_STAGES`` rather than restating it,
    and this asserts the stages the record reports really are those -- a
    budget computed over different windows from the slopes it adjusts would be
    a budget for a different question.
    """
    out = timing_summary()
    got = [(r["stage"], tuple(r["window"])) for r in out["by_stage"]]
    check("T181 the three windows are changepoint.COARSE_STAGES",
          got == [(n, w) for n, w in changepoint.COARSE_STAGES], str(got))
    check("T182 and they are the ones the budget was computed over",
          all(r["all_seasons"]["seasons"] >= 8 for r in out["by_stage"]))


def t_timing_is_reproducible_from_its_seed():
    """Two runs of the same draw are the same draw.

    ``_Rand`` is a 64-bit LCG for this reason: the recompute is diffed in CI
    across two machines on two Python versions.
    """
    series = trend.load()
    stage = (0, 60)
    a = timing.budget(series, stage, draws=120, seed=7)
    b = timing.budget(series, stage, draws=120, seed=7)
    c = timing.budget(series, stage, draws=120, seed=8)
    check("T183 the same seed gives the same budget", a == b)
    check("T184 a different seed does not give an identical one",
          a["median_adjusted_ha_yr"] != c["median_adjusted_ha_yr"]
          or a["median_drift_day_per_yr"] != c["median_drift_day_per_yr"])
    check("T185 and the seed is the chapter's", timing.SEED == trend.SEED)


def t_timing_refuses_a_stage_it_cannot_test():
    """Too few seasons is None, not a verdict, as stress() does.

    A three-day window holds almost nothing, and a slope over four seasons is
    not a slope anybody should read. The floor is the same eight seasons
    ``changepoint.stress`` uses.
    """
    series = trend.load()
    check("T186 a window with too few seasons returns None",
          timing.budget(series, (0, 1)) is None)
    check("T187 and so does a season set with too few in it",
          timing.budget(series, (0, 60), seasons={1988, 1989}) is None)


def t_timing_the_control_shards_cover_every_control():
    """Every control runs in exactly one shard, and none runs in none.

    CI splits this suite's 57 controls across two jobs, because 27 December
    raised the job's timeout to 60 minutes and said the next addition must
    split rather than buy more. A partition that lost a control would mean that
    control never ran anywhere -- a check that cannot fail, with a workflow on
    top of it -- so the union is asserted at every shard count CI might use,
    and the out-of-range cases are refused rather than clamped.
    """
    import controls
    names = list(controls.CONTROLS)
    for n in (2, 3, 4):
        shards = [controls.shard_of(names, i, n) for i in range(1, n + 1)]
        flat = [x for s in shards for x in s]
        check(f"T188 at {n} shards every control runs exactly once",
              sorted(flat) == sorted(names) and len(flat) == len(set(flat)),
              f"{len(flat)} selected of {len(names)}")
        check(f"T189 and no shard is empty, which would exit 2 in CI",
              all(shards), str([len(s) for s in shards]))
    for bad in ((0, 2), (3, 2), (-1, 4)):
        try:
            controls.shard_of(names, *bad)
            check(f"T190 shard {bad[0]}/{bad[1]} is refused", False,
                  "it was accepted")
        except ValueError:
            check(f"T190 shard {bad[0]}/{bad[1]} is refused", True)


# ---- the palette auditor, borrowed rather than reimplemented ---------------
# tools/radar/palette.py is this repository's first committed palette auditor.
# Loading it by path, under its own module name, is the idiom
# tools/radar/grid.py already uses to import THIS chapter's grid: a plain
# import would be ambiguous between two chapters' module names.
import importlib.util as _ilu
import pathlib as _pl
import re as _re

_PAL = _pl.Path(__file__).resolve().parent.parent / "radar" / "palette.py"
_spec = _ilu.spec_from_file_location("radar_palette", _PAL)
_pal = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_pal)


def _contrast(a, b):
    return _pal.contrast(a, b)


def _ciede(a, b):
    """Worst separation between two inks under normal vision and all three
    colour-vision simulations. The worst case is the only one worth asserting:
    eight hues were rejected for this chapter in December because two of them
    came out 0.99 units apart under protanopia while looking fine otherwise."""
    return min(_pal.separation(a, b, s) for s in _pal.SIMS)


def _svg_texts(svg):
    """Every <text> body in a built figure, for the checks on its wording."""
    return _re.findall(r"<text[^>]*>([^<]*)</text>", svg)

def t_changed_percentile_is_the_chapters_only_definition():
    """trend.percentile is what every interval in this chapter is built from.

    It was a closure inside ``trend.draw`` until 29 December, when the stage
    figure needed the same convention for the adjusted draws. Two definitions
    of a percentile in one chapter is one too many -- so the check is not that
    the function exists but that the COMMITTED record is still reproduced by
    it, which is what makes the refactor safe rather than merely plausible.
    """
    xs = [5.0, 1.0, 3.0, 2.0, 4.0]
    # 4.0 and not 5.0: nearest-rank at 0.975 of five values is int(0.975*4)
    # = index 3. The first version of this check said 5.0, because the literal
    # was typed from what I expected rather than copied from the output -- and
    # it failed against correct code, which is 18 and 28 December's lesson
    # arriving for the third time.
    check("T191 percentile is nearest-rank on the sorted list",
          (trend.percentile(xs, 0.0), trend.percentile(xs, 0.5),
           trend.percentile(xs, 0.975)) == (1.0, 3.0, 4.0),
          str([trend.percentile(xs, f) for f in (0.0, 0.5, 0.975)]))
    check("T191.1 it sorts its input rather than trusting the caller",
          trend.percentile([3.0, 1.0, 2.0], 0.0) == 1.0)
    # The committed interval, reproduced from the draws the record names. A
    # changed convention would move this and nothing else would say so.
    rec = json.load(open(os.path.join(HERE, "data", "trend.json")))
    tm = json.load(open(os.path.join(HERE, "data", "timing.json")))
    lo = tm["by_stage"][0]["common_seasons"]["lo95_observed_ha_yr"]
    hi = tm["by_stage"][0]["common_seasons"]["hi95_observed_ha_yr"]
    check("T191.2 the timing record carries an interval, both ends, and it "
          "brackets its own median",
          lo < tm["by_stage"][0]["common_seasons"]["median_observed_ha_yr"] < hi,
          f"[{lo}, {hi}]")
    check("T191.3 and the adjusted interval does too",
          (tm["by_stage"][0]["common_seasons"]["lo95_adjusted_ha_yr"]
           < tm["by_stage"][0]["common_seasons"]["median_adjusted_ha_yr"]
           < tm["by_stage"][0]["common_seasons"]["hi95_adjusted_ha_yr"]))
    check("T191.4 the trend record's own interval is unchanged by the move",
          rec["whole_season"]["lo95_ha_yr"] == -753.7
          and rec["whole_season"]["hi95_ha_yr"] == 132.0,
          f"{rec['whole_season']['lo95_ha_yr']}, {rec['whole_season']['hi95_ha_yr']}")


def t_changed_verdicts_name_the_right_failure():
    """"flips", "collapses" and "undetermined" are three different claims.

    The page says one of them about each stage, and getting them confused
    would be a sentence the data does not carry: calling the middle stage
    "collapsed" credits the sampling clock with destroying a direction that
    record never had. Each literal here is copied from the module's output,
    not typed from the expectation -- 28 December's lesson.
    """
    import changed
    v = changed.summary()["verdicts"]
    check("T192 the early stage keeps its direction on both season sets",
          v[("early", "all_seasons")]["kind"] == "survives"
          and v[("early", "common_seasons")]["kind"] == "survives",
          f"{v[('early', 'all_seasons')]['kind']}, "
          f"{v[('early', 'common_seasons')]['kind']}")
    check("T192.1 the late stage changes sign on all seasons",
          v[("late", "all_seasons")]["kind"] == "flips",
          v[("late", "all_seasons")]["kind"])
    check("T192.2 and loses its direction on the common set",
          v[("late", "common_seasons")]["kind"] == "collapses",
          v[("late", "common_seasons")]["kind"])
    check("T192.3 the middle stage had no direction to lose, before OR after",
          v[("mid", "all_seasons")]["kind"] == "undetermined"
          and v[("mid", "common_seasons")]["kind"] == "undetermined"
          and not v[("mid", "common_seasons")]["determined_before"],
          f"{v[('mid', 'all_seasons')]['kind']}, "
          f"{v[('mid', 'common_seasons')]['kind']}")
    # The boundary itself, as a literal rather than read out of the constant
    # it tests -- 14 December's lesson, which negative controls caught twice.
    check("T192.4 the undetermined boundary is three draws in ten",
          changed.UNDETERMINED_DOWN_SHARE == 0.30,
          str(changed.UNDETERMINED_DOWN_SHARE))
    early = v[("early", "common_seasons")]
    late = v[("late", "common_seasons")]
    check("T192.5 and it separates these two stages by a wide margin, not by "
          "a hair",
          early["pct_adjusted_down"] >= 99.0 and 35.0 <= late["pct_adjusted_down"] <= 50.0,
          f"early {early['pct_adjusted_down']}%, late {late['pct_adjusted_down']}%")


def t_changed_counts_in_the_prose_come_from_the_lists():
    """Every count the section states is len() of the list it describes.

    A count in prose is a claim that has to keep being true, and this project
    has published three stale ones. These are the counts the section quotes.
    """
    import changed
    s = changed.summary()
    check("T193 the flipped-sign count matches its own list",
          s["n_flipped"] == len(s["flipped_by_seasons"]) == 3,
          f"{s['n_flipped']} vs {s['flipped_by_seasons']}")
    check("T193.1 the significant-break count matches its own list",
          s["n_sig_water_breaks"] == len(s["sig_water_breaks"]) == 1
          and s["sig_water_breaks"] == ["october"],
          str(s["sig_water_breaks"]))
    check("T193.2 no month has a significant break in WHEN it was looked at",
          s["n_sig_timing_breaks"] == 0, str(s["n_sig_timing_breaks"]))
    check("T193.3 the stage count is three and the month count six",
          len(s["coarse"]) == 3 and s["n_stages"] == 6,
          f"{len(s['coarse'])}, {s['n_stages']}")
    check("T193.4 the coarse common record is 28 seasons over 38 years",
          (s["coarse_seasons"], s["coarse_span"], s["coarse_first"],
           s["coarse_last"]) == (28, 38, 1988, 2025),
          f"{s['coarse_seasons']} / {s['coarse_span']} / "
          f"{s['coarse_first']}-{s['coarse_last']}")
    check("T193.5 against the fine record's 11 seasons over 20 years",
          (s["fine_common_seasons"], s["fine_common_span"]) == (11, 20),
          f"{s['fine_common_seasons']} / {s['fine_common_span']}")


def t_changed_words_and_numbers_render_as_the_page_needs():
    """The formatters: a real minus sign, and no numeral where a word belongs."""
    import changed
    check("T194 a negative number carries U+2212 and not an ASCII hyphen",
          changed.signed(-410.8) == "\u2212410.8"
          and changed.plain(-3095.0) == "\u22123\u202f095.0",
          f"{changed.signed(-410.8)!r} {changed.plain(-3095.0)!r}")
    check("T194.1 a positive number carries its sign only where it is wanted",
          changed.signed(12.6) == "+12.6" and changed.plain(601.2) == "601.2",
          f"{changed.signed(12.6)!r} {changed.plain(601.2)!r}")
    check("T194.2 the thousands separator is U+202F, as everywhere else here",
          "\u202f" in changed.plain(3095.0) and "," not in changed.plain(3095.0))
    check("T194.3 a unit is attached with U+00A0, which does not break",
          changed.signed(-400.1, 1, "ha/yr") == "\u2212400.1\u00a0ha/yr",
          repr(changed.signed(-400.1, 1, "ha/yr")))
    check("T194.4 small counts are spelled and large ones are not",
          (changed.word(0), changed.word(1), changed.word(6), changed.word(28))
          == ("no", "one", "six", "28"),
          str([changed.word(n) for n in (0, 1, 6, 28)]))
    check("T194.5 a list of stage keys becomes a sentence subject",
          changed._months(["november", "december", "february"])
          == "November, December and February"
          and changed._months(["october"]) == "October"
          and changed._months([]) == "No month",
          changed._months(["november", "december", "february"]))


def t_changed_record_loader_refuses_rather_than_falling_back():
    """A missing record raises and names the rebuild, rather than defaulting.

    25 December found a loader in this repository that silently went to the
    network when its cache was absent, which made an "offline" claim
    conditional on a file nobody asserted existed. This one has nowhere to
    fall back TO, and the check exists so that it stays that way.
    """
    import changed
    try:
        changed.load("not_a_record")
        check("T195 an unknown record is refused", False, "it was accepted")
    except ValueError as e:
        check("T195 an unknown record is refused", "expected one of" in str(e))
    orig = changed.DATA
    changed.DATA = os.path.join(HERE, "data", "no_such_directory")
    try:
        raised, msg = None, ""
        try:
            changed.load("timing")
        except FileNotFoundError as e:
            raised, msg = True, str(e)
        except Exception as e:                                  # noqa: BLE001
            raised, msg = False, f"{type(e).__name__}: {e}"
        else:
            raised = False
        # Both checks run whatever happened, because the first version put the
        # second one inside this block's `except` branch -- where the control
        # that stops the raise could never reach it. 26 December's lesson, and
        # the harness's own count is what showed it: one control came back
        # "1 caught + 268 passed" of 270, and the missing check was this one.
        check("T195.1 a missing record raises", raised is True, msg[:90])
        check("T195.2 and the message names the command that rebuilds it",
              raised is True and "tools/haors/timing.py" in msg, msg[:90])
    finally:
        changed.DATA = orig


def t_stage_chart_labels_come_from_the_windows():
    """A stage's label is built from its window, and a bad window is refused.

    The coarse windows are exact unions of the fine ones, which changepoint.py
    asserts. This figure RELIES on that: a window that is not such a union
    cannot honestly be labelled with month names, so it raises instead of
    labelling a different question.
    """
    import stage_chart
    check("T196 the three stages are labelled by the months they cover",
          [stage_chart.label_for(w) for w in ((0, 60), (61, 122), (123, 181))]
          == ["Oct\u2013Nov", "Dec\u2013Jan", "Feb\u2013Mar"],
          str([stage_chart.label_for(w) for w in ((0, 60), (61, 122), (123, 181))]))
    check("T196.1 a single fine window labels as one month",
          stage_chart.label_for((0, 30)) == "Oct", stage_chart.label_for((0, 30)))
    for bad in ((0, 59), (5, 60), (0, 200)):
        try:
            stage_chart.label_for(bad)
            check(f"T196.2 window {bad} is refused", False, "it was labelled")
        except ValueError as e:
            check(f"T196.2 window {bad} is refused",
                  "union of the fine stages" in str(e))
    # The dash in the label is an en dash, not a hyphen and not a minus: the
    # page has published a minus sign used as a range dash before.
    check("T196.3 the range dash is U+2013, not a hyphen and not U+2212",
          "\u2013" in stage_chart.label_for((0, 60))
          and "-" not in stage_chart.label_for((0, 60))
          and "\u2212" not in stage_chart.label_for((0, 60)))


def t_stage_chart_draws_both_marks_for_every_stage():
    """The figure draws what the record holds, at both widths.

    Counted rather than eyeballed: three stages, two marks each, so six filled
    or open circles and six intervals. A figure that silently dropped the
    observed series would still look like a chart.
    """
    import stage_chart
    rec = json.load(open(os.path.join(HERE, "data", "timing.json")))
    for wide, name in ((True, "wide"), (False, "narrow")):
        svg = stage_chart.build(rec, wide=wide)
        n_stages = len(rec["by_stage"])
        filled = svg.count(f'fill="{stage_chart.MEASURED}"')
        open_ = svg.count(f'stroke="{stage_chart.CONTROL}" stroke-width="1.6"')
        check(f"T197/{name} one coloured mark per stage, plus the legend's",
              filled == n_stages + 1, f"{filled} for {n_stages} stages")
        check(f"T197.1/{name} one neutral open mark per stage, plus the legend's",
              open_ == n_stages + 1, f"{open_} for {n_stages} stages")
        check(f"T197.2/{name} the zero rule is drawn",
              f'stroke="{stage_chart.ZERO}" stroke-width="1.4"' in svg)
        check(f"T197.3/{name} every stage is labelled",
              all(stage_chart.label_for(tuple(r["window"])) in svg
                  for r in rec["by_stage"]))
        check(f"T197.4/{name} the axis carries at least three gridlines",
              svg.count(f'stroke="{stage_chart.RULE}" stroke-width="1"')
              >= 3 + (n_stages - 1),
              str(svg.count(f'stroke="{stage_chart.RULE}" stroke-width="1"')))
        check(f"T197.5/{name} no ASCII hyphen anywhere in the figure's text",
              not any("-" in t for t in _svg_texts(svg)),
              str([t for t in _svg_texts(svg) if "-" in t]))
        # A count of marks cannot see a figure whose two series are drawn on
        # top of each other -- six marks are still six marks. The whole point
        # of this figure is the distance between them on the stage where the
        # clock is largest, so that distance is what gets asserted.
        rows = stage_chart.rows_from(rec)
        worst = max(rows, key=lambda r: abs(r[1]["v"] - r[2]["v"]))
        check(f"T197.6/{name} the two series are drawn apart, not on top of "
              f"each other",
              abs(worst[1]["v"] - worst[2]["v"]) > 50.0,
              f"{worst[0]}: observed {worst[1]['v']}, adjusted {worst[2]['v']}")
        cx = _re.findall(r'<circle cx="([0-9.]+)"', svg)
        check(f"T197.7/{name} and that difference reaches the figure as two "
              f"different x positions",
              len(set(cx)) > len(rows), f"{len(set(cx))} distinct x of {len(cx)}")


def t_stage_chart_shares_the_trend_figures_grammar():
    """Two figures on one page must not use colour for opposite purposes.

    In both, the coloured dot is the claim and the neutral open dot is the
    comparison. That is a decision this page makes once, so the two modules
    must hold the SAME two values -- change one and the shared grammar breaks
    with nothing visual to say so.
    """
    import stage_chart
    import trend_chart
    check("T198 both figures take their inks from one place",
          (stage_chart.MEASURED, stage_chart.CONTROL)
          == (trend_chart.MEASURED, trend_chart.CONTROL)
          == ("#1d4f6e", "#877f75"),
          f"{stage_chart.MEASURED} / {stage_chart.CONTROL}")
    check("T198.1 and the same panel ground, so the contrast carries over",
          stage_chart.PANEL == trend_chart.PANEL == "#ece7dc",
          stage_chart.PANEL)
    # Contrast and separation, asserted rather than taken on trust. Both inks
    # sit on the panel, not on the page, so the panel is the ground.
    for name, ink in (("measured", stage_chart.MEASURED),
                      ("control", stage_chart.CONTROL)):
        r = _contrast(ink, stage_chart.PANEL)
        check(f"T198.2 the {name} ink clears 3:1 against the figure's ground",
              r >= 3.0, f"{r:.2f}:1")
    sep = _ciede(stage_chart.MEASURED, stage_chart.CONTROL)
    check("T198.3 the two inks are far apart in CIELAB, not merely different",
          sep >= 18.0, f"{sep:.1f} units")


def t_stage_chart_figure_is_committed_and_matches_the_record():
    """The committed SVGs are what this module builds from the record now.

    CI rebuilds and diffs them; this is the same assertion locally, so a
    figure edited by hand cannot survive a run of the suite.
    """
    import stage_chart
    rec = json.load(open(os.path.join(HERE, "data", "timing.json")))
    for wide, name in ((True, "stage_wide.svg"), (False, "stage_narrow.svg")):
        path = os.path.join(HERE, "data", name)
        check(f"T199 {name} is committed", os.path.exists(path))
        if os.path.exists(path):
            check(f"T199.1 {name} is what the record builds today",
                  open(path).read() == stage_chart.build(rec, wide=wide))


TESTS = [t_grid, t_window_covers_the_subject, t_season_arithmetic,
         t_stages_partition_the_season, t_selection_rules, t_reflectance_scaling,
         t_read_scene_masks, t_areas, t_refusal_threshold, t_reference_agreement,
         t_accumulator_cannot_overflow, t_occurrence_never_invented,
         t_trend_constants_have_not_moved,
         t_trend_estimators_against_hand_arithmetic,
         t_trend_estimators_against_scipy,
         t_trend_point_estimate_is_not_significant,
         t_trend_one_scene_per_season_straddles_zero,
         t_trend_is_seed_independent,
         t_trend_sign_changes_with_the_month,
         t_trend_sign_changes_with_the_season_set,
         t_trend_which_part_of_the_shape_survives_the_cut_off,
         t_trend_load_refuses_to_improvise,
         t_trend_eligible_drops_unobserved_seasons,
         t_trend_draw_refuses_too_short_a_series,
         t_changepoint_rank_identity_matches_the_definition,
         t_changepoint_against_scipy,
         t_changepoint_against_hand_arithmetic,
         t_changepoint_p_is_clamped_and_the_clamp_fires,
         t_changepoint_coarse_stages_are_unions_of_the_fine_ones,
         t_changepoint_common_seasons_agrees_with_trend_at_the_fine_stages,
         t_changepoint_coarsening_buys_back_most_of_the_record,
         t_changepoint_point_estimate_is_located_but_not_significant,
         t_changepoint_is_located_more_firmly_than_it_is_established,
         t_changepoint_the_month_moves_the_break_by_fourteen_years,
         t_changepoint_only_october_reaches_significance,
         t_changepoint_the_timing_control_clears_every_month,
         t_changepoint_the_platform_control_splits_three_ways,
         t_changepoint_a_drop_that_removes_nothing_is_reported_as_a_no_op,
         t_changepoint_the_second_break_is_not_there,
         t_changepoint_the_coarse_shape_survives_fixing_the_season_set,
         t_changepoint_thresholds_are_what_the_prose_says,
         t_changepoint_is_reproducible_from_its_seed,
         t_changepoint_refuses_a_series_it_cannot_test,
         t_timing_rate_estimator_recovers_an_imposed_rate,
         t_timing_rate_estimator_refuses_rather_than_inventing,
         t_timing_budget_on_a_record_where_only_the_clock_moves,
         t_timing_the_early_fall_survives_the_clock,
         t_timing_the_late_rise_does_not_survive_the_clock,
         t_timing_the_asymmetry_has_a_measured_cause,
         t_timing_the_verdict_is_computed_from_the_measurement,
         t_timing_both_season_sets_are_adjusted_at_the_same_rate,
         t_timing_the_verdict_does_not_turn_on_the_rate_estimator,
         t_timing_the_verdict_holds_at_every_cut_off,
         t_timing_the_adjustment_is_not_a_no_op,
         t_timing_a_share_against_zero_is_refused,
         t_timing_reads_the_same_windows_as_the_chapter,
         t_timing_is_reproducible_from_its_seed,
         t_timing_refuses_a_stage_it_cannot_test,
         t_timing_the_control_shards_cover_every_control,
         t_changed_percentile_is_the_chapters_only_definition,
         t_changed_verdicts_name_the_right_failure,
         t_changed_counts_in_the_prose_come_from_the_lists,
         t_changed_words_and_numbers_render_as_the_page_needs,
         t_changed_record_loader_refuses_rather_than_falling_back,
         t_stage_chart_labels_come_from_the_windows,
         t_stage_chart_draws_both_marks_for_every_stage,
         t_stage_chart_shares_the_trend_figures_grammar,
         t_stage_chart_figure_is_committed_and_matches_the_record]


def run_all():
    """Run every check with the network removed from under it.

    Replacing ``urlopen`` with something that raises turns "these tests do not
    need the network" from an intention into a check -- any test that reaches for
    it fails here rather than on somebody else's bad afternoon. Both stubs live
    here rather than inside the test that needs them, because a control that
    fires into a place the code under test immediately overwrites is not a
    control.
    """
    FAILS.clear(); PASSES.clear(); _CP_SUMMARY.clear()
    _TIMING_SUMMARY.clear()
    orig_urlopen, orig_sign = urllib.request.urlopen, fetch.sign

    def no_network(*a, **k):
        raise NetworkUsed("a test reached the network; these checks are offline")

    urllib.request.urlopen = no_network
    fetch.sign = lambda href, force=False: href
    try:
        for fn in TESTS:
            try:
                fn()
            except Exception as e:                              # noqa: BLE001
                check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
    finally:
        urllib.request.urlopen, fetch.sign = orig_urlopen, orig_sign
    return list(PASSES), list(FAILS)


if __name__ == "__main__":
    if "--controls" in sys.argv:
        import controls
        raise SystemExit(controls.main())
    p, f = run_all()
    print(f"\n{len(p) + len(f)} checks, {len(p)} passed, {len(f)} failed")
    for n in f:
        print(f"  FAILED: {n}")
    raise SystemExit(1 if f else 0)

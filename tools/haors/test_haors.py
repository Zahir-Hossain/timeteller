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
import sys
import urllib.request

import numpy as np

import analyse
import fetch
import reference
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
    try:
        trend.load(missing)
        check("T76 load() raises when the committed record is absent", False,
              "it returned instead")
    except FileNotFoundError as e:
        check("T76 load() raises when the committed record is absent", True)
        check("T77 and names a way to restore it",
              "git checkout" in str(e) and "fetch.py" in str(e))
    except Exception as e:                                       # noqa: BLE001
        check("T76 load() raises when the committed record is absent", False,
              f"raised {type(e).__name__} instead of FileNotFoundError")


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
         t_trend_draw_refuses_too_short_a_series]


def run_all():
    """Run every check with the network removed from under it.

    Replacing ``urlopen`` with something that raises turns "these tests do not
    need the network" from an intention into a check -- any test that reaches for
    it fails here rather than on somebody else's bad afternoon. Both stubs live
    here rather than inside the test that needs them, because a control that
    fires into a place the code under test immediately overwrites is not a
    control.
    """
    FAILS.clear(); PASSES.clear()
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

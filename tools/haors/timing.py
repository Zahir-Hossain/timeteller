"""Does the coarse-stage trend survive its own sampling clock? One does, one does not.

27 December's finding was constructive: fixing the month silently fixes the
season set, and coarsening the six 30-day stages into three 60-day ones -- exact
unions, so nothing is reclassified -- takes the seasons observed in every stage
from 11 spanning 2006-2025 to 28 spanning 1988-2025. At that definition the
early season falls and the late season rises, on both season sets, with the
early fall down in 100% of draws. That is the most robust statement chapter
nine's record makes, and `studio/roadmap.md` records that nothing explains it.

This module asks the question that was asked of the fine stages and never of the
coarse ones. ``changepoint.stress`` takes ``field="doy"`` -- the timing control,
which runs every draw's day-of-season through the same test -- and
``changepoint.summary`` applies it to each of ``trend.STAGES``' six windows and
to none of ``COARSE_STAGES``' three. **A 60-day window is twice as much room for
the confound to act in, and the stage whose slope is quoted is the stage whose
clock was never read.**

**Why a clock can manufacture a slope here.** Within one stage of one season the
basin is draining the whole time, so the water area a scene reports depends on
which day of the window the satellite looked. If the day it looked drifts across
the decades -- because which scenes exist and which pass cloud screening is not
constant -- then a record of area against season carries a record of the drift,
at a rate of exchange this archive can measure.

**The budget.** Three numbers per stage, each measured rather than assumed:

1. ``rate``, ha/day: how much area a day of the window costs, estimated
   *within* seasons -- the median over seasons of the Sen slope of area on
   day-of-season, using only the seasons holding scenes on two or more distinct
   days. Pooling across seasons instead mixes the drawdown with between-season
   variation, and on the early stage the two differ by 43%; the pooled figure is
   reported beside it so the conclusion can be read against both.
2. ``drift``, day/yr: the Sen slope of the drawn scenes' day-of-season against
   season, per draw, from the same draws as the area slope -- not from the
   seasonal mean, because what biases a draw is the timing of the scenes that
   draw actually chose.
3. ``manufactured = rate * drift``, ha/yr: the slope the clock alone accounts
   for. Subtracted from the observed slope per draw, this gives ``adjusted``.

**The answer, and the two halves of it point opposite ways.**

- **The early fall survives.** The clock accounts for -14.7 of -622.1 ha/yr over
  all seasons and -12.6 of -410.8 on the common set: 2.4% and 3.1%. Adjusted, it
  is still down in 100% of draws at the default cut-off, and in all but one draw
  in a thousand at the loosest (99.9%). *That last figure is here because the
  check written for it asserted 100% at all three and failed against correct
  code; the literal now comes from the output.*
- **The late rise does not.** The clock manufactures +181.5 ha/yr against an
  observed +123.6 -- *more than the whole effect* -- and the adjusted slope goes
  to -40.4 ha/yr, down in 76.0% of draws where the observed one was down in
  6.4%. On the common set +193.7 becomes +12.6, down in 42.4%, which is to say
  indistinguishable from zero. At all three cut-offs the adjusted late slope
  lands between +14 and +33 ha/yr and its share of downward draws rises from
  1-3% to 35-42%.

The asymmetry has a plain cause and the two factors compound. February and March
are where the drawdown is steepest -- **-462.9 ha/day against the early stage's
-150.7** -- so the same few days of drift buy three times the area there. And
the drift is four times larger: **-0.392 day/yr late against +0.098 early**.

**So: "the early season falls" stands and is strengthened, and "the late season
rises" should not be reported from this archive.** Neither sentence is on a
published page -- chapter nine has carried no new section since 26 December,
pending founder item 1g -- so no published figure moves. What moves is the
record.

**What this is not.** It is a first-order correction, not a removal, and three
limits are published with it rather than under it:

- One rate per stage is applied to every season, and the rate varies between
  seasons. The spread is reported.
- The rate is estimated from the same scenes whose slope is being adjusted, so
  the adjustment is not independent of the thing it adjusts.
- A linear exchange over a 60-day window of a drawdown that is not linear is an
  approximation, and the mid stage -- the one whose slope is near zero
  throughout -- is also the one whose rate is not stably signed across the three
  cut-offs, which is the honest sign that a single rate does not describe it.

And it says nothing whatever about whether this basin's late season has changed.
It says this archive cannot report that it has, once its own clock is paid for.

Nothing here reads imagery or touches the network. Every figure comes from
``cache/series.json`` through ``trend.load``, and the only dependency is the
standard library, so the whole thing recomputes on a machine with no GDAL and no
numpy.
"""
import collections
import os
import statistics

import changepoint
import trend

HERE = os.path.dirname(os.path.abspath(__file__))

DRAWS = changepoint.STAGE_DRAWS
SEED = trend.SEED

HA_PER_KM2 = trend.HA_PER_KM2
SLOPE_DP = trend.SLOPE_DP
PCT_DP = changepoint.PCT_DP
RATE_DP = 1
DRIFT_DP = 4

# A season contributes to the rate only if it holds scenes on two or more
# DISTINCT days of the window -- two scenes on one day give no slope, and
# sen_slope raises rather than inventing one. Held here so a control can move it.
MIN_DISTINCT_DAYS = 2

# What counts as "the clock accounts for most of it". A manufactured slope at or
# above this share of the observed one means the observed slope may not be about
# the basin at all. 0.5 rather than 1.0 because a confound carrying half an
# effect has already made that effect unreportable, and because the late stage
# comes in above 1.0 anyway, so the verdict does not turn on where this sits.
MOSTLY_CLOCK = 0.5


def rate_per_day(series, stage, threshold=trend.DEFAULT_THRESHOLD,
                 seasons=None, min_days=MIN_DISTINCT_DAYS):
    """How much water area a day of this window costs, in ha/day.

    The median over seasons of the Sen slope of area on day-of-season, taken
    *within* each season so the drawdown is not confounded with between-season
    variation. Returns None where no season qualifies.
    """
    key = trend.area_key(threshold)
    elig = trend.eligible(series, threshold, stage, seasons)
    per = []
    for rows in elig.values():
        if len({r["doy"] for r in rows}) < min_days:
            continue
        per.append(trend.sen_slope([r[key] for r in rows],
                                   [r["doy"] for r in rows]) * HA_PER_KM2)
    if not per:
        return None
    return {
        "ha_per_day": round(statistics.median(per), RATE_DP),
        "seasons_used": len(per),
        "lo": round(min(per), RATE_DP),
        "hi": round(max(per), RATE_DP),
        # The pooled estimate, reported so the conclusion can be read against
        # both. It is NOT used in the budget: pooling mixes the within-season
        # drawdown with between-season variation.
        "pooled_ha_per_day": round(
            trend.sen_slope([r[key] for rows in elig.values() for r in rows],
                            [r["doy"] for rows in elig.values() for r in rows])
            * HA_PER_KM2, RATE_DP),
    }


def budget(series, stage, threshold=trend.DEFAULT_THRESHOLD, seasons=None,
           draws=DRAWS, seed=SEED, rate=None):
    """Observed, manufactured and adjusted slope for one stage, per draw.

    One scene per season, ``draws`` times, on the same generator and seed the
    rest of this chapter uses. Each draw yields an area slope and a
    day-of-season slope over the same drawn scenes; the second times ``rate``
    is what the clock accounts for, and the difference is what is left.

    ``rate`` may be supplied to hold the exchange rate fixed across season sets;
    by default it is measured on the same stage and season set.
    """
    elig = trend.eligible(series, threshold, stage, seasons)
    ss = sorted(elig)
    if len(ss) < 8:
        return None
    if rate is None:
        measured = rate_per_day(series, stage, threshold, seasons)
        if measured is None:
            return None
        rate = measured["ha_per_day"]
    key = trend.area_key(threshold)
    rnd = trend._Rand(seed)
    observed, drift, adjusted = [], [], []
    for _ in range(draws):
        pick = [rnd.choice(elig[s]) for s in ss]
        obs = trend.sen_slope([r[key] for r in pick], ss) * HA_PER_KM2
        dft = trend.sen_slope([float(r["doy"]) for r in pick], ss)
        observed.append(obs)
        drift.append(dft)
        adjusted.append(obs - rate * dft)
    med_drift = statistics.median(drift)
    med_obs = statistics.median(observed)
    manufactured = rate * med_drift
    # The share of the observed slope the clock accounts for. Undefined when the
    # observed slope is zero, and reported as None rather than as a large number
    # -- a ratio against something indistinguishable from zero is not a share.
    share = abs(manufactured) / abs(med_obs) if med_obs else None
    return {
        "seasons": len(ss),
        "first_season": ss[0],
        "last_season": ss[-1],
        "draws": draws,
        "rate_ha_per_day": round(rate, RATE_DP),
        "median_drift_day_per_yr": round(med_drift, DRIFT_DP),
        "median_observed_ha_yr": round(med_obs, SLOPE_DP),
        # The 2.5 and 97.5 percentiles of the draws, on the same nearest-rank
        # convention as every other interval in this chapter -- literally the
        # same function, trend.percentile, because two definitions of a
        # percentile in one chapter is one too many. Added 29 December so the
        # page figure can draw the spread rather than only the median: a chart
        # of three point estimates against a zero rule would be an argument
        # about signs with its uncertainty left off, and the whole finding here
        # is that one of these stages has no determined direction left.
        "lo95_observed_ha_yr": round(trend.percentile(observed, 0.025), SLOPE_DP),
        "hi95_observed_ha_yr": round(trend.percentile(observed, 0.975), SLOPE_DP),
        "pct_observed_down": round(100.0 * sum(1 for v in observed if v < 0)
                                   / draws, PCT_DP),
        "manufactured_ha_yr": round(manufactured, SLOPE_DP),
        "median_adjusted_ha_yr": round(statistics.median(adjusted), SLOPE_DP),
        "lo95_adjusted_ha_yr": round(trend.percentile(adjusted, 0.025), SLOPE_DP),
        "hi95_adjusted_ha_yr": round(trend.percentile(adjusted, 0.975), SLOPE_DP),
        "pct_adjusted_down": round(100.0 * sum(1 for v in adjusted if v < 0)
                                   / draws, PCT_DP),
        "clock_share_of_observed": (None if share is None
                                    else round(share, 3)),
        "mostly_clock": (None if share is None else share >= MOSTLY_CLOCK),
        # Does the sign of the median survive paying for the clock? Reported
        # beside the share because "the sign flips" and "the slope is
        # indistinguishable from zero" are the same fact, as trend.py says of
        # its own unstable months.
        "sign_survives": (med_obs > 0) == (statistics.median(adjusted) > 0),
    }


def synthetic_clock(seasons, stage, rate_ha_day, drift_day_yr, base_km2=500.0,
                    day0=None, per_season=1, spacing=8):
    """A record in which NOTHING happens but the clock, for a positive control.

    Area is a function of day-of-season alone, at ``rate_ha_day``, and the day
    each season's scenes fall on drifts by ``drift_day_yr``. There is no trend
    in the basin at all, so an honest instrument must report an observed slope
    of about ``rate * drift`` and an adjusted slope of about zero. Days are
    rounded to whole days, as the archive's own are.

    ``per_season`` places that many scenes ``spacing`` days apart, which is what
    gives ``rate_per_day`` something to recover: with one scene a season no
    season holds two distinct days, and the rate is correctly refused rather
    than invented. Both cases are controls and both are exercised in the suite.
    """
    lo, hi = stage
    mid = day0 if day0 is not None else (lo + hi) // 2
    rows = []
    for i, season in enumerate(sorted(seasons)):
        for k in range(per_season):
            doy = int(round(mid + drift_day_yr * i + k * spacing))
            doy = max(lo, min(hi, doy))
            km2 = base_km2 + (rate_ha_day / HA_PER_KM2) * (doy - mid)
            row = {"id": f"SYN_{season}_{k}", "date": f"{season}-01-01",
                   "season": season, "doy": doy, "platform": "synthetic",
                   "slc_off": False, "cloud": 0.0, "observed_km2": 4789.25,
                   "valid_pct": 100.0}
            for th in trend.MNDWI_THRESHOLDS:
                row[trend.area_key(th)] = km2
                row[f"water_pct@{th:+.2f}"] = 100.0 * km2 / 4789.25
            rows.append(row)
    return rows


def summary(series=None):
    """Everything the record quotes, computed from the committed series."""
    if series is None:
        series = trend.load()
    common = set(changepoint.common_seasons(series))

    stages = []
    for name, window in changepoint.COARSE_STAGES:
        measured = rate_per_day(series, window)
        # The SAME rate on both season sets, so that the only thing differing
        # between the two rows is the season set -- which is the comparison
        # 27 December's finding rests on. A rate re-measured per set would make
        # the two rows differ in two ways at once.
        rate = measured["ha_per_day"] if measured else None
        stages.append({
            "stage": name,
            "window": list(window),
            "rate": measured,
            "all_seasons": budget(series, window, rate=rate),
            "common_seasons": budget(series, window, seasons=common,
                                     rate=rate),
        })

    # Across the three cut-offs, on the common set, because a verdict that holds
    # at one threshold and not the others is a verdict about the threshold.
    by_threshold = []
    for th in trend.MNDWI_THRESHOLDS:
        rows = []
        for name, window in changepoint.COARSE_STAGES:
            measured = rate_per_day(series, window, threshold=th)
            rows.append({
                "stage": name,
                "rate_ha_per_day": (measured["ha_per_day"] if measured
                                    else None),
                "budget": budget(series, window, threshold=th, seasons=common,
                                 rate=(measured["ha_per_day"] if measured
                                       else None)),
            })
        by_threshold.append({"threshold": th, "by_stage": rows})

    # Which stages the clock accounts for most of, and which survive it. Built
    # from the measurement rather than named, so the record cannot go stale.
    survives, does_not = [], []
    for row in stages:
        b = row["all_seasons"]
        if not b:
            continue
        (does_not if b["mostly_clock"] else survives).append(row["stage"])

    return {
        "scenes": len(series),
        "threshold": trend.DEFAULT_THRESHOLD,
        "draws": DRAWS,
        "seed": SEED,
        "min_distinct_days": MIN_DISTINCT_DAYS,
        "mostly_clock_share": MOSTLY_CLOCK,
        "common_seasons": len(common),
        "by_stage": stages,
        "by_threshold": by_threshold,
        "stages_surviving_the_clock": survives,
        "stages_mostly_clock": does_not,
    }


def main():
    import json
    out = summary()
    path = os.path.join(HERE, "data", "timing.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w"), indent=1)
    print(f"wrote {path}")
    print(f"  {out['scenes']} scenes, {out['common_seasons']} common seasons, "
          f"{out['draws']} draws, seed {out['seed']}")
    for row in out["by_stage"]:
        r = row["rate"]
        print(f"\n  {row['stage']} (days {row['window'][0]}-{row['window'][1]}): "
              f"rate {r['ha_per_day']:+.1f} ha/day from {r['seasons_used']} "
              f"seasons [{r['lo']:+.1f}, {r['hi']:+.1f}], "
              f"pooled {r['pooled_ha_per_day']:+.1f}")
        for label in ("all_seasons", "common_seasons"):
            b = row[label]
            if not b:
                print(f"    {label:14s} too few seasons")
                continue
            share = ("n/a" if b["clock_share_of_observed"] is None
                     else f"{100 * b['clock_share_of_observed']:.0f}%")
            print(f"    {label:14s} {b['seasons']:2d} seasons  "
                  f"observed {b['median_observed_ha_yr']:+8.1f} "
                  f"({b['pct_observed_down']:5.1f}% down)  "
                  f"drift {b['median_drift_day_per_yr']:+.4f} d/yr  "
                  f"clock {b['manufactured_ha_yr']:+8.1f} ({share})  "
                  f"adjusted {b['median_adjusted_ha_yr']:+8.1f} "
                  f"({b['pct_adjusted_down']:5.1f}% down)")
    print(f"\n  survives the clock: {out['stages_surviving_the_clock']}; "
          f"mostly clock: {out['stages_mostly_clock']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

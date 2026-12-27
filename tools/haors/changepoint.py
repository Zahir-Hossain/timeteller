"""Where does this basin's record break, and does the break survive what the slope did not?

``trend.py`` asked whether forty seasons of water area carry a trend, and found
that three sampling choices each move the slope by more than the slope: which
scene within a season, which month of the drawdown, and -- silently, underneath
the second -- which seasons. This module asks the next question down, because the
study it answers asks it too.

**Aziz et al. 2026** report, for Hakaluki Haor inside this window, not only a
Sen's slope but **change points near 2004-05 and 2015**, with post-2015 recovery
attributed to government re-excavation of beels and canals. A change point is a
different claim from a slope -- a step rather than a ramp -- and there is no
reason to assume it fails in the same way. It might be the more robust statistic:
a step is a comparison of two halves of a record, where a slope is a weighted
average over a draw whose scene timing this archive cannot control.

So this module runs **Pettitt's test** over the same committed record, through
the same three choices, and adds two controls the slope work did not need.

**What it found, in one line.** The break is located far more consistently than
the slope is signed, it is almost always a step *down*, and it is not
significant -- except in one stage, whose significance then turns out to rest on
the series being long rather than on the stage being special.

**The instrument.** Pettitt's statistic is the maximum over split points of
``|U(t)|``, where ``U(t)`` is the Mann-Whitney sum of signs between the first t
values and the rest. It is computed here from the **rank identity**
``U(t) = 2 * sum(ranks[:t]) - t * (n + 1)`` with midranks for ties, which is
O(n log n) against the O(n^3) double loop -- and the suite checks the two against
each other on the committed series and on random series with ties forced, where
they agree exactly. ``K`` and the split index come straight out of that; the
p-value is Pettitt's own approximation, which is one-sided-conservative for small
p and is clamped at 1 because it exceeds it for large K-to-n ratios.

**Two controls, because a break is easier to fake than a slope.**

1. *The timing control.* Every draw's day-of-season is run through the same test
   as its water area. If a stage's water break were really a break in when the
   satellite happened to look, the timing series would break in the same place.
   None of the six stages shows a significant timing break and October's falls
   fourteen years from its water break, so the water breaks are not that.
2. *The platform control.* Each Landsat platform is dropped from the record
   entirely and the question re-asked, the way the radar chapter tested its
   fading reference. The break's **location and direction survive every drop**;
   its **significance does not survive any of them**, because every drop also
   shortens the series and Pettitt's p falls steeply with n. That is reported as
   a limit on the significance, not as a platform effect.

**And one constructive finding, which is why this module is not only negative.**
``trend.py`` paid for fixing the month by losing most of the record: only 11 of
40 seasons hold a cloud-free scene in each of its six 30-day windows, and those
eleven span 2006-2025. **Coarsening the stage definition to three 60-day windows
takes the common set to 28 seasons spanning 1988-2025** -- so the third choice
largely stops biting, and the seasonal shape can be read on a 38-year common set
instead of a 20-year one. At that definition the shape is the same one
``trend.py`` called the reproducible part, and its signs no longer flip when the
season set is fixed: **early season down, late season up, the middle
indistinguishable from zero.**

> **28 December: half of that last sentence did not survive being checked, and
> the check was the one this module never ran on these windows.** ``stress``
> takes ``field="doy"`` -- the timing control -- and ``summary`` applies it to
> each of ``trend.STAGES``' six fine windows and to none of the three coarse
> ones whose slopes the paragraph above quotes. ``timing.py`` pays for that
> clock and finds the two halves point opposite ways: **the early fall survives
> it** (the clock accounts for 2.4% of -622.1 ha/yr) **and the late rise does
> not** (the clock manufactures +181.5 ha/yr against an observed +123.6, which
> is more than the whole of it, and the adjusted slope changes sign). February
> and March are where the drawdown is steepest and where the drift is largest,
> and the budget is their product. **So "late season up" should not be read off
> this module**; the early fall is the finding that stands, and it stands
> harder than it did. ``timeteller/sampling-clock.md``.

Nothing here reads imagery or touches the network. Every figure comes from
``cache/series.json`` through ``trend.load``, and the only dependency is the
standard library.
"""
import collections
import math
import os
import statistics

import trend

HERE = os.path.dirname(os.path.abspath(__file__))

# Three 60-day windows against trend.STAGES' six 30-day ones. The boundaries are
# the existing ones merged in pairs, so the coarse stages are unions of the fine
# ones and nothing is reclassified -- asserted in the suite, because a "coarser"
# definition that moved a boundary would be a different question wearing the same
# name.
COARSE_STAGES = (("early", (0, 60)),      # october + november
                 ("mid", (61, 122)),      # december + january
                 ("late", (123, 181)))    # february + march

DRAWS = 4000
STAGE_DRAWS = 1500
SEED = trend.SEED

HA_PER_KM2 = trend.HA_PER_KM2
SLOPE_DP = trend.SLOPE_DP
PCT_DP = 1

# Pettitt's p exceeds 1 for a large K against a short series, so it is clamped.
# The clamp is a property of the approximation, not of the data, and the suite
# asserts that it fires -- an unclamped value above 1 printed as a probability
# would be a nonsense a reader could not check.
P_MAX = 1.0

# The significance level, and what counts as "in most draws". Both are held
# here rather than written as literals at the three places that use them: a
# threshold deciding how loudly a result speaks belongs in one file, and a
# literal buried in a comprehension is a threshold no negative control can
# reach.
ALPHA = 0.05
MOST_DRAWS_PCT = 50.0


def ranks(xs):
    """Midranks, 1-based. Ties share the mean of the positions they occupy."""
    n = len(xs)
    order = sorted(range(n), key=lambda i: xs[i])
    out = [0.0] * n
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2.0 + 1
        i = j + 1
    return out


def pettitt_u(xs):
    """``U(t)`` for every split t = 1 .. n-1, from the rank identity.

    ``U(t) = sum_{i<=t} sum_{j>t} sgn(x_i - x_j)``, which equals
    ``2 * sum(ranks[:t]) - t * (n + 1)``. The suite checks this against the
    definition's own double loop rather than taking the algebra on trust.
    """
    n = len(xs)
    if n < 2:
        raise ValueError("Pettitt's test needs at least two values")
    r = ranks(xs)
    out, run = [], 0.0
    for t in range(1, n):
        run += r[t - 1]
        out.append(2.0 * run - t * (n + 1))
    return out


def pettitt(xs):
    """(K, split, p) -- Pettitt's statistic, the split before which it falls, p.

    ``split`` is a count, not an index: the break is taken to fall *after* the
    ``split``-th value, so ``xs[:split]`` and ``xs[split:]`` are the two
    segments. Ties in |U| take the earliest split, which is arbitrary and is why
    the modal split across a resample is reported rather than any single one.
    """
    u = pettitt_u(xs)
    k = max(range(len(u)), key=lambda i: abs(u[i]))
    kk = abs(u[k])
    n = len(xs)
    p = 2.0 * math.exp(-6.0 * kk * kk / (n ** 3 + n ** 2))
    return kk, k + 1, min(P_MAX, p)


def step(xs, split):
    """The change in mean across a split, in the series' own units.

    Pettitt locates a step and says nothing about its direction, so the
    direction is measured separately and reported beside it.
    """
    return statistics.mean(xs[split:]) - statistics.mean(xs[:split])


def common_seasons(series, stages=COARSE_STAGES):
    """Seasons holding at least one accepted scene in EVERY given stage.

    ``trend.common_seasons`` is this function at ``trend.STAGES``; the suite
    asserts the two agree there, so coarsening is a change of argument rather
    than a second implementation of the same idea.
    """
    bys = trend.by_season(series)
    out = set(bys)
    for _, window in stages:
        out &= {s for s, rows in bys.items()
                if any(window[0] <= r["doy"] <= window[1] for r in rows)}
    return sorted(out)


def stress(series, threshold=trend.DEFAULT_THRESHOLD, stage=None, seasons=None,
           draws=DRAWS, seed=SEED, field=None):
    """Resample one scene per season and describe where the record breaks.

    ``field`` names the per-scene quantity to test; the default is the water
    area at ``threshold``, and ``"doy"`` is the timing control. Returns the modal
    break season and how often it wins, the interval of break seasons, the share
    of draws reaching p < 0.05, the share whose step is downward, and the median
    Sen slope beside it so the two statistics can be read together.
    """
    elig = trend.eligible(series, threshold, stage, seasons)
    ss = sorted(elig)
    if len(ss) < 8:
        return None
    key = field or trend.area_key(threshold)
    rnd = trend._Rand(seed)
    breaks, ps, steps, slopes = [], [], [], []
    for _ in range(draws):
        pick = [rnd.choice(elig[s]) for s in ss]
        xs = [r[key] for r in pick]
        _, split, p = pettitt(xs)
        breaks.append(ss[split - 1])
        ps.append(p)
        steps.append(step(xs, split))
        slopes.append(trend.sen_slope(xs, ss) * HA_PER_KM2)
    counted = collections.Counter(breaks)
    modal, modal_n = counted.most_common(1)[0]
    ordered = sorted(breaks)
    return {
        "seasons": len(ss),
        "first_season": ss[0],
        "last_season": ss[-1],
        "span_years": ss[-1] - ss[0] + 1,
        "draws": draws,
        "modal_break": modal,
        "modal_break_pct": round(100.0 * modal_n / draws, PCT_DP),
        "median_break": int(statistics.median(breaks)),
        "lo95_break": ordered[int(0.025 * (draws - 1))],
        "hi95_break": ordered[int(0.975 * (draws - 1))],
        "pct_significant": round(100.0 * sum(1 for p in ps if p < ALPHA)
                                 / draws, PCT_DP),
        "median_p": round(statistics.median(ps), 3),
        "pct_step_down": round(100.0 * sum(1 for d in steps if d < 0)
                               / draws, PCT_DP),
        "median_step_km2": round(statistics.median(steps), 1),
        "median_slope_ha_yr": round(statistics.median(slopes), SLOPE_DP),
    }


def point_estimate(series, threshold=trend.DEFAULT_THRESHOLD):
    """Pettitt on the per-season median series -- no draw, every scene used."""
    key = trend.area_key(threshold)
    bys = trend.by_season(series)
    ss = sorted(bys)
    xs = [statistics.median(r[key] for r in bys[s]) for s in ss]
    kk, split, p = pettitt(xs)
    return {
        "seasons": len(ss),
        "k": kk,
        "break_after_season": ss[split - 1],
        "p": round(p, 4),
        "significant": p < ALPHA,
        "mean_before_km2": round(statistics.mean(xs[:split]), 1),
        "mean_after_km2": round(statistics.mean(xs[split:]), 1),
        "step_km2": round(step(xs, split), 1),
    }


def segmented(series, threshold=trend.DEFAULT_THRESHOLD, min_seasons=8):
    """Split at the first break and ask each half for a second one.

    The reference reports TWO change points. Pettitt finds one, so the usual
    move is to recurse -- and the usual caveat applies and is stated on the
    page: a second test chosen by the first test's answer is not a second
    independent test, and no multiplicity correction is offered here because
    this record does not reach significance in either half anyway.
    """
    key = trend.area_key(threshold)
    bys = trend.by_season(series)
    ss = sorted(bys)
    xs = [statistics.median(r[key] for r in bys[s]) for s in ss]
    _, split, _ = pettitt(xs)
    out = []
    for label, lo, hi in (("before", 0, split), ("after", split, len(xs))):
        seg, segs = xs[lo:hi], ss[lo:hi]
        if len(seg) < min_seasons:
            out.append({"half": label, "seasons": len(seg), "result": None})
            continue
        kk, s2, p = pettitt(seg)
        out.append({"half": label, "seasons": len(seg),
                    "first_season": segs[0], "last_season": segs[-1],
                    "result": {"break_after_season": segs[s2 - 1],
                               "p": round(p, 4), "significant": p < ALPHA,
                               "step_km2": round(step(seg, s2), 1)}})
    return out


def platform_control(series, stage, threshold=trend.DEFAULT_THRESHOLD,
                     draws=STAGE_DRAWS):
    """Drop each platform entirely and re-ask, with the series length reported.

    The length is the point. Dropping a platform from a 39-year Landsat record
    does not merely remove scenes, it removes *seasons*, and Pettitt's p falls
    steeply with n -- so a significance that does not survive a drop may be
    telling you about the record's length rather than about the platform.
    """
    def in_window(rows):
        return [r for r in rows if stage[0] <= r["doy"] <= stage[1]]

    base_scenes = in_window(series)
    base_seasons = {r["season"] for r in base_scenes}

    rows = {"all platforms": series}
    for plat in sorted({r["platform"] for r in series}):
        rows[f"without {plat}"] = [r for r in series if r["platform"] != plat]
    out = []
    for label, subset in rows.items():
        kept = in_window(subset)
        # A variant that removes no scene from the window under test is a
        # control that cannot fail, and it is invisible unless it is counted:
        # Landsat 4 flies in this record but not in October, so dropping it
        # reproduces the baseline exactly. Report the cost of every drop.
        out.append({
            "variant": label,
            "scenes_dropped": len(base_scenes) - len(kept),
            "seasons_lost": len(base_seasons
                                - {r["season"] for r in kept}),
            "no_op": len(kept) == len(base_scenes),
            "result": stress(subset, threshold, stage, draws=draws),
        })
    return out


def summary(series=None):
    """Everything the record quotes, computed from the committed series."""
    if series is None:
        series = trend.load()
    fine_common = trend.common_seasons(series)
    coarse_common = common_seasons(series)

    coarse = []
    for name, window in COARSE_STAGES:
        coarse.append({
            "stage": name, "window": list(window),
            "all_seasons": stress(series, stage=window, draws=STAGE_DRAWS),
            "common_seasons": stress(series, stage=window,
                                     seasons=set(coarse_common),
                                     draws=STAGE_DRAWS),
        })

    fine = []
    for name, window in trend.STAGES:
        fine.append({
            "stage": name, "window": list(window),
            "water": stress(series, stage=window, draws=STAGE_DRAWS),
            "timing": stress(series, stage=window, draws=STAGE_DRAWS,
                             field="doy"),
        })

    # Which coarse stages keep the sign of their step when the season set is
    # fixed, and which do not -- reported with how near zero the unstable ones
    # sit, exactly as trend.py reports its unstable months, because "the sign
    # flips" and "the slope is indistinguishable from zero" are the same fact.
    stable, unstable = [], []
    for row in coarse:
        a, b = row["all_seasons"], row["common_seasons"]
        if not (a and b):
            continue
        same = (a["median_slope_ha_yr"] > 0) == (b["median_slope_ha_yr"] > 0)
        (stable if same else unstable).append(row["stage"])
    unstable_max = max(
        (abs(v) for row in coarse if row["stage"] in unstable
         for v in (row["all_seasons"]["median_slope_ha_yr"],
                   row["common_seasons"]["median_slope_ha_yr"])),
        default=0.0)

    sig_fine = [r["stage"] for r in fine
                if r["water"] and r["water"]["pct_significant"] >= MOST_DRAWS_PCT]
    timing_sig = [r["stage"] for r in fine
                  if r["timing"] and r["timing"]["pct_significant"] >= MOST_DRAWS_PCT]

    return {
        "scenes": len(series),
        "seasons": len(trend.by_season(series)),
        "threshold": trend.DEFAULT_THRESHOLD,
        "draws": DRAWS,
        "stage_draws": STAGE_DRAWS,
        "seed": SEED,
        "point_estimate": point_estimate(series),
        "whole_season": stress(series, draws=DRAWS),
        "segmented": segmented(series),
        "by_stage_fine": fine,
        "stages_with_significant_water_break": sig_fine,
        "stages_with_significant_timing_break": timing_sig,
        "platform_control_stage": trend.STAGES[0][0],
        "platform_control": platform_control(series, trend.STAGES[0][1]),
        "fine_common_seasons": len(fine_common),
        "fine_common_span_years": fine_common[-1] - fine_common[0] + 1,
        "coarse_common_seasons": len(coarse_common),
        "coarse_common_first": coarse_common[0],
        "coarse_common_last": coarse_common[-1],
        "coarse_common_span_years": coarse_common[-1] - coarse_common[0] + 1,
        "by_stage_coarse": coarse,
        "coarse_stages_sign_stable": stable,
        "coarse_stages_sign_unstable": unstable,
        "unstable_coarse_max_abs_ha_yr": round(unstable_max, SLOPE_DP),
    }


def main():
    import json
    out = summary()
    path = os.path.join(HERE, "data", "changepoint.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w"), indent=1)
    print(f"wrote {path}")

    pe = out["point_estimate"]
    print(f"  point estimate ({pe['seasons']} seasons): break after season "
          f"{pe['break_after_season']}, K={pe['k']:.0f}, p={pe['p']:.4f}, "
          f"step {pe['step_km2']:+.1f} km2 "
          f"({pe['mean_before_km2']:.1f} -> {pe['mean_after_km2']:.1f})")
    w = out["whole_season"]
    print(f"  one scene per season, {w['draws']} draws: modal break "
          f"{w['modal_break']} in {w['modal_break_pct']}% of draws, "
          f"95% [{w['lo95_break']}, {w['hi95_break']}], "
          f"step down in {w['pct_step_down']}%, "
          f"p<0.05 in {w['pct_significant']}%")
    print("  segmented: " + "; ".join(
        f"{h['half']} n={h['seasons']}" + ("" if h["result"] is None else
        f" break after {h['result']['break_after_season']} p={h['result']['p']:.4f}")
        for h in out["segmented"]))
    print("  by month -- water break / timing control:")
    for r in out["by_stage_fine"]:
        if not r["water"]:
            continue
        wt, tm = r["water"], r["timing"]
        print(f"    {r['stage']:9s} n={wt['seasons']:2d}  water {wt['modal_break']} "
              f"({wt['modal_break_pct']:4.1f}%) sig {wt['pct_significant']:5.1f}% "
              f"down {wt['pct_step_down']:5.1f}%  |  timing {tm['modal_break']} "
              f"sig {tm['pct_significant']:4.1f}%")
    print(f"  stages whose water break is significant in most draws: "
          f"{out['stages_with_significant_water_break']}")
    print(f"  stages whose TIMING break is: "
          f"{out['stages_with_significant_timing_break']}")
    print(f"  platform control on the {out['platform_control_stage']} window:")
    for v in out["platform_control"]:
        r = v["result"]
        if r is None:
            print(f"    {v['variant']:22s} too few seasons")
            continue
        print(f"    {v['variant']:22s} -{v['scenes_dropped']:2d} scenes "
              f"-{v['seasons_lost']:2d} seasons  n={r['seasons']:2d} "
              f"{r['first_season']}..{r['last_season']}  break {r['modal_break']} "
              f"({r['modal_break_pct']:5.1f}%)  sig {r['pct_significant']:5.1f}%  "
              f"down {r['pct_step_down']:5.1f}%  slope "
              f"{r['median_slope_ha_yr']:+.1f}"
              f"{'   [NO-OP]' if v['no_op'] else ''}")
    print(f"  common season set: {out['fine_common_seasons']} seasons over "
          f"{out['fine_common_span_years']} years at six 30-day windows, "
          f"{out['coarse_common_seasons']} over "
          f"{out['coarse_common_span_years']} at three 60-day windows "
          f"({out['coarse_common_first']}..{out['coarse_common_last']})")
    print("  coarse stages -- all seasons / common set:")
    for row in out["by_stage_coarse"]:
        a, b = row["all_seasons"], row["common_seasons"]
        print(f"    {row['stage']:6s} slope {a['median_slope_ha_yr']:+8.1f} / "
              f"{b['median_slope_ha_yr']:+8.1f} ha/yr   break "
              f"{a['modal_break']} / {b['modal_break']}   sig "
              f"{a['pct_significant']:5.1f}% / {b['pct_significant']:5.1f}%   "
              f"down {a['pct_step_down']:5.1f}% / {b['pct_step_down']:5.1f}%")
    print(f"  sign survives fixing the season set: "
          f"{out['coarse_stages_sign_stable']}; does not: "
          f"{out['coarse_stages_sign_unstable']}, within "
          f"{out['unstable_coarse_max_abs_ha_yr']:.1f} ha/yr of zero")


if __name__ == "__main__":
    main()

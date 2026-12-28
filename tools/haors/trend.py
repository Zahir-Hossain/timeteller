"""Is there a forty-season trend in this basin's water area? Three reasons not to say.

Chapter nine publishes its epoch table as *a description of the record and not a
trend*, on the strength of one pair: two cloud-free Landsat scenes eight days
apart in one November that disagree by 352 km², more than any difference between
two epochs. That is an anecdote supporting a correct verdict. This module turns
it into a measurement.

The question is live rather than academic. A published study of this same basin
-- Aziz et al. 2026, *Air, Soil and Water Research*, the same index (MNDWI) on
the same satellite family -- reports a **significant increasing** water-area
trend, Sen's slope +19.55 ha/yr at p = .001 over 1990-2020. Chapter nine reports
no trend at all. Both can be right, and the point of this module is that the gap
between them is a sampling question rather than a disagreement about the basin.

Nothing here reads imagery or touches the network: every figure comes from
``cache/series.json``, one row per accepted scene, which is committed. The
standard library is the only dependency, so the whole thing recomputes on a
machine with no GDAL and no numpy.

**The instrument.** Mann-Kendall's S with the tie correction, and Sen's slope as
the median pairwise slope -- the two estimators the trend literature on wetlands
uses, including the study above. Both are implemented here in about fifteen
lines each and both are cross-checked against SciPy in the unit suite, because a
hand-rolled estimator is exactly the kind of instrument this project has learned
to distrust before its output.

**What a study has to choose, and what each choice costs.** An annual series
needs one number per year, and this archive offers a median of eight scenes per
season spread across a basin that is draining the whole time. So:

1. *Which scene within a season.* Drawing one per season at random, the 95%
   interval of Sen's slope straddles zero, and the slope it reports tracks the
   trend in **when** the drawn scenes fell.
2. *Which month of the drawdown.* Hold the month fixed and the slope still moves
   between the months -- in sign, not only in size.
3. *Which seasons.* Not every season has a cloud-free scene in every month, so
   holding the month fixed silently changes the season set. Holding BOTH fixed
   changes the answer again, and costs most of the record: the seasons observed
   in all six months are a late subset, so that version answers a twenty-year
   question rather than a forty-year one.

Each of those three is larger than the slope itself. That is the finding, and it
is a statement about this archive, not about the basin: the basin may well be
changing, and nothing here is evidence that it is not.

**What is stable, measured rather than hoped for.** A first draft of this
docstring claimed the month-by-month ordering survives the cut-off. It does not,
and the code said so: at the three MNDWI cut-offs the sign pattern comes out
``-++++-``, ``-+++--`` and ``-+++-+``. What actually survives is the *first four
months* -- October negative, November, December and January positive at every
cut-off -- while February and March sit within a few tens of hectares a year of
zero and take their sign from the cut-off. So the part of the seasonal shape that
is reproducible is named, and the part that is noise is named as noise, instead
of the whole being claimed as either.
"""
import collections
import json
import math
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
SERIES = os.path.join(CACHE, "series.json")

# Held here as literals and asserted equal to fetch.py's in the unit suite. This
# module must import on a machine with no GDAL, and importing fetch pulls grid,
# which pulls rasterio; the drift check belongs in the suite either way.
STAGES = (("october",  (0, 30)),
          ("november", (31, 60)),
          ("december", (61, 91)),
          ("january",  (92, 122)),
          ("february", (123, 150)),
          ("march",    (151, 181)))
MNDWI_THRESHOLDS = (-0.10, 0.00, 0.10)
DEFAULT_THRESHOLD = 0.00

# A draw is cheap. Measured across five seeds at this count, the median slope
# moves by 10.3 ha/yr and the 95% bounds by under 30 -- small against an interval
# half-width of about 440, and the interval straddles zero on every seed. The
# suite asserts the seed-independence of the conclusion, not of the decimals.
DRAWS = 4000
# The per-month tables quote a median rather than an interval, which settles far
# sooner, and there are thirty of them; 1500 keeps the whole summary a few
# seconds on one core so it can run inside a negative-control harness that
# re-runs the entire suite once per control.
STAGE_DRAWS = 1500
SEED = 20261226

# Slopes are reported in hectares per year because that is the unit the study
# this module answers uses. One km2 is 100 ha.
HA_PER_KM2 = 100.0
SLOPE_DP = 1
CORR_DP = 3


def load(path=SERIES):
    """The committed per-scene record. Raises rather than fetching anything.

    There is no network fallback here on purpose. A step that claims to recompute
    offline must fail loudly when its input is missing, or the claim is
    conditional on a file nobody asserted was there.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"{path} is missing. It is committed; restore it with "
            f"`git checkout -- tools/haors/cache/series.json`, or rebuild the "
            f"whole cache with `python3 tools/haors/fetch.py` (which needs the "
            f"network and about half an hour).")
    return json.load(open(path))


def area_key(threshold):
    return f"water_km2@{threshold:+.2f}"


def mann_kendall(xs):
    """(S, z, p) -- the Mann-Kendall statistic, tie-corrected, two-sided.

    S is the count of increasing pairs minus decreasing pairs. The variance
    carries the standard correction for tied values, which matters here because
    areas are stored rounded. The continuity correction subtracts one from |S|.
    """
    n = len(xs)
    s = 0
    for i in range(n):
        for j in range(i + 1, n):
            d = xs[j] - xs[i]
            s += (d > 0) - (d < 0)
    tied = sum(t * (t - 1) * (2 * t + 5)
               for t in collections.Counter(xs).values() if t > 1)
    var = (n * (n - 1) * (2 * n + 5) - tied) / 18.0
    if var <= 0:
        return s, 0.0, 1.0
    if s > 0:
        z = (s - 1) / math.sqrt(var)
    elif s < 0:
        z = (s + 1) / math.sqrt(var)
    else:
        z = 0.0
    return s, z, math.erfc(abs(z) / math.sqrt(2))


def sen_slope(xs, ts):
    """Median of the pairwise slopes, in x-units per t-unit."""
    slopes = [(xs[j] - xs[i]) / (ts[j] - ts[i])
              for i in range(len(xs)) for j in range(i + 1, len(xs))
              if ts[j] != ts[i]]
    if not slopes:
        raise ValueError("no pair of distinct seasons to take a slope over")
    return statistics.median(slopes)


def spearman(a, b):
    """Spearman's rho with midranks for ties."""
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        out = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2.0 + 1
            i = j + 1
        return out
    ra, rb = ranks(a), ranks(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra)
                    * sum((y - mb) ** 2 for y in rb))
    return num / den if den else 0.0


def by_season(series):
    out = collections.defaultdict(list)
    for r in series:
        out[r["season"]].append(r)
    return dict(out)


def eligible(series, threshold, stage=None, seasons=None):
    """{season: [rows]} for the scenes a draw may choose from.

    ``stage`` is a (lo, hi) day-of-season window or None for the whole season;
    ``seasons`` restricts the season set. Seasons left with no eligible scene are
    dropped, which is the silent restriction this module exists to make visible.
    """
    del threshold                      # every row carries every cut-off
    out = {}
    for season, rows in by_season(series).items():
        if seasons is not None and season not in seasons:
            continue
        keep = [r for r in rows
                if stage is None or stage[0] <= r["doy"] <= stage[1]]
        if keep:
            out[season] = keep
    return out


class _Rand:
    """A tiny deterministic generator, so a recompute is byte-identical.

    ``random`` would do, but its stream is a documented-but-movable
    implementation detail across Python versions and this output is diffed in
    CI across two machines. A 64-bit LCG is reproducible for ever.
    """

    def __init__(self, seed):
        self.s = seed & ((1 << 64) - 1)

    def below(self, n):
        self.s = (self.s * 6364136223846793005 + 1442695040888963407) \
            & ((1 << 64) - 1)
        return (self.s >> 11) % n

    def choice(self, seq):
        return seq[self.below(len(seq))]


def percentile(values, f):
    """The one place this chapter turns a list of draws into a percentile.

    Nearest-rank on the sorted list, which is what every interval this chapter
    has ever published means. It lived as a closure inside ``draw`` until
    29 December, when ``timing.py`` needed the same convention for its adjusted
    draws -- and two definitions of a percentile in one chapter is one too many.
    The body is unchanged, and that is checked rather than claimed:
    ``data/trend.json`` recomputes byte-identically.
    """
    ordered = sorted(values)
    return ordered[int(f * (len(ordered) - 1))]


def draw(series, threshold=DEFAULT_THRESHOLD, stage=None, seasons=None,
         draws=DRAWS, seed=SEED):
    """Resample one scene per season ``draws`` times and describe the slopes.

    Returns the median Sen slope in ha/yr, its 2.5 and 97.5 percentiles, the
    share of draws reaching p < 0.05, the share whose slope is positive, and the
    correlation between a draw's slope and the trend in its drawn day-of-season
    -- which is how a result that is really about scene timing announces itself.
    """
    elig = eligible(series, threshold, stage, seasons)
    ss = sorted(elig)
    if len(ss) < 8:
        return None
    key = area_key(threshold)
    rnd = _Rand(seed)
    slopes, ps, doy_slopes = [], [], []
    for _ in range(draws):
        pick = [rnd.choice(elig[s]) for s in ss]
        xs = [r[key] for r in pick]
        slopes.append(sen_slope(xs, ss) * HA_PER_KM2)
        ps.append(mann_kendall(xs)[2])
        doy_slopes.append(sen_slope([r["doy"] for r in pick], ss))
    ordered = sorted(slopes)

    def pct(f):
        return percentile(ordered, f)

    return {
        "seasons": len(ss),
        "first_season": ss[0],
        "last_season": ss[-1],
        "draws": draws,
        "slope_ha_yr": round(statistics.median(slopes), SLOPE_DP),
        "lo95_ha_yr": round(pct(0.025), SLOPE_DP),
        "hi95_ha_yr": round(pct(0.975), SLOPE_DP),
        "straddles_zero": pct(0.025) < 0 < pct(0.975),
        "pct_significant": round(100.0 * sum(1 for p in ps if p < 0.05)
                                 / draws, 1),
        "pct_positive": round(100.0 * sum(1 for s in slopes if s > 0)
                              / draws, 1),
        "median_p": round(statistics.median(ps), CORR_DP),
        "rho_slope_vs_timing": round(spearman(slopes, doy_slopes), CORR_DP),
    }


def season_medians(series, threshold=DEFAULT_THRESHOLD):
    """One defensible point estimate: the per-season median, over every season.

    This is not a draw -- it uses every scene a season has -- and it is the
    fairest single series this archive supports. It is reported beside the draws
    so the reader can see that the honest point estimate is not significant
    either.
    """
    key = area_key(threshold)
    bys = by_season(series)
    ss = sorted(bys)
    xs = [statistics.median(r[key] for r in bys[s]) for s in ss]
    s, z, p = mann_kendall(xs)
    return {
        "seasons": len(ss),
        "slope_ha_yr": round(sen_slope(xs, ss) * HA_PER_KM2, SLOPE_DP),
        "mk_s": s,
        "mk_z": round(z, CORR_DP),
        "mk_p": round(p, 4),
        "significant": p < 0.05,
    }


def common_seasons(series):
    """Seasons holding at least one accepted scene in EVERY stage.

    Fixing the month silently fixes the season set too, because not every season
    has a cloud-free scene in every month. This is the set that lets the month be
    changed without the seasons changing underneath it -- and its span is
    reported with it, because it is much shorter than the record.
    """
    out = set(by_season(series))
    for _, window in STAGES:
        out &= {s for s, rows in by_season(series).items()
                if any(window[0] <= r["doy"] <= window[1] for r in rows)}
    return sorted(out)


def stage_table(series, threshold=DEFAULT_THRESHOLD, seasons=None,
                draws=STAGE_DRAWS):
    """The slope month by month, which is where the sign changes."""
    return [{"stage": name, "window": list(window),
             "result": draw(series, threshold, window, seasons, draws)}
            for name, window in STAGES]


def sign_pattern(table):
    """The ordering the stage table reports, as a string of + - and 0.

    A compact form, so that "the pattern does not change with the cut-off" is a
    comparison of three short strings rather than of eighteen numbers.
    """
    out = ""
    for row in table:
        r = row["result"]
        out += "." if r is None else ("+" if r["slope_ha_yr"] > 0 else
                                      "-" if r["slope_ha_yr"] < 0 else "0")
    return out


def summary(series=None):
    """Everything the page quotes, computed from the committed record."""
    if series is None:
        series = load()
    common = common_seasons(series)
    whole = draw(series)
    by_stage_all = stage_table(series)
    by_stage_common = stage_table(series, seasons=set(common))

    patterns, per_stage_slopes = {}, collections.defaultdict(list)
    for t in MNDWI_THRESHOLDS:
        table = (by_stage_common if t == DEFAULT_THRESHOLD
                 else stage_table(series, t, set(common)))
        patterns[f"{t:+.2f}"] = {
            "pattern": sign_pattern(table),
            "slopes_ha_yr": [None if r["result"] is None
                             else r["result"]["slope_ha_yr"] for r in table],
        }
        for row in table:
            if row["result"]:
                per_stage_slopes[row["stage"]].append(
                    row["result"]["slope_ha_yr"])

    # Which months keep their sign at every cut-off, and which do not. The
    # unstable ones are reported with how near zero they are, because "the sign
    # flips" and "the slope is indistinguishable from zero" are the same fact
    # and the second is the honest way to say it.
    stable, unstable = [], []
    for name, _ in STAGES:
        vals = per_stage_slopes.get(name) or []
        if len(vals) < len(MNDWI_THRESHOLDS):
            continue
        (stable if len({v > 0 for v in vals}) == 1 else unstable).append(name)
    unstable_max = max((abs(v) for n in unstable
                        for v in per_stage_slopes[n]), default=0.0)

    flipped = [a["stage"] for a, b in zip(by_stage_all, by_stage_common)
               if a["result"] and b["result"]
               and (a["result"]["slope_ha_yr"] > 0) !=
               (b["result"]["slope_ha_yr"] > 0)]

    allslopes = [r["result"]["slope_ha_yr"] for r in by_stage_all
                 if r["result"]]
    return {
        "scenes": len(series),
        "seasons": len(by_season(series)),
        "threshold": DEFAULT_THRESHOLD,
        "draws": DRAWS,
        "stage_draws": STAGE_DRAWS,
        "seed": SEED,
        "point_estimate": season_medians(series),
        "whole_season": whole,
        "by_stage": by_stage_all,
        "common_seasons": common,
        "common_span_years": common[-1] - common[0] + 1,
        "by_stage_common": by_stage_common,
        "signs_flipped_by_fixing_seasons": flipped,
        "stage_slope_min_ha_yr": min(allslopes),
        "stage_slope_max_ha_yr": max(allslopes),
        "threshold_patterns": patterns,
        "pattern_is_threshold_stable":
            len({v["pattern"] for v in patterns.values()}) == 1,
        "stages_sign_stable_across_thresholds": stable,
        "stages_sign_unstable_across_thresholds": unstable,
        "unstable_stage_max_abs_ha_yr": round(unstable_max, SLOPE_DP),
    }


def main():
    out = summary()
    path = os.path.join(HERE, "data", "trend.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w"), indent=1)
    print(f"wrote {path}")
    pe = out["point_estimate"]
    print(f"  point estimate (per-season median, {pe['seasons']} seasons): "
          f"{pe['slope_ha_yr']:+.1f} ha/yr, MK p = {pe['mk_p']:.4f}")
    w = out["whole_season"]
    print(f"  one scene per season, {w['draws']} draws: "
          f"{w['slope_ha_yr']:+.1f} ha/yr, "
          f"95% [{w['lo95_ha_yr']:+.1f}, {w['hi95_ha_yr']:+.1f}], "
          f"p<0.05 in {w['pct_significant']}% of draws")
    print(f"  slope vs drawn timing: rho = {w['rho_slope_vs_timing']:+.3f}")
    print(f"  by month: " + ", ".join(
        f"{r['stage'][:3]} {r['result']['slope_ha_yr']:+.1f}"
        for r in out["by_stage"] if r["result"]))
    print(f"  on the {len(out['common_seasons'])} seasons observed in every "
          f"month ({out['common_span_years']}-year span): " + ", ".join(
              f"{r['stage'][:3]} {r['result']['slope_ha_yr']:+.1f}"
              for r in out["by_stage_common"] if r["result"]))
    print(f"  signs flipped by fixing the season set: "
          f"{out['signs_flipped_by_fixing_seasons']}")
    print(f"  sign pattern by cut-off: " + ", ".join(
        f"{k} {v['pattern']}" for k, v in out["threshold_patterns"].items())
        + f"  all-six stable: {out['pattern_is_threshold_stable']}")
    print(f"  same sign at every cut-off: "
          f"{out['stages_sign_stable_across_thresholds']}")
    print(f"  sign set by the cut-off: "
          f"{out['stages_sign_unstable_across_thresholds']}, all within "
          f"{out['unstable_stage_max_abs_ha_yr']:.1f} ha/yr of zero")


if __name__ == "__main__":
    main()

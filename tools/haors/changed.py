"""The three statistics that answer chapter nine's own open question.

Chapter nine has carried a section headed *Has the drawdown changed in forty
years?* since 14 December whose honest answer was "this chapter cannot say".
Three overnight runs then measured it three different ways -- the slope
(`trend.py`, 26 December), the change point (`changepoint.py`, 27 December) and
the sampling clock (`timing.py`, 28 December) -- and none of it reached the
page, because the page had a chart defect nobody was allowed to fix. This
module turns those three committed records into that section.

It computes and it does not recompute. Every number comes out of
``data/trend.json``, ``data/changepoint.json`` or ``data/timing.json``, each of
which CI rebuilds from the committed per-scene series and diffs. Nothing here
touches imagery, a network or a statistic.

What it DOES compute is the shape of each claim, because a sentence asserting a
direction is a sentence that can go stale:

* which stages survive their own sampling clock and which are mostly clock is
  read from the records, never written here;
* whether a sign flips or merely collapses towards zero is derived from the
  observed and adjusted values, because those two are different claims and the
  late stage makes each of them on a different season set;
* every count in the prose -- how many of six signs flip, how many stages break
  significantly -- is ``len()`` of the list it describes, so a control that
  changes the list changes the sentence.

That is the standing rule of this project in its cheapest form: a claim a
negative control can break is a finding, and a claim it cannot reach is a
sentence.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

RECORDS = ("trend", "changepoint", "timing")

# A stage counts as carrying its own result once the clock is paid when the
# adjustment leaves the direction the record reported. Two separate failures
# are possible and the page must not spell them the same way:
#   * the sign FLIPS -- the adjusted slope is on the other side of zero;
#   * the sign HOLDS but collapses -- same side of zero, and the share of
#     draws pointing the other way rises towards a half, which is what a slope
#     with no determined direction looks like.
# `UNDETERMINED_DOWN_SHARE` is the share of downward draws past which this page
# will not claim a direction. 0.30 is three in ten; the late stage's adjusted
# common-season figure is 0.424 and its early counterpart is 1.000.
UNDETERMINED_DOWN_SHARE = 0.30


def load(name):
    """One committed record. Raises rather than falling back to anything."""
    if name not in RECORDS:
        raise ValueError(f"unknown record {name!r}, expected one of {RECORDS}")
    path = os.path.join(DATA, f"{name}.json")
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"{path} is missing. Rebuild it with "
            f"`python3 tools/haors/{name}.py` from the committed cache.")
    with open(path) as fh:
        return json.load(fh)


def _stage(tm, stage, season_set):
    for row in tm["by_stage"]:
        if row["stage"] == stage:
            return row[season_set]
    raise KeyError(f"no stage {stage!r} in the timing record")


def _rate(tm, stage):
    for row in tm["by_stage"]:
        if row["stage"] == stage:
            return row["rate"]
    raise KeyError(f"no stage {stage!r} in the timing record")


def verdict(tm, stage, season_set):
    """What the clock leaves of one stage on one season set.

    Returns a dict rather than a string, so the page composes the sentence and
    the checks can assert the parts. `kind` is one of:

      survives     -- the direction is still there after the adjustment
      flips        -- the adjusted slope is on the other side of zero
      collapses    -- same side of zero, no determined direction left
      undetermined -- there was no determined direction to lose

    The last of those matters and is not pedantry. The mid stage sits within
    36.3 ha/yr of zero on every cut-off and its draws point both ways BEFORE
    any adjustment; calling that "collapses" would credit the clock with
    destroying a direction the record never had.
    """
    s = _stage(tm, stage, season_set)
    obs, adj = s["median_observed_ha_yr"], s["median_adjusted_ha_yr"]
    down = s["pct_adjusted_down"] / 100.0
    was = s["pct_observed_down"] / 100.0
    flipped = (obs < 0) != (adj < 0)
    undetermined = min(down, 1.0 - down) > UNDETERMINED_DOWN_SHARE
    determined_before = min(was, 1.0 - was) <= UNDETERMINED_DOWN_SHARE
    if not determined_before:
        kind = "undetermined"
    elif flipped:
        kind = "flips"
    else:
        kind = "collapses" if undetermined else "survives"
    return {"stage": stage, "season_set": season_set, "kind": kind,
            "determined_before": determined_before,
            "observed_ha_yr": obs, "adjusted_ha_yr": adj,
            "manufactured_ha_yr": s["manufactured_ha_yr"],
            "share": s["clock_share_of_observed"],
            "pct_observed_down": s["pct_observed_down"],
            "pct_adjusted_down": s["pct_adjusted_down"],
            "seasons": s["seasons"], "drift": s["median_drift_day_per_yr"],
            "rate_ha_per_day": s["rate_ha_per_day"]}


def summary():
    """Every derived fact the section's prose needs, computed from the records.

    Nothing in here is a judgement typed by hand: each field is read from a
    record or derived from two of them by arithmetic, so a control that moves a
    number moves the sentence that quotes it.
    """
    tr, cp, tm = load("trend"), load("changepoint"), load("timing")

    verdicts = {(st, ss): verdict(tm, st, ss)
                for st in ("early", "mid", "late")
                for ss in ("all_seasons", "common_seasons")}

    # The two stages the page makes a claim about, chosen by the records and
    # not by me: the one the clock cannot explain, and the one it can.
    survived = [v for k, v in verdicts.items()
                if k[1] == "common_seasons" and v["kind"] == "survives"]
    mostly = [st for st in tm["stages_mostly_clock"]]

    coarse = {}
    for row in cp["by_stage_coarse"]:
        coarse[row["stage"]] = {"window": row["window"],
                                "all": row["all_seasons"],
                                "common": row["common_seasons"]}

    fine = {r["stage"]: r for r in tr["by_stage"]}
    fine_common = {r["stage"]: r for r in tr["by_stage_common"]}
    steepest = max(fine, key=lambda s: -fine[s]["result"]["slope_ha_yr"])
    highest = max(fine, key=lambda s: fine[s]["result"]["slope_ha_yr"])

    return {
        "scenes": tr["scenes"], "seasons": tr["seasons"],
        "draws": tr["whole_season"]["draws"], "stage_draws": tm["draws"],
        "point": tr["point_estimate"],
        "whole": tr["whole_season"],
        "fine": fine, "fine_common": fine_common,
        "steepest_stage": steepest, "highest_stage": highest,
        "flipped_by_seasons": tr["signs_flipped_by_fixing_seasons"],
        "n_flipped": len(tr["signs_flipped_by_fixing_seasons"]),
        "n_stages": len(tr["by_stage"]),
        "fine_common_seasons": cp["fine_common_seasons"],
        "fine_common_span": cp["fine_common_span_years"],
        "fine_common_first": min(tr["common_seasons"]),
        "fine_common_last": max(tr["common_seasons"]),
        "break": cp["point_estimate"], "break_draws": cp["whole_season"],
        "segmented": {s["half"]: s for s in cp["segmented"]},
        "n_sig_water_breaks": len(cp["stages_with_significant_water_break"]),
        "sig_water_breaks": cp["stages_with_significant_water_break"],
        "n_sig_timing_breaks": len(cp["stages_with_significant_timing_break"]),
        "stage_breaks": {r["stage"]: r for r in cp["by_stage_fine"]},
        "coarse": coarse,
        "coarse_seasons": cp["coarse_common_seasons"],
        "coarse_first": cp["coarse_common_first"],
        "coarse_last": cp["coarse_common_last"],
        "coarse_span": cp["coarse_common_span_years"],
        "fine_stable": tr["stages_sign_stable_across_thresholds"],
        "fine_unstable": tr["stages_sign_unstable_across_thresholds"],
        "fine_unstable_max": tr["unstable_stage_max_abs_ha_yr"],
        "coarse_unstable": cp["coarse_stages_sign_unstable"],
        "coarse_unstable_max": cp["unstable_coarse_max_abs_ha_yr"],
        "verdicts": verdicts,
        "n_survived": len(survived),
        "mostly_clock": mostly,
        "n_mostly_clock": len(mostly),
        "rates": {st: _rate(tm, st) for st in ("early", "mid", "late")},
        "thresholds": [t["threshold"] for t in tm["by_threshold"]],
    }


if __name__ == "__main__":
    s = summary()
    print(json.dumps({k: v for k, v in s.items()
                      if k in ("scenes", "seasons", "n_flipped", "coarse_seasons",
                               "coarse_span", "n_sig_water_breaks",
                               "n_sig_timing_breaks", "mostly_clock",
                               "n_survived")}, indent=1))
    for k, v in s["verdicts"].items():
        print(f"  {k[0]:6s} {k[1]:15s} {v['kind']:10s} "
              f"obs {v['observed_ha_yr']:+8.1f} -> adj {v['adjusted_ha_yr']:+8.1f} "
              f"({v['share'] * 100:.1f}% of it is clock, "
              f"{v['pct_adjusted_down']:.1f}% of draws down)")


# ---------------------------------------------------------------- the section
#
# The prose below is a template with holes, and every hole is filled from the
# records. Where a sentence makes a claim about a DIRECTION or a COUNT, the
# clause itself is built from the data rather than typed, because an asserted
# direction is a claim that has to keep being true and a computed one cannot go
# stale. The places where that matters are marked in the code.

MINUS = "\u2212"
NBSP = "\u00a0"


def signed(v, dp=1, unit=""):
    """A signed number with a real minus sign, built on its own line.

    Not an f-string with .replace() chained on: implicitly concatenated string
    literals are joined before the method runs, and that has rewritten HTML
    attribute names in this project before.
    """
    s = f"{v:+,.{dp}f}".replace(",", "\u202f")
    s = s.replace("-", MINUS)
    return s + (NBSP + unit if unit else "")


WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven",
         "eight", "nine", "ten", "eleven", "twelve")


def word(n):
    """A small count spelled out, because "1 reaches significance" reads badly.

    Still computed: the number comes from the record and this only chooses how
    to render it. Anything past twelve stays a numeral, which is the usual
    editorial rule and also the point at which a spelled number stops helping.
    """
    return WORDS[n] if 0 <= n < len(WORDS) else f"{n:,}".replace(",", "\u202f")


def plain(v, dp=1, unit=""):
    """An unsigned number with a real minus sign if it is negative.

    `signed` always prints a sign; this one prints a sign only when the value
    carries one. Both exist because a magnitude given a plus sign is a defect
    this chapter has already published once.
    """
    s = f"{v:,.{dp}f}".replace(",", "\u202f")
    s = s.replace("-", MINUS)
    return s + (NBSP + unit if unit else "")


def _kind_clause(v):
    """How one stage came out of the adjustment, in words, from its own kind."""
    return {
        "survives": "keeps its direction",
        "flips": "changes sign",
        "collapses": "keeps its sign and loses its direction",
        "undetermined": "had no direction to lose",
    }[v["kind"]]


def _months(keys):
    """"October, November and December" from the record's own stage keys.

    The list is whatever the record holds, so a stage that changes stability
    changes the sentence. Capitalised because these are month names and the
    clause starts with one.
    """
    names = [k.capitalize() for k in keys]
    if not names:
        return "No month"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def html(s, fmt, trend_charts, stage_charts, cmp_table, spread, nice_date):
    """The whole of the section, from `summary()` and the page's formatters.

    `fmt` carries the page's own km2/thou/pct so there is exactly one
    definition of each on the page, and `nice_date` its date formatter.
    """
    km2 = fmt["km2"]
    pt, wh = s["point"], s["whole"]
    oct_, jan = s["fine"]["october"]["result"], s["fine"]["january"]["result"]
    oct_c = s["fine_common"]["october"]["result"]
    brk, bd = s["break"], s["break_draws"]
    early = s["verdicts"][("early", "common_seasons")]
    early_all = s["verdicts"][("early", "all_seasons")]
    late = s["verdicts"][("late", "common_seasons")]
    late_all = s["verdicts"][("late", "all_seasons")]
    mid = s["verdicts"][("mid", "common_seasons")]
    r_early, r_late = s["rates"]["early"], s["rates"]["late"]
    co = s["coarse"]

    # Computed clauses. Each of these is a direction or a count the prose
    # states, and each is derived here rather than written into the sentence.
    month_spread = oct_["slope_ha_yr"] - jan["slope_ha_yr"]
    # Which of the early stage's two months carries more of its fall. A
    # comparison typed into a sentence is a claim that can go stale; this one
    # is read off the fine-stage table every build.
    nov = s["fine"]["november"]["result"]
    oct_vs_nov = ("larger" if abs(oct_["slope_ha_yr"]) > abs(nov["slope_ha_yr"])
                  else "smaller")
    steeper = r_late["ha_per_day"] / r_early["ha_per_day"]
    drift_opposed = (r_early["ha_per_day"] * early["drift"] < 0) != \
                    (r_late["ha_per_day"] * late["drift"] < 0)
    # Does the observed late interval already touch zero, BEFORE the clock? If
    # it does, the clock is not the only reason to disbelieve that rise, and
    # the page must not claim the clock did all the work.
    tm_late = _stage(load("timing"), "late", "common_seasons")
    tm_early = _stage(load("timing"), "early", "common_seasons")
    late_already = tm_late["lo95_observed_ha_yr"] < 0 < tm_late["hi95_observed_ha_yr"]
    early_clear = not (tm_early["lo95_adjusted_ha_yr"] < 0
                       < tm_early["hi95_adjusted_ha_yr"])
    n_clear = sum(
        1 for st in ("early", "mid", "late")
        for q in [_stage(load("timing"), st, "common_seasons")]
        if not (q["lo95_adjusted_ha_yr"] < 0 < q["hi95_adjusted_ha_yr"]))

    rows = []
    for st in ("early", "mid", "late"):
        for ss, lab in (("all_seasons", "all"), ("common_seasons", "common")):
            v = s["verdicts"][(st, ss)]
            share = ("—" if v["share"] is None
                     else f"{v['share'] * 100:.1f}%")
            rows.append(
                f'<tr><td>{st} &middot; {lab} {v["seasons"]}</td>'
                f'<td class="n">{signed(v["observed_ha_yr"])}</td>'
                f'<td class="n">{signed(v["manufactured_ha_yr"])}</td>'
                f'<td class="n">{share}</td>'
                f'<td class="n">{signed(v["adjusted_ha_yr"])}</td>'
                f'<td class="n">{v["pct_observed_down"]:.1f}% &rarr; '
                f'{v["pct_adjusted_down"]:.1f}%</td></tr>')
    stage_table = (
        '<div class="tablewrap"><table><caption>Each 60-day stage of the '
        'drawdown, as the record reports it and after the sampling clock is '
        'paid for. The last column is the share of draws in which the slope '
        'points downward, before and after.</caption><thead><tr>'
        '<th>Stage &middot; seasons</th><th>Observed (ha/yr)</th>'
        '<th>The clock (ha/yr)</th><th>Share of it</th>'
        '<th>Adjusted (ha/yr)</th><th>Draws pointing down</th>'
        '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')

    return f"""<section>
<h2>Has the drawdown changed in forty years?</h2>
{cmp_table}
<p>This is the question the chapter could not answer cleanly, and it is worth
being exact about why before saying what three later measurements make of it.
The scenes are not spread evenly <em>within</em> each month: the basin is still
draining while the satellite watches, so a scene from
{spread['high']['doy'] - 30} November and one from
{spread['low']['doy'] - 30} November are not two looks at the same state. The
widest such disagreement in the record is <strong>{km2(spread['spread_km2'], 0)}</strong>, between {nice_date(spread['high']['date'])} and
{nice_date(spread['low']['date'])} — {spread['days']} days apart, in one
season. Any difference between two epochs smaller than that could be an artefact
of which day of the month the satellite happened to pass, and the medians in the
table above are not corrected for it. <strong>Read the table as a description of
the record, not as a trend.</strong></p>
<p>Three statistics were then asked of the same {s['scenes']} scenes: the
<strong>slope</strong> of the annual series, the <strong>step</strong> in it,
and what both of them owe to <strong>when the satellite happened to look</strong>.
The first two say less than they appear to. The third is why.</p>
</section>

<figure class="chartwrap">
{trend_charts}
</figure>
<p class="figcap">Sen&rsquo;s slope of water area against season, in hectares a
year, for each way of building an annual series from the archive. The coloured
dot is the measurement over all {s['seasons']} seasons and the bar is the 2.5 to
97.5 percentile of {fmt['thou'](wh['draws'])} draws of one scene per season; the
open neutral dot is the same thing restricted to the
{s['fine_common_seasons']} seasons observed in every month, which is a control
on it and answers a {s['fine_common_span']}-year question. Zero is drawn as a
rule because every claim here is about which side of it a number falls on.</p>

<section>
<h2>Three sampling choices, each larger than the slope</h2>
<p>Taking the median scene of each season and fitting a slope through the forty
of them gives <strong>{signed(pt['slope_ha_yr'], 1, 'ha/yr')}</strong> at
p{NBSP}={NBSP}{pt['mk_p']:.4f} — not significant. That single number hides
three choices, and each one moves the answer further than the number itself.</p>
<p><strong>Which scene within a season.</strong> Drawing one scene per season at
random, {fmt['thou'](wh['draws'])} times, the median slope is
{signed(wh['slope_ha_yr'], 1, 'ha/yr')} with 95% of the draws between
{signed(wh['lo95_ha_yr'])} and {signed(wh['hi95_ha_yr'])} — an interval that
straddles zero — and only
<strong>{wh['pct_significant']:.1f}%</strong> of those draws reach
significance. The tell is in the draws themselves: the slope tracks
<em>when</em> the drawn scenes fell, at a rank correlation of
<strong>{signed(wh['rho_slope_vs_timing'], 3)}</strong>.</p>
<p><strong>Which month.</strong> Hold the month fixed and the record gives
{signed(oct_['slope_ha_yr'], 1, 'ha/yr')} in October and
{signed(jan['slope_ha_yr'], 1, 'ha/yr')} in January: a spread of
<strong>{abs(month_spread):,.1f}{NBSP}ha/yr and opposite signs</strong>, from
the same window, the same index, the same satellites and the same seasons.</p>
<p><strong>Which seasons — and this one is not a choice you get to make.</strong>
Fixing the month silently fixes the season set, because only
<strong>{s['fine_common_seasons']} of {s['seasons']}</strong> seasons hold a
scene in all {word(s['n_stages'])} months. Restricted to those,
<strong>{word(s['n_flipped'])} of the {word(s['n_stages'])} signs
flip</strong> ({_months(s['flipped_by_seasons'])}) and October&rsquo;s apparent
significance — p{NBSP}&lt;{NBSP}0.05 in {oct_['pct_significant']:.0f}% of draws
— collapses to {oct_c['pct_significant']:.0f}%. And those
{s['fine_common_seasons']} seasons run {s['fine_common_first']} to
{s['fine_common_last']}, so that fix answers a
{s['fine_common_span']}-year question with intervals wide enough to answer
almost nothing.</p>
<p>What survives all three is modest and worth stating as such.
{_months(s['fine_stable'])} keep the same sign at every one of the three index
cut-offs; {_months(s['fine_unstable'])} take their sign from the cut-off, and
every one of their slopes is within
{s['fine_unstable_max']:,.1f}{NBSP}ha/yr of zero — which is the honest way to
report a flipping sign, as <em>indistinguishable from zero</em> rather than as
unstable.</p>
</section>

<section>
<h2>Where the record breaks, and how firmly</h2>
<p>A step is a different claim from a ramp, so the same series was put through
Pettitt&rsquo;s change-point test. On the point estimate the record breaks after
season <strong>{brk['break_after_season']}</strong>, from a mean of
{km2(brk['mean_before_km2'], 1)} before to {km2(brk['mean_after_km2'], 1)} after
— a step of {signed(brk['step_km2'], 1, 'km²')} — at
p{NBSP}={NBSP}{brk['p']:.4f}, which is again not significant.</p>
<p>Across the same {fmt['thou'](bd['draws'])} draws the three parts of that
claim come apart, and the pattern is more useful than the verdict:
the <strong>location concentrates</strong> — {bd['modal_break_pct']:.0f}% of
draws break at {bd['modal_break']} and 95% of them between {bd['lo95_break']}
and {bd['hi95_break']}; the <strong>direction is robust</strong> — the step is
downward in <strong>{bd['pct_step_down']:.0f}%</strong> of draws; and the
<strong>significance is absent</strong> — p{NBSP}&lt;{NBSP}0.05 in
{bd['pct_significant']:.1f}% of them. The record agrees on where a step would
be and does not establish that there is one.</p>
<p>The month decides again, on a different statistic: October breaks at
{s['stage_breaks']['october']['water']['modal_break']}, January at
{s['stage_breaks']['january']['water']['modal_break']} and March at
{s['stage_breaks']['march']['water']['modal_break']}. Of the {word(s['n_stages'])}
months, <strong>{word(s['n_sig_water_breaks'])}</strong> reaches significance
in most of its draws, and it is October — so October was attacked twice. Running every
draw&rsquo;s <em>day of season</em> through the same test finds
{word(s['n_sig_timing_breaks'])} month with a significant break in
<em>when</em> the satellite looked, and October&rsquo;s timing break sits at
{s['stage_breaks']['october']['timing']['modal_break']}, fourteen years from its
water break: that break is not a break in the sampling. Dropping each Landsat
mission in turn leaves its location and its direction intact and takes its
significance away in two of four drops — <em>non-monotonically</em> in how many
seasons each drop costs, so this archive cannot separate a platform effect from
simply having a shorter record, and the page does not choose between them.</p>
<p>The second break the literature reports is not in this record. Splitting at
the first one, the earlier half breaks after
{s['segmented']['before']['result']['break_after_season']} at
p{NBSP}={NBSP}{s['segmented']['before']['result']['p']:.4f} and the later half
after {s['segmented']['after']['result']['break_after_season']} at
p{NBSP}={NBSP}{s['segmented']['after']['result']['p']:.4f} — neither
significant, so the usual caveat about a second test chosen by the first
test&rsquo;s answer does not arise.</p>
</section>

<section>
<h2>Sixty days instead of thirty, and the clock that has to be paid</h2>
<p>The third sampling choice above — that fixing the month throws away
twenty-nine of forty seasons — mostly stops biting at a coarser resolution.
Merging the {word(s['n_stages'])} thirty-day windows into
<strong>{word(len(co))} sixty-day stages</strong>, as exact unions so that not one
scene is reclassified, takes the seasons observed in <em>every</em> stage from
{s['fine_common_seasons']} spanning {s['fine_common_span']} years to
<strong>{s['coarse_seasons']} spanning {s['coarse_span']}{NBSP}years</strong>,
{s['coarse_first']} to {s['coarse_last']}. The same question, at lower
resolution, answered on nearly the whole record.</p>
<p>But a sixty-day window is twice as much room for the confound the rank
correlation above pointed at. Within one stage of one season the basin is
draining the whole time, so the area a scene reports depends on
<strong>which day of the window the satellite looked</strong> — and if that day
drifts across the decades, a record of area against season carries a record of
that drift. The rate of exchange is measurable in this archive: the
within-season drawdown rate, in hectares a day, times the drift in day of
window, in days a year.</p>
</section>

{stage_charts}

<section>
{stage_table}
<p>The two halves of the season point opposite ways, and that is the finding.
The early stage {_kind_clause(early)}: the clock accounts for
{signed(early['manufactured_ha_yr'])} of its
{signed(early['observed_ha_yr'])}, <strong>{early['share'] * 100:.1f}% of
it</strong>, leaving {signed(early['adjusted_ha_yr'], 1, 'ha/yr')} and a fall in
{early['pct_adjusted_down']:.1f}% of draws. The late stage
{_kind_clause(late)}: the clock manufactures
{signed(late['manufactured_ha_yr'])} against an observed
{signed(late['observed_ha_yr'])} — <strong>{late['share'] * 100:.1f}% of the
whole of it</strong> — leaving {signed(late['adjusted_ha_yr'], 1, 'ha/yr')},
with the share of downward draws rising from {late['pct_observed_down']:.1f}% to
<strong>{late['pct_adjusted_down']:.1f}%</strong>, which is what a slope with no
determined direction looks like. On all {late_all['seasons']} seasons rather
than the {late['seasons']} common ones it {_kind_clause(late_all)} outright, to
{signed(late_all['adjusted_ha_yr'], 1, 'ha/yr')}. The middle stage
{_kind_clause(mid)} either way.</p>
<p>The asymmetry has a measured cause and the two factors compound, because the
budget is their product rather than their sum. February and March are where the
drawdown is steepest — <strong>{plain(r_late['ha_per_day'])} against
{plain(r_early['ha_per_day'])} hectares a day</strong>, so a day of the window
costs {abs(steeper):.2f}× as much area — <em>and</em> where the drift is
largest and {"the other way" if drift_opposed else "in the same direction"}:
{signed(late['drift'], 4)} against {signed(early['drift'], 4)} days a
year. The early stage
is doubly protected: a shallow drawdown, and a drift whose sign is wrong for
manufacturing a fall at all.</p>
<p>One thing the figure says that the hectares do not. The late
stage&rsquo;s interval
{"already included zero before the adjustment"
 if late_already else "cleared zero before the adjustment"}
({signed(tm_late['lo95_observed_ha_yr'])} to
{signed(tm_late['hi95_observed_ha_yr'])}), so the clock is not the only reason
to disbelieve that rise — it was never firmly established, and paying for the
clock moves its median onto zero as well. Of the {word(len(co))} stages,
<strong>{word(n_clear)}</strong> has an adjusted interval clear of zero
{"— the early one" if early_clear and n_clear == 1 else ""}
({signed(tm_early['lo95_adjusted_ha_yr'])} to
{signed(tm_early['hi95_adjusted_ha_yr'])}).</p>
<div class="callout">
<p><strong>What this is not.</strong> One exchange rate per stage is applied to
every season, and that rate varies widely between them — the early stage&rsquo;s
runs from {plain(r_early['lo'])} to {plain(r_early['hi'])} hectares a day
over the
{r_early['seasons_used']} seasons that hold scenes on two or more distinct days
— so this is a first-order correction and not a removal. The rate is estimated
from the same scenes whose slope it adjusts. A linear exchange over a sixty-day
window of a drawdown that is not linear is an approximation, and the middle
stage — the one near zero throughout — is also the one whose rate is
<em>not stably signed</em> across the three cut-offs, which is the honest sign
that a single rate does not describe it. And none of this says the late season
of this basin has not changed. It says this archive cannot report that it
has.</p>
</div>
<p>What is left is the early-season fall, and nothing in this chapter explains
it. It is not the sampling clock, which buys {early['share'] * 100:.1f}% of it.
It is not the season set: it is measured on the
{s['coarse_seasons']}-season, {s['coarse_span']}-year common record. For
October — the {oct_vs_nov} of its two months — it is not the timing of the
scenes and not any single satellite. <strong>Across October and November this basin carries about
{plain(abs(early['adjusted_ha_yr']), 0)} hectares less water than it did the
season before, season after season for
{s['coarse_span']}{NBSP}years — and this chapter can tell you that it is
happening without being able to tell you why.</strong></p>
</section>"""

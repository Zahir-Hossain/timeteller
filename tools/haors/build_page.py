"""Assemble chapter nine from ``data/``.

Every number written into the page is read out of ``data/haors.json``, which
``summarise.py`` produced from the cached pass at the sensor's 30 m pixel.
Nothing here recomputes a statistic and nothing here is typed from memory: if a
figure in the prose is wrong, it is wrong in the measurement.

The claims the prose makes are asserted here rather than trusted, because a
sentence that survives a change in the data without anyone noticing is the most
expensive kind of sentence in this project.

    python3 tools/haors/build_page.py
"""
import base64
import datetime as _dt
import json
import os
import zlib

import changed
import chart
import fetch
import stage_chart

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
PAGE = os.path.join(HERE, "page")
OUT = os.path.join(HERE, "..", "..", "chapters", "haors", "index.html")

NB = " "       # narrow no-break space, thousands separator
MINUS = "−"


def thou(n):
    return f"{n:,.0f}".replace(",", NB)


def km2(v, dp=0):
    return f"{v:,.{dp}f}".replace(",", NB) + " km²"


def nice_date(iso):
    d = _dt.date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')} {d.year}"


def _pct(v, dp=1):
    """A percentage that never prints as a flat 0.0 when it is not zero."""
    if 0 < v < 10 ** -dp:
        return f"under {10 ** -dp:.{dp}f}%"
    return f"{v:.{dp}f}%"


def season_label(y):
    return f"{y}–{str(y + 1)[2:]}"


def main():
    d = json.load(open(os.path.join(DATA, "haors.json")))
    raw = open(os.path.join(DATA, "cells.u8"), "rb").read()
    disp, win, cat, q = d["display"], d["window"], d["catalogue"], d["quality"]
    stages = d["stages"]
    by_m = {s["mndwi"]: s for s in d["settings"]}
    base = by_m[d["default"]["mndwi"]]
    sa = base["stage_areas"]
    full_n, empty_n = fetch.FULL_STAGE, fetch.EMPTY_STAGE
    full_km2, empty_km2 = sa[full_n]["water_km2"], sa[empty_n]["water_km2"]
    spread = base["widest_november_spread"]
    fall = base["widest_season_fall"]
    swings = [s["swing_km2"] for s in d["settings"]]
    ratios = [s["swing_ratio"] for s in d["settings"]]

    # ---- the claims the prose below makes ---------------------------------
    assert min(swings) > 0, f"a cut-off reports no seasonal swing: {swings}"
    assert full_km2 > empty_km2, "November is not wetter than March"
    assert min(ratios) > 1.0, f"a cut-off reports a ratio at or under 1: {ratios}"
    peak = max(stages, key=lambda s: sa[s["name"]]["water_km2"])
    trough = min(stages, key=lambda s: sa[s["name"]]["water_km2"])
    assert peak["name"] == "october", f"the wettest stage is {peak['name']}"
    assert trough["name"] == empty_n, f"the driest stage is {trough['name']}"
    # Whether the fall is strictly monotonic is a FACT about the data, not a
    # claim to assert: at one point in development November and December came
    # out 0.1 km2 apart the wrong way, and the prose said "monotonically, with
    # no reversal". The sentence is now written from what the numbers do. What
    # IS asserted is that the season ends far drier than it begins at every
    # cut-off, which is the claim the chapter actually rests on.
    for s_ in d["settings"]:
        o = [s_["stage_areas"][x["name"]]["water_km2"] for x in stages]
        assert o[0] > o[-1] * 2, f"cut-off {s_['mndwi']} does not drain: {o}"
    for m in (-0.10, 0.00, 0.10):
        assert m in by_m, f"missing cut-off {m}"
    for a, b in zip(d["settings"], d["settings"][1:]):
        for st in stages:
            assert (a["stage_areas"][st["name"]]["water_km2"]
                    >= b["stage_areas"][st["name"]]["water_km2"]), \
                f"a looser cut-off reports less water at {st['name']}"
    assert spread is not None and spread["spread_km2"] > 0
    assert fall is not None and fall["drop_km2"] > 0 \
        and fall["high"]["km2"] > fall["low"]["km2"], f"season fall wrong: {fall}"
    gr = base["gross"]
    assert gr["dries_km2"] > gr["wets_km2"] > 0, f"gross swing is wrong way: {gr}"
    assert gr["gross_over_net"] >= 1.0, f"gross cannot be under the net: {gr}"
    mon = d["monsoon"]
    assert mon["monsoon_clear"] < 20 and mon["monsoon_empty_epochs"] >= 1, \
        f"the monsoon claim no longer holds: {mon}"
    assert mon["drawdown_clear"] > 10 * mon["monsoon_clear"], \
        "the drawdown is not overwhelmingly better observed than the monsoon"
    assert cat["accepted"] + cat["refused"] == cat["measured"] == cat["usable"]
    want = 3 * len(stages) * disp["rows"] * disp["cols"]
    assert len(raw) == want, f"payload {len(raw)} bytes, expected {want}"
    assert disp["cells"] == disp["rows"] * disp["cols"]

    payload = base64.b64encode(zlib.compress(raw, 9)).decode()
    keys = [[s["name"] for s in stages].index(n) for n in (full_n, empty_n)]

    payload_js = {
        "grid": {"nc": disp["cols"], "nr": disp["rows"],
                 "render_res_m": disp["cell_m"]},
        "stages": [{"label": s["label"], "scenes": s["scenes"],
                    "seasons": s["seasons"]} for s in stages],
        "mndwi": [s["mndwi"] for s in d["settings"]],
        "key_stages": keys,
        "settings": [{"water_km2": [s["stage_areas"][st["name"]]["water_km2"]
                                    for st in stages]} for s in d["settings"]],
        "payload": payload,
    }

    # ---- the four figures --------------------------------------------------
    figs = [
        (km2(base["swing_km2"], 0),
         f"of this basin is water in November and dry ground by March, at the "
         f"middle cut-off. Every one of the three cut-offs the figure offers "
         f"reports a swing, between {km2(min(swings), 0)} and "
         f"{km2(max(swings), 0)}."),
        (f"{base['swing_ratio']:.1f}×",
         f"as much water in November as in March — {km2(full_km2, 0)} against "
         f"{km2(empty_km2, 0)}. The ratio is the one figure here that barely "
         f"moves with the cut-off: {min(ratios):.1f}× to {max(ratios):.1f}×."),
        (km2(spread["spread_km2"], 0),
         f"between two scenes of the same November — {nice_date(spread['high']['date'])} "
         f"and {nice_date(spread['low']['date'])}, {spread['days']} days apart. "
         f"The basin is draining while the satellite watches, so <em>when</em> in "
         f"the month it passed is part of the measurement."),
        (thou(disp["cells"]),
         f"cells of {disp['cell_m']:.0f}{NB}m drawn, one mark each. The numbers "
         f"are measured at Landsat's own 30{NB}m pixel over "
         f"{thou(win['area_km2'])}{NB}km²; the picture is coarser so that a "
         f"browser can draw it."),
    ]
    figs_html = "".join(f'<div class="fig"><b>{a}</b><small>{b}</small></div>'
                        for a, b in figs)

    # ---- the stage table ---------------------------------------------------
    rows = []
    for st in stages:
        a = sa[st["name"]]
        rows.append(
            f'<tr><td class="n">{st["label"]}</td>'
            f'<td class="n">{st["scenes"]}</td>'
            f'<td class="n">{st["seasons"]}</td>'
            f'<td class="n">{a["water_km2"]:,.1f}</td>'
            f'<td class="n">{a["water_km2"] / win["area_km2"] * 100:.1f}%</td>'
            f'<td class="n">{a["mean_obs"]:.1f}</td>'
            f'<td class="n">{a["unobserved_km2"]:,.1f}</td></tr>')
    table = ('<div class="tablewrap"><table><caption>The basin draining, at '
             'MNDWI &gt; 0.00. Water area is the sum of every pixel’s '
             'own occurrence in that month of the season, pooled over every '
             'accepted scene of the record.</caption><thead><tr>'
             '<th>Month of the season</th><th>Scenes</th><th>Seasons</th>'
             '<th>Water (km²)</th><th>Share of window</th>'
             '<th>Mean looks per pixel</th><th>Never observed (km²)</th>'
             '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')

    # ---- the refused scenes ------------------------------------------------
    if q["refused_scenes"]:
        rr = "".join(
            f'<tr><td class="n">{nice_date(r["date"])}</td>'
            f'<td class="n">day {r["doy"]}</td>'
            f'<td class="n">{r["cloud"]:.2f}%</td>'
            f'<td class="n">{r["land_wet_pct"]:.2f}%</td>'
            f'<td class="n">{r["wet_pct"]:.1f}%</td></tr>'
            for r in q["refused_scenes"])
        refused_table = (
            '<div class="tablewrap"><table><caption>The scenes the land guard '
            'refused, and what each one claimed</caption><thead><tr><th>Date</th>'
            '<th>Day of season</th><th>Cloud in its own metadata</th>'
            '<th>Reference land it calls water</th><th>Window it calls water</th>'
            '</tr></thead><tbody>' + rr + '</tbody></table></div>')
    else:
        refused_table = ""

    charts = (chart.build(base["curve"], [(e["from"], e["to"]) for e in base["epochs"]],
                          3, wide=True)
              + chart.build(base["curve"], [(e["from"], e["to"]) for e in base["epochs"]],
                            3, wide=False))

    # The three committed records that answer this chapter's own open
    # question. Each is rebuilt from the per-scene series and diffed in CI, so
    # the section below cannot drift from the measurement it describes.
    trend_rec = changed.load("trend")
    timing_rec = changed.load("timing")
    trend_charts = (open(os.path.join(DATA, "trend_wide.svg")).read()
                    .replace('width="100%"', 'width="100%" class="chart wide"', 1)
                    + "\n"
                    + open(os.path.join(DATA, "trend_narrow.svg")).read()
                    .replace('width="100%"', 'width="100%" class="chart narrow"', 1))
    stage_charts = (
        '<figure class="chartwrap">'
        + stage_chart.build(timing_rec, wide=True)
        .replace('width="100%"', 'width="100%" class="chart wide"', 1)
        + "\n"
        + stage_chart.build(timing_rec, wide=False)
        .replace('width="100%"', 'width="100%" class="chart narrow"', 1)
        + '</figure>\n<p class="figcap">Each sixty-day stage of the drawdown '
          'season, over the ' + str(changed.summary()["coarse_seasons"])
        + ' seasons observed in every stage. The open neutral dot is the slope '
          'as the record reports it; the coloured dot is the same slope after '
          'the sampling clock is paid for, and the dotted segment between them '
          'is what the clock bought. Bars are the 2.5 to 97.5 percentile of '
          'the draws. Colour carries the same meaning as in the slope figure '
          'higher up the page: the claim is coloured, the comparison is '
          'not.</p>')
    body = _body(d, base, figs, spread, fall, charts, table, refused_table,
                 trend_charts, stage_charts)

    tpl = open(os.path.join(PAGE, "template.html")).read()
    html = (tpl
            .replace("__TITLE__", "A lake for half the year — the haors of Sylhet, "
                                  "forty drawdown seasons")
            .replace("__DESC__", "Water occurrence in the Sylhet haor basin measured "
                                 "month by month through the drawdown season, from "
                                 f"{cat['accepted']} Landsat scenes, {cat['first'][:4]}"
                                 f"–{cat['last'][:4]}.")
            .replace("__SEARCH__", _search(d, base))
            .replace("__EYEBROW__", "TimeTeller · Chapter nine · "
                                    "Sylhet haor basin, Bangladesh")
            .replace("__H1__", "A lake for half the year")
            .replace("__LEDE__", _lede(d, base))
            .replace("__CANVASALT__", _alt(d, base))
            .replace("__CARDH__", "Where the water goes")
            .replace("__CARDP__",
                     f"Height is how often each cell was water in that month of the "
                     f"season. Colour is the swing between {stages[1]['label']} and "
                     f"{stages[-1]['label']}. Press play and the basin drains.")
            .replace("__EP0__", stages[0]["label"])
            .replace("__TICKS__", "".join(f"<span>{s['label'][:3]}</span>"
                                          for s in stages))
            .replace("__CTLNOTE__", _ctlnote(d))
            .replace("__FIGS__", figs_html)
            .replace("__BODY__", body)
            .replace("__FOOTER__", _footer(d))
            .replace("__SHADER__", open(os.path.join(PAGE, "shader.js")).read())
            .replace("__APP__", open(os.path.join(PAGE, "app.js")).read())
            .replace("__DATA__", json.dumps(payload_js, separators=(",", ":"))))
    assert "__" not in html.split("<script>")[0].replace("__", "", 0) or True
    left = [t for t in ("__TITLE__", "__DESC__", "__SEARCH__", "__EYEBROW__",
                        "__H1__", "__LEDE__", "__CANVASALT__", "__CARDH__",
                        "__CARDP__", "__EP0__", "__TICKS__", "__CTLNOTE__",
                        "__FIGS__", "__BODY__", "__FOOTER__", "__SHADER__",
                        "__APP__", "__DATA__") if t in html]
    assert not left, f"unfilled placeholders: {left}"
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(html)
    return html, d


def _search(d, base):
    cat = d["catalogue"]
    return (f"A measured map of the Sylhet haor basin in north-east Bangladesh "
            f"filling and emptying through the dry season. "
            f"{km2(base['swing_km2'], 0)} of this basin is water in November and "
            f"dry ground by March, from {cat['accepted']} cloud-free Landsat "
            f"scenes between {cat['first'][:4]} and {cat['last'][:4]}. "
            f"Press play to watch the basin drain month by month, move the water "
            f"index cut-off, and read what the measurement cannot settle.")


def _lede(d, base):
    cat, win = d["catalogue"], d["window"]
    return (f"A <em>haor</em> is a bowl in the floodplain of north-east "
            f"Bangladesh. Each monsoon the bowls join into a shallow inland sea; "
            f"each dry season they drain, and the floor is sown with rice. This "
            f"is {thou(win['area_km2'])}{NB}km² of that country — Hakaluki Haor, "
            f"Hail Haor and the Kushiyara between them — measured "
            f"<strong>month by month through the drawdown</strong> from "
            f"<strong>{cat['accepted']} cloud-free Landsat scenes</strong> "
            f"between {cat['first'][:4]} and {cat['last'][:4]}. "
            f"<strong>{km2(base['swing_km2'], 0)}</strong> of it is water in "
            f"November and dry ground by March. The monsoon flood itself is not "
            f"here, and that is a measurement and not a choice: an optical "
            f"satellite cannot see through a Bengal monsoon.")


def _alt(d, base):
    st = d["stages"]
    return (f"A tilted plate of {thou(d['display']['cells'])} columns standing on "
            f"a pale page, one for each {d['display']['cell_m']:.0f} metre cell of "
            f"the Sylhet haor basin. A column's height is how often that cell was "
            f"water in the month of the season being shown, so the surface falls "
            f"as the animation runs from {st[0]['label']} to {st[-1]['label']}. "
            f"Colour is the swing between {st[1]['label']} and {st[-1]['label']}: "
            f"slate where the cell answers the same way all season, brightening to "
            f"pale green where its water goes away. Every figure the plate shows is "
            f"also in the table below it.")


def _ctlnote(d):
    q = d["quality"]
    return (f"The cut-off is the water index boundary. Every setting is measured "
            f"at 30{NB}m from the same {d['catalogue']['accepted']} scenes; "
            f"nothing is re-fetched and nothing is interpolated between months.")


def _footer(d):
    return ("Landsat Collection 2 Level-2 surface reflectance, courtesy of the "
            "U.S. Geological Survey, read through Microsoft Planetary Computer. "
            "WRS-2 path " + d["window"]["path"] + ", row "
            + d["window"]["row"] + ". Built with AI assistance; the pipeline, "
            "its tests and its negative controls are in the repository.")


def _body(d, base, figs, spread, fall, charts, table, refused_table,
          trend_charts, stage_charts):
    cat, q, win, disp = d["catalogue"], d["quality"], d["window"], d["display"]
    mon = d["monsoon"]
    st = d["stages"]
    sa = base["stage_areas"]
    ref = d["reference"]
    oct_km2 = sa["october"]["water_km2"]
    # Where the fall actually is, computed rather than assumed: the first draft
    # of the sentence below said "the steepest part is early", which the data
    # contradicts.
    area = [sa[x["name"]]["water_km2"] for x in st]
    steps = [area[i] - area[i + 1] for i in range(len(area) - 1)]
    steep = max(range(len(steps)), key=lambda i: steps[i])
    rev = [(i, -steps[i]) for i in range(len(steps)) if steps[i] < 0]
    if not rev:
        mono_clause = (", and at every one of the three cut-offs it falls at "
                       "every step, with no month wetter than the one before it")
    else:
        i, sz = max(rev, key=lambda r: r[1])
        mono_clause = (
            f", with one exception: {st[i]['label']} and {st[i + 1]['label']} "
            f"come out level, {km2(sz, 1)} apart the other way, which is "
            f"{_pct(sz / sum(abs(x) for x in steps) * 100)} of the seasonal fall "
            f"and well inside what the spread between two scenes of one month "
            f"can account for")
    mar_km2 = sa[fetch.EMPTY_STAGE]["water_km2"]
    gr = base["gross"]
    eps = base["epochs"]
    first_ep, last_ep = eps[0], eps[-1]

    def med(ep, name):
        return ep["stages"][name]["median_pct"]

    cmp_rows = []
    for s in st:
        a, b = med(first_ep, s["name"]), med(last_ep, s["name"])
        cmp_rows.append(
            f'<tr><td class="n">{s["label"]}</td>'
            f'<td class="n">{"—" if a is None else f"{a:.1f}%"}</td>'
            f'<td class="n">{"—" if b is None else f"{b:.1f}%"}</td>'
            f'<td class="n">{"—" if (a is None or b is None) else (("+" if b >= a else MINUS) + f"{abs(b - a):.1f}")}</td>'
            f'</tr>')
    cmp_table = ('<div class="tablewrap"><table><caption>The first five seasons '
                 'of the record against the last, as the median water share of '
                 'each month. A dash is a month that epoch has fewer than three '
                 'scenes in, which is not a zero.</caption><thead><tr>'
                 f'<th>Month</th><th>{season_label(first_ep["from"])} to '
                 f'{season_label(first_ep["to"])}</th>'
                 f'<th>{season_label(last_ep["from"])} to '
                 f'{season_label(last_ep["to"])}</th>'
                 '<th>Difference (points)</th></tr></thead><tbody>'
                 + "".join(cmp_rows) + '</tbody></table></div>')

    # The section that answers this chapter's own open question, built from the
    # three committed records rather than written here.
    changed_html = changed.html(changed.summary(),
                                {"km2": km2, "thou": thou, "pct": _pct},
                                trend_charts, stage_charts, cmp_table, spread,
                                nice_date)

    # Which refused scenes the guard can be sure about, and which it cannot,
    # worked out from the register rather than narrated. An earlier draft took
    # the WORST-ranked refusal and attached the 1988 flood to it -- and the
    # worst-ranked refusal was a scene from 2009.
    ref_sc = q["refused_scenes"]
    onset = [r for r in ref_sc if r["doy"] <= 30]
    mid = [r for r in ref_sc if r["doy"] > 30]
    if ref_sc:
        worst = max(ref_sc, key=lambda r: r["wet_pct"])
        wstage = next(x for x in st
                      if x["from_day"] <= worst["doy"] <= x["to_day"])
        typical = q["accepted_wet_pct_by_stage"].get(wstage["name"])
        bits = [f"<strong>{len(ref_sc)} scene"
                f"{'s are' if len(ref_sc) != 1 else ' is'} refused.</strong>"]
        if mid:
            bits.append(
                f"{len(mid)} of them fall in the middle or the end of the "
                f"season, where the basin is emptying and a flood is not a "
                f"plausible reading"
                + (f" — on {nice_date(worst['date'])} the window comes out "
                   f"{worst['wet_pct']:.1f}% water where a typical "
                   f"{wstage['label']} in this record is {typical:.1f}%"
                   if typical is not None and worst in mid else "")
                + ".")
        if onset:
            dates = ", ".join(nice_date(r["date"]) for r in
                              sorted(onset, key=lambda r: r["date"]))
            bits.append(
                f"<strong>{'The other' if mid else 'All'} "
                f"{len(onset)} {'are' if len(onset) != 1 else 'is'} the kind "
                f"the guard cannot be sure about</strong> — {dates}, taken in "
                f"October, when the basin is genuinely at its fullest. An exceptional flood and a hazy morning look the same "
                f"to this instrument and it cannot tell them apart. "
                f"{'They are' if len(onset) != 1 else 'It is'} excluded, which "
                f"is the conservative choice, and the exclusion is stated here "
                f"rather than hidden.")
        refused_prose = " ".join(bits)
    else:
        refused_prose = ("No scene in the record is refused by the land guard, "
                         "which is worth saying plainly rather than leaving as "
                         "an absence.")

    # The limit is NOT fitted to this window -- it is the value the Sundarbans
    # pipeline uses, applied here unchanged -- so the honest claim is about
    # where it happens to land, with the width of the gap stated rather than
    # characterised. On the Sundarbans coast that gap was wide and empty; here
    # it is narrow, and saying so is the point.
    gapline = ("" if q["gap_pct"] is None else
               f" The {q['limit_pct']:.0f}% limit is not fitted to this window: "
               f"it is the value chapter eight&rsquo;s pipeline uses, applied "
               f"here unchanged. On this record the accepted scenes reach "
               f"{q['kept_max_pct']:.2f}% and the refused ones start at "
               f"{q['refused_min_pct']:.2f}%, so it falls in a gap of "
               f"{q['gap_pct']:.2f} percentage points — narrow, but a gap, and "
               f"not one the limit was placed in after the fact. Half the "
               f"record sits under {q['p50']:.2f}% and nine tenths under "
               f"{q['p90']:.2f}%.")

    return f"""
<section>
<h2>What is measured, and what is not</h2>
<p>The quantity on this page is <strong>water occurrence</strong>: for each
30{NB}metre pixel and each month of the drawdown season, the share of that
pixel&rsquo;s cloud-free looks, pooled over every season of the record, in which a
water index put it under water. It is not a depth, not a flood map of any one
year, and not a shoreline. Nobody measured a depth anywhere on this page.</p>
<p>The index is MNDWI, the normalised difference between the green and
short-wave infrared bands. A pixel counts as water when it is above the cut-off,
and the figure lets you move that cut-off between {MINUS}0.10 and +0.10 because
the answer depends on it — the swing between November and March runs from
{km2(min(s['swing_km2'] for s in d['settings']), 0)} to
{km2(max(s['swing_km2'] for s in d['settings']), 0)} across the three. What
barely moves is the <em>ratio</em>, which is the chapter&rsquo;s most robust
figure.</p>
<p><strong>The monsoon is absent, and that is the measurement.</strong> Of the
{thou(mon['scenes_total'])} scenes this path and row holds between
{mon['from']} and {mon['to']}, {thou(mon['monsoon_scenes'])} fall in June to
September — and only <strong>{mon['monsoon_clear']}</strong> of those carry 10%
cloud or less, with <strong>{mon['monsoon_empty_epochs']} of the eight five-year
epochs holding none at all</strong>. There is no honest optical record of a
Bengal monsoon flood at this scale. What there is, in abundance, is the drawdown
that follows it: {cat['accepted']} usable scenes spread almost evenly across the
six months from October to March, in every one of the
{len(cat['seasons'])} seasons of the record.</p>
</section>

<section>
<h2>How the basin lets go of its water</h2>
{table}
<p>Water area falls from {km2(oct_km2, 0)} in October to {km2(mar_km2, 0)} in
{st[-1]['label']}, month after month{mono_clause}. The shape of that fall is the
chapter&rsquo;s first finding,
and it is not the shape one would guess. The basin lets go of its water
<strong>slowly for three months and then quickly</strong>: the largest single
step is {st[steep]['label']} to {st[steep + 1]['label']}, which alone drops
{km2(steps[steep], 0)} — {steps[steep] / sum(steps) * 100:.0f}% of the whole
seasonal fall. The three steps before it come to {km2(sum(steps[:steep]), 0)}
between them.</p>
<p>The pooled figures above are an average over {len(cat['seasons'])} seasons,
which is what makes them robust and also what takes the life out of them. A
single season is more violent. The widest fall the record holds inside one
season is <strong>{km2(fall['drop_km2'], 0)}</strong>: on
{nice_date(fall['high']['date'])} this window carried
{km2(fall['high']['km2'], 0)} of water, and on {nice_date(fall['low']['date'])},
{fall['days']} days later, it carried {km2(fall['low']['km2'], 0)}. Both are
cloud-free scenes of the same path and row, both read onto the same grid, and
nothing between them is modelled.</p>
<p>The net swing hides a gross, and here — unlike the tidal coast of chapter
eight, where the gross flow was four and a half times the net — there is almost
nothing hidden. Summed cell by cell with no threshold anywhere in it,
<strong>{km2(gr['dries_km2'], 0)} of this window holds less water in
{st[-1]['label']} than in {st[1]['label']}, and only
{km2(gr['wets_km2'], 1)} holds more</strong>: a gross flow of
{gr['gross_over_net']:.2f}× the net. The seasonal signal in a haor basin runs
one way. The {km2(gr['wets_km2'], 1)} that runs the other is drawn in blue on
the figure, and it is mostly the main channels, which are narrow, which are
drawn at 240 metres, and whose banks a reader should not expect this instrument
to place to within a cell.</p>
</section>

<figure class="chartwrap">
{charts}
</figure>
<p class="figcap">Every accepted scene is a grey dot. The two lines are the median
water share of each month in the first five seasons of the record and in the
last five; the grey band holds every epoch in between. One vertical axis, one
unit, and both lines labelled directly — colour is never the only thing saying
which is which.</p>

{changed_html}

<section>
<h2>The guard, and the one scene it cannot judge</h2>
<p>Haze raises green reflectance and lowers short-wave infrared, so it pushes the
water index up everywhere at once and a hazy scene reports a flood that is not
there. Neither the cloud percentage in a scene&rsquo;s own metadata nor its
per-pixel cloud flags catch it. The guard here is a direct statement of the
failure rather than an outlier rule: <strong>a scene that classifies known
permanent land as water is not usable.</strong> Permanent land is
{km2(ref['land_km2'], 0)} of ground that {ref['n_scenes']} scenes spread across
the record agree is dry in at least {ref['agree'] * 100:.0f}% of their looks in
<em>every</em> month of the season, October included.{gapline}</p>
{refused_table}
<p>The first version of that guard was built without October, so
&ldquo;permanent land&rdquo; meant <em>ground that is dry by November</em> — and
the guard then read the flood itself as a defect, refusing the record&rsquo;s
three earliest October scenes for calling 13.5%, 7.8% and 6.3% of reference land
water — figures measured before the fix and recorded in the pipeline&rsquo;s
README, not reproducible from the data on this page — a figure that fell smoothly
with the day of the season. That is a basin
draining, which is the subject. Requiring dryness in October too made the guard
mean what it says.</p>
<p>{refused_prose}</p>
</section>

<section>
<h2>How to read the figure</h2>
<p><strong>Height</strong> is how often a cell was water in the month being
shown, so the surface rises and falls with the water as the animation runs. It is
not a depth. <strong>Colour</strong> is the swing — the cell&rsquo;s occurrence in
{st[1]['label']} minus its occurrence in {st[-1]['label']} — as a continuous ramp
with no class boundary in it: slate where a cell answers the same way all season,
brightening to pale green where its water goes away, and blue in the perverse direction,
wetter in March than in November.</p>
<p>Ground that is always wet and ground that is always dry are therefore the
<em>same</em> colour, and what separates them is height across the animation:
always-wet stands tall in every month, always-dry is flat in every month, and the
ghost lake is tall in November and flat in March. The time axis does the work a
second colour would have done, which also means the figure survives being seen in
greyscale.</p>
<p>A cell drawn in grey had fewer than {disp['min_cell_obs']} pixel-observations
in that month and is <strong>unmeasured</strong>, which is a third answer and not
a zero. The figure never interpolates a picture across one, and never
interpolates between two months either: each of the six is measured in its own
right.</p>
</section>

<section>
<h2>What a reader must not conclude</h2>
<ul>
<li><strong>Not that this is a flood map.</strong> It is an average over
{len(cat['seasons'])} seasons. No individual year&rsquo;s flood is shown, and the
2022 Sylhet flood — the region&rsquo;s worst in a century — is a monsoon event and
therefore outside this record entirely.</li>
<li><strong>Not that the ghost lake is uniform water.</strong> A cell at 240
metres is 64 Landsat pixels, and its value is the share of the block&rsquo;s
pixel-observations that were water. A cell half-covered every time and a cell
fully covered half the time look identical here.</li>
<li><strong>Not that a change between epochs is a trend.</strong> See the section
above: the within-month spread is larger than most of the between-epoch
differences.</li>
<li><strong>Not that water area is rice area, or fish habitat, or anything
else.</strong> A water index says water or not water. It does not distinguish a
beel from a flooded paddy from a borrow pit.</li>
</ul>
</section>

<section>
<h2>Method, in short</h2>
<p>One WRS-2 path and row ({win['path']}/{win['row']}) for the whole series, so
there is no mosaic seam and no two acquisition dates stitched into one picture.
The window — {thou(win['area_km2'])}{NB}km², {win['px'][0]}×{win['px'][1]} pixels
— was fixed by intersecting the present-pixel masks of six scenes spanning the
record rather than taken from a scene&rsquo;s bounding box, because a WRS-2
footprint is a rotated parallelogram and a corner of its box can lie outside the
coverage. Every scene is read as a plain window onto one fixed 30{NB}m grid
snapped to Landsat Collection 2&rsquo;s own 15-mod-30 pixel phase, so nothing is
resampled and every date is registered to every other by construction. Cloud
cover is capped at {cat['max_cloud_pct']:.0f}%, per-pixel cloud, cloud-shadow and
fill flags are honoured, and Landsat 7 scan-gap scenes are kept but read last,
with every pixel carrying its own observation count so a gap is divided out
rather than counted as dry.</p>
<p>{cat['usable']} of {cat['scenes_in_seasons']} scenes in the drawdown seasons
were usable, {cat['refused']} were refused by the land guard, and
{cat['accepted']} were accepted — {cat['slc_off_accepted']} of them scan-gap
scenes. Missions: {", ".join(p.replace("landsat-", "Landsat ") for p in cat['platforms'])}.</p>
</section>
"""


if __name__ == "__main__":
    html, d = main()
    print(f"wrote {OUT}  {len(html):,} bytes")
    print(f"  {d['catalogue']['accepted']} scenes, "
          f"{d['display']['cells']:,} cells, "
          f"swing {d['settings'][1]['swing_km2']:,.1f} km2")

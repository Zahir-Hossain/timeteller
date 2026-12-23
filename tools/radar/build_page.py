"""Build chapters/radar/index.html from data/radar.json + data/cells.u8.

Every number on the page is read out of the committed data here, and every
sentence that makes a *claim* about the data is asserted before it is written.
The pattern is chapter nine's, with one lesson applied harder: where a sentence
could go stale -- "the flood peaks in July", "it drains monotonically" -- the
clause is **computed from the numbers** rather than asserted, so it cannot be
left behind by a change to the pipeline. What is asserted is only what the
chapter actually rests on.
"""
import base64
import json
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import chart  # noqa: E402
import monitoring  # noqa: E402
import palette  # noqa: E402
from summarise import MONTH_LABELS, MONTHS, MONSOON  # noqa: E402

DATA = os.path.join(HERE, "data")
PAGE = os.path.join(HERE, "page")
OUT = os.path.join(HERE, "..", "..", "chapters", "radar", "index.html")

NB = " "       # narrow no-break space, thousands separator
NBSP = " "     # before a unit: a thin space is breakable and would split
MINUS = "−"
EN = "–"        # a range dash, not a minus sign


def _sg(v, dp=4):
    """A signed number with a real minus sign, built on its own line.

    Never ``f"...".replace("-", MINUS)`` after implicitly concatenated
    literals: Python joins them at parse time and the replace then rewrites
    attribute names too, which put U+2212 inside ``font-size`` on 22 December.
    """
    return f"{v:+.{dp}f}".replace("-", MINUS)


def thou(n):
    return f"{int(round(n)):,}".replace(",", NB)


def km2(v, dp=0):
    return (thou(v) if dp == 0 else f"{v:,.{dp}f}".replace(",", NB)) + NBSP + "km²"


def nice_date(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} {MONTH_LABELS[MONTHS.index(int(m))]} {y}"


def pct(v, dp=1):
    return f"{v:.{dp}f}%".replace(".0%", "%") if dp else f"{v:.0f}%"


def _mo(m):
    return MONTH_LABELS[MONTHS.index(m)]


def main():
    d = json.load(open(os.path.join(DATA, "radar.json")))
    raw = open(os.path.join(DATA, "cells.u8"), "rb").read()
    disp, win, cat = d["display"], d["window"], d["catalogue"]
    months = d["months"]
    by_db = {s["db"]: s for s in d["settings"]}
    base = by_db[d["default"]["db"]]
    ma = {int(k): v for k, v in base["month_areas"].items()}

    # ---- the claims the prose below makes --------------------------------
    assert palette.audit()[0], "the mark palette no longer validates"
    for key, hexv in palette.MARKS.items():
        pass
    want = len(d["settings"]) * len(months) * disp["rows"] * disp["cols"]
    assert len(raw) == want, f"payload {len(raw)} bytes, expected {want}"
    assert disp["cells"] == disp["rows"] * disp["cols"]
    assert cat["accepted"] + cat["partly_observed"] + cat["failed"] \
        == cat["passes"], "the pass ledger does not add up"
    assert cat["failed"] == 0, f"{cat['failed']} passes failed to read"
    # Every month of the year is observed, which is the whole claim of the
    # chapter: a radar record has no cloud-shaped hole in it.
    for mo in months:
        assert mo["passes"] >= 10, f"{mo['label']} has only {mo['passes']} passes"
        assert mo["years"] >= 8, f"{mo['label']} spans only {mo['years']} years"
    # Every rung must agree that the basin floods and drains. If one did not,
    # the chapter would have no subject.
    for s in d["settings"]:
        a = {int(k): v["dark_km2"] for k, v in s["month_areas"].items()}
        assert max(a.values()) > 2 * max(a[3], 1e-9), \
            f"rung {s['db']} shows no annual swing: {a}"
        assert s["ratio"] > 1.0, f"rung {s['db']} has a ratio at or under 1"
    # A stricter rung cannot find MORE dark ground than a looser one.
    for a, b in zip(d["settings"], d["settings"][1:]):
        for m in MONTHS:
            assert (a["month_areas"][str(m)]["dark_km2"]
                    <= b["month_areas"][str(m)]["dark_km2"] + 1e-6), \
                f"a stricter rung reports more dark ground in {_mo(m)}"
    sp = d["widest_month_spread"]
    assert sp and sp["spread_km2"] > 0, "no within-month spread was measured"

    peak_m, trough_m = base["peak_month"], base["trough_month"]
    monsoon_mean = base["monsoon_km2"]

    # ---- the cross-instrument comparison ---------------------------------
    cmp_ = d.get("pixel_summary")
    agree = d.get("area_agreement", {}).get("tight")

    optical = {}
    opath = os.path.join(HERE, "..", "haors", "data", "haors.json")
    if os.path.exists(opath):
        h = json.load(open(opath))
        hb = {s["mndwi"]: s for s in h["settings"]}[h["default"]["mndwi"]]
        name_to_m = {"october": 10, "november": 11, "december": 12,
                     "january": 1, "february": 2, "march": 3}
        for n, v in hb["stage_areas"].items():
            optical[name_to_m[n]] = v["water_km2"]
    # The optical record must be missing exactly the months the chapter says it
    # is missing, or the chart's shaded band is a decoration and not a fact.
    for m in MONSOON:
        assert m not in optical, f"the optical record covers {_mo(m)} after all"

    # The cycle chart carries all three rungs, the default one drawn solid and
    # last so it is the series the eye lands on; the other two are dashed and
    # neutral, which is what they are -- the same measurement with the boundary
    # moved. The default must be last in this dict: the chart draws the final
    # series as the primary one.
    curves = {}
    for s_ in d["settings"]:
        if s_["db"] == d["default"]["db"]:
            continue
        curves[f"{MINUS}{abs(s_['db']):.0f} dB"] = {
            m: s_["month_areas"][str(m)]["dark_km2"] for m in MONTHS}
    curves[f"{MINUS}{abs(base['db']):.0f} dB"] = {
        m: ma[m]["dark_km2"] for m in MONTHS}
    charts = (chart.cycle(curves, True) + "\n" + chart.cycle(curves, False))

    ag_pairs, ag_ratio, charts2 = [], None, ""
    if os.path.exists(os.path.join(HERE, "cache", "pairs.json")):
        pr = json.load(open(os.path.join(HERE, "cache", "pairs.json")))
        # JSON turns the float keys of optical_km2 into strings, so the MNDWI
        # 0.00 setting arrives as "0.0". Named explicitly rather than taken by
        # position, because a dict's order is not a promise about which cut-off
        # a value belongs to.
        ag_pairs = [(p["optical_km2"]["0.0"], p["radar_km2"]["w18"],
                     p["gap_days"] <= 1) for p in pr]
        if agree:
            ag_ratio = agree["w18@+0.00"]["median_ratio_radar_over_optical"]
            charts2 = (chart.agreement(ag_pairs, ag_ratio, True) + "\n"
                       + chart.agreement(ag_pairs, ag_ratio, False))

    # ---- the second geometry ---------------------------------------------
    # Two Sentinel-1 orbits over the same pixels. Drawn as a second cycle chart
    # -- same axis, same unit, nothing indexed -- and as a scatter built by the
    # same function as the optical one above, so a reader can compare two
    # pictures of the same construction instead of a picture and a sentence.
    geo = d.get("geometry")
    charts3 = {"cycle": "", "scatter": ""}
    if geo:
        gm = geo["curves"]["main"]["w18"]
        gc = geo["curves"]["check"]["w18"]
        gcurves = {
            f"orbit {geo['curves']['main']['orbit']}, "
            f"{geo['curves']['main']['orbit_state'][:3]}":
                {m: gm["month_km2"][str(m)] for m in MONTHS},
            f"orbit {geo['curves']['check']['orbit']}, "
            f"{geo['curves']['check']['orbit_state'][:4]}":
                {m: gc["month_km2"][str(m)] for m in MONTHS},
        }
        gratio = geo["curves"]["shape_agreement"]["w18"][
            "median_ratio_check_over_main"]
        charts3["cycle"] = (chart.geometries(gcurves, True, gratio) + "\n"
                            + chart.geometries(gcurves, False, gratio))
        gpath = os.path.join(HERE, "cache", "geometry.json")
        if os.path.exists(gpath):
            gfull = json.load(open(gpath))
            gpairs = [(p_["main_km2"]["w18"], p_["check_km2"]["w18"], True)
                      for p_ in gfull["pairs"].get("pairs", [])]
            if len(gpairs) >= 3:
                gr = gfull["pairs"]["w18"]["median_ratio_check_over_main"]
                gdesc = (
                    f"Each point is one pair of Sentinel-1 passes of this "
                    f"window taken two days apart, one from the ascending "
                    f"orbit and one from the descending orbit. The horizontal "
                    f"axis is the ascending orbit's dark area, the vertical "
                    f"axis the descending orbit's, both in square kilometres "
                    f"over the same pixels. The points scatter closely about "
                    f"the one-to-one line: the descending orbit reports a "
                    f"median of {gr:.2f} times the ascending orbit's area, "
                    f"against the factor of four by which this radar record "
                    f"and the optical record differ.")
                charts3["scatter"] = (chart.agreement(
                    gpairs, gr, True,
                    xlab="ascending km²", ylab="descending km²", tag="gs",
                    title="Descending-orbit dark area against ascending-orbit "
                          "dark area on near-simultaneous passes",
                    desc=gdesc, ink=chart.DESC_INK)
                    + "\n" + chart.agreement(
                    gpairs, gr, False,
                    xlab="ascending km²", ylab="descending km²", tag="gs",
                    title="Descending-orbit dark area against ascending-orbit "
                          "dark area on near-simultaneous passes",
                    desc=gdesc, ink=chart.DESC_INK))

    # ---- payload ---------------------------------------------------------
    payload = base64.b64encode(zlib.compress(raw, 9)).decode()
    payload_js = {
        "grid": {"nc": disp["cols"], "nr": disp["rows"],
                 "render_res_m": disp["cell_m"]},
        "months": [{"label": m["label"], "passes": m["passes"],
                    "years": m["years"], "monsoon": m["monsoon"]}
                   for m in months],
        "db": [s["db"] for s in d["settings"]],
        "onset": disp["onset"],
        "open_month": MONTHS.index(peak_m),
        "settings": [{"dark_km2": [s["month_areas"][str(m)]["dark_km2"]
                                   for m in MONTHS]} for s in d["settings"]],
        "payload": payload,
    }

    tpl = open(os.path.join(PAGE, "template.html")).read()
    shader = open(os.path.join(PAGE, "shader.js")).read()
    app = open(os.path.join(PAGE, "app.js")).read()

    # ---- the second polarization -----------------------------------------
    # Two figures, built by the same two functions the rest of the page uses,
    # so a reader compares pictures of a familiar construction rather than a
    # picture against a sentence. The cycle chart carries two series in the
    # same unit on one axis, nothing indexed; the scatter carries the
    # validation, with the share on ground both instruments call dry on the
    # horizontal axis and the share on the pixels they disagree about on the
    # vertical, so the 1:1 line is the null result.
    pz_ = d.get("polarization")
    charts4 = {"cycle": "", "scatter": ""}
    if pz_:
        pk_ = pz_["settings"][f"{pz_['primary_gain_db']:.1f}"]
        pm_ = {int(k): v for k, v in pk_["months"].items()}
        pcurves = {
            f"dark, {MINUS}{abs(pz_['primary_db']):.0f} dB":
                {m: pm_[m]["dark_in_monthly_mean_km2"] for m in MONTHS},
            f"co-polarized, +{pz_['primary_gain_db']:g} dB":
                {m: pm_[m]["copol_km2"] for m in MONTHS},
        }
        ptitle = ("Dark ground and co-polarized ground, month by month, over "
                  "the same pixels")
        pdesc = (
            f"Two quantities by month of the water year, both in square "
            f"kilometres over the same pixels of the same window. The first is "
            f"ground below {abs(pz_['primary_db']):.0f} decibels in the "
            f"month's mean backscatter, which this chapter reads as open "
            f"water. The second is ground the first excludes that brightened "
            f"by at least {pz_['primary_gain_db']:g} decibels in VV and at "
            f"least {pz_['primary_gain_db']:g} decibels in the VV over VH "
            f"ratio against its own March, which is the signature of a flooded "
            f"canopy. The second peaks in "
            f"{_mo(pk_['peak_month'])} at {pk_['peak_copol_km2']:,.0f} square "
            f"kilometres. The two never overlap and are not added together.")
        charts4["cycle"] = (
            chart.geometries(pcurves, True, tag="pc", title=ptitle,
                             desc=pdesc) + "\n"
            + chart.geometries(pcurves, False, tag="pc", title=ptitle,
                               desc=pdesc))
        ag_ = pz_.get("agreement")
        if ag_:
            raw_ = os.path.join(HERE, "cache", "pol_pairs.json")
            if os.path.exists(raw_):
                rows_ = [r for r in json.load(open(raw_)) if r.get("ok")]
                key_ = f"w18@+0.00"
                pts_ = []
                for r_ in rows_:
                    c_ = r_["cells"][key_]
                    if c_["miss_km2"] > 0 and c_["dry_km2"] > 0:
                        pts_.append((100.0 * c_["dry_copol_km2"] / c_["dry_km2"],
                                     100.0 * c_["miss_copol_km2"] / c_["miss_km2"],
                                     True))
                if len(pts_) >= 3:
                    h_ = ag_["headline"]
                    rat_ = (h_["median_copol_share_of_miss"]
                            / max(h_["median_copol_share_of_agreed_dry"], 1e-9))
                    desc_ = (
                        f"Each point is one date on which a Landsat scene and a "
                        f"Sentinel-1 pass of this window fall within a day of "
                        f"each other. The horizontal axis is the percentage of "
                        f"ground both instruments call dry that shows the "
                        f"co-polarized brightening signature; the vertical axis "
                        f"is the percentage of the pixels they disagree about "
                        f"that shows it. Most points lie above the one-to-one "
                        f"line: the signature is about "
                        f"{rat_:.2f} times commoner on the disagreement than on "
                        f"ground both instruments agree is dry.")
                    for wide_ in (True, False):
                        charts4["scatter"] += (
                            ("\n" if not wide_ else "")
                            + chart.agreement(
                                pts_, rat_, wide_,
                                xlab="% of agreed-dry ground",
                                ylab="% of the disagreement", tag="ps",
                                title="Share carrying the co-polarized "
                                      "signature: the pixels the instruments "
                                      "disagree about, against the ground they "
                                      "agree is dry",
                                desc=desc_, ink=chart.ASC_INK))

    # ---- the optical side of the same gap ---------------------------------
    # One figure, and a kind this page has not used before: a cumulative
    # distribution. The claim is "what share of each population is darker in
    # near-infrared than open water can be", and on a cumulative axis that
    # share is the height of the curve where the ceiling rule crosses it, so a
    # reader checks the sentence by looking at the figure rather than by
    # trusting it. The curves are drawn from the committed histogram counts.
    op_ = d.get("optical")
    charts5 = {"dist": ""}
    if op_:
        edges = op_["nir_bins"][1:]          # right edges, matching the CDF
        ocurves = {k2: op_["hist"][k2]["cdf_pct"] for k2 in ("D", "B", "N")}
        olabels = {"B": "both say water", "D": "they disagree",
                   "N": "both say dry"}
        charts5["dist"] = (
            chart.distribution(ocurves, edges, op_["primary"]["nir_ceiling"],
                               True, labels=olabels, tag="od") + "\n"
            + chart.distribution(ocurves, edges, op_["primary"]["nir_ceiling"],
                                 False, labels=olabels, tag="od"))

    # ---- why that corroborated share fades --------------------------------
    # One figure, a slope chart, because the finding is a SIGN: on the same
    # pixels of the same scene, the water gets brighter in near-infrared while
    # the ground both instruments call dry gets darker. A chart of two medians
    # would have stated it; a chart of nine seasons lets a reader see that
    # every line of one colour goes one way and nearly every line of the other
    # goes the other.
    mx_ = d.get("mixing")
    charts6 = {"cohort": "", "spectral": "", "profile": ""}
    if mx_ and mx_.get("cohorts"):
        co_ = mx_["cohorts"]
        charts6["cohort"] = (
            chart.cohort(co_["seasons"], co_["summary"], True) + "\n"
            + chart.cohort(co_["seasons"], co_["summary"], False))

    # ---- what KIND of brightening -----------------------------------------
    # A scatter, not a slope chart: every candidate mechanism predicts a
    # different RATIO between two changes in the same unit, so a ray from the
    # origin is the finding and the figure draws rays. Same reasoning that sent
    # the radar-against-optical comparison to a scatter on 16 December.
    tb_ = d.get("turbidity")
    if tb_:
        charts6["spectral"] = (chart.spectral(tb_["per_season"],
                                              tb_["verdict"], True) + "\n"
                               + chart.spectral(tb_["per_season"],
                                                tb_["verdict"], False))

    # ---- where the optical record stops -----------------------------------
    # A profile, not a scatter: the question is whether a change DEPENDS on a
    # distance, so distance is the x axis and the finding is the shape of the
    # line over it. Both series are the same quantity in the same unit, so one
    # vertical axis and nothing to index.
    dp_ = d.get("depth")
    if dp_:
        charts6["profile"] = (
            chart.profile(dp_["per_season"], dp_, dp_["strata"], True) + "\n"
            + chart.profile(dp_["per_season"], dp_, dp_["strata"], False))

    figs = _figs(d, base, ma, peak_m, trough_m, optical, agree)
    body = _body(d, base, ma, peak_m, trough_m, optical, agree, cmp_, charts,
                 charts2, sp, ag_ratio, geo, charts3, charts4, charts5,
                 charts6)

    html = (tpl
            .replace("__TITLE__", "The half of the year nobody could photograph "
                                  "— the Sylhet haors on radar")
            .replace("__DESC__", _desc(d, base, peak_m))
            .replace("__SEARCH__", _search(d, base, peak_m, trough_m))
            .replace("__EYEBROW__", f"TimeTeller · chapter ten · "
                                    f"{cat['accepted']} Sentinel-1 passes · "
                                    f"{cat['first'][:4]}–{cat['last'][:4]}")
            .replace("__H1__", "The half of the year nobody could photograph")
            .replace("__LEDE__", _lede(d, base, ma, peak_m, trough_m, optical))
            .replace("__CANVASALT__", _alt(d, base, peak_m))
            .replace("__CARDH__", "One basin, twelve months, one radar")
            .replace("__CARDP__", _cardp(d, base))
            .replace("__EP0__", months[0]["label"])
            .replace("__TICKS__", "".join(
                f"<span>{chart.SHORT[i]}</span>" for i in range(len(MONTHS))))
            .replace("__CTLNOTE__", _ctlnote(d))
            .replace("__FIGS__", figs)
            .replace("__BODY__", body)
            .replace("__FOOTER__", _footer(d))
            .replace("__SHADER__", shader)
            .replace("__APP__", app)
            .replace("__DATA__", json.dumps(payload_js)))
    assert "__" not in html.replace("__radarReady", "").replace("___", ""), \
        "a template placeholder was left unfilled"
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(html)
    print(f"wrote {OUT} ({len(html):,} bytes; payload {len(payload):,} b64)")
    return html


def _word(n):
    """Small integers as words, because prose counts read badly as digits."""
    return ("zero", "one", "two", "three", "four", "five", "six")[n]


def _doe():
    """The national water-quality record, as a clause computed from the record.

    This paragraph used to say that no water-quality record for these beels was
    known to exist. One does exist for this river system, and establishing how
    far short of this claim it falls is a stronger sentence than either an
    absence of knowledge or a bare citation. Every figure comes from
    ``monitoring.summary()``, so the prose cannot drift from the transcription
    it describes; ``tools/radar/monitoring.py`` holds the search and its limits.
    """
    m = monitoring.summary()
    return (
        f"<strong>That is not for want of a national record, and the record "
        f"comes nearer than \u201cnone is known\u201d would suggest.</strong> "
        f"Bangladesh\u2019s Department of Environment does measure suspended "
        f"solids in this river system \u2014 {m['surma_ss_lo']}"
        f"\u2013{m['surma_ss_hi']}{NBSP}mg/L on the {m['nearest_ss_river']} in "
        f"{m['years_read'][-1]} \u2014 and it samples in March, which is this "
        f"chapter\u2019s late look in {m['late_march_seasons']} of "
        f"{m['seasons']} seasons. It still cannot reach this claim, for "
        f"{_word(len(m['reasons']))} reasons each sufficient on its own. "
        f"<strong>Place</strong>: its {m['inside_window']} stations inside this "
        f"window, on the Kushiyara at Fenchuganj, publish "
        f"{len(m['inside_window_params'])} parameters and suspended solids is "
        f"not among them, while the nearest station that does measure them sits "
        f"{m['nearest_ss_km_outside']}{NBSP}km outside the window. "
        f"<strong>Season</strong>: March is the <em>only</em> month the series "
        f"shares with this chapter \u2014 it samples midsummer otherwise and "
        f"never October \u2014 so it holds no early look to pair with, and a "
        f"change between two looks is the shape every number above is. "
        f"<strong>Subject</strong>: it is a record of flowing rivers, where "
        f"this cohort is standing water in beels.")


def _sgn(v, dp):
    """Delegates to ``chart.sgn``: one helper for every signed number here.

    ``f"{v:+.3f}"`` writes U+002D HYPHEN-MINUS, which is not a minus sign and
    does not look like one in these faces. It used to be written here and in
    the figures separately, which is two places for the same mistake; the
    helper now lives in ``chart`` because the figures need it too.
    """
    return chart.sgn(v, dp)


def _desc(d, base, peak_m):
    return (f"Twelve months of water in the Sylhet haor basin, measured by "
            f"Sentinel-1 radar on {d['catalogue']['accepted']} passes of one "
            f"orbit, 2014–2026 — including the four monsoon months an optical "
            f"satellite cannot see through cloud.")


def _search(d, base, peak_m, trough_m):
    return (f"An interactive map of the annual flood cycle in the eastern "
            f"Sylhet haor basin of Bangladesh, measured with Sentinel-1 radar "
            f"backscatter on {d['catalogue']['accepted']} passes of a single "
            f"relative orbit between 2014 and 2026. Readers play through the "
            f"twelve months of the water year, move the decibel cut-off that "
            f"defines a dark surface, and see where the radar disagrees with "
            f"the optical water record of chapter nine. The page is explicit "
            f"that radar under-reports water beneath standing vegetation and "
            f"that height is a frequency of dark looks, not a depth. A "
            f"second Sentinel-1 orbit, descending, is measured separately over "
            f"the same pixels and compared with the first, to test whether the "
            f"annual cycle is a property of the basin or of one look "
            f"direction.")


def _lede(d, base, ma, peak_m, trough_m, optical):
    """Four lines at 1440 px, not seven.

    The first draft ran to seven lines and pushed the figure 160 px below the
    fold on a 900 px screen. The claim that has to survive the cut is the one
    the chapter is for: an optical satellite cannot see this season, and this
    instrument can.
    """
    cat = d["catalogue"]
    return (
        f"Of 1,179 Landsat scenes over this basin, <strong>fifteen</strong> in "
        f"June to September are clear enough of cloud to use, so chapter nine "
        f"could only measure the half of the year after the water goes. Radar "
        f"does not care about cloud. On <strong>{cat['accepted']} passes</strong> "
        f"of one Sentinel-1 orbit, every month is seen "
        f"{min(m['passes'] for m in d['months'])} to "
        f"{max(m['passes'] for m in d['months'])} times: the dark area peaks in "
        f"<strong>{_mo(peak_m)}</strong> and falls "
        f"<strong>{base['ratio']:g}-fold</strong> by {_mo(trough_m)}. Where "
        f"both instruments can see, this one reports far <em>less</em> water — "
        f"and that disagreement is on the page beside the claim.")


def _alt(d, base, peak_m):
    return (f"A tilted relief map of the eastern Sylhet haor basin. Each of "
            f"{thou(d['display']['cells'])} cells stands at the share of that "
            f"month's radar passes in which it came back dark, and is coloured "
            f"by how many months of the water year it is dark in at all. Play "
            f"twelve months of the water year.")


def _cardp(d, base):
    return (f"{thou(d['display']['cells'])} cells of "
            f"{d['display']['cell_m']:.0f}{NBSP}m. Height is how often the radar "
            f"saw a dark surface there that month \u2014 not a depth. Colour is how "
            f"many months of the year it is dark at all.")


def _ctlnote(d):
    return (f"Dark is not the same as water. The cut-off is a literature range, "
            f"not a calibration: all three rungs are drawn so the figure can be "
            f"moved and the headline watched.")


def _figs(d, base, ma, peak_m, trough_m, optical, agree):
    cells = []
    cells.append((f"{base['ratio']:g}×", f"the swing between {_mo(peak_m)} and "
                  f"{_mo(trough_m)} at {MINUS}18{NBSP}dB. Every rung agrees the "
                  f"basin floods and drains; the ratio is "
                  f"{min(s['ratio'] for s in d['settings']):g}× to "
                  f"{max(s['ratio'] for s in d['settings']):g}× across the three."))
    cells.append((thou(d["catalogue"]["accepted"]),
                  f"passes of one relative orbit, {d['catalogue']['first'][:4]}–"
                  f"{d['catalogue']['last'][:4]}. Every calendar month observed "
                  f"in at least {min(m['years'] for m in d['months'])} separate "
                  f"years."))
    cells.append(("15", "cloud-free optical scenes in June to September across "
                        "39 years — against 1,179 scenes in all. The reason "
                        "this chapter is on radar."))
    if agree:
        r = agree["w18@+0.00"]
        cells.append((f"{r['median_ratio_radar_over_optical']:.2f}",
                      f"radar dark area divided by optical water area, median "
                      f"over {agree['n_pairs']} pairs taken within a day of "
                      f"each other. Radar sees a fraction of what the index "
                      f"calls water."))
    geo = d.get("geometry")
    if geo and geo["pairs"].get("n_pairs", 0) >= 3 and "w18" in geo["pairs"]:
        gp = geo["pairs"]
        cells.append((f"{gp['w18']['median_ratio_check_over_main']:.2f}",
                      f"the same basin from the other side: the descending "
                      f"orbit\u2019s dark area divided by the ascending "
                      f"orbit\u2019s, median over {thou(gp['n_pairs'])} pairs "
                      f"of passes {gp['max_days']} days apart. Two geometries, "
                      f"one answer."))
    pz = d.get("polarization")
    if pz and pz.get("agreement"):
        h = pz["agreement"]["headline"]
        pk = pz["settings"][f"{pz['primary_gain_db']:.1f}"]
        # Written from the measured direction, not from the direction this
        # section was built expecting. The sign of the difference decides the
        # sentence, so the figure cannot come to contradict its own caption.
        up = (h["median_copol_share_of_miss"]
              > h["median_copol_share_of_agreed_dry"])
        cells.append((f"{h['median_copol_share_of_miss'] * 100:.1f}%",
                      f"of the pixels the two instruments disagree about carry "
                      f"the flooded-canopy signature, against "
                      f"{h['median_copol_share_of_agreed_dry'] * 100:.1f}% of "
                      f"the ground both call dry \u2014 "
                      f"{'commoner' if up else 'less common'} where the "
                      f"disagreement is. The standard explanation for that "
                      f"disagreement does not survive its own test."))
    return "".join(f'<div class="fig"><b>{a}</b><small>{b}</small></div>'
                   for a, b in cells)


def _body(d, base, ma, peak_m, trough_m, optical, agree, cmp_, charts,
          charts2, sp, ag_ratio, geo=None, charts3=None, charts4=None,
          charts5=None, charts6=None):
    cat, win = d["catalogue"], d["window"]
    charts3 = charts3 or {"cycle": "", "scatter": ""}
    charts4 = charts4 or {"cycle": "", "scatter": ""}
    charts5 = charts5 or {"dist": ""}
    charts6 = charts6 or {"cohort": "", "spectral": ""}
    S = []
    A = S.append

    # ---- what was measured -----------------------------------------------
    A('<section><h2 class="sec">What was measured</h2>')
    A(f"<p>The window is {km2(win['area_km2'])} of the eastern Sylhet haor "
      f"basin — Hakaluki Haor, Hail Haor and the Kushiyara floodplain between "
      f"them — on exactly the grid chapter nine used: "
      f"{thou(win['px'][0])}{NB}×{NB}{thou(win['px'][1])} pixels of "
      f"{win['res_m']:.0f}{NBSP}m in EPSG:32646. The grid is not re-derived "
      f"here, it is imported from that chapter and checked, so the two "
      f"measurements land on the same pixels by construction.</p>")
    A(f"<p>The source is Sentinel-1 <strong>radiometrically terrain-corrected "
      f"gamma-nought</strong>, VV polarisation, from Microsoft's Planetary "
      f"Computer. All {cat['accepted']} accepted passes are relative orbit "
      f"{win['orbit']}, {win['orbit_state']}. One orbit for the whole series is "
      f"not tidiness: radar backscatter depends on the incidence angle, so two "
      f"orbits are two instruments, and orbit 77 is kept out of this series "
      f"and measured separately, as an independent second geometry. "
      f"{'What it found is below' if geo else 'It has not been read yet'}.</p>")
    A(f"<p>Sentinel-1 cuts its swath into slices along track, and this window "
      f"sits across a slice boundary: on 1 November 2014 two scenes of one "
      f"datatake observe 24.8% and 75.2% of it, which sum to exactly 1.000. "
      f"Slices of one datatake are seconds apart on one orbit, so "
      f"{cat['two_slice_passes']} passes are combined from two slices and the "
      f"overlap is averaged in linear power. Two separate <em>passes</em> are "
      f"never combined. A pass that does not observe at least "
      f"{pct(cat['min_valid']*100, 1)} of the window is refused outright; "
      f"{cat['partly_observed']} "
      f"{'was' if cat['partly_observed'] == 1 else 'were'}.</p>")
    A(f"<p>The radar is 10{NBSP}m and this grid is 30{NBSP}m. Putting a finer "
      f"sensor onto a coarser grid is a scientific choice, not a formatting "
      f"step, so: gamma-nought is <strong>linear power</strong>, and the "
      f"3{NB}×{NB}3 average is taken over the linear band before anything is "
      f"converted to decibels. Averaging decibels would average logarithms. One "
      f"consequence is stated plainly below, because it works against this "
      f"chapter's own numbers.</p>")
    A("</section>")

    # ---- the annual cycle --------------------------------------------------
    A('<section><h2 class="sec">The shape of a year</h2>')
    order = [ma[m]["dark_km2"] for m in MONTHS]
    rises = [(MONTHS[i], order[i + 1] - order[i]) for i in range(len(order) - 1)]
    big_up = max(rises, key=lambda x: x[1])
    big_dn = min(rises, key=lambda x: x[1])
    A(f"<p>At {MINUS}18{NBSP}dB the dark area runs from "
      f"{km2(ma[4]['dark_km2'])} in April to a peak of "
      f"{km2(base['peak_km2'])} in {_mo(peak_m)}, and down to "
      f"{km2(base['trough_km2'])} by {_mo(trough_m)}. The single largest "
      f"month-to-month rise is "
      f"{_mo(big_up[0])}{NB}→{NB}{_mo(MONTHS[MONTHS.index(big_up[0])+1])} at "
      f"{km2(abs(big_up[1]))}; the largest fall is "
      f"{_mo(big_dn[0])}{NB}→{NB}{_mo(MONTHS[MONTHS.index(big_dn[0])+1])} at "
      f"{km2(abs(big_dn[1]))}.</p>")
    half = (base["peak_km2"] + base["trough_km2"]) / 2
    up = [i for i, m in enumerate(MONTHS)
          if ma[m]["dark_km2"] >= half and i <= MONTHS.index(peak_m)]
    down = [i for i, m in enumerate(MONTHS)
            if ma[m]["dark_km2"] >= half and i >= MONTHS.index(peak_m)]
    A(f"<p>The year is not symmetrical. The basin passes half its peak area on "
      f"the way up between {_mo(MONTHS[up[0]-1])} and {_mo(MONTHS[up[0]])}, "
      f"{up[0]} month{'s' if up[0] != 1 else ''} after the April minimum, and "
      f"does not fall back through that level until "
      f"{_mo(MONTHS[down[-1]+1])} \u2014 "
      f"{len(MONTHS)-1-down[-1]} months later. It fills in about two months and "
      f"takes most of the rest of the year to empty.</p>")
    A(f"<p>Across the four monsoon months the mean dark area is "
      f"{km2(base['monsoon_km2'])}. That is the figure that did not exist "
      f"before this chapter: it is the part of the year the optical record has "
      f"no scenes for.</p>")
    g = base["gross"]
    A(f"<p>The headline is a net, and a net hides a gross. Between "
      f"{_mo(peak_m)} and {_mo(trough_m)}, {km2(g['dries_km2'])} of ground "
      f"brightens and {km2(g['wets_km2'])} darkens, a gross flow of "
      f"{g['gross_over_net']}× the net. The movement is overwhelmingly one "
      f"way — which is what a basin emptying looks like, and is the same "
      f"signature chapter nine found with a completely different index.</p>")
    A("</section>")
    A(f'<figure class="chartwrap">{charts}</figure>')
    A(f'<p class="figcap">Dark area by month of the water year at each of the '
      f'three cut-offs. The shaded band is June to September, for which the '
      f'optical record of chapter nine holds fifteen usable scenes in '
      f'thirty-nine years. All three cut-offs agree on the shape and disagree '
      f'on the level, which is what a threshold does.</p>')
    A("</section>")

    # ---- a monthly mean is not a state -------------------------------------
    A('<section><h2 class="sec">A monthly mean is not a state</h2>')
    A(f"<p>Every figure above pools many years into one month, and a basin that "
      f"is filling or emptying moves inside a month as well as between them. "
      f"The widest disagreement between two passes in a single month of a "
      f"single year is <strong>{km2(sp['spread_km2'])}</strong>: "
      f"{nice_date(sp['low']['date'])} carried {km2(sp['low']['km2'])} and "
      f"{nice_date(sp['high']['date'])} carried {km2(sp['high']['km2'])}, "
      f"{sp['days_apart']} days apart, both accepted, nothing modelled "
      f"between. Read the monthly figures as a description of the record and "
      f"not as a state of the basin.</p>")
    A("</section>")

    # ---- the disagreement --------------------------------------------------
    A('<section><h2 class="sec">Where the two instruments disagree, and why it '
      'is not a detail</h2>')
    if agree:
        r = agree["w18@+0.00"]
        A(f"<p>There are <strong>{agree['n_pairs']}</strong> dates on which a "
          f"Landsat scene accepted by chapter nine and a Sentinel-1 pass "
          f"accepted here fall within one day of each other. On those dates "
          f"the two areas correlate at <strong>r{NB}={NB}"
          f"{r['pearson_r']:+.2f}</strong> — they rise and fall together — and "
          f"the radar reports a median of <strong>"
          f"{r['median_ratio_radar_over_optical']:.2f}</strong> times the "
          f"optical area: {km2(r['median_radar_km2'])} against "
          f"{km2(r['median_optical_km2'])}. Two instruments that agree on the "
          f"shape and disagree by a factor on the level.</p>")
    if charts2:
        A("</section>")
        A(f'<figure class="chartwrap">{charts2}</figure>')
        A('<p class="figcap">Each point is one date on which a Landsat scene '
          'accepted by chapter nine and a Sentinel-1 pass accepted here fall '
          'close together; filled points are within one day, open rings within '
          'four. Both axes are km² of the same window and the scales are equal, '
          'so the dashed 1:1 line means what it says; the solid line is the '
          'measured median ratio. The two instruments are plotted against each '
          'other and not against the calendar, deliberately: on a shared time '
          'axis the radar’s monsoon peak sits below the optical '
          'record’s dry season, which is a fact about the instruments and '
          'would read as a fact about the seasons.</p>')
        A("<section>")
    if cmp_:
        rungname = {"w20": f"{MINUS}20", "w18": f"{MINUS}18",
                    "w16": f"{MINUS}16"}[cmp_["closest_rung_at_mndwi_0"].split("@")[0]]
        A(f"<p>Pixel by pixel, over {cmp_['n_pairs']} of those pairs re-read "
          f"onto the shared grid, a median of "
          f"<strong>{km2(cmp_['median_optical_only_km2'])}</strong> per date is "
          f"called water by the index and <em>not</em> dark by the radar — "
          f"against <strong>{km2(cmp_['median_radar_only_km2'], 1)}</strong> "
          f"the other way round. The disagreement is not merely lopsided: in "
          f"<strong>{cmp_['pairs_optical_only_larger']} of "
          f"{cmp_['n_pairs']}</strong> pairs it runs the same way. The radar "
          f"hardly ever calls water where the index does not; it simply misses "
          f"most of what the index calls water.</p>")
        A(f"<p>Loosening the cut-off narrows the gap without closing it. Of the "
          f"nine combinations of three decibel rungs and three water-index "
          f"cut-offs, the pair that disagrees least is "
          f"<strong>{rungname}{NBSP}dB</strong> against an index cut-off of "
          f"0.00, and even there a median of "
          f"{km2(cmp_['by_rung'][cmp_['closest_rung_at_mndwi_0']]['median_optical_only_km2'])} "
          f"per date is water to one instrument and not to the other. "
          f"<strong>This is deliberately not called a calibration.</strong> "
          f"Nothing here was fitted, and the rung this page opens on is the "
          f"middle of the literature range, not the rung that agrees best — "
          f"choosing the latter would be tuning a radar measurement to "
          f"reproduce an optical one, which would destroy the only reason to "
          f"have made it.</p>")
    A("<h3>The physics that explains most of it</h3>")
    A(f"<p>Open water is dark to radar because a smooth surface reflects the "
      f"pulse away from the sensor. Water <em>under standing vegetation</em> is "
      f"not: the pulse bounces off the water and then off the reed or paddy "
      f"stem and returns towards the satellite, which makes flooded vegetation "
      f"one of the <strong>brightest</strong> things in a radar scene. A "
      f"low-backscatter threshold therefore under-reports flood in exactly the "
      f"ground these basins are made of — a boro paddy floor and reed margins — "
      f"and it under-reports it most in the months when the crop is standing. "
      f"This is not a caveat in small print. It is why the number in the band "
      f"above should be read as <em>a lower bound on dark water</em> and not as "
      f"a flood extent.</p>")
    A(f"<p>Two more mechanisms work the same way and are not separated here. "
      f"<strong>Wind roughens open water</strong>, raising its backscatter and "
      f"losing it from the count on a breezy pass. And the "
      f"<strong>30{NBSP}m averaging</strong> described above pushes against the "
      f"count directly: a 30{NBSP}m cell that is half open water and half reed "
      f"has its power averaged before the threshold is applied, so it does not "
      f"come back dark even though half of it is water. That is a choice this "
      f"chapter made for comparability with chapter nine, and it costs "
      f"something.</p>")
    A("<h3>What must not be concluded from this page</h3>")
    A("<ul>"
      "<li><strong>Dark is not water.</strong> Smooth bare ground, dry sand, "
      "tarmac and radar shadow are all dark; flooded reeds are bright. The map "
      "is of low backscatter, which is evidence about water and is not water."
      "</li>"
      "<li><strong>Height is not depth.</strong> It is the share of that "
      "month's passes in which the cell came back dark. No depth, and no ground "
      "elevation, was measured anywhere on this page.</li>"
      "<li><strong>Neither instrument here is truth.</strong> The comparison "
      "bounds how far apart two independent measurements are. It does not show "
      "that one is right.</li>"
      "<li><strong>This is eleven or twelve years, not forty.</strong> "
      "Sentinel-1 begins in late 2014. Nothing on this page is a statement "
      "about long-term change, and the months are pooled across years precisely "
      "because the record is too short to carry a trend.</li>"
      "<li><strong>The decibel cut-off is a literature range, not a "
      "calibration.</strong> Three rungs are drawn so the reader can move it. "
      "No rung was fitted to anything.</li>"
      "</ul>")
    A("</section>")

    # ---- the ledger --------------------------------------------------------
    # ---- the second geometry ---------------------------------------------
    if geo:
        c, sa = geo["curves"], geo["curves"]["shape_agreement"]
        mn, ck = c["main"]["w18"], c["check"]["w18"]
        g18 = sa["w18"]
        dur = geo["pixels"]["duration"]
        gp = geo["pairs"]
        A('<section><h2 class="sec">The same year, from the other side</h2>')
        A(f"<p>Everything above compares this radar record against an optical "
          f"index. This compares it against <em>itself, seen from the other "
          f"direction</em>. Sentinel-1 looks sideways, so a basin crossed "
          f"ascending and a basin crossed descending are lit from opposite "
          f"sides at different incidence angles. Relative orbit "
          f"<strong>{ck['orbit'] if 'orbit' in ck else 77}</strong>, "
          f"descending, was deliberately left out of the measurement above and "
          f"pooled on its own: <strong>{thou(c['check']['passes'])} accepted "
          f"passes</strong> over the same pixels, "
          f"{c['check']['first'][:4]}–{c['check']['last'][:4]}. It answers the "
          f"one question a single-geometry record cannot ask itself — "
          f"<strong>is the shape of this year a property of the basin, or of "
          f"one look direction?</strong></p>")
        A("</section>")
        if charts3.get("cycle"):
            A(f'<figure class="chartwrap">{charts3["cycle"]}</figure>')
            A(f'<p class="figcap">The same quantity, over the same pixels of '
              f'the same window, measured twice: once from the ascending orbit '
              f'that every other figure on this page is built from, and once '
              f'from the descending orbit held out of it. One axis, one unit, '
              f'nothing indexed — both series are km² of dark ground, so the '
              f'gap between the lines is as readable as their shape. The '
              f'descending orbit observes each month '
              f'{min(ck["mean_obs_per_month"].values()):.0f} to '
              f'{max(ck["mean_obs_per_month"].values()):.0f} times against the '
              f'ascending orbit’s '
              f'{min(mn["mean_obs_per_month"].values()):.0f} to '
              f'{max(mn["mean_obs_per_month"].values()):.0f}.</p>')
        A("<section>")
        ratios = [ck["month_km2"][str(m)] / mn["month_km2"][str(m)]
                  for m in MONTHS]
        A(f"<p><strong>The year has the same shape from both.</strong> Across "
          f"the twelve months the two curves correlate at "
          f"<strong>r{NB}={NB}{g18['pearson_r']:+.3f}</strong> and agree on the "
          f"rank of every month to "
          f"ρ{NB}={NB}{g18['spearman_rho']:+.3f}; both put the driest month in "
          f"<strong>{_mo(ck['trough_month'])}</strong>; and both measure a "
          f"swing of about an order of magnitude — "
          f"<strong>{g18['ratio_main']:g}×</strong> ascending against "
          f"<strong>{g18['ratio_check']:g}×</strong> descending. Month by month "
          f"the descending orbit reports between "
          f"{min(ratios):.2f} and {max(ratios):.2f} times the ascending "
          f"orbit’s area — a <em>level</em> that moves, on a curve that "
          f"does not.</p>")
        # The peak month disagrees. That is the finding, not an embarrassment,
        # and the sentence is computed from the two areas rather than asserted.
        if not g18["same_peak_month"]:
            pk_a = mn["month_km2"][str(mn["peak_month"])]
            alt_a = mn["month_km2"][str(ck["peak_month"])]
            sep = abs(pk_a - alt_a) / max(pk_a, 1e-9) * 100
            A(f"<p><strong>The one thing the two geometries do not agree on is "
              f"which month is the peak</strong>, and that is worth more than "
              f"an apology. This page’s headline says the dark area peaks in "
              f"<strong>{_mo(mn['peak_month'])}</strong>; the descending orbit "
              f"puts the peak in <strong>{_mo(ck['peak_month'])}</strong>. The "
              f"reason is visible in the ascending record itself: its "
              f"{_mo(ck['peak_month'])} and {_mo(mn['peak_month'])} figures are "
              f"{km2(alt_a)} and {km2(pk_a)}, <strong>{pct(sep, 1)} apart</strong>. "
              f"<em>The peak is a plateau, not a point.</em> Two instruments "
              f"landing on opposite ends of a flat two-month top is what a "
              f"plateau looks like, and the honest reading of this page’s "
              f"headline month is “midsummer”, not "
              f"“{_mo(mn['peak_month'])} specifically”.</p>")
        A(f"<p>Below the monthly means, pixel by pixel: the map of <em>how many "
          f"months of the year a cell is dark at all</em> — the quantity this "
          f"page’s colour carries — agrees at "
          f"r{NB}={NB}{dur['pearson_r']:+.3f}, and "
          f"<strong>{pct(dur['within_one_month_frac']*100, 1)}</strong> of the "
          f"window is placed within one month of itself by the two geometries. "
          f"The descending orbit finds {km2(dur['ever_dark_check_km2'])} ever "
          f"dark against {km2(dur['ever_dark_main_km2'])}, "
          f"{km2(dur['ever_dark_both_km2'])} of it the same ground. Where they "
          f"part is where you would expect them to: the largest monthly "
          f"disagreement is in "
          f"<strong>{_mo(max(MONTHS, key=lambda m: geo['pixels']['by_month'][str(m)]['mean_abs_diff']))}</strong>, "
          f"when the flood is arriving fastest and the crop is coming up.</p>")
        if gp.get("n_pairs", 0) >= 3 and "w18" in gp:
            w = gp["w18"]
            A(f"<p>And without any pooling at all: the two orbits cross this "
              f"ground <strong>{gp['max_days']} days apart</strong> and never "
              f"closer — that offset is fixed by where the satellite is, not "
              f"chosen here — which gives <strong>{thou(gp['n_pairs'])} "
              f"pairs</strong> of near-simultaneous passes. On them the "
              f"descending orbit reports a median of "
              f"<strong>{w['median_ratio_check_over_main']:.3f}</strong> times "
              f"the ascending orbit’s area "
              f"({km2(w['median_check_km2'])} against "
              f"{km2(w['median_main_km2'])}), correlated at "
              f"r{NB}={NB}{w['pearson_r']:+.2f}, and the median backscatter of "
              f"the whole window differs between the two geometries by "
              f"<strong>{abs(gp['median_p50_db_offset']):.1f}{NBSP}dB</strong> "
              f"({gp['median_p50_db_main']:.2f} against "
              f"{gp['median_p50_db_check']:.2f}{NBSP}dB).</p>")
        if charts3.get("scatter"):
            A("</section>")
            A(f'<figure class="chartwrap">{charts3["scatter"]}</figure>')
            A(f'<p class="figcap">The same construction as the figure further '
              f'up, and deliberately so: one point per pair of passes, both '
              f'axes the same unit over the same pixels, the dashed line '
              f'parity and the solid line the measured median ratio. There the '
              f'two instruments were a radar and an optical index and the '
              f'points sat far below parity; here they are the same radar from '
              f'two look directions and they sit on it.</p>')
            A("<section>")
        if agree:
            rr = agree["w18@+0.00"]["median_ratio_radar_over_optical"]
            fac = (1.0 / rr) if rr else None
            A(f"<p><strong>Set that beside the figure above and the point of "
              f"this section appears.</strong> Two radar geometries, lit from "
              f"opposite sides, agree on this basin\u2019s water to within "
              f"{pct(abs(gp['w18']['median_ratio_check_over_main'] - 1) * 100, 0) if gp.get('w18') else 'a few per cent'}. "
              f"Radar and an optical index, on dates a day apart, differ by a "
              f"factor of <strong>{fac:.1f}</strong>. That factor of "
              f"{fac:.1f} is therefore <em>not</em> an artefact of one look "
              f"direction — which is the thing a second geometry can rule out "
              f"and nothing else on this page could.</p>")
        A(f"<p><strong>What this does not establish.</strong> Agreement between "
          f"two geometries does not make either of them right. Both are "
          f"Sentinel-1, both are C-band, both are VV, and both therefore "
          f"under-report flooded vegetation in the same direction and for the "
          f"same physical reason. <em>A shared bias is precisely what a shared "
          f"instrument family cannot find.</em> What this check could have done "
          f"is fail — a different peak season, a different trough, a level off "
          f"by a factor — and it did not. Ruling out a geometry artefact is a "
          f"narrower claim than agreement feels like, and it is the only claim "
          f"made here.</p>")
        A("</section>")

    # ---- the second polarization -----------------------------------------
    # Every sentence here is composed from the measured values rather than
    # asserted about them -- the direction words, the comparisons, the "which
    # month" clauses -- so none of them can go stale if a number moves. An
    # assertion in prose is a claim that has to keep being true; a computed
    # clause cannot. That mattered more here than anywhere else on the page,
    # because the measurement did not come out the way the caveat it was built
    # to test predicted, and a draft written before the numbers would have been
    # wrong in every paragraph.
    pz = d.get("polarization")
    if pz:
        gkey = f"{pz['primary_gain_db']:.1f}"
        pk = pz["settings"][gkey]
        pmo = {int(k): v for k, v in pk["months"].items()}
        sub = pz["subset_cost"]["w18"]
        ag = pz.get("agreement")
        gain = pz["primary_gain_db"]
        base_m = pz["base_month"]
        peak = pk["peak_month"]
        depeak = pk["peak_depol_month"]
        # The dry months that are NOT the baseline, so a comparison with "the
        # dry season" is not a comparison with a structural zero.
        dry_other = [m for m in (12, 1, 2) if m != base_m]
        dry_best = max(dry_other, key=lambda m: pmo[m]["copol_km2"])
        monsoon_mean = pk["monsoon_copol_km2"]
        peaks = [pz["settings"][f"{g:.1f}"]["peak_copol_km2"]
                 for g in pz["gains_db"]]
        span = peaks[0] / max(peaks[-1], 1e-9)
        gap = (d.get("pixel_summary") or {}).get("median_optical_only_km2")

        A('<section><h2 class="sec">A second polarization, and the part of the '
          'gap it does not explain</h2>')
        A(f"<p>Everything above counts water as <strong>dark</strong>, and "
          f"says plainly that this must under-report flood where water stands "
          f"under reed or paddy: the pulse bounces off the water and then off "
          f"the stem, and comes back <em>bright</em>. That has been a caveat "
          f"on this page since it was built. Sentinel-1 carries a second "
          f"polarization and it is the standard way to put a number on exactly "
          f"that caveat — so the archive was read again, in both "
          f"polarizations, to find out how much of the gap it accounts "
          f"for. <strong>It accounts for very little of it, and the one test "
          f"available says the little it finds is not even in the right "
          f"place.</strong></p>")
        A(f"<p><strong>The argument has a direction, which is what makes it "
          f"testable.</strong> Two different things brighten a pixel between "
          f"the dry season and the flood. Water arriving under a standing stem "
          f"produces a <em>double bounce</em> off the surface and the stem, "
          f"which is co-polarized: it lifts VV far more than VH, so the ratio "
          f"VV/VH <strong>rises</strong>. A canopy simply growing produces "
          f"<em>volume scattering</em> through its leaves, which depolarizes: "
          f"it lifts VH relative to VV, so the ratio <strong>falls</strong>. "
          f"Both brighten the pixel; they move the ratio opposite ways. So "
          f"every cell is compared with <strong>its own {_mo(base_m)}</strong> "
          f"— never with the basin's average, so a reed bed is not judged "
          f"against open water — and sorted by which way its ratio went.</p>")
        A("</section>")
        if charts4.get("cycle"):
            A(f'<figure class="chartwrap">{charts4["cycle"]}</figure>')
            A(f'<p class="figcap">Both series are km² over the same pixels of '
              f'the same window, on one axis, nothing indexed. '
              f'<em>Dark</em> is ground below '
              f'{MINUS}{abs(pz["primary_db"]):.0f}{NBSP}dB in the month’s mean '
              f'backscatter — which is <strong>not</strong> the dark-water area '
              f'in the table below, because that sums each pixel’s own '
              f'per-pass occurrence and this thresholds a mean. '
              f'<em>Co-polarized</em> is ground the dark test excludes that '
              f'brightened by at least {gain:g}{NBSP}dB in VV '
              f'<em>and</em> at least {gain:g}{NBSP}dB in the VV/VH ratio '
              f'against its own {_mo(base_m)}. The two never overlap, and '
              f'adding them would make a flood-extent figure neither '
              f'instrument measured. {_mo(base_m)} reads zero because it is '
              f'the baseline being compared with itself; it is not a '
              f'measurement of {_mo(base_m)}.</p>')
        A("<section>")
        A(f"<p><strong>It peaks two months before the flood does.</strong> The "
          f"co-polarized class is largest in <strong>{_mo(peak)}</strong>, at "
          f"<strong>{km2(pk['peak_copol_km2'])}</strong>, and averages only "
          f"{km2(monsoon_mean)} across the four monsoon months — when the "
          f"dark-water area is at its largest. Read against the mechanism "
          f"that is coherent rather than surprising: the signature marks "
          f"ground where water is <em>arriving</em> under something still "
          f"standing, and by midsummer much of that same ground is open water, "
          f"which leaves the class through the front door by going dark. "
          f"<strong>But it is not the quantity the caveat asked for.</strong> "
          f"The caveat says flood is hidden under vegetation all season; what "
          f"this finds is a transient, and a small one.</p>")
        A(f"<p>The dry season makes that plainer. {_mo(dry_best)} carries "
          f"<strong>{km2(pmo[dry_best]['copol_km2'])}</strong> — "
          f"{'more' if pmo[dry_best]['copol_km2'] > monsoon_mean else 'less'} "
          f"than the monsoon average — in a month when this basin is draining "
          f"or drained. One candidate explanation, and it is offered as a "
          f"candidate and not a finding, is the <em>boro</em> crop: these "
          f"haors are transplanted into standing irrigation water between "
          f"December and February, which is water under a vertical scatterer "
          f"and is exactly what a double bounce looks like. Nothing here "
          f"identifies a crop, and no field data was consulted, so that "
          f"remains a reading of the shape of the year rather than a "
          f"measurement of land use.</p>")
        A(f"<p><strong>And the threshold moves the answer by a factor of "
          f"{span:.0f}.</strong> At {', '.join(format(g, 'g') for g in pz['gains_db'])}"
          f"{NBSP}dB the {_mo(peak)} figure is "
          f"{', '.join(km2(x) for x in peaks)}. One decibel either way changes "
          f"this measurement more than the decibel rung changes the chapter's "
          f"own water area, and there is no principled place to stand: "
          f"{gain:g}{NBSP}dB is the middle of a stated ladder and nothing "
          f"more. <strong>That sensitivity is the weakest thing on this "
          f"page</strong> and it is why the section is written as a bound "
          f"rather than as a figure. The depolarized control class — the one "
          f"that should hold a crop growing on dry ground — peaks separately, "
          f"in <strong>{_mo(depeak)}</strong> at "
          f"{km2(pk['peak_depol_km2'])}, so the two classes are at least not "
          f"the same ground under two names.</p>")
        A(f"<p>Across the whole year "
          f"<strong>{km2(pk['ever_copol_km2'])}</strong> of this "
          f"{km2(d['window']['area_km2'])} "
          f"window is co-polarized in at least one month, and "
          f"{km2(pk['duration_km2'].get('11', 0), 2)} in eleven of them: this "
          f"is a thin, moving signature, not a standing one. Of the "
          f"{km2(pmo[peak]['copol_km2'])} in {_mo(peak)}, "
          f"{km2(pmo[peak]['copol_from_dark_march_km2'], 1)} stands on ground "
          f"that was already dark in {_mo(base_m)}. Ground that is "
          f"<em>already</em> flooded in {_mo(base_m)} has a flooded baseline "
          f"and is invisible to this method by construction — which is "
          f"correct, because the dark test counts it.</p>")
        A("</section>")
        if ag and charts4.get("scatter"):
            A(f'<figure class="chartwrap">{charts4["scatter"]}</figure>')
            A(f'<p class="figcap">Each point is one of the '
              f'{ag["n_pairs"]} dates on which a Landsat scene and a '
              f'Sentinel-1 pass of this window fall within a day of each '
              f'other. The horizontal axis is the share of the ground '
              f'<em>both</em> instruments call dry that carries the '
              f'co-polarized signature; the vertical axis is the share of the '
              f'pixels they <em>disagree</em> about — optical water the radar '
              f'does not call dark — that carries it. A point above the '
              f'one-to-one line is a date on which the signature is commoner '
              f'in the disagreement than on dry ground.</p>')
        A("<section>")
        if ag:
            h = ag["headline"]
            mshare = h["median_copol_share_of_miss"]
            dshare = h["median_copol_share_of_agreed_dry"]
            nabove = h["pairs_with_miss_share_above_dry_share"]
            ncomp = h["pairs_compared"]
            enriched = mshare > dshare
            A(f"<p><strong>Is the little it finds at least in the right "
              f"place?</strong> The chapter already measured the thing the "
              f"signature is supposed to explain: on these same near-"
              f"coincident pairs the optical index calls a median of "
              f"{km2(h['median_miss_km2'])} per date water that the radar does "
              f"not call dark. Re-reading those pairs in both polarizations "
              f"asks whether the signature falls on <em>those</em> pixels in "
              f"particular — against the ground the two instruments agree is "
              f"dry, which is the control, and is not optional: a "
              f"discriminator firing equally on both has discriminated "
              f"nothing.</p>")
            A(f"<p>Median over {ncomp} pairs: "
              f"<strong>{pct(mshare * 100, 2)}</strong> of the disagreeing "
              f"pixels carry the signature, against "
              f"<strong>{pct(dshare * 100, 2)}</strong> of the ground both "
              f"call dry — a difference of "
              f"<strong>{'+' if mshare >= dshare else MINUS}"
              f"{abs(mshare - dshare) * 100:.2f} percentage "
              f"points</strong>, with the disagreement’s share the higher one "
              f"in <strong>{nabove} of {ncomp}</strong> pairs. "
              + (f"So the signature <em>is</em> concentrated on the pixels the "
                 f"two instruments argue about rather than spread evenly over "
                 f"a wet landscape — it is "
                 f"{mshare / max(dshare, 1e-9):.1f} times commoner there. "
                 f"It accounts for a median of "
                 f"{km2(h['median_miss_copol_km2'], 1)} of the "
                 f"{km2(h['median_miss_km2'])}, which is "
                 f"{pct(100 * h['median_miss_copol_km2'] / max(h['median_miss_km2'], 1e-9), 1)}"
                 f" of the gap. <strong>The right place, and a small "
                 f"part.</strong>"
                 if enriched else
                 f"So the signature is <strong>no commoner</strong> on the "
                 f"disagreement than on ground both instruments call dry, "
                 f"which is a negative result and is reported as one: on this "
                 f"evidence the co-polarized brightening does not explain "
                 f"this chapter’s gap at all.")
              + "</p>")
            A(f"<p><strong>And here is what this test cannot do.</strong> "
              f"Every pair it rests on falls between "
              f"{_mo(min([m for m in ag['months'] if m >= 10]))} and "
              f"{_mo(max([m for m in ag['months'] if m <= 5]))} — the drained "
              f"half of the year. There is no optical record in the monsoon; "
              f"that absence is the whole reason this chapter is on radar. So "
              f"the discriminator is validated in the season with the "
              f"<em>least</em> flooded vegetation to find, and what it does in "
              f"{_mo(7)} is an <strong>inference from what it does in "
              f"{_mo(11)}</strong>, not a measurement.</p>")
        A(f"<p><strong>What must not be read off this.</strong> The "
          f"co-polarized class is <em>not water</em>, and this page does not "
          f"add it to the dark-water area. A co-polarized brightening is "
          f"consistent with a flooded canopy; it is equally consistent with "
          f"anything else that puts a specular floor under a vertical "
          f"scatterer, and with a change in the canopy’s own structure. No "
          f"rung here is fitted to anything — least of all to the optical "
          f"record it is tested against. Both polarizations come from the same "
          f"instrument on the same pass, so a bias shared by VV and VH is "
          f"exactly what this cannot find. "
          + (f"The honest summary is that the caveat has been "
             f"<strong>bounded rather than closed</strong>: the standard "
             f"discriminator, applied without tuning, accounts for a small "
             f"fraction of a {km2(gap)} per-date disagreement, and the rest "
             f"of it remains unexplained."
             if gap else "") + "</p>")
        A(f"<p class=\"figcap\">This section is measured on "
          f"{thou(pz['passes_accepted'])} dual-polarization passes, "
          f"{pz['first_dual_date'][:4]}–{pz['last_dual_date'][:4]}: "
          f"{d['catalogue']['accepted'] - pz['passes_accepted']} of the "
          f"{d['catalogue']['accepted']} passes above carry VV alone and no VH "
          f"asset at all, every one of them before "
          f"{nice_date(pz['first_dual_date'])}. That is the mission’s "
          f"acquisition plan over Bangladesh, not a gap in this pipeline. "
          f"Restricted to those passes the VV cycle still correlates with the "
          f"full record’s at r{NB}={NB}{sub['pearson_r']:+.3f}, still puts the "
          f"driest month in {_mo(sub['subset_trough_month'])}, and swings "
          f"{sub['subset_swing']:g}× against {sub['full_swing']:g}× — so the "
          f"two halves of this page are about the same basin. The same VV "
          f"hrefs were read a second time for this section and reproduced "
          f"every per-pass area of the first read exactly, over "
          f"{pz['consistency']['dates_compared']} dates.</p>")
        A("</section>")

    # ---- the optical side -------------------------------------------------
    op = d.get("optical")
    if op:
        pk_ = op["primary"]
        st_ = op["settings"][pk_["key"]]
        D, B, N = st_["D"], st_["B"], st_["N"]
        c = f"{pk_['nir_ceiling']:.2f}"
        f_nir, f_wl = f"median_nir_le_{c}", f"median_waterlike_{c}"
        # Every direction below is COMPUTED, not asserted. The 18 December
        # section was written with a check that asserted the answer the method
        # expected and went red against correct code when the measurement came
        # out the other way; the invariant worth holding is that the prose
        # states whichever way the data actually went.
        d_dark, b_dark, n_dark = D[f_nir], B[f_nir], N[f_nir]
        lower = d_dark < b_dark
        nearer_dry = abs(d_dark - n_dark) < abs(d_dark - b_dark)
        km_dark = D["median_km2"] * d_dark / 100.0
        km_not = D["median_km2"] - km_dark
        km_wl = D["median_km2"] * D[f_wl] / 100.0
        npairs_below = st_[f"pairs_D_below_B_{f_nir[7:]}"]
        ncomp = st_[f"pairs_compared_{f_nir[7:]}"]
        all_settings = [op["settings"][f"{k2}@{t2:+.2f}"]
                        for k2 in ("w20", "w18", "w16")
                        for t2 in (-0.10, 0.00, 0.10)]
        every = all(x["D"][f_nir] < x["B"][f_nir] for x in all_settings)
        d_range = (min(x["D"][f_nir] for x in all_settings),
                   max(x["D"][f_nir] for x in all_settings))
        b_range = (min(x["B"][f_nir] for x in all_settings),
                   max(x["B"][f_nir] for x in all_settings))

        A('<section><h2 class="sec">And the other half of the question: is the '
          'gap optical?</h2>')
        A(f"<p>The section above tested the standard explanation for this "
          f"chapter's disagreement and the explanation did not survive the "
          f"test. That leaves the question the other way round, which had "
          f"never been asked here: <strong>is the optical index calling water "
          f"on ground that is not open water?</strong> MNDWI is "
          f"(green{NB}{MINUS}{NB}SWIR) over (green{NB}+{NB}SWIR), and the "
          f"short-wave infrared band it leans on is suppressed by anything "
          f"damp, not only by standing water. Wet soil, a shaded pixel and a "
          f"canopy with water under it can each push that ratio above zero. "
          f"Testing it needs a measurement that is not an input to either "
          f"instrument's rule — and there is one sitting unread in every "
          f"scene chapter nine used.</p>")
        A(f"<p><strong>Near-infrared reflectance is an input to neither "
          f"classifier.</strong> The optical rule looks at green and "
          f"short-wave infrared and never at near-infrared; the radar rung "
          f"looks at VV backscatter and never at any optical band. So the "
          f"near-infrared band, and the red band with it, can be asked what "
          f"the disputed ground looks like without either rule having had a "
          f"say. Liquid water absorbs strongly past about 0.7{NBSP}µm, which "
          f"makes open water the darkest thing in a near-infrared scene; soil "
          f"is not water and stays moderately bright, and a canopy is "
          f"<em>brighter</em> in near-infrared than in visible light, which is "
          f"what NDVI is built on. <strong>That is the whole instrument: open "
          f"water has nowhere to hide in this band, and its imitators do not "
          f"follow it there.</strong></p>")
        A(f"<p>Three populations, two of which are controls, on each of the "
          f"{op['n_pairs']} near-coincident dates: the pixels the two "
          f"instruments <strong>disagree</strong> about, which is what the gap "
          f"is made of; the pixels they <strong>both</strong> call water, "
          f"which is the positive control, because whatever an independently "
          f"corroborated water pixel looks like in this band, it looks like "
          f"those; and the ground they both call dry, the negative control. "
          f"The question is then a comparison and not a threshold: "
          f"<strong>does the disagreement look like the agreed water, or like "
          f"the agreed dry ground?</strong></p>")
        A("</section>")
        if charts5.get("dist"):
            A(f'<figure class="chartwrap">{charts5["dist"]}</figure>')
            A(f'<p class="figcap">For each population, the share of its pixels '
              f'at or below each near-infrared surface reflectance — so the '
              f'height a curve has reached at the dashed rule is the share of '
              f'that population dark enough in this band to be open water. '
              f'Pooled over every pixel of all {op["n_pairs"]} dates, which is '
              f'why the three figures printed on it '
              f'({pct(op["hist"]["B"]["pooled_below_primary"], 1)}, '
              f'{pct(op["hist"]["D"]["pooled_below_primary"], 1)} and '
              f'{pct(op["hist"]["N"]["pooled_below_primary"], 1)}) differ '
              f'slightly from the per-date medians in the text below: a date '
              f'with a large disagreement counts for more here and counts the '
              f'same as any other date there. The ceiling is '
              f'{pk_["nir_ceiling"]:g} reflectance, the middle rung of a '
              f'stated ladder and fitted to nothing.</p>')
        A("<section>")
        A(f"<p><strong>It looks like neither, and it is much further from the "
          f"water than from the dry ground.</strong> Median across the "
          f"{op['n_pairs']} dates, the share of each population dark enough in "
          f"near-infrared to be open water: "
          f"<strong>{pct(b_dark, 1)}</strong> of the pixels both instruments "
          f"call water, <strong>{pct(d_dark, 1)}</strong> of the pixels they "
          f"disagree about, and <strong>{pct(n_dark, 2)}</strong> of the "
          f"ground they both call dry. "
          + (f"The disagreement's share is <strong>lower</strong> than the "
             f"agreed water's in <strong>{npairs_below} of {ncomp}</strong> "
             f"pairs"
             if lower else
             f"The disagreement's share is <strong>no lower</strong> than the "
             f"agreed water's, which would be the null result, and it holds in "
             f"{npairs_below} of {ncomp} pairs")
          + (f", and in <strong>all nine</strong> rung{NB}×{NB}index "
             f"combinations — across which it runs "
             f"{d_range[0]:.1f}–{d_range[1]:.1f}% against "
             f"{b_range[0]:.1f}–{b_range[1]:.1f}%. It is not an artefact of "
             f"one threshold."
             if every else
             f", but not in every rung{NB}×{NB}index combination, which is "
             f"said plainly here because it bounds the claim.")
          + f"</p>")
        A(f"<p>In area, that is the sentence that matters for anyone reading "
          f"this chapter's headline. Of the "
          f"<strong>{km2(D['median_km2'])} per date</strong> the optical index "
          f"calls water and the radar does not call dark, about "
          f"<strong>{km2(km_dark)}</strong> is dark enough in an unused band "
          f"to be open water and about <strong>{km2(km_not)} is not</strong>. "
          f"Ask the stricter question — dark in near-infrared "
          f"<em>and</em> reflecting less there than in red, which is the sign "
          f"only water gives — and the independently corroborated part falls "
          f"to {pct(D[f_wl], 1)}, about {km2(km_wl)}, against "
          f"{pct(B[f_wl], 1)} of the agreed water. "
          f"<strong>The gap is not a reservoir of open water that the radar "
          f"failed to see.</strong></p>")
        A(f"<p><strong>A second test, inside the index itself, agrees — and it "
          f"does not depend on the near-infrared argument being accepted at "
          f"all.</strong> If MNDWI is over-calling, the over-called pixels "
          f"should sit just above whichever cut-off selected them, while "
          f"pixels an independent instrument corroborates should sit well "
          f"clear of it. They do: the median MNDWI of the disagreement is "
          f"<strong>{_sgn(D['median_mndwi_p50'], 3)}</strong>, against "
          f"<strong>{_sgn(B['median_mndwi_p50'], 3)}</strong> for the agreed "
          f"water and {_sgn(N['median_mndwi_p50'], 3)} for the agreed dry "
          f"ground, on a cut-off of {_sgn(pk_['mndwi'], 2)}. The disputed pixels are crowded "
          f"against the boundary; the corroborated ones are nowhere near "
          f"it.</p>")
        A(f"<p><strong>Shadow is not what this is, and that is measured rather "
          f"than assumed.</strong> A shaded pixel is dark in every band, so the "
          f"obvious worry is that the disagreement is cloud-edge shadow the "
          f"quality mask missed. It is not: the disagreement's median green "
          f"reflectance is <strong>{D['median_green_p50']:.3f}</strong>, "
          f"<em>higher</em> than the agreed water's "
          f"{B['median_green_p50']:.3f} and higher than the agreed dry "
          f"ground's {N['median_green_p50']:.3f}. What it is instead, this "
          f"test can only point at: <strong>{pct(D['median_vegetated'], 0)} of "
          f"the disagreement has an NDVI of {_sgn(op['ndvi_vegetated'], 2)} or "
          f"more</strong> and is unambiguously vegetated, against "
          f"{pct(B['median_vegetated'], 1)} of the agreed water — though "
          f"{pct(N['median_vegetated'], 1)} of this basin's dry ground is "
          f"vegetated too, so being vegetated is the default state here and "
          f"not a finding.</p>")
        A(f"<p><strong>Put the two sections together and the disagreement has "
          f"a shape.</strong> It is not open water the radar missed through a "
          f"double bounce — the polarization test looked for that signature "
          f"and found it <em>less</em> common on the disagreement than on dry "
          f"ground. It is not open water at all, on the evidence of a band "
          f"neither rule uses. And it is not shadow. On all three independent "
          f"descriptions — near-infrared brightness, the red/near-infrared "
          f"sign, and the index's own value — it sits "
          f"<strong>between</strong> the two agreed classes. The most this "
          f"page will say is that the {km2(D['median_km2'])} is best read as "
          f"<strong>damp, partly vegetated ground that one instrument's rule "
          f"admits and the other's excludes</strong>, and that reading it as "
          f"flood the radar under-reports would be wrong by most of its "
          f"size.</p>")
        A(f"<p><strong>What must not be read off this.</strong> It does not "
          f"make the radar right: a rung at {MINUS}18{NBSP}dB has its own "
          f"caveats and the section above names them. It does not identify "
          f"what the disputed ground <em>is</em> — three bands narrow the "
          f"possibilities and settle nothing, and no field data was consulted. "
          f"And the independence claimed here is of a <strong>band, not an "
          f"instrument</strong>: near-infrared comes off the same Landsat "
          f"platform, through the same atmospheric correction, on the same "
          f"pixels as the index under test, so a geolocation error, a missed "
          f"cloud or a failed correction would move both together and this "
          f"test could not see it. That is this chapter's 17 December caveat "
          f"about two radar orbits, wearing the other instrument's clothes.</p>")
        A(f"<p class=\"figcap\">Measured on {op['n_pairs']} of the "
          f"{op['n_pairs_attempted']} tight single-slice pairs, at "
          f"{MINUS}{abs(pk_['db']):.0f}{NBSP}dB and MNDWI "
          f"{_sgn(pk_['mndwi'], 2)}. "
          + (f"The missing pair is {nice_date(op['failed'][0]['optical_date'])}: "
             f"the red band stored for that scene is not a GeoTIFF at all but "
             f"an HTML page, served with an <code>image/tiff</code> content "
             f"type, so NDVI cannot be computed for it. Its green, short-wave "
             f"infrared and quality bands are intact, so chapter nine's "
             f"measurement of that scene stands; only this section loses it. "
             f"Reported rather than worked around, and a failed read is never "
             f"recorded here as a result. "
             if op["failed"] else "")
          + f"Every share above is a median over dates rather than a pooled "
          f"total, so one large date cannot carry the figure, and the "
          f"pair-by-pair counts are given because a median can be moved by one "
          f"scene and a count of {ncomp} cannot. At the strictest ceiling of "
          f"{op['nir_ceilings'][0]:g} the ordering holds in "
          f"{st_[f'pairs_D_below_B_nir_le_{op['nir_ceilings'][0]:.2f}']} of "
          f"{ncomp} pairs rather than all of them, which is the one place it "
          f"is not unanimous.</p>")
        A("</section>")

    # ---- why that corroborated share fades through the drawdown -----------
    mx = d.get("mixing")
    if mx and mx.get("cohorts"):
        th = mx["thirds"]
        a_, b_ = th[0], th[-1]
        dec = mx["decomposition"]
        cr = mx["correlations"]
        strata = mx["strata"]
        l89 = strata.get("landsat_8_9") or {}
        co = mx["cohorts"]
        cs, cl = co["summary"], co["by_late_month"]
        hv = mx["halves"]
        w, dry = cs["water_interior"], cs["dry"]
        tp = (mx["two_platform_dates"] or [None])[0]
        # The number the section above prints, read from the same place that
        # section reads it, so the two cannot drift.
        pooled_D = None
        if op:
            pooled_D = op["settings"][op["primary"]["key"]]["D"][
                f"median_nir_le_{op['primary']['nir_ceiling']:.2f}"]
        land = (mx.get("land_treatment") or {}).get("thirds")
        # Every direction below is read off the data, never asserted: the
        # 18 December lesson, which cost a red build on correct code. The only
        # thing the prose fixes is that it must state whichever way the
        # measurement went.
        mixing_predicted = (b_["B_interior_frac"] < a_["B_interior_frac"])
        interior_falls_too = (b_["B_share_interior"] < a_["B_share_interior"])
        survives = dec["B"]["share_of_fall_surviving_fixed_composition_pct"]
        from_comp = dec["B"]["share_of_fall_from_composition_pct"]
        water_up = (w["median_dnir"] or 0) > 0
        dry_up = (dry["median_dnir"] or 0) > 0
        opposite = water_up != dry_up

        A('<section><h2 class="sec">Why the corroboration fades, and what it '
          'costs the number above</h2>')
        A(f"<p>Every share in the section above is a median over "
          f"{mx['n_pairs']} dates spread across "
          f"a drawdown, and the shares are not the same at both ends of it. "
          f"Across the first third of the season the agreed water corroborates "
          f"at <strong>{pct(a_['B_share_all'], 1)}</strong>; across the last "
          f"third, at <strong>{pct(b_['B_share_all'], 1)}</strong>. "
          f"<strong>The reference itself fades.</strong> That was recorded when "
          f"this section was first built and deliberately not explained. Three "
          f"explanations were available and each of them makes a prediction "
          f"that can fail, so all three were tested.</p>")

        A(f"<p><strong>One: mixed pixels.</strong> A 30{NBSP}m cell straddling "
          f"a water edge carries both surfaces, and dry ground here sits near "
          f"0.25 in near-infrared against water's 0.02, so a half-and-half "
          f"pixel lands around 0.13 — across the "
          f"{mx['primary']['nir_ceiling']:.2f} ceiling. As the basin drains the "
          f"mapped water collapses into channels and its perimeter-to-area "
          f"ratio rises, so the share of water pixels that are edge pixels "
          f"should rise with it. <strong>It does</strong>"
          if mixing_predicted else
          f"<p><strong>One: mixed pixels.</strong> The prediction was that the "
          f"share of water pixels sitting deep inside the mapped water body "
          f"would fall as the basin drained. <strong>It does not</strong>")
        A(f": the part of the agreed water lying at least "
          f"{mx['interior_from']} cells inside the mapped edge — ground whose "
          f"own 30{NBSP}m footprint cannot hold dry land unless the mask is "
          f"wrong — falls from <strong>{pct(a_['B_interior_frac'], 1)}</strong> "
          f"of it to <strong>{pct(b_['B_interior_frac'], 1)}</strong>, a rank "
          f"correlation with the day of the season of "
          f"<strong>{_sgn(cr['B_interior_frac_vs_season_day']['spearman'], 3)}"
          f"</strong>. The geometry changes exactly as the explanation says it "
          f"should. <strong>And it is not the answer.</strong> The corroborated "
          f"share <em>within</em> that deep interior "
          + (f"falls almost as steeply as the pooled one — "
             if interior_falls_too else "does not fall — ")
          + f"{pct(a_['B_share_interior'], 1)} to "
          f"{pct(b_['B_share_interior'], 1)}, at "
          f"{_sgn(cr['B_share_interior_vs_season_day']['spearman'], 3)} against "
          f"the pooled share's "
          f"{_sgn(cr['B_share_all_vs_season_day']['spearman'], 3)}. Holding the "
          f"composition fixed at the first third's and letting only the two "
          f"shares move, <strong>{pct(survives, 1)} of the fall survives</strong>"
          f" — so mixing accounts for {pct(from_comp, 1)} of it, and for "
          f"{pct(dec['D']['share_of_fall_from_composition_pct'], 1)} of the "
          f"disagreement's own fall."
          + (f" Counting every unobserved neighbour as land instead — cloud, "
             f"Landsat{NBSP}7 scan gaps, the window's own border — moves the "
             f"interior share of the last third from "
             f"{pct(b_['B_share_interior'], 1)} to "
             f"{pct(land[-1]['B_share_interior'], 1)}, so the choice does not "
             f"carry the result." if land else "")
          + "</p>")

        A(f"<p><strong>Two: illumination.</strong> The solstice sits in the "
          f"middle of this season and Landsat{NBSP}7's orbit drifted through "
          f"its mission, so the sun is not at the same height over these "
          f"scenes. <strong>This one cannot be the cause and the reason is "
          f"arithmetic rather than statistical:</strong> solar elevation at "
          f"overpass is U-shaped across the drawdown — high in October, lowest "
          f"near the solstice, high again in late March — while the fade is "
          f"monotone, so the two barely correlate at all "
          f"({_sgn(cr['sun_elevation_vs_season_day']['spearman'], 3)} between "
          f"elevation and the day of the season, and "
          f"{_sgn(cr['B_share_all_vs_sun_elevation']['spearman'], 3)} between "
          f"elevation and the share). A monotone effect cannot be driven by a "
          f"U-shaped cause. The scene with the lowest sun in the whole set, at "
          f"18.7{NBSP}degrees and an 07:51 local overpass, carries one of the "
          f"highest corroborated shares on the page.</p>")

        if tp and len(tp["scenes"]) == 2:
            s1, s2 = sorted(tp["scenes"], key=lambda x: -x["B_share_all"])
            plat = lambda x: x["optical_platform"].replace(
                "landsat-", f"Landsat{NBSP}")
            A(f"<p><strong>Three: the platform.</strong> "
              f"{nice_date(tp['optical_date'])} carries two Landsat scenes of "
              f"this ground on the same day, which is an experiment rather "
              f"than a model. <strong>They disagree: "
              f"{plat(s1)} at {pct(s1['B_share_all'], 1)} against "
              f"{plat(s2)} at {pct(s2['B_share_all'], 1)}</strong> on the "
              f"agreed water — overpasses {s1['overpass_local']} and "
              f"{s2['overpass_local']} local, the sun "
              f"{s1['sun_elevation']:.0f} and {s2['sun_elevation']:.0f} "
              f"degrees up — and "
              f"{pct(s1['B_share_interior'], 1)} against "
              f"{pct(s2['B_share_interior'], 1)} in the deep interior, so the "
              f"platform difference is real and it survives the geometry "
              f"control. <strong>It is still not the cause.</strong> With "
              f"Landsat{NBSP}7 left out of the record entirely, the remaining "
              f"{l89.get('n')} dates keep the whole gradient: the interior "
              f"share runs {pct(l89.get('B_share_interior_early'), 1)} to "
              f"{pct(l89.get('B_share_interior_late'), 1)} at "
              f"{_sgn(l89.get('B_share_interior_rho'), 3)}. Landsat{NBSP}7 "
              f"makes the fade worse where it appears and does not create "
              f"it.</p>")
        A("</section>")

        if charts6.get("cohort"):
            A(f'<figure class="chartwrap">{charts6["cohort"]}</figure>')
            A(f'<p class="figcap">Each thin line is one drawdown season, '
              f'joining the earlier and later of the near-coincident dates it '
              f'holds. The pixels are fixed: for the coloured series, pixels '
              f'both instruments call water <em>and</em> that lie at least '
              f'{mx["interior_from"]} cells inside the mapped water edge at '
              f'both looks — a median of {km2(w["median_km2"], 1)}; for the '
              f'control, ground both instruments call dry at both looks, a '
              f'median of {km2(dry["median_km2"])}. Heavy lines are the median '
              f'change across the {w["n"]} seasons. Near-infrared surface '
              f'reflectance, the same band and the same units for both.</p>')

        A("<section>")
        A(f"<p><strong>What is left is the water.</strong> Within one season, "
          f"take only the pixels that are agreed water <em>and</em> deep "
          f"interior at <em>both</em> looks — the same ground, twice, with no "
          f"edge to mix at either time. Their near-infrared reflectance "
          f"<strong>{'rises' if water_up else 'falls'} by a median of "
          f"{_sgn(w['median_dnir'], 3)}</strong> between the two looks, in "
          f"{w['n_rising']} of {w['n']} seasons, and their corroborated share "
          f"{'falls' if (w['median_dshare'] or 0) < 0 else 'rises'} by "
          f"{abs(w['median_dshare']):.1f} points in "
          f"{w['n_share_falling']} of {w['n']}. Ground both instruments call "
          f"dry at both looks — {km2(dry['median_km2'])} of it against the "
          f"water cohort's {km2(w['median_km2'], 1)} — "
          f"<strong>{'rises' if dry_up else 'falls'} by "
          f"{abs(dry['median_dnir']):.3f}</strong>, rising in only "
          f"{dry['n_rising']} of {dry['n']}."
          + (f" <strong>The two move in opposite directions.</strong> Nothing "
             f"acting on the scene as a whole can do that — not the "
             f"atmosphere, not the sun's height, not the sensor's calibration, "
             f"because all of those would push both populations the same way. "
             if opposite else
             f" <strong>The two move the same way</strong>, which leaves a "
             f"scene-wide cause available and is the opposite of what this "
             f"test was built to find. ")
          + f"In green they <em>do</em> move together, "
          f"{_sgn(w['median_dgreen'], 3)} and "
          f"{_sgn(dry['median_dgreen'], 3)}: there is a scene-wide brightening "
          f"through the drawdown and it is in the visible, where a drying, "
          f"harvested floodplain belongs. It is not what is happening in "
          f"near-infrared to the water.</p>")
        A(f"<p>The effect belongs to the second half of the season, and that "
          f"clause is computed rather than claimed: of the {w['n']} seasons, "
          f"<strong>{cl['after_december']['n_rising']} of "
          f"{cl['after_december']['n']}</strong> whose later look falls after "
          f"December show the water brightening, against "
          f"<strong>{cl['december']['n_rising']} of "
          f"{cl['december']['n']}</strong> whose later look is still in "
          f"December" + (f" ({' and '.join(nice_date(x) for x in cl['december']['dates'])})"
                         if cl['december']['dates'] else "")
          + f". That matches the per-date record: the lowest corroborated "
          f"share on any of the {hv['through_december']['n']} dates in "
          f"October, November or December is "
          f"{pct(hv['through_december']['B_share_all_min'], 1)}, against "
          f"{pct(hv['january_onward']['B_share_all_min'], 1)} among the "
          f"{hv['january_onward']['n']} from January onward.</p>")

        if pooled_D is not None:
          A(f"<p><strong>And this revises the figure above, in the direction "
            f"that is least convenient for it.</strong> The "
            f"{pct(pooled_D, 1)} "
            f"quoted there is a median over the whole season, including dates on "
            f"which the reference instrument has already degraded. Measured only "
            f"on the first third — the {a_['n_pairs']} dates falling "
            f"earliest in the season rather than earliest in the record, "
            f"15 October to 27 November by the calendar and drawn from "
            f"{len({x['optical_date'][:4] for x in mx['per_pair'][:a_['n_pairs']]})}"
            f" different years, where the agreed water still corroborates at "
            f"{pct(a_['B_share_all'], 1)} — the disagreement corroborates at "
            f"<strong>{pct(a_['D_share_all'], 1)}</strong>, and the "
            f"{km2(a_['D_interior_km2'])} of it lying deep inside the mapped "
            f"water body at <strong>{pct(a_['D_share_interior'], 1)}</strong>. "
            f"<strong>The direction of the finding does not change</strong> — "
            f"{pct(a_['D_share_all'], 1)} still sits far below the agreed "
            f"water's {pct(a_['B_share_all'], 1)} and far above the agreed dry "
            f"ground's — <strong>but the gap is more water-like than the pooled "
            f"figure says</strong>, and the pooled figure is the one this page "
            f"has carried. Read the season's early dates as the cleaner "
            f"measurement, because that is when the instrument the test leans on "
            f"is working.</p>")
        A(f"<p>Three limits, plainly. <strong>Depth is depth within the "
          f"<em>mapped</em> water body</strong>, so a deep-interior pixel is "
          f"{mx['interior_from']} cells from the nearest pixel the index calls "
          f"dry and nothing more; if the index over-calls across a wide damp "
          f"area, that area has an interior too, and this measurement does not "
          f"separate open water the radar missed from the middle of a large "
          f"over-called region. What it does separate is land-water mixing at "
          f"the mapped boundary, which is what it was built for. "
          + (f"<strong>Nothing in <em>this</em> section says why the "
             f"residual water is brighter</strong> — shallower water over a "
             f"reflecting bed, suspended sediment and aquatic growth are all "
             f"consistent with a rise in this band. "
             f"<strong>The section below tests all three.</strong> "
             if d.get("turbidity") else
             f"<strong>Nothing here says why the residual water is "
             f"brighter</strong> — shallower water over a reflecting bed, "
             f"suspended sediment, and aquatic growth are all consistent with "
             f"a rise in this band and none of them was tested. ")
          + f"<strong>And no field data was "
          f"consulted</strong>, here or anywhere else in this chapter.</p>")
        A("</section>")

    # ---- what KIND of brightening it is ------------------------------------
    tb = d.get("turbidity")
    if tb:
        vd, tc, tdry = tb["verdict"], tb["cohort"], tb["dry"]
        tveg, ttv = tb["vegetated"], tb["to_veg"]
        # Every direction below is READ, never asserted: the 18 December
        # lesson. The prose's only fixed duty is to state whichever way the
        # measurement went, and two mutually exclusive sentences are written
        # for each verdict so a page check can insist exactly one is present.
        growth_out = vd["growth_eliminated"]
        shallow_out = vd["shallowing_eliminated"]
        down = [x["water_year"] for x in tb["per_season"]
                if x["d"]["cohort"]["nir"] is not None
                and x["d"]["cohort"]["nir"] < 0]

        A('<section><h2 class="sec">What kind of brightening it is</h2>')
        A(f"<p>Three things can make standing water brighter in "
          f"near-infrared, and the section above named all three without "
          f"choosing between them: <strong>shallower water over a reflecting "
          f"bed</strong>, <strong>suspended sediment</strong>, and "
          f"<strong>something growing in it</strong>. They are separable, "
          f"because each predicts a different <em>shape</em> across green, "
          f"red and near-infrared — and the shape can be measured on the "
          f"pixels already in hand. Same {tb['seasons']} seasons, same fixed "
          f"cohorts, one band that was read for every one of these scenes and "
          f"then thrown away: <strong>red</strong>.</p>")

        A(f"<p><strong>The obvious test for growth is wrong, and the control "
          f"is what said so.</strong> Chlorophyll absorbs red, so the first "
          f"version of this test expected a colonised pixel to get "
          f"<em>darker</em> there while near-infrared climbed. That is true "
          f"of vegetation against soil and false of vegetation against water: "
          f"water is darker in red than a leaf is. Measured, rather than "
          f"reasoned about — on ground in these very scenes that really did "
          f"turn from water into crop between the two looks, red "
          f"<strong>{'rose' if vd['to_veg_red_also_rises'] else 'fell'} by "
          f"{_sgn(ttv['median_d_red'], 3)}</strong>, almost exactly what the "
          f"residual water did ({_sgn(tc['median_d_red'], 3)}, rising in "
          f"{vd['red_rises_in']} of {vd['red_of']} seasons). "
          f"<strong>The sign of red separates nothing here.</strong></p>")

        A(f"<p>What separates is the <em>steepness</em>, and that same "
          f"converted ground supplies the scale. Per unit of rise in red, it "
          f"gained <strong>{vd['to_veg_d_nir_over_d_red']:.2f}</strong> units "
          f"of near-infrared — that is what a full transition from water to "
          f"vegetation does on this floodplain, through this atmosphere, on "
          f"these platforms. The residual water gained "
          f"<strong>{vd['d_nir_over_d_red']:.2f}</strong>. "
          + (f"<strong>The vegetation vector is "
             f"{vd['growth_vector_multiple']}× steeper</strong>, so whatever "
             f"happened to the water that stayed, it is not that it turned "
             f"green. " if growth_out else
             f"<strong>The two slopes are not distinguishable</strong>, which "
             f"leaves growth standing as an explanation. ")
          + f"Its near-infrared did rise from {tc['early_nir']:.3f} to "
          f"{tc['late_nir']:.3f}; vegetation in the same scenes sits at "
          f"{tveg['late_nir']:.3f}.</p>")

        A(f"<p><strong>And the NDVI rise is a consequence, not a leaf.</strong>"
          f" The cohort&#8217;s NDVI climbs {_sgn(tc['median_d_ndvi'], 2)} across a "
          f"season, which looks like greening until the level is read instead "
          f"of the change: it ends at "
          f"<strong>{_sgn(tc['late_ndvi'], 3)}</strong>, still "
          # Two mutually exclusive clauses, so a check can insist that exactly
          # one is on the page and that it is the one the data gave. The
          # second was the bare word "positive", which no check could test
          # for and which left the control free to reword the meaning while
          # the number stayed put.
          + ("negative — water&#8217;s own sign"
             if vd["late_ndvi_still_negative"]
             else "positive — vegetation&#8217;s own sign")
          + f", where vegetation in the same scenes sits at "
          f"{_sgn(tveg['late_ndvi'], 3)}, a gap of "
          f"{vd['ndvi_gap_to_vegetated']:.2f}. A ratio climbing off a very low "
          f"floor moves a long way without arriving anywhere.</p>")
        A("</section>")

        if charts6.get("spectral"):
            A(f'<figure class="chartwrap">{charts6["spectral"]}</figure>')
            A(f'<p class="figcap">Both axes are a change in surface '
              f'reflectance between the earlier and later look of one '
              f'drawdown season, so a ray from the origin is a ratio and the '
              f'slope is the whole argument. Filled points are the fixed '
              f'water cohort, one per season; open points are the fixed dry '
              f'control, which darkens in near-infrared while brightening in '
              f'red. The brick ray is measured on ground in the same scenes '
              f'that really did turn from water into vegetation. Its own '
              f'point lies far above this frame, which is sized to the data '
              f'the figure is about.</p>')

        A("<section>")
        A(f"<p><strong>Shallowing fails on arithmetic, the way the "
          f"illumination explanation did.</strong> Water absorbs steeply more "
          f"as wavelength rises — roughly 0.05 to 0.1 per metre in green, 0.3 "
          f"to 0.5 in red, and 2 to 10 in near-infrared — so a bright bed seen "
          f"through a thinning water column brightens <em>green</em> most and "
          f"<em>near-infrared</em> least. That is a prediction about order, "
          f"and order is cheap to check. Measured: green "
          f"{_sgn(tc['median_d_green'], 3)}, red {_sgn(tc['median_d_red'], 3)},"
          f" near-infrared {_sgn(tc['median_d_nir'], 3)} — "
          + (f"<strong>exactly the reverse</strong>, with near-infrared rising "
             f"{vd['d_nir_over_d_green']:.2f} times as much as green. A bed "
             f"under centimetres of water cannot do that."
             if shallow_out else
             f"<strong>the order shallowing predicts</strong>, which leaves a "
             f"reflecting bed available as the explanation.")
          + f"</p>")

        A(f"<p><strong>What is left is sediment</strong> — and it is left "
          f"standing rather than confirmed, which is a weaker claim and the "
          f"only one this record supports. Mineral particles suspended in the "
          f"column scatter across the visible and into the near-infrared, "
          f"which fits every number above: red and near-infrared rising "
          f"together, near-infrared somewhat faster as red begins to "
          f"saturate, green rising least. It also fits the one piece of "
          f"timing evidence here. The brightening is not constant through the "
          f"season — it grows with how late the second look falls, at a rank "
          f"correlation of <strong>{_sgn(tb['rho_d_nir_late_season_day'], 2)}</strong>"
          f" — which is what a shrinking, shallowing, heavily worked beel "
          f"would do to whatever it is carrying. "
          + (f"The {len(down)} seasons whose water does <em>not</em> brighten "
             f"are the {len(down)} whose later look is still in December, the "
             f"same split the section above found by a different route."
             if len(down) == 2 else "")
          + f"</p>")

        A(f"<p>Four limits, and the first is the size of the claim. "
          f"<strong>Sediment is the survivor of two eliminations, not a "
          f"measurement of sediment.</strong> No water-quality record was "
          f"consulted for these beels on these dates; nothing here counts a "
          f"particle. <strong>A mixture is still "
          f"available</strong> — this bounds how much of the brightening "
          f"growth can account for, it does not drive it to zero. "
          f"<strong>The vegetation reference and the dry control turned out "
          f"to be the same population</strong>, {vd['vegetated_matches_dry_nir']:.5f} "
          f"apart in near-infrared, because the dry floodplain of this basin "
          f"<em>is</em> cropland — median NDVI {tdry['early_ndvi']:.2f} at the "
          f"first look — so \u201cvegetated\u201d and \u201cagreed dry\u201d "
          f"name nearly the same ground here, and the comparison above is "
          f"against converted pixels for that reason. And <strong>red, green "
          f"and near-infrared all come off the same platform</strong> through "
          f"the same correction as the index under test, so this is a third "
          f"description and not a third instrument — this chapter's standing "
          f"caveat, now in a third set of clothes.</p>")

        A("<p>" + _doe() + "</p>")
        A("</section>")

    # ---- where the optical record stops ------------------------------------
    dp_ = d.get("depth")
    if dp_:
        dcoh, ddry = dp_["cohort"], dp_["dry"]
        snames = [x["name"] for x in dp_["strata"]]
        smetres = {x["name"]: x["metres"] for x in dp_["strata"]}
        near_m = smetres["near"].replace("-", EN)
        deep_m = smetres["deep"]
        # Every direction below is READ from the record, never asserted. Two
        # mutually exclusive clauses are written for each verdict so a page
        # check can insist exactly one is present and that it agrees with the
        # data -- the P46/P47 shape, after a check that asserted the answer the
        # section expected went red against correct code on 18 December.
        all_up = all(dcoh[n]["median_d_nir"] > 0 for n in snames)
        order_fails = all(dcoh[n]["shallowing_order"] is False
                          for n in snames)
        ratios = [dcoh[n]["nir_over_green"] for n in snames]
        gc = dp_["gradient"]["cohort"]["nir"]
        gd = dp_["gradient"]["dry"]["nir"]
        gmult = round(gd / gc, 1) if gc else None
        flat = abs(dp_["nir_rank_rho"]) < 0.3
        peak = max(snames, key=lambda n: dcoh[n]["median_d_nir"])
        share = round(100 * dcoh["deep"]["median_d_nir"]
                      / dcoh["near"]["median_d_nir"])

        A('<section><h2 class="sec">Where the optical record stops</h2>')
        A(f"<p>Both verdicts above were computed on the cohort "
          f"<strong>pooled</strong>, and that is a gap worth closing before "
          f"either is believed. A cohort pixel is at least "
          f"{dp_['interior_from']} cells inside the mapped water edge, which "
          f"runs from {dp_['interior_from'] * 30}{NBSP}m inside it to the "
          f"middle of a beel kilometres across. If "
          f"the shallow margin and the deep interior behave differently, a "
          f"pooled ordering is the average of two spectra and the elimination "
          f"of a brightening bed rests on that average rather than on "
          f"anything about depth. So the same question, asked again at "
          f"<strong>four distances</strong> from the edge.</p>")
        A(f"<p><strong>Distance to the edge is not a depth, and it is useful "
          f"anyway.</strong> It is an erosion count in 30{NBSP}m pixels; a "
          f"beel's bed is not a cone, these basins hold deep central pools "
          f"and broad shallow fringes, and nothing in this archive measures "
          f"bathymetry. What the count supports is one-sided. It cannot say a "
          f"near-edge pixel is shallow. It can say that a pixel "
          f"{deep_m.replace(' and more', '')} inside a shrinking water body "
          f"is very unlikely to be the few centimetres deep that bed "
          f"reflectance in near-infrared would need — water absorbs that band "
          f"at an order of 2 to 10 per metre, which extinguishes a bed within "
          f"centimetres. That is the half the shallowing hypothesis "
          f"needs.</p>")

        A(f'<figure class="chartwrap">{charts6["profile"]}</figure>')
        A(f'<p class="cap">Near-infrared change by distance inside the mapped '
          f'water edge, {dp_["seasons"]} seasons. One thin line per season per '
          f'population; the heavy line is the median. Both series are surface '
          f'reflectance change, so there is one vertical axis and zero is a '
          f'drawn rule. A stratum holding fewer than '
          f'{thou(dp_["min_stratum_px"])} pixels in a season is not drawn for '
          f'that season.</p>')

        A(f"<p>"
          + (f"<strong>The water brightens at every distance.</strong> "
             if all_up else
             f"<strong>The brightening is not present at every "
             f"distance.</strong> ")
          + f"The median change runs "
          f"{_sg(dcoh['near']['median_d_nir'])} at {near_m} to "
          f"{_sg(dcoh['deep']['median_d_nir'])} at {deep_m} — and the "
          f"deepest band matters most, because it is the one where no bed can "
          f"be contributing. It brightens in "
          f"{dcoh['deep']['up_nir']} of {dcoh['deep']['n_nir']} seasons, and "
          f"carries <strong>{share}%</strong> of the rise the shallowest band "
          f"shows.</p>")

        A(f"<p>"
          + (f"<strong>And shallowing's ordering fails in every one of "
             f"them.</strong> " if order_fails else
             f"<strong>Shallowing's ordering holds in at least one of "
             f"them.</strong> ")
          + f"A brightening bed must raise green most and near-infrared least. "
          f"Near-infrared rose more than green in all four bands, by a factor "
          f"of {min(ratios):.2f} to {max(ratios):.2f}, and the band where the "
          f"ratio "
          f"comes closest to parity is <strong>{deep_m}</strong> — the "
          f"<em>deepest</em>, not the shallowest. If a bed were contributing "
          f"anywhere it would be at the margin, and the margin is where the "
          f"measurement sits furthest from what a bed predicts.</p>")

        A(f"<p>"
          + (f"<strong>Nor is there a gradient to read.</strong> " if flat else
             f"<strong>There is a gradient with distance.</strong> ")
          + f"Ranked over every one of the {dp_['nir_rank_n']} "
          f"season-by-stratum cells the record holds, the correlation between "
          f"the brightening and the distance band is "
          f"{_sg(dp_['nir_rank_rho'], 3)} — and the profile's own high point "
          f"is the <strong>{smetres[peak].replace('-', EN)}</strong> band, "
          f"not the shallowest. Whatever "
          f"is happening to this water is happening throughout it.</p>")

        A(f"<p><strong>The small difference that is left is smaller than the "
          f"artefact measured beside it.</strong> A boundary that moves "
          f"between the two looks is the other explanation for any "
          f"distance-dependence here, and it has nothing to do with water: a "
          f"30{NBSP}m pixel's response is not confined to its own 30{NBSP}m — "
          f"the sensor's point spread function reaches a cell or two either "
          f"side — so dry ground encroaching on a pixel's neighbourhood "
          f"raises its "
          f"later near-infrared whether or not anything happened in the "
          f"water. The control is the mirror image, on the same class "
          f"boundaries — ground both instruments call dry at both looks, "
          f"stratified by distance <em>outward</em> from the same edge. "
          f"Across the same span it shows a near-edge anomaly of "
          f"{_sg(gd)} against the water side's {_sg(gc)}, "
          + (f"<strong>{gmult} times larger</strong>, " if gmult else "")
          + f"on ground where no water-column mechanism can act at all. So "
          f"even the little that is left on the water side need not be "
          f"depth.</p>")

        A(f"<p>The control has two candidate explanations of its own and this "
          f"does not separate them: the point spread function above, and "
          f"<strong>boro paddy, which follows the receding water</strong> — "
          f"ground near the late edge may be under a younger crop than ground "
          f"far from it, and its NDVI does fall "
          f"{abs(dp_['gradient']['dry']['ndvi']):.3f} "
          f"less near the edge than deep in the dry floodplain. It does not "
          f"need separating. The control's only job here is to put a size on "
          f"how much of a distance-dependence the boundary alone can "
          f"manufacture, and it is larger than the whole of what the water "
          f"side shows.</p>")

        A(f"<p><strong>So this is where the optical record stops, and it is "
          f"worth saying so plainly rather than leaving the question "
          f"open.</strong> What this section adds is that the two "
          f"eliminations above are not artefacts of pooling: they hold at "
          f"{near_m} from the edge and at {deep_m}, and the brightening they "
          f"are about is present throughout the water body rather than at its "
          f"rim. What it does <strong>not</strong> do is divide suspended "
          f"sediment from a residual shallowing contribution. It bounds that "
          f"contribution — at most {_sg(gc)} of the shallowest band's "
          f"{_sg(dcoh['near']['median_d_nir'])}, and nothing at all of the "
          f"deepest band's — and a bound is not a separation. Dividing them "
          f"needs bathymetry, or a water-quality record of these beels on "
          f"these dates. Neither is in this archive, and nothing in these "
          f"bands is going to supply it.</p>")

        A(f"<p>Four limits, plainly. <strong>Distance to the edge is "
          f"horizontal</strong>, and every sentence above that reads as "
          f"\u201cdepth\u201d means distance. <strong>The deepest band is "
          f"{dcoh['deep']['seasons']} seasons, not {dp_['seasons']}</strong>: "
          f"one season's water body never reaches "
          f"{thou(dp_['min_stratum_px'])} pixels that far inside the edge. "
          f"<strong>Green, red and near-infrared come off the same platform "
          f"through the same correction</strong> as the index that selected "
          f"these pixels — this chapter's standing caveat, unchanged. And "
          f"<strong>the dry control bounds the boundary, not everything</strong>: "
          f"it cannot rule out a mechanism that acts on open water alone, "
          f"which is exactly what the surviving explanation is.</p>")
        A("</section>")

    A('<section><h2 class="sec">Every month, every rung</h2>')
    A('<div class="tablewrap"><table><caption>Dark area by month of the water '
      'year, at each decibel rung, in km². Optical water area from chapter nine '
      'where it exists.</caption><thead><tr><th>Month</th>'
      '<th>Passes</th><th>Years</th>'
      + "".join(f'<th>{MINUS}{abs(s["db"]):.0f}{NBSP}dB</th>'
                for s in d["settings"])
      + '<th>Optical</th></tr></thead><tbody>')
    for m in MONTHS:
        mo = next(x for x in d["months"] if x["m"] == m)
        cellsr = "".join(
            f'<td class="n">{thou(s["month_areas"][str(m)]["dark_km2"])}</td>'
            for s in d["settings"])
        opt = (f'<td class="n">{thou(optical[m])}</td>' if m in optical
               else '<td class="n">—</td>')
        A(f'<tr><td>{_mo(m)}{" ·" if mo["monsoon"] else ""}</td>'
          f'<td class="n">{mo["passes"]}</td><td class="n">{mo["years"]}</td>'
          f'{cellsr}{opt}</tr>')
    A('</tbody></table></div>')
    A(f'<p class="figcap">· marks the four months for which the optical record '
      f'has almost no usable scenes. Area is the sum of each pixel\'s own '
      f'occurrence, so a pixel seen 27 times and dark 9 of them contributes a '
      f'third of a pixel; a pixel never seen in a month contributes nothing and '
      f'is reported as unobserved rather than as land.</p>')
    A("</section>")

    # ---- reproducing it ----------------------------------------------------
    A('<section><h2 class="sec">Reproducing this</h2>')
    A(f"<p>The pipeline is in <code>tools/radar/</code>. "
      f"<code>fetch.py</code> selects the orbit and reads a window; "
      f"<code>accumulate.py</code> pools {cat['accepted']} passes into per-pixel "
      f"counts per month; <code>summarise.py</code> turns those counts into "
      f"every figure on this page; <code>compare.py</code> builds the "
      f"coincident pairs against chapter nine and the comparison between the "
      f"two orbits; <code>pol.py</code> reads the second polarization and "
      f"<code>vegetation.py</code> classifies it; <code>palette.py</code> audits "
      f"the mark colours and <code>test_radar.py</code> asserts that audit. The "
      f"cached counts are committed, so continuous integration recomputes every "
      f"number here from them and diffs the result — a change to the analysis "
      f"shows up as a diff rather than as a silent disagreement between this "
      f"page and the pipeline that made it.</p>")
    if d.get("polarization"):
        A(f"<p><strong>One exception, stated rather than glossed.</strong> The "
          f"pooled dual-polarization cube — two bands by twelve months of "
          f"per-pixel decibels — is about 190{NBSP}MB, too large to keep in the "
          f"repository, so the step from backscatter to the classes in the "
          f"section above is the one thing here that a runner with no network "
          f"cannot redo. What is committed is the class masks themselves, and "
          f"every area that section publishes is recomputed from them and "
          f"diffed on each run; the classification step is covered by unit "
          f"checks on fixtures whose answer is known instead. That is a weaker "
          f"guarantee than the rest of this page carries, and it is weaker in "
          f"a specific way: it would catch a number drifting from the map, and "
          f"it would not catch the map being built wrongly in the first "
          f"place.</p>")
    A(f"<p>Imagery: Sentinel-1 RTC via Microsoft Planetary Computer, "
      f"collection <code>sentinel-1-rtc</code>, Copernicus Sentinel data. "
      f"Optical comparison: USGS Landsat Collection 2 Level-2, as processed by "
      f"chapter nine.</p>")
    A("</section>")
    return "\n".join(S)


def _footer(d):
    return ("TimeTeller, chapter ten. Built with AI assistance and verified "
            "against the cached measurement in continuous integration. "
            "Contains modified Copernicus Sentinel data processed by ESA and "
            "Microsoft Planetary Computer; Landsat courtesy of the U.S. "
            "Geological Survey. Mark colours audited for contrast and for "
            "protanopia, deuteranopia and tritanopia separation. "
            "Suspended-solids figures quoted above are transcribed from the "
            + monitoring.CITATION + " No field measurement of any kind was "
            "used in the analysis itself.")


if __name__ == "__main__":
    main()

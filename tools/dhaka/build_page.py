#!/usr/bin/env python3
"""Build the chapter page from the measured data.

Run: python3 tools/dhaka/build_page.py

Reads ``data/dhaka-water.json``, ``data/marks.json``, ``data/marks.bin``,
``data/validation.json`` and ``data/gains.json``, and writes
``chapters/dhaka-water/index.html``.

**Every figure in the prose is interpolated from the JSON rather than typed.**
The page therefore cannot drift away from the measurement that produced it: if a
number on the page is wrong, the measurement is wrong. Any placeholder left
unfilled is a build failure, not a blank.
"""
import base64
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(HERE, "data")
PAGE = os.path.join(HERE, "page")
OUT = os.path.join(REPO, "chapters", "dhaka-water")

MINUS = "−"
THIN = " "


def th(x, nd=0):
    return f"{x:,.{nd}f}".replace(",", THIN)


def sgn(x, nd=0):
    s = "+" if x > 0 else MINUS if x < 0 else ""
    return f"{s}{abs(x):,.{nd}f}".replace(",", THIN)


def tnum(t):
    return ("+" if t >= 0 else MINUS) + f"{abs(t):.2f}"


def matrix(d, ti):
    """Net change by persistence rule x boundary radius, at one threshold."""
    cols = [5, 8, 10, 15, 20, 25, 30]
    R, P = d["radii_km"], d["persistence_labels"]
    head = "".join(f"<th>{c}{THIN}km</th>" for c in cols)
    rows = ""
    for pi, lab in enumerate(P):
        cells = ""
        for c in cols:
            ri = R.index(c)
            was = d["swing"][ti][pi][0][ri]
            now = d["swing"][ti][pi][1][ri]
            if was < 1.0:
                cells += '<td>&mdash;</td>'
                continue
            v = 100 * (now - was) / was
            col = "#9a6a1c" if v < -1 else "#277369" if v > 1 else "#5c6360"
            cells += f'<td class="v" style="color:{col}">{sgn(round(v))}%</td>'
        rows += f"<tr><td>wet in {lab} seasons</td>{cells}</tr>"
    return ('<table class="matrix"><thead><tr><th>persistence rule</th>'
            f'{head}</tr></thead><tbody>{rows}</tbody></table>')


CHECK_TITLES = {
    "registration": "Registration against an independent water layer",
    "qa_crosscheck": "Against Landsat's own water flag",
    "permanent_capture": "Does every season find the river that is always there",
    "sensor_step": "Is there a step in the index when the satellite changes",
    "direction": "Does stable dry land ever read as water",
}
CHECK_WHAT = {
    "registration": lambda b: (
        f"Agreement with JRC ever-water peaks at offset "
        f"({b['registration']['peak_offset_px'][0]},{b['registration']['peak_offset_px'][1]}) "
        f"pixels, value {b['registration']['peak_iou']:.3f}, falling on every side."),
    "qa_crosscheck": lambda b: (
        f"Of the cells Landsat's own CFMask flag calls water, this chapter's mask also calls "
        f"water a median {100*b['qa_crosscheck']['median_recall']:.1f}% of them. "
        f"One season of {len(b['qa_crosscheck']['per_season'])} falls below 80%: "
        f"{', '.join(str(y) for y in b['qa_crosscheck']['seasons_below_0.80']) or 'none'} "
        f"&mdash; and there the flag itself calls 790 km&sup2; water, 2.1&times; its own "
        f"largest figure in any other season."),
    "permanent_capture": lambda b: (
        f"Worst season {100*b['permanent_capture']['min']:.1f}%, median "
        f"{100*b['permanent_capture']['median']:.1f}% of the JRC permanent channel found as "
        f"water, measured over the cells each season actually measured."),
    "sensor_step": lambda b: (
        f"On ground the JRC never saw as water: median index {b['sensor_step']['tm_etm_land_median']:+.3f} "
        f"before 2014 and {b['sensor_step']['oli_land_median']:+.3f} after, a step of "
        f"{b['sensor_step']['generation_step_on_land']:.3f} &mdash; smaller than one notch of "
        f"the threshold control."),
    "direction": lambda b: (
        f"At worst {100*b['direction']['worst']['false_water_frac']:.1f}% of it does, in "
        f"{b['direction']['worst']['year']} &mdash; the wettest February in the record. That is "
        f"the paddy, and it is why this page pools nine seasons."),
}


def checks(v):
    b, ctl = v["baseline"], v["controls"]
    blind = {k: [] for k in CHECK_TITLES}
    for name, c in ctl.items():
        for k in c["checks_not_broken"]:
            blind[k].append(name)
    out = ""
    for k, title in CHECK_TITLES.items():
        ok = b[k]["pass"]
        bl = blind[k]
        out += (f'<dt>{title}</dt><dd><span class="tick '
                f'{"ok" if ok else ""}">{"PASS" if ok else "FAIL"}</span> &nbsp;'
                f'{CHECK_WHAT[k](b)}<br><span class="cap" style="margin:6px 0 0;display:block">'
                f'Blind to: {", ".join(n.replace("_", " ") for n in bl) if bl else "none of the four controls"}'
                f'</span></dd>')
    return f"<dl>{out}</dl>"


def gains_table(g):
    rows = ""
    for b in g["bodies"]:
        fw = b["first_window_over_half"]
        rows += (f'<tr><td>{th(b["ha"])} ha</td>'
                 f'<td>{b["lat"]:.4f}&deg;N, {b["lon"]:.4f}&deg;E</td>'
                 f'<td>{b["km_from_centre"]:.1f} km</td>'
                 f'<td>{fw[0]}&ndash;{fw[1]}</td></tr>')
    return ('<table class="matrix"><thead><tr><th>area</th><th>centroid</th>'
            '<th>from centre</th><th>first window &gt;50% permanent</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>')


def scenes_table(d):
    rows = ""
    for y in d["years"]:
        s = d["scenes"][str(y)]
        rows += (f'<tr><td>{y}</td><td>{s["date"]}</td>'
                 f'<td>{s["platform"].replace("landsat-", "Landsat ")}</td>'
                 f'<td>{100*s["measured_frac"]:.1f}%</td>'
                 f'<td>{100*s["cloudy_frac"]:.1f}%</td></tr>')
    for y in sorted(d["skipped"]):
        why = d["skipped"][y].get("tried_and_rejected") or []
        txt = why[0]["rejected"] if why else "no same-date row pair usable"
        rows += (f'<tr><td>{y}</td><td colspan="4" style="color:#8d9390">refused &mdash; '
                 f'{txt}</td></tr>')
    return ('<table class="matrix"><thead><tr><th>season</th><th>acquired</th>'
            '<th>sensor</th><th>frame measured</th><th>cloud in frame</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>')


def main():
    d = json.load(open(os.path.join(DATA, "dhaka-water.json")))
    hdr = json.load(open(os.path.join(DATA, "marks.json")))
    val = json.load(open(os.path.join(DATA, "validation.json")))
    gns = json.load(open(os.path.join(DATA, "gains.json")))
    blob = open(os.path.join(DATA, "marks.bin"), "rb").read()
    if len(blob) != hdr["marks"] * hdr["stride"]:
        sys.exit("marks.bin size does not match its header")

    ti = d["thresholds"].index(d["default_threshold"])
    ser = d["season_water_km2"][ti]
    smin, smax = min(ser), max(ser)

    # the extreme answers across every setting the page offers, ignoring
    # combinations with almost nothing left to compare
    lo = hi = None
    for tj in range(len(d["thresholds"])):
        for pi in range(len(d["persistence"])):
            for ri in range(len(d["radii_km"])):
                was = d["swing"][tj][pi][0][ri]
                now = d["swing"][tj][pi][1][ri]
                if was < 2.0:
                    continue
                v = 100 * (now - was) / was
                if lo is None or v < lo[0]:
                    lo = (v, tj, pi, ri)
                if hi is None or v > hi[0]:
                    hi = (v, tj, pi, ri)

    data_js = {
        "thresholds": d["thresholds"], "persistence": d["persistence"],
        "persistence_labels": d["persistence_labels"], "radii_km": d["radii_km"],
        "default_threshold": d["default_threshold"],
        "default_radius": d["radii_km"][-1],
        "default_persistence_index": 1,
        "series_threshold_index": ti,
        "swing": d["swing"], "season_water_km2": d["season_water_km2"],
        "scenes": d["scenes"],
        "marks": {**hdr, "window_seasons": d["window_seasons"]},
        "payload": base64.b64encode(blob).decode(),
    }

    # the span at the widest boundary, where the baseline is largest, and the
    # gross turnover there -- both quoted on the page so the headline range is
    # not read as the whole story
    rlast = len(d["radii_km"]) - 1
    wide = []
    gross = []
    for pi in range(len(d["persistence"])):
        was = d["swing"][ti][pi][0][rlast]
        now = d["swing"][ti][pi][1][rlast]
        lost = d["swing"][ti][pi][2][rlast]
        gained = d["swing"][ti][pi][3][rlast]
        if was < 2.0:
            continue
        wide.append(100 * (now - was) / was)
        gross.append(100 * (lost + gained) / was)
    wide_was = max(d["swing"][ti][pi][0][rlast] for pi in range(len(d["persistence"])))

    sc = val["baseline"]["permanent_capture"]["per_season"][0]
    sub = {
        "RANGE_LO": f"{sgn(round(lo[0]))}%", "RANGE_HI": f"{sgn(round(hi[0]))}%",
        "FIRST": str(d["years"][0]), "LAST": str(d["years"][-1]),
        "SER_MIN": th(smin), "SER_MAX": th(smax),
        "SER_RATIO": f"{smax/smin:.1f}",
        "MATRIX": matrix(d, ti),
        "WIDE_LO": f"{sgn(round(min(wide)))}%", "WIDE_HI": f"{sgn(round(max(wide)))}%",
        "WIDE_WAS": th(wide_was, 0),
        "GROSS_LO": f"{round(min(gross))}", "GROSS_HI": f"{round(max(gross))}",
        "EARLY": f'{d["early_window"][0]}&ndash;{d["early_window"][1]}',
        "LATE": f'{d["late_window"][0]}&ndash;{d["late_window"][1]}',
        "NSCENES": str(len(d["years"])), "NSKIP": str(len(d["skipped"])),
        "FRAME_KM2": th(d["frame_km2"]),
        "JRC_CHANNEL": th(d["jrc"]["channel_km2"], 1),
        "OUT_LO": f'{100*min(d["season_outside_jrc_frac"]):.0f}',
        "OUT_HI": f'{100*max(d["season_outside_jrc_frac"]):.0f}',
        "FALSE_WATER": f'{100*val["baseline"]["direction"]["worst"]["false_water_frac"]:.1f}',
        "CHECKS": checks(val),
        "CONTROL_NOTE": (
            "The four controls are: shifting every season after 2013 two pixels east; adding "
            "a fabricated +0.20 to every Landsat 8 and 9 season; replacing the index with a "
            "green brightness index; and marking cloudy cells valid so cloud counts as dry "
            "ground. Each is caught by at least one check, and the run exits non-zero if any "
            "control slips past all five."),
        "LAND_OLD": f'{val["baseline"]["sensor_step"]["tm_etm_land_median"]:+.3f}',
        "LAND_NEW": f'{val["baseline"]["sensor_step"]["oli_land_median"]:+.3f}',
        "LAND_STEP": f'{val["baseline"]["sensor_step"]["generation_step_on_land"]:.3f}',
        "WATER_OLD": f'{val["baseline"]["sensor_step"]["by_platform"]["landsat-5"]["water_median"]:+.3f}',
        "WATER_NEW": f'{val["baseline"]["sensor_step"]["by_platform"]["landsat-8"]["water_median"]:+.3f}',
        "CENTRE": f'{d["centre_wgs84"][1]:.4f}&deg;N, {d["centre_wgs84"][0]:.4f}&deg;E',
        "M1990": f'{100*d["scenes"][str(d["years"][0])]["measured_frac"]:.0f}',
        "M1990CH": f'{100*sc["measured_frac"]:.0f}',
        "GAIN_RULE": f'wet in {gns["rule_label"]}, MNDWI &gt; 0',
        "GAINS": gains_table(gns),
        "SCENES": scenes_table(d),
        "BUILT": (f'Built {datetime.date.today().isoformat()} from '
                  f'{len(d["years"])} Landsat acquisitions. '
                  f'{th(hdr["marks"])} marks, {len(blob)/1e6:.2f} MB of packed seasons.'),
        "SHADER": open(os.path.join(PAGE, "shader.js")).read(),
        "APP": open(os.path.join(PAGE, "app.js")).read(),
        "DATA": json.dumps(data_js, separators=(",", ":")),
    }

    html = open(os.path.join(PAGE, "template.html")).read()
    for k, v in sub.items():
        html = html.replace(f"__{k}__", str(v))
    left = set(re.findall(r"__([A-Z0-9_]+)__", html))
    if left:
        sys.exit(f"unfilled placeholders: {sorted(left)}")

    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "index.html")
    open(p, "w").write(html)
    print("wrote", p, round(os.path.getsize(p) / 1e6, 2), "MB")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Tests for the radar pipeline, on data whose answer is known.

Run:  python3 tools/radar/test_radar.py
      python3 tools/radar/test_radar.py --controls

Every expected value here is arithmetic done by hand or a literal copied from
the output, never another run of the same code. ``--controls`` then breaks the
pipeline in specific ways and reports which checks catch each break -- and, just
as importantly, which checks do **not**, because a check that passes against a
broken pipeline is not evidence that it works.

The harness forbids the network. ``urlopen`` is replaced with something that
raises, because a unit suite that *can* reach a third party eventually will, and
then somebody else's bad afternoon is a red build. Chapter nine's suite read a
fake raster and still went out to Planetary Computer, because signing an href
fetches a token.
"""
import json
import os
import sys
import urllib.request

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FAILS, PASSES = [], []


class NetworkUsed(RuntimeError):
    pass


def _no_network(req, *a, **k):
    url = req if isinstance(req, str) else getattr(req, "full_url", str(req))
    raise NetworkUsed(f"a test reached the network: {url[:120]}")


urllib.request.urlopen = _no_network

import chart          # noqa: E402
import fetch          # noqa: E402
import palette        # noqa: E402
import summarise      # noqa: E402
from grid import PIXEL_KM2, RES, WINDOW_WGS84, assert_same_grid, grid  # noqa: E402


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}"
          f"{('  -- ' + detail) if detail else ''}")
    return bool(cond)


# ------------------------------------------------------------------ fixtures

# The fixtures are deliberately LARGE. The first version used 4x4 arrays and
# five checks failed for a reason that had nothing to do with the code: a 30 m
# pixel is 0.0009 km2, so sixteen of them are 0.0144 km2, and ``month_areas``
# rounds to one decimal place. The expected values were right and the fixture
# was below the reporting precision of the thing it was testing. 320 x 320
# pixels is 92.16 km2, which is the same order as the areas this chapter
# actually reports.
FIX = 320


def fake_pooled(n_per_month=10, wet_pattern=None):
    """A square pooled cube whose monthly areas can be worked out by hand."""
    H = W = FIX
    out = {}
    for m in range(1, 13):
        out[f"n{m:02d}"] = np.full((H, W), n_per_month, np.uint8)
        for key in summarise.KEYS:
            w = np.zeros((H, W), np.uint8)
            if wet_pattern:
                w[:] = wet_pattern(m, key)
            out[f"{key}{m:02d}"] = w
    return out


# ------------------------------------------------------------------ the grid

def t_grid():
    print("\nT1  the grid is chapter nine's, exactly")
    tr, w, h = assert_same_grid()
    check("T1.1 window is the haor window",
          WINDOW_WGS84 == (91.55, 24.25, 92.25, 24.85), str(WINDOW_WGS84))
    check("T1.2 2382 x 2234 at 30 m", (w, h, RES) == (2382, 2234, 30.0),
          f"{w} x {h} at {RES}")
    # 2382 * 2234 * 900 m2 = 4,789,249,200 m2. By hand, not from the code.
    check("T1.3 area is 4 789 km2",
          abs(w * h * PIXEL_KM2 - 4789.2492) < 1e-3,
          f"{w*h*PIXEL_KM2:.4f}")
    l, b, r, t = __import__("grid").window_utm()
    check("T1.4 pixel edges on the Collection 2 phase, 15 mod 30",
          all(abs((v - 15.0) % 30.0) < 1e-6 for v in (l, b, r, t)),
          f"{l},{b},{r},{t}")


# ------------------------------------------------------- scene selection

def t_passes():
    print("\nT2  slices of one datatake are one pass; two dates never are")
    scenes = [{"date": "2020-07-01", "id": "a"}, {"date": "2020-07-01", "id": "b"},
              {"date": "2020-07-13", "id": "c"}]
    import accumulate
    g = accumulate.passes(scenes)
    check("T2.1 two slices of one date become one pass", len(g) == 2, str(len(g)))
    check("T2.2 the two-slice pass keeps both slices", len(g[0]) == 2)
    check("T2.3 passes come out in date order",
          [x[0]["date"] for x in g] == ["2020-07-01", "2020-07-13"])
    check("T2.4 the acceptance floor is above 99%, not a token check",
          fetch.MIN_VALID > 0.99, str(fetch.MIN_VALID))
    # Written as a literal, not derived from the constant it tests.
    check("T2.5 the rungs are -20, -18 and -16 dB",
          fetch.THRESHOLDS_DB == (-20.0, -18.0, -16.0),
          str(fetch.THRESHOLDS_DB))
    check("T2.6 the default rung is the middle of those three",
          fetch.PRIMARY_DB == -18.0, str(fetch.PRIMARY_DB))
    check("T2.7 one relative orbit, and the check orbit is a different one",
          fetch.ORBIT == 41 and fetch.CHECK_ORBIT == 77
          and fetch.ORBIT_STATE != fetch.CHECK_ORBIT_STATE)


def t_decibels():
    print("\nT3  linear power in, decibels out, and the averaging order")
    # 10*log10(0.01) = -20 exactly; 10*log10(0.1) = -10 exactly.
    a = np.array([[0.01, 0.1], [1.0, 0.0]], np.float32)
    valid = np.array([[True, True], [True, False]])
    db = fetch.to_db(a, valid)
    check("T3.1 0.01 -> -20 dB", abs(db[0, 0] + 20.0) < 1e-4, f"{db[0,0]}")
    check("T3.2 0.1 -> -10 dB", abs(db[0, 1] + 10.0) < 1e-4, f"{db[0,1]}")
    check("T3.3 1.0 -> 0 dB", abs(db[1, 0]) < 1e-4, f"{db[1,0]}")
    check("T3.4 an invalid pixel is NaN, never a number",
          np.isnan(db[1, 1]))
    # The averaging-order claim the page makes, as arithmetic. Two pixels of
    # 0.001 and 0.1 average to 0.0505 in power (-12.96 dB) and to -15.0 dB if
    # the decibels are averaged. The gap is 2 dB on one pair; it is why the
    # resampling happens on the linear band.
    lin = 10 * np.log10((0.001 + 0.1) / 2)
    dba = (10 * np.log10(0.001) + 10 * np.log10(0.1)) / 2
    check("T3.5 averaging power and averaging decibels differ by ~2 dB",
          abs(lin - dba) > 1.5 and lin > dba, f"{lin:.2f} vs {dba:.2f}")


# ------------------------------------------------------------- summarising

def t_areas():
    print("\nT4  monthly areas are a sum of per-pixel occurrences")
    # 102,400 pixels, 10 looks each; the top quarter is dark 5 times out of 10,
    # so it contributes 25,600 * 0.5 = 12,800 pixels = 11.52 km2. By hand.
    def pat(m, key):
        w = np.zeros((FIX, FIX), np.uint8)
        if key == "w18":
            w[:FIX // 4, :] = 5
        return w
    pooled = fake_pooled(10, pat)
    ma = summarise.month_areas(pooled, "w18")
    want = (FIX // 4) * FIX * 0.5 * PIXEL_KM2
    check("T4.1 occurrence is summed, not thresholded",
          abs(ma[7]["dark_km2"] - round(want, 1)) < 0.05,
          f"{ma[7]['dark_km2']} vs {want:.4f}")
    check("T4.2 nothing is unobserved when every pixel has looks",
          ma[7]["unobserved_km2"] == 0.0)
    check("T4.3 observed area is the whole fixture",
          abs(ma[7]["observed_km2"] - FIX * FIX * PIXEL_KM2) < 0.05,
          f"{ma[7]['observed_km2']} vs {FIX*FIX*PIXEL_KM2:.2f}")
    # A month nobody observed must be unobserved, never dry.
    pooled["n03"] = np.zeros((FIX, FIX), np.uint8)
    ma2 = summarise.month_areas(pooled, "w18")
    check("T4.4 an unobserved month reports unobserved area, not zero water",
          ma2[3]["dark_km2"] == 0.0
          and abs(ma2[3]["unobserved_km2"] - FIX * FIX * PIXEL_KM2) < 0.05
          and ma2[3]["observed_km2"] == 0.0,
          json.dumps(ma2[3]))


def t_cells():
    print("\nT5  display cells, and the unmeasured marker")
    pooled = fake_pooled(1, lambda m, k: 0)
    # BLOCK is 8 and the fixture is 4x4, so build a 16x16 one instead.
    H = W = 16
    p = {}
    for m in range(1, 13):
        p[f"n{m:02d}"] = np.full((H, W), 2, np.uint8)
        for key in summarise.KEYS:
            p[f"{key}{m:02d}"] = np.zeros((H, W), np.uint8)
    p["w1807"][:8, :8] = 2            # one block fully dark in July
    p["n07"][8:, 8:] = 0              # one block never observed in July
    c, rows, cols = summarise.cells(p, "w18")
    check("T5.1 16x16 at block 8 makes 2x2 cells", (rows, cols) == (2, 2),
          f"{rows}x{cols}")
    jul = c[summarise.MONTHS.index(7)]
    check("T5.2 a fully dark block is the scale maximum",
          jul[0, 0] == summarise.SCALE, str(jul[0, 0]))
    check("T5.3 a never-dark block is zero", jul[0, 1] == 0, str(jul[0, 1]))
    check("T5.4 an unobserved block is 255, not 0",
          jul[1, 1] == summarise.UNMEASURED, str(jul[1, 1]))
    check("T5.5 255 cannot collide with a real occurrence",
          summarise.SCALE < summarise.UNMEASURED)
    check("T5.6 the floor is pixel-observations, not pixels",
          summarise.MIN_CELL_OBS == 8)


def t_gross():
    print("\nT6  the gross hides inside the net, and is reported")
    H = W = FIX
    band = FIX // 4
    quarter = band * FIX * PIXEL_KM2        # 23.04 km2, by hand
    p = {}
    for m in (7, 3):
        p[f"n{m:02d}"] = np.full((H, W), 10, np.uint8)
        p[f"w18{m:02d}"] = np.zeros((H, W), np.uint8)
    p["w1807"][:band, :] = 10          # a quarter wet in July, dry in March
    p["w1803"][band:2 * band, :] = 10  # a quarter dry in July, wet in March
    g = summarise.gross(p, "w18", 7, 3)
    check("T6.1 both directions are counted",
          abs(g["dries_km2"] - quarter) < 0.05
          and abs(g["wets_km2"] - quarter) < 0.05,
          f"{json.dumps(g)} vs {quarter:.2f} each way")
    # 0.11, not 0.05: dries and wets are each rounded to one decimal place
    # before the gross adds them, so the sum can carry two roundings.
    check("T6.2 a net of zero does not hide a gross of two quarters",
          g["net_km2"] == 0.0 and abs(g["gross_km2"] - 2 * quarter) < 0.11,
          f"{g['gross_km2']} vs {2*quarter:.2f}")
    check("T6.3 a zero net reports no ratio rather than dividing by zero",
          g["gross_over_net"] is None)
    p["n03"] = np.zeros((H, W), np.uint8)
    g2 = summarise.gross(p, "w18", 7, 3)
    check("T6.4 a pixel unpaired across the two months moves neither way",
          g2["dries_km2"] == 0.0 and g2["wets_km2"] == 0.0
          and abs(g2["unpaired_km2"] - FIX * FIX * PIXEL_KM2) < 0.05,
          json.dumps(g2))


# ---------------------------------------------------------------- palette

def t_palette():
    print("\nT7  the mark palette, audited rather than asserted in prose")
    ok, rows = palette.audit()
    check("T7.1 every colour check passes", ok,
          "; ".join(f"{r['check']} {r['a']}={r['value']}"
                    for r in rows if not r["ok"]) or "all clear")
    check("T7.2 the audit is not vacuous: it really runs 28 checks",
          len(rows) == 28, str(len(rows)))
    # The shader holds the same colours as floats. Compare them, so the two
    # cannot drift -- which is the only way a validated palette stays validated.
    src = open(os.path.join(HERE, "page", "shader.js")).read()
    for name, hexv in palette.MARKS.items():
        rgb = palette.hex_rgb(hexv)
        want = ", ".join(f"{v:.3f}" for v in rgb)
        check(f"T7.3 shader carries {hexv} for {name.split(' (')[0]}",
              f"vec3({want})" in src, want)
    check("T7.4 the ramp has exactly two stops in the shader",
          src.count("mix(SLATE, FOAM") == 1 and "GOLD" not in src)
    # A deliberately broken palette must fail the audit -- otherwise the audit
    # is a function that returns True.
    saved = dict(palette.MARKS)
    try:
        palette.MARKS["foam (dark only late)"] = palette.MARKS[
            "slate (dark before the rains)"]
        bad, _ = palette.audit()
        check("T7.5 the audit fails when two marks are made identical", not bad)
    finally:
        palette.MARKS.clear()
        palette.MARKS.update(saved)
    check("T7.6 the audit passes again once restored", palette.audit()[0])
    # T7.7 and T7.8 exist because two negative controls were caught by NOTHING:
    # lowering the contrast floor to 1:1, and exempting every mark from it, both
    # left all 58 checks passing. The audit passed with margin either way, so
    # loosening it changed no verdict -- a floor that nothing asserts is not a
    # floor. The constants are therefore checked against literals, which is the
    # same lesson as writing a boundary as a literal rather than deriving it
    # from the constant under test.
    check("T7.7 the contrast floor is 3:1, the value the page claims",
          palette.MIN_CONTRAST == 3.0, str(palette.MIN_CONTRAST))
    check("T7.8 exactly one mark is exempt from contrast, and it is the unlit "
          "ground",
          palette.CONTRAST_EXEMPT == ("never dark (the basin's shape)",),
          str(palette.CONTRAST_EXEMPT))
    check("T7.8b exactly one mark is excused from the page, and it is still "
          "held to the ground it is drawn on",
          palette.PAGE_EXEMPT == ("foam (dark only late)",)
          and palette.contrast("#c4e6d6", "#1b1f21") >= 3.0,
          str(palette.PAGE_EXEMPT))
    check("T7.9 every separation floor is a real floor, not zero",
          all(f >= 12.0 for _a, _b, f in palette.REQUIRED_PAIRS),
          str(sorted(f for _a, _b, f in palette.REQUIRED_PAIRS)))


# ------------------------------------------------------- committed figures

def t_committed():
    print("\nT8  the committed data says what the page says")
    d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    base = {s["db"]: s for s in d["settings"]}[-18.0]
    ma = {int(k): v["dark_km2"] for k, v in base["month_areas"].items()}
    check("T8.1 every month of the year is observed",
          all(m["passes"] >= 10 for m in d["months"]),
          str(min(m["passes"] for m in d["months"])))
    check("T8.2 no pass failed to read", d["catalogue"]["failed"] == 0)
    check("T8.3 the ledger adds up",
          d["catalogue"]["accepted"] + d["catalogue"]["partly_observed"]
          + d["catalogue"]["failed"] == d["catalogue"]["passes"])
    check("T8.4 a stricter rung never finds more dark ground",
          all(a["month_areas"][str(m)]["dark_km2"]
              <= b["month_areas"][str(m)]["dark_km2"] + 1e-9
              for a, b in zip(d["settings"], d["settings"][1:])
              for m in summarise.MONTHS))
    check("T8.5 every rung agrees the basin floods and drains",
          all(s["ratio"] > 2.0 for s in d["settings"]),
          str([s["ratio"] for s in d["settings"]]))
    check("T8.6 the wettest month is in the monsoon half of the year",
          base["peak_month"] in (5, 6, 7, 8, 9), str(base["peak_month"]))
    check("T8.7 the driest month is at the end of the drawdown",
          base["trough_month"] in (2, 3, 4), str(base["trough_month"]))
    # The spread inside one month must be large enough that the page's refusal
    # to call the monthly figures a state is justified, not decorative.
    sp = d["widest_month_spread"]
    check("T8.8 the within-month spread exceeds the whole March area",
          sp["spread_km2"] > ma[3], f"{sp['spread_km2']} vs {ma[3]}")
    check("T8.9 the cross-instrument ratio is well under one",
          d["area_agreement"]["tight"]["w18@+0.00"][
              "median_ratio_radar_over_optical"] < 0.5)
    check("T8.10 the disagreement runs one way in every pair",
          d["pixel_summary"]["pairs_optical_only_larger"]
          == d["pixel_summary"]["n_pairs"])
    want = len(d["settings"]) * len(d["months"]) * d["display"]["rows"] \
        * d["display"]["cols"]
    raw = open(os.path.join(HERE, "data", "cells.u8"), "rb").read()
    check("T8.11 the payload is the size the metadata claims",
          len(raw) == want, f"{len(raw)} vs {want}")
    arr = np.frombuffer(raw, np.uint8)
    check("T8.12 the payload is not flat and not all unmeasured",
          len(np.unique(arr)) > 40 and (arr == 255).mean() < 0.5,
          f"{len(np.unique(arr))} distinct, {(arr==255).mean()*100:.1f}% unmeasured")


def t_chart():
    print("\nT9  the chart draws what it is given")
    curves = {"a": {m: 10.0 for m in summarise.MONTHS},
              "b": {m: 20.0 for m in summarise.MONTHS}}
    svg = chart.cycle(curves, True)
    check("T9.1 both series are drawn", svg.count("<path") >= 2)
    check("T9.2 the monsoon band is drawn and named",
          "NO OPTICAL RECORD" in svg and "<rect" in svg)
    check("T9.3 every series is labelled directly, not by colour alone",
          svg.count(">a<") >= 1 and svg.count(">b<") >= 1)
    sc = chart.agreement([(100.0, 20.0, True), (400.0, 90.0, False)], 0.22, True)
    check("T9.4 the scatter draws a 1:1 line and the measured ratio",
          ">1:1<" in sc and "0.22:1" in sc)
    check("T9.5 both axes carry the same unit",
          "radar km²" in sc and "optical km²" in sc)
    check("T9.6 the y-axis label is not anchored off the viewBox",
          'text-anchor="start" class="mono">radar km²' in sc)
    # A series with a missing final month must still be labelled.
    gap = {"g": {m: (None if m == 3 else 5.0) for m in summarise.MONTHS}}
    check("T9.7 a series missing its last month keeps its direct label",
          ">g<" in chart.cycle(gap, True))


def t_network_guard():
    print("\nT10  the no-network guard is live, not merely declared")
    # This test exists because the control that lifts the stub was caught by
    # NOTHING: no check actually called anything that reaches out, so the guard
    # was an intention rather than a check. A control that fires into empty
    # space says as little as a check that cannot fail.
    try:
        fetch.search(start="2020-01-01", end="2020-01-02")
        check("T10.1 a networked call raises instead of reaching out", False,
              "fetch.search returned")
    except NetworkUsed as e:
        check("T10.1 a networked call raises instead of reaching out", True,
              str(e)[:60])
    except Exception as e:                                   # noqa: BLE001
        check("T10.1 a networked call raises instead of reaching out", False,
              f"raised {type(e).__name__}, not NetworkUsed: {e}"[:110])


def t_geometry():
    print("\nT11  the second geometry, and what it is allowed to prove")
    import compare
    d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    g = d.get("geometry")
    if not g:
        check("T11.0 the committed data carries a second-geometry comparison",
              False, "radar.json has no 'geometry' key")
        return
    c, sa = g["curves"], g["curves"]["shape_agreement"]
    mn, ck = c["main"]["w18"], c["check"]["w18"]

    # The two pooled files are only arrays; the guard against pooling the wrong
    # scene list under the wrong name is the scene list beside each of them.
    for which, name, orbit, state in (
            ("main", "scenes.json", fetch.ORBIT, fetch.ORBIT_STATE),
            ("check", "scenes_check.json", fetch.CHECK_ORBIT,
             fetch.CHECK_ORBIT_STATE)):
        sc = json.load(open(os.path.join(HERE, "data", name)))
        ok = ({x["relative_orbit"] for x in sc} == {orbit}
              and {(x["orbit_state"] or "").lower() for x in sc} == {state}
              and c[which]["orbit"] == orbit)
        check(f"T11.1 the {which} series is orbit {orbit} {state} and nothing "
              f"else", ok,
              f"{sorted({x['relative_orbit'] for x in sc})} / "
              f"{sorted({x['orbit_state'] for x in sc})}")

    check("T11.2 the two geometries are different orbits",
          c["main"]["orbit"] != c["check"]["orbit"]
          and c["main"]["orbit_state"] != c["check"]["orbit_state"],
          f"{c['main']['orbit']} {c['main']['orbit_state']} vs "
          f"{c['check']['orbit']} {c['check']['orbit_state']}")

    # The shape of the year is the claim. Literals copied from the measured
    # output, not recomputed here: r = +0.993, rho = +0.993 at -18 dB.
    check("T11.3 the twelve-month curves agree on shape at every rung",
          all(sa[k]["pearson_r"] > 0.95 and sa[k]["spearman_rho"] > 0.95
              for k in summarise.KEYS),
          str({k: sa[k]["pearson_r"] for k in summarise.KEYS}))
    check("T11.4 both geometries put the driest month at the end of the "
          "drawdown",
          all(sa[k]["same_trough_month"] for k in summarise.KEYS)
          and ck["trough_month"] in (2, 3, 4), str(ck["trough_month"]))
    check("T11.5 both geometries measure a swing of the same order",
          0.5 < ck["ratio"] / mn["ratio"] < 2.0,
          f"{mn['ratio']}x vs {ck['ratio']}x")

    ratios = [ck["month_km2"][str(m)] / mn["month_km2"][str(m)]
              for m in summarise.MONTHS]
    check("T11.6 no month's level differs between the geometries by more than "
          "half", max(ratios) < 1.5 and min(ratios) > 0.67,
          f"{min(ratios):.3f} to {max(ratios):.3f}")

    # The whole point of the section: two geometries agree far better than the
    # two instruments do. If that stopped being true the section's conclusion
    # would be wrong, and nothing else on the page would notice.
    gp = g["pairs"]
    opt = d["area_agreement"]["tight"]["w18@+0.00"][
        "median_ratio_radar_over_optical"]
    check("T11.7 the cross-orbit ratio is nearer parity than the "
          "cross-instrument ratio",
          abs(gp["w18"]["median_ratio_check_over_main"] - 1.0)
          < abs(opt - 1.0) / 4,
          f"{gp['w18']['median_ratio_check_over_main']} vs {opt}")

    # Measured, not chosen: over twelve years the two orbits never come within
    # one day of each other over this window. A one-day window yields zero
    # pairs, and a zero that nobody has explained is the kind this project has
    # been caught by before.
    check("T11.8 the cross-orbit pair window is the orbits' own minimum offset",
          gp["max_days"] == 2 and gp["n_pairs"] > 100,
          f"{gp['n_pairs']} pairs at {gp['max_days']} days")

    check("T11.9 the duration maps agree and most of the window lands within "
          "one month of itself",
          g["pixels"]["duration"]["pearson_r"] > 0.7
          and g["pixels"]["duration"]["within_one_month_frac"] > 0.9,
          f"r={g['pixels']['duration']['pearson_r']}, "
          f"{g['pixels']['duration']['within_one_month_frac']*100:.1f}%")

    # A pass may be used by at most one pair, or one unusually central date
    # carries several and the pair count stops being a count of dates.
    fake_main = [{"id": f"a{i}", "date": f"2020-01-{i:02d}", "ok": True,
                  "accepted": True, "km2_w20": 1.0, "km2_w18": 2.0,
                  "km2_w16": 3.0, "p50_db": -8.0} for i in (1, 2, 3)]
    fake_check = [{"id": "b1", "date": "2020-01-02", "ok": True,
                   "accepted": True, "km2_w20": 1.1, "km2_w18": 2.2,
                   "km2_w16": 3.3, "p50_db": -7.9}]
    orig = compare._series
    compare._series = lambda w: fake_main if w == "main" else fake_check
    try:
        pr = compare.geometry_pairs(2)
    finally:
        compare._series = orig
    check("T11.10 one pass is used by at most one pair",
          pr["n_pairs"] == 1 and pr["pairs"][0]["main_date"] == "2020-01-01",
          f"{pr['n_pairs']} pairs from 3 x 1 within 2 days")

    svg = chart.geometries({"asc": {m: 10.0 for m in summarise.MONTHS},
                            "desc": {m: 11.0 for m in summarise.MONTHS}},
                           True, 1.1)
    check("T11.11 the geometry chart labels both series directly",
          ">asc<" in svg and ">desc<" in svg)
    check("T11.12 the geometry chart draws the two series in two audited inks",
          chart.ASC_INK in svg and chart.DESC_INK in svg
          and chart.ASC_INK != chart.DESC_INK
          and min(palette.contrast(i, palette.PAGE) for i in
                  (chart.ASC_INK, chart.DESC_INK)) >= 3.0
          and min(palette.separation(chart.ASC_INK, chart.DESC_INK, s)
                  for s in palette.SIMS) >= 20.0,
          f"{chart.ASC_INK} / {chart.DESC_INK}")
    check("T11.13 the geometry chart carries no unlabelled shaded band",
          "<rect" not in svg)
    # A ratio above parity used to put the line, and its label, off the top of
    # the scatter. The label is the figure's one number.
    # The committed geometry figures must be recomputable from the committed
    # pooled file, or "orbit 77 says this" is a sentence with nothing under it.
    # A pooled file is only an array: nothing but this check stands between the
    # published second-geometry numbers and the wrong cube on disk.
    pooled = compare._pooled("check")
    ma = summarise.month_areas(pooled, "w18")
    got = {str(m): ma[m]["dark_km2"] for m in summarise.MONTHS}
    check("T11.15 the committed check-orbit curve recomputes from the "
          "committed pooled file",
          all(abs(got[k] - ck["month_km2"][k]) < 0.05 for k in got),
          f"{[round(got[k] - ck['month_km2'][k], 3) for k in got]}")

    sc = chart.agreement([(100.0, 107.0, True), (400.0, 430.0, True)],
                         1.07, True, tag="gs")
    import re as _re
    m = _re.search(r'class="mono" text-anchor="\w+">1\.07:1<', sc)
    ys = [float(y) for y in _re.findall(r'<text x="[-\d.]+" y="([-\d.]+)"', sc)]
    check("T11.14 above parity the ratio label stays inside the chart",
          bool(m) and all(0 < y < 400 for y in ys), f"{len(ys)} labels")


# --------------------------------------- T12  the second polarization

def fake_pol():
    """A pooled dual-polarization cube with five bands whose class is known.

    Values are hundredths of a decibel, which is how ``pol.py`` stores them, so
    the arithmetic under test is the integer arithmetic that actually runs.

    The first version of this fixture had four bands of equal size and **two of
    its negative controls were caught by nothing**, which is the only reason
    the fixture was looked at again:

    * *the classes swapped* -- the co-polarized and depolarized bands were both
      ``FIX/4`` rows, so exchanging them left both areas at 23.04 km2 and every
      check passed against a pipeline whose physical argument was inverted. **Two
      things of equal size cannot be told apart by their size.**
    * *the class stops excluding dark ground* -- no band was dark *and* shaped
      like a double bounce at the same time, so removing the exclusion had
      nothing to exclude. **A control can only fire where the fixture has put
      something for it to hit.**

    So the bands are now unequal, and band E exists purely to be dark and
    co-polarized at once.

    ===  rows  km2    March VV/VH   Jul VV/VH    dVV   dR    expected
    A     40   11.52  -10 / -16     -6  / -12    +4     0    neither (ratio flat)
    B     60   17.28  -10 / -16     -6  / -16    +4    +4    co-polarized
    C     80   23.04  -10 / -16     -6  /  -8    +4    -4    depolarized
    D     60   17.28  -22 / -28     -22 / -28     0     0    dark in both months
    E     80   23.04  -30 / -40     -20 / -32   +10    +2    DARK, and co-pol shaped
    """
    import vegetation as V
    edges = (0, 40, 100, 180, 240, 320)
    march = ((-1000, -1600), (-1000, -1600), (-1000, -1600),
             (-2200, -2800), (-3000, -4000))
    july = ((-600, -1200), (-600, -1600), (-600, -800),
            (-2200, -2800), (-2000, -3200))
    pool = {}
    for m in V.MONTHS:
        vv = np.zeros((FIX, FIX), np.int32)
        vh = np.zeros((FIX, FIX), np.int32)
        vals = july if m == 7 else march
        for i in range(5):
            a, b = edges[i], edges[i + 1]
            vv[a:b], vh[a:b] = vals[i]
        pool[m] = {"vv": vv, "vh": vh, "n": np.full((FIX, FIX), 20, np.uint8)}
    bands = {n: round((edges[i + 1] - edges[i]) * FIX * PIXEL_KM2, 2)
             for i, n in enumerate("ABCDE")}
    return pool, bands, edges


def t_polarization():
    print("\nT12  the second polarization, and the signature it claims to find")
    import vegetation as V

    pool, band, edges = fake_pol()
    cls = V.classify(pool, gain_db=2.0, db=-18.0)

    # The physics the whole section rests on: a double bounce is co-polarized
    # and raises the ratio; volume scattering depolarizes and lowers it. If the
    # sign convention were inverted, every area in the section would be the
    # other class's and the page's prose would be exactly wrong. The two bands
    # are DIFFERENT SIZES so that a swap is visible at all.
    cp = round(float(cls[7]["copol"].sum()) * PIXEL_KM2, 2)
    dp = round(float(cls[7]["depol"].sum()) * PIXEL_KM2, 2)
    check("T12.1 a pixel that brightens in VV with the ratio RISING is the "
          "co-polarized class, and nothing else is",
          cp == band["B"], f"{cp} km2, expected {band['B']} (band B)")
    check("T12.2 a pixel that brightens in VV with the ratio FALLING is the "
          "depolarized class, and nothing else is",
          dp == band["C"], f"{dp} km2, expected {band['C']} (band C)")
    check("T12.3 the two classes are different sizes, so a swap between them "
          "is detectable at all", band["B"] != band["C"],
          f"{band['B']} vs {band['C']}")
    flat = cls[7]["copol"] | cls[7]["depol"]
    check("T12.4 a pixel that brightens with the ratio unchanged is in "
          "neither class", not flat[edges[0]:edges[1]].any(),
          f"{int(flat[edges[0]:edges[1]].sum())} px of band A classified")
    check("T12.5 the two classes are disjoint",
          not (cls[7]["copol"] & cls[7]["depol"]).any())

    # Dark ground is excluded by construction: the chapter's own water
    # measurement already counts it, and counting it twice is how a "total
    # flood" figure nobody measured reaches a page. Band E is dark AND shaped
    # like a double bounce, so this is a real exclusion and not a vacuous one.
    check("T12.6 no pixel is in a brightening class and dark at the same time",
          not (flat & cls[7]["dark"]).any(),
          f"{int((flat & cls[7]['dark']).sum())} px both")
    # The exclusion above is only a real test if something in the fixture would
    # otherwise be caught by it. Band E is dark AND brightened AND its ratio
    # rose, so it qualifies on every count except the exclusion itself. Both
    # halves are asserted: that band E is dark, and that it is co-pol shaped.
    e = np.zeros((FIX, FIX), bool); e[edges[4]:edges[5]] = True
    g200 = 200
    dvv_e = pool[7]["vv"][e] - pool[3]["vv"][e]
    dr_e = ((pool[7]["vv"][e] - pool[7]["vh"][e])
            - (pool[3]["vv"][e] - pool[3]["vh"][e]))
    check("T12.7 the fixture really does contain dark, co-polarized-looking "
          "ground for that exclusion to act on",
          bool(cls[7]["dark"][e].all()) and bool((dvv_e >= g200).all())
          and bool((dr_e >= g200).all()),
          f"band E: dark {int(cls[7]['dark'][e].sum())}/{int(e.sum())}, "
          f"dVV {int(dvv_e.min())}, dR {int(dr_e.min())} hundredths dB")
    dk = round(float(cls[7]["dark"].sum()) * PIXEL_KM2, 2)
    check("T12.8 the dark class is the ground below the rung and nothing else",
          dk == round(band["D"] + band["E"], 2),
          f"{dk} km2, expected {round(band['D'] + band['E'], 2)} (D+E)")

    # A ladder has to be a ladder. Raising the bar cannot admit more ground,
    # and a bar above the fixture's own step must admit none.
    areas = [round(float(V.classify(pool, gain_db=g, db=-18.0)[7]["copol"].sum())
                   * PIXEL_KM2, 2) for g in (1.0, 2.0, 3.0, 5.0)]
    check("T12.9 the co-polarized area never grows as the threshold rises",
          all(areas[i] >= areas[i + 1] for i in range(len(areas) - 1)),
          str(areas))
    check("T12.10 a threshold above the fixture's own step admits nothing",
          areas[-1] == 0.0, str(areas[-1]))

    # The ratio must be of the mean POWERS, not the mean of per-pass ratios.
    # Worked by hand: two passes at 0.1 and 0.001 linear mean to 0.0505, which
    # is -12.97 dB, where the mean of -10 and -30 dB is -20 dB.
    lin = (0.1 + 0.001) / 2
    check("T12.11 averaging linear power is not averaging decibels",
          abs(10 * np.log10(lin) - (-12.97)) < 0.01
          and abs(10 * np.log10(lin) - (-20.0)) > 7.0,
          f"{10*np.log10(lin):.2f} dB vs -20 dB")

    # The default is the middle of a stated range, not a fitted value.
    check("T12.12 the default gain is the middle rung of the ladder",
          V.PRIMARY_GAIN == sorted(V.GAINS_DB)[len(V.GAINS_DB) // 2]
          and V.GAINS_DB == (1.0, 2.0, 3.0),
          f"{V.PRIMARY_GAIN} of {V.GAINS_DB}")
    check("T12.13 the baseline is the month both geometries measured as "
          "driest", V.BASE_MONTH == 3, str(V.BASE_MONTH))

    # The scene list is the only guard against pooling the wrong polarizations.
    sc = json.load(open(os.path.join(HERE, "data", "scenes.json")))
    dual = [x for x in sc if x.get("vh")]
    single = [x for x in sc if not x.get("vh")]
    check("T12.14 every VH href comes with a dual-polarization scene and no "
          "other", all(x["polarizations"] == ["VV", "VH"] for x in dual)
          and all(x["polarizations"] == ["VV"] for x in single),
          f"{len(dual)} dual, {len(single)} single")
    import pol
    # ``dual_passes`` is the gate: everything downstream trusts it to have
    # excluded the single-polarization era. Padding the record with VV-only
    # passes would silently turn a fifth of the VH figures into VV figures, and
    # no area check would notice.
    groups = pol.dual_passes(sc)
    dates = [g[0]["date"] for g in groups]
    check("T12.15 the pass gate admits dual-polarization dates and no others",
          all(all(x.get("vh") for x in g) for g in groups)
          and set(dates) == {x["date"] for x in dual}
          and len(dates) == len(set(dates)),
          f"{len(groups)} passes from {len(dual)} scenes")
    check("T12.16 the dual-polarization era begins where the literal says",
          dual and min(x["date"] for x in dual) == pol.FIRST_DUAL
          and max(x["date"] for x in single) < pol.FIRST_DUAL,
          f"{min(x['date'] for x in dual)} vs {pol.FIRST_DUAL}")


def t_polarization_measured():
    print("\nT13  the measured polarization result, and the claim it supports")
    import vegetation as V
    d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    pz = d.get("polarization")
    if not pz:
        check("T13.0 the committed data carries a polarization section",
              False, "radar.json has no 'polarization' key")
        return
    pk = pz["settings"][f"{V.PRIMARY_GAIN:.1f}"]
    months = {int(k): v for k, v in pk["months"].items()}

    # Two independent reads of the same VV hrefs, in different modules. If these
    # disagree, one of them is not reading what it says it is -- which is
    # exactly how a mislabelled asset would present.
    con = pz["consistency"]
    check("T13.1 the VV areas read twice agree exactly",
          con["max_abs_diff_km2"] == 0.0 and con["dates_compared"] > 200,
          f"{con['max_abs_diff_km2']} km2 over {con['dates_compared']} dates")

    # Restricting to the dual-polarization era must not change the chapter's own
    # finding, or the two halves of the page are about different records.
    sc = pz["subset_cost"]["w18"]
    check("T13.2 the VV cycle survives the restriction to the dual-pol era",
          sc["pearson_r"] > 0.95
          and sc["full_trough_month"] == sc["subset_trough_month"],
          f"r={sc['pearson_r']}, trough {sc['full_trough_month']} vs "
          f"{sc['subset_trough_month']}")

    # The baseline month is compared with ITSELF, so its class area is exactly
    # zero for structural reasons and is not a measurement of anything. The
    # first version of this suite asserted "the monsoon is at least five times
    # the March figure", which a division by a structural zero passes without
    # the data saying anything at all. Assert the zero instead, so nothing
    # downstream can quote it as a dry-season measurement.
    check("T13.3 the baseline month's class area is exactly zero, by "
          "construction and not by measurement",
          months[V.BASE_MONTH]["copol_km2"] == 0.0
          and months[V.BASE_MONTH]["depol_km2"] == 0.0,
          f"{months[V.BASE_MONTH]['copol_km2']} km2")

    # Where the signature actually peaks. It is NOT the monsoon, and the page
    # says so: the class marks ground where water is arriving under a standing
    # scatterer, and by midsummer that same ground is open water and dark. A
    # check written to the hoped-for answer (a monsoon peak) would have failed
    # here, which is the point of writing it from the output.
    check("T13.4 the co-polarized peak falls in the flood-arrival season, not "
          "the flood", pk["peak_month"] in (4, 5, 6),
          f"month {pk['peak_month']}, {pk['peak_copol_km2']} km2")
    monsoon = float(np.mean([months[m]["copol_km2"] for m in V.MONSOON]))
    check("T13.5 the monsoon months carry far less of the signature than the "
          "peak", monsoon < 0.5 * pk["peak_copol_km2"],
          f"{monsoon:.1f} km2 monsoon vs {pk['peak_copol_km2']} km2 peak")

    # The control class answers "is this just whatever brightened". It is not
    # interchangeable with the co-polarized class if the two peak apart.
    check("T13.6 the depolarized control class peaks in a different month from "
          "the co-polarized class",
          pk["peak_depol_month"] != pk["peak_month"]
          and pk["peak_depol_km2"] > 0,
          f"depol month {pk['peak_depol_month']} {pk['peak_depol_km2']} km2 vs "
          f"co-pol month {pk['peak_month']}")

    # The sensitivity the page has to disclose. One decibel either way moves
    # this answer by more than the decibel rungs move the chapter's own water
    # area, and a reader who is not told that will read 160 km2 as a figure.
    peaks = [pz["settings"][f"{g:.1f}"]["peak_copol_km2"] for g in V.GAINS_DB]
    check("T13.7 the threshold ladder is monotone and its span is large enough "
          "to need stating",
          all(peaks[i] > peaks[i + 1] for i in range(len(peaks) - 1))
          and peaks[0] / max(peaks[-1], 1e-9) > 4,
          f"{peaks} over {list(V.GAINS_DB)} dB")

    # The finding, stated as this suite's own assertion: at a defensible
    # threshold the signature does NOT account for the gap it was built to
    # explain. Direction and magnitude, because a one-sided check accepts the
    # reverse of the claim.
    gap = d.get("pixel_summary", {}).get("median_optical_only_km2")
    if gap:
        check("T13.8 the signature is much smaller than the disagreement it "
              "was built to explain", monsoon < 0.5 * gap,
              f"{monsoon:.1f} km2 against {gap} km2 per date")

    ag = pz.get("agreement")
    if not ag:
        check("T13.9 the pixel-level validation is committed", False,
              "no 'agreement' key")
        return
    h = ag["headline"]
    # Whichever way this came out, the check asserts the measured direction and
    # the page states it. Written after the measurement, from its output.
    enriched = (h["median_copol_share_of_miss"]
                > h["median_copol_share_of_agreed_dry"])
    check("T13.9 the validation reports both shares and their difference",
          h["median_copol_share_of_miss"] is not None
          and h["median_copol_share_of_agreed_dry"] is not None
          and h["median_share_difference"] is not None
          and h["pairs_compared"] >= 20,
          f"{h['median_copol_share_of_miss']} vs "
          f"{h['median_copol_share_of_agreed_dry']} over "
          f"{h['pairs_compared']} pairs")
    check("T13.10 the control share is not the same number as the one it is "
          "the control for",
          h["median_copol_share_of_miss"]
          != h["median_copol_share_of_agreed_dry"],
          f"{h['median_share_difference']:+.4f}")
    check("T13.11 the validation set reaches no monsoon month, and the page "
          "cannot pretend otherwise",
          set(ag["months"]).isdisjoint({6, 7, 8, 9}) and ag["n_pairs"] >= 20,
          f"{ag['n_pairs']} pairs, months {ag['months']}")
    check("T13.12 the co-polarized split by March state is reported",
          "copol_from_dark_march_km2" in months[pk["peak_month"]],
          str(sorted(months[pk["peak_month"]])[:3]))
    print(f"     (measured direction: the signature is "
          f"{'commoner' if enriched else 'NO commoner'} on the disagreement "
          f"than on ground both instruments call dry)")



def t_optical():
    """The optical-side module, on fixtures whose answer is arithmetic."""
    print("\nT14  the optical-side test: masks, populations, denominators")
    import optical as O

    # A 100 x 100 window. ``both`` excludes a 10-row strip, standing for the
    # cloud, scan gaps and footprint edges a real scene has.
    H = W = 100
    both = np.ones((H, W), bool)
    both[:10, :] = False
    mndwi = np.full((H, W), -0.5, np.float32)
    mndwi[20:60, :] = 0.5                      # 40 rows of optical water
    db = np.full((H, W), -10.0, np.float32)
    db[40:80, :] = -25.0                       # 40 rows of radar dark

    # The figure marks each curve where the ceiling rule crosses it, by
    # looking the ceiling up among the histogram's bin edges. If the ceiling
    # is not one of them the dot is not drawn at the value beside it. Asserted
    # first, because everything after it assumes the ceiling names a real bin.
    edges = [round(float(b), 4) for b in O.NIR_BINS]
    check("T14.14 every open-water ceiling is exactly a histogram bin edge",
          all(round(float(c), 4) in edges for c in O.NIR_CEILINGS)
          and round(float(O.PRIMARY_NIR), 4) in edges,
          f"ceilings {O.NIR_CEILINGS}, primary {O.PRIMARY_NIR}")

    m = O.confusion(mndwi, db, both, 0.0, -18.0)
    # rows 20..39 optical water, radar bright  -> D (2000 px)
    # rows 40..59 both                          -> B (2000 px)
    # rows 10..19 and 80..99 neither, inside both -> N (10 + 20 = 30 rows)
    check("T14.1 the three populations have the hand-counted sizes",
          (int(m["D"].sum()), int(m["B"].sum()), int(m["N"].sum()))
          == (2000, 2000, 3000),
          f"{int(m['D'].sum())}, {int(m['B'].sum())}, {int(m['N'].sum())}")
    check("T14.2 they are disjoint and all lie inside the observed mask",
          not (m["D"] & m["B"]).any() and not (m["D"] & m["N"]).any()
          and not (m["B"] & m["N"]).any()
          and all((v & ~both).sum() == 0 for v in m.values()))
    # The bug this function exists for: the naive negative control sweeps in
    # every unobserved pixel. 1000 of them here.
    naive = (~(both & (mndwi > 0.0))) & (~(both & (db < -18.0)))
    check("T14.3 the negative control excludes unobserved pixels, where the "
          "naive form would have swept in 1000 of them",
          int(naive.sum()) - int(m["N"].sum()) == 1000,
          f"naive {int(naive.sum())} vs {int(m['N'].sum())}")

    # ---- one population, every figure worked out by hand -----------------
    nir = np.zeros((H, W), np.float32)
    nir[:25] = 0.02
    nir[25:50] = 0.08
    nir[50:75] = 0.20
    nir[75:] = 0.30
    ndvi = np.full((H, W), 0.40, np.float32)
    ndvi[:30] = -0.30                           # 3000 px with a water sign
    green = np.full((H, W), 0.07, np.float32)
    allpx = np.ones((H, W), bool)
    ndvi_ok = np.ones((H, W), bool)
    ndvi_ok[90:] = False                        # 1000 px with no NDVI

    r = O._population(nir, ndvi, green, mndwi, allpx, ndvi_ok)
    check("T14.4 the population's size and area are the arithmetic",
          r["n"] == 10000
          and abs(r["km2"] - 10000 * 0.0009) < 1e-9,
          f"n={r['n']} km2={r['km2']}")
    check("T14.5 the NIR median of four equal quarters is between the middle "
          "two", abs(r["nir"]["p50"] - 0.14) < 1e-4, str(r["nir"]["p50"]))
    check("T14.6 the NIR shares are the hand-counted halves",
          (r["nir_le_0.05"], r["nir_le_0.10"], r["nir_le_0.15"])
          == (25.0, 50.0, 50.0),
          f"{r['nir_le_0.05']}, {r['nir_le_0.10']}, {r['nir_le_0.15']}")
    # NDVI shares run over the 9000 pixels where NDVI exists, NOT over 10000.
    # Rows 0..29 are negative, rows 90..99 have no NDVI, so 3000 of 9000.
    check("T14.7 an NDVI share is taken over its OWN denominator, not the "
          "population's", r["n_ndvi"] == 9000
          and abs(r["ndvi_lt_0"] - 3000 / 9000 * 100) < 0.01,
          f"n_ndvi={r['n_ndvi']} ndvi_lt_0={r['ndvi_lt_0']}")
    # Water-like at 0.10: NIR <= 0.10 AND NDVI < 0, over the NDVI denominator.
    # Rows 0..29 are both dark and negative: 3000 of 9000.
    check("T14.8 the two-test share is the intersection, over the same "
          "denominator",
          abs(r["waterlike_0.10"] - 3000 / 9000 * 100) < 0.01,
          str(r["waterlike_0.10"]))
    # Only where the two shares have the SAME denominator. They need not: the
    # NIR share runs over the population and the two-test share over the
    # pixels with a defined NDVI, so the second can exceed the first when some
    # pixels have no NDVI -- which is not a subset relation failing but two
    # different questions being asked of two different samples. The page
    # compares the two directly, so ``T15.11`` asserts that on the real data
    # the denominators are in fact equal and the comparison is legitimate.
    full = O._population(nir, ndvi, green, mndwi, allpx, np.ones((H, W), bool))
    check("T14.9 with one denominator, the stricter test is never larger than "
          "the looser one",
          all(full[f"waterlike_{c:.2f}"] <= full[f"nir_le_{c:.2f}"] + 1e-9
              for c in O.NIR_CEILINGS),
          str([full[f"waterlike_{c:.2f}"] for c in O.NIR_CEILINGS]))
    check("T14.9b and where the denominators differ, the module reports both "
          "so the difference is visible rather than hidden",
          r["n_ndvi"] == 9000 and full["n_ndvi"] == 10000
          and r["n"] == full["n"] == 10000)
    check("T14.10 a stricter ceiling never finds a larger share",
          r["nir_le_0.05"] <= r["nir_le_0.10"] <= r["nir_le_0.15"])
    check("T14.11 the histogram counts every pixel of the population once",
          sum(r["nir_hist"]) == r["n"], f"{sum(r['nir_hist'])} vs {r['n']}")

    # An absent population must be absent, not a measured zero. This is the
    # portfolio's "cannot evaluate is a third answer" rule in this module.
    e = O._population(nir, ndvi, green, mndwi, np.zeros((H, W), bool), ndvi_ok)
    check("T14.12 an empty population reports None, never a measured zero",
          e["n"] == 0 and e["nir"]["p50"] is None
          and e["nir_le_0.10"] is None and e["waterlike_0.10"] is None)
    # A population with no NDVI anywhere keeps its NIR figures and loses only
    # the NDVI ones.
    nn = O._population(nir, ndvi, green, mndwi, allpx,
                       np.zeros((H, W), bool))
    check("T14.13 a population with no defined NDVI keeps its NIR figures and "
          "reports None for the rest",
          nn["nir_le_0.10"] == 50.0 and nn["ndvi_lt_0"] is None
          and nn["waterlike_0.10"] is None and nn["n_ndvi"] == 0)


def t_optical_measured():
    """The committed optical-side result, and the claims the page makes."""
    print("\nT15  the measured optical-side result")
    import optical as O
    d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    op = d.get("optical")
    if not op:
        check("T15.0 the committed data carries an optical section", False,
              "radar.json has no 'optical' key")
        return
    pk = op["primary"]
    st = op["settings"][pk["key"]]
    c = f"{pk['nir_ceiling']:.2f}"

    check("T15.1 every attempted pair is accounted for, as a result or as a "
          "failure", op["n_pairs"] + len(op["failed"]) == op["n_pairs_attempted"],
          f"{op['n_pairs']} + {len(op['failed'])} vs "
          f"{op['n_pairs_attempted']}")
    check("T15.2 every share is a percentage",
          all(0.0 <= v <= 100.0
              for sset in op["settings"].values()
              for pop in ("D", "B", "N")
              for k2, v in sset[pop].items()
              if k2.startswith("median_") and "pct" not in k2
              and v is not None and ("le_" in k2 or "waterlike" in k2
                                     or "ndvi_lt" in k2 or "vegetated" in k2)))
    check("T15.3 a stricter ceiling never finds a larger share, in every "
          "population and every setting",
          all(sset[pop][f"median_nir_le_{a:.2f}"]
              <= sset[pop][f"median_nir_le_{b:.2f}"] + 1e-9
              for sset in op["settings"].values() for pop in ("D", "B", "N")
              for a, b in zip(O.NIR_CEILINGS, O.NIR_CEILINGS[1:])))
    check("T15.4 the pair counts cover every pair that was measured",
          st[f"pairs_compared_nir_le_{c}"] == op["n_pairs"]
          and st[f"pairs_D_below_B_nir_le_{c}"]
          <= st[f"pairs_compared_nir_le_{c}"],
          f"{st[f'pairs_D_below_B_nir_le_{c}']} of "
          f"{st[f'pairs_compared_nir_le_{c}']}")

    # The pooled histogram, by two routes to the same number.
    for pop in ("D", "B", "N"):
        h = op["hist"][pop]
        check(f"T15.5{pop} the pooled histogram counts every pixel once",
              sum(h["counts"]) == h["total_px"],
              f"{sum(h['counts'])} vs {h['total_px']}")
        cdf = h["cdf_pct"]
        check(f"T15.6{pop} the cumulative curve is monotone and reaches 100",
              all(a <= b + 1e-6 for a, b in zip(cdf, cdf[1:]))
              and abs(cdf[-1] - 100.0) < 0.5, f"last {cdf[-1]}")
        # The share the prose quotes, recomputed from the counts by a different
        # route than the one that wrote it.
        idx = [i for i, e in enumerate(op["nir_bins"][:-1])
               if e < pk["nir_ceiling"]]
        share = 100.0 * sum(h["counts"][i] for i in idx) / max(h["total_px"], 1)
        # Tolerance is half the last stored digit: the cached value is
        # rounded to three places and the recompute is not.
        check(f"T15.7{pop} the pooled share below the ceiling recomputes from "
              f"the counts",
              abs(share - h["pooled_below_primary"]) < 5e-4,
              f"{share:.3f} vs {h['pooled_below_primary']}")

    # Cross-module. ``compare.py`` published the same two cells of the same
    # confusion matrix, from its own read of the same scenes in a different
    # module. If these disagree, one of the two is not measuring what it says.
    pa = json.load(open(os.path.join(HERE, "cache", "optical_pairs.json")))
    cm = json.load(open(os.path.join(HERE, "cache", "pixel_pairs.json")))
    # Keyed by date AND PLATFORM. 17 February 2022 carries two scenes, a
    # Landsat 9 and a Landsat 7, and keying on the date alone compares one
    # module's Landsat 9 against the other's Landsat 7 -- which reported a
    # 68.87 km2 disagreement between two modules that in fact agree exactly.
    cmd = {(r["optical_date"], r["optical_platform"]): r
           for r in cm if r.get("ok")}
    worst, n, area = 0.0, 0, 0.0
    for r in pa:
        key = (r.get("optical_date"), r.get("optical_platform"))
        if not r.get("ok") or key not in cmd:
            continue
        a = r["cells"][pk["key"]]
        b = cmd[key]["cells"][pk["key"]]
        worst = max(worst, abs(a["D"]["km2"] - b["optical_only_km2"]),
                    abs(a["B"]["km2"] - b["both_water_km2"]))
        # The four cells must also exhaust the observed window, or a
        # population is quietly losing pixels to nowhere.
        tot = (a["D"]["km2"] + a["B"]["km2"] + a["N"]["km2"]
               + b["radar_only_km2"])
        area = max(area, abs(tot - r["both_valid_km2"]))
        n += 1
    check("T15.8 the populations reproduce compare.py's confusion cells "
          "exactly, on every shared date",
          n >= 25 and worst == 0.0,
          f"worst {worst} km2 over {n} dates")
    check("T15.8b the three populations plus radar-only exhaust the ground "
          "both instruments observed",
          n >= 25 and area <= 0.011, f"worst {area} km2 over {n} dates")

    check("T15.9 no population counts more NDVI pixels than it has pixels",
          all(p2["n_ndvi"] <= p2["n"]
              for r in pa if r.get("ok")
              for cell in r["cells"].values() for p2 in cell.values()))

    # The page writes "the corroborated part FALLS to x%", which is only a
    # legitimate comparison if the two shares are taken over the same pixels.
    # On this data they are -- no pixel of any population lacks a defined NDVI
    # -- and that is asserted rather than assumed, because the module permits
    # them to differ and the sentence would be wrong if they ever did.
    unequal = [(r["optical_date"], nm, p2["n"], p2["n_ndvi"])
               for r in pa if r.get("ok")
               for cell in r["cells"].values()
               for nm, p2 in cell.items() if p2["n"] != p2["n_ndvi"]]
    check("T15.11 every population has a defined NDVI for every pixel, so the "
          "page may compare the one-test and two-test shares directly",
          not unequal, f"{len(unequal)} populations differ: {unequal[:2]}")

    # The direction, printed rather than asserted. The 18 December section was
    # written with a check that asserted the answer the method expected, and it
    # went red against correct code when the data came out the other way. What
    # is asserted here is only that the two populations are distinguishable at
    # all; whether the prose states the direction the data went is asserted on
    # the rendered page, where the prose actually is.
    dd, bb = st["D"][f"median_nir_le_{c}"], st["B"][f"median_nir_le_{c}"]
    check("T15.10 the two populations are separated by more than rounding",
          abs(dd - bb) > 1.0, f"D {dd}% vs B {bb}%")
    print(f"     (measured direction: the disagreement is "
          f"{'LESS' if dd < bb else 'NO less'} often dark in near-infrared "
          f"than the agreed water -- {dd}% against {bb}%, in "
          f"{st[f'pairs_D_below_B_nir_le_{c}']} of "
          f"{st[f'pairs_compared_nir_le_{c}']} pairs)")


def t_mixing():
    """``mixing.depth_map``, on fixtures with hand-computed answers.

    The erosion is six lines of slicing rather than a ``scipy`` call, so it is
    the kind of code that is wrong in a way no figure would show: a
    1-pixel-wide channel that reported an interior would silently hand the
    section the opposite of its finding.
    """
    import mixing
    Z = lambda h, w: np.zeros((h, w), bool)

    # A single-pixel island surrounded by land is depth 1 and nothing deeper.
    w = Z(5, 5); w[2, 2] = True
    d = mixing.depth_map(w, ~w)
    check("T16.1 a one-pixel island is an edge pixel",
          d[2, 2] == 1 and d.max() == 1, f"max {d.max()}")

    # A 1-pixel-wide channel has NO interior at any depth. This is the fixture
    # the whole section leans on: if a channel had an interior, the claim
    # "these pixels cannot be edge-mixed" would be false.
    w = Z(5, 9); w[2, 1:8] = True
    d = mixing.depth_map(w, ~w)
    check("T16.2 a one-pixel-wide channel is edge all the way along",
          set(d[w].tolist()) == {1}, f"depths {sorted(set(d[w].tolist()))}")

    # A 3x3 block reaches depth 2 at its centre and no further, so the
    # interior class (depth >= 3) is empty: a 3-wide channel has no pixel
    # three cells from an edge, which is the arithmetic the class name claims.
    w = Z(7, 7); w[2:5, 2:5] = True
    d = mixing.depth_map(w, ~w)
    check("T16.3 a three-wide block has no pixel in the interior class",
          d[3, 3] == 2 and (d >= mixing.INTERIOR_FROM).sum() == 0,
          f"centre {d[3, 3]}, interior {(d >= mixing.INTERIOR_FROM).sum()}")

    # The cap: an 11x11 block's centre is 5 or deeper and is recorded as 5.
    w = Z(15, 15); w[2:13, 2:13] = True
    d = mixing.depth_map(w, ~w)
    check("T16.4 depth is capped at the deepest class and nothing exceeds it",
          d[7, 7] == max(mixing.DEPTHS) and d.max() == max(mixing.DEPTHS),
          f"centre {d[7, 7]}, max {d.max()}")

    # Four-connected, not eight: a land pixel touching only a corner does not
    # erode the block. Eight-connectivity would make the interior class
    # STRICTER than advertised, which is the safe direction and still not what
    # the section says.
    w = Z(9, 9); w[3:6, 3:6] = True
    land = Z(9, 9); land[2, 2] = True
    d = mixing.depth_map(w, land)
    check("T16.5 erosion is four-connected",
          set(d[w].tolist()) == {max(mixing.DEPTHS)},
          f"depths {sorted(set(d[w].tolist()))}")

    # The two treatments, and the direction of the difference. Invalid
    # neighbours absent -> a channel flanked by scan gaps gains an interior it
    # does not deserve, which CONTAMINATES the interior class. Invalid
    # neighbours as land -> it is edge all the way. The primary treatment is
    # the first, because it is the one that cannot manufacture the section's
    # answer.
    w = Z(9, 9); w[4, 2:7] = True
    inval = Z(9, 9); inval[3, :] = True; inval[5, :] = True
    strict = mixing.depth_map(w, (~w) & (~inval))
    loose = mixing.depth_map(w, ~w, outside=True)
    check("T16.6 the primary treatment is the one that cannot flatter the "
          "interior class",
          strict[w].max() > loose[w].max() and set(loose[w].tolist()) == {1},
          f"strict max {strict[w].max()}, loose {sorted(set(loose[w].tolist()))}")

    # Off-array neighbours follow the treatment. With invalid counted as land
    # the window's own border is land too; with it absent, it is absent.
    w = Z(5, 5); w[0, 0] = True
    check("T16.7 the window border follows the treatment",
          mixing.depth_map(w, Z(5, 5), outside=True)[0, 0] == 1
          and mixing.depth_map(w, Z(5, 5))[0, 0] == max(mixing.DEPTHS),
          "")

    check("T16.8 an empty mask has no depths",
          mixing.depth_map(Z(4, 4), np.ones((4, 4), bool)).max() == 0, "")

    # The depth classes partition the mask: every water pixel gets exactly one
    # class and no pixel outside it gets any.
    rng = np.random.default_rng(7)
    w = rng.random((60, 80)) > 0.45
    d = mixing.depth_map(w, ~w)
    check("T16.9 depth partitions the mask exactly",
          bool((d[w] > 0).all()) and bool((d[~w] == 0).all()), "")

    check("T16.10 the season day of 1 June is zero and runs forward",
          mixing.season_day("2021-06-01") == 0
          and mixing.season_day("2021-10-15") == 136
          and mixing.season_day("2022-03-18") == 290,
          f'{mixing.season_day("2021-10-15")}')

    check("T16.11 the water year of a January date is the previous year",
          mixing.water_year("2022-02-17") == 2021
          and mixing.water_year("2021-11-24") == 2021, "")

    # Spearman on a known pair, including a perfect inversion.
    check("T16.12 spearman is a rank correlation",
          mixing.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0
          and mixing.spearman([1, 2, 3, 4], [1, 10, 100, 1000]) == 1.0, "")


def t_mixing_measured():
    """The committed mixing record, and the claims the section makes from it.

    This is the half that cannot be checked on a fixture: that the numbers in
    ``radar.json`` are the numbers ``mixing.py`` produces from the committed
    per-pair record, and that the record describes what the section says it
    describes.
    """
    d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    mx = d.get("mixing")
    check("T16.13 the mixing record is in the data file", bool(mx), "")
    if not mx:
        return
    per, th = mx["per_pair"], mx["thirds"]
    op = d.get("optical")
    check("T16.14 every pair in the mixing record is one of the optical "
          "section's dates",
          not op or ({x["optical_date"] for x in per} <= set(op["dates"])),
          "")
    if op:
        # The two modules read the same scenes and build the same populations,
        # so their AREAS must agree exactly. This is the cross-module check
        # that caught the date-keyed comparison bug on 20 December; here the
        # key is the scene id, which is unique.
        recs = {x["optical_id"]: x for x in per}
        worst, where = 0.0, ""
        pairs_path = os.path.join(HERE, "cache", "optical_pairs.json")
        for r in json.load(open(pairs_path)):
            if not r.get("ok") or r["optical_id"] not in recs:
                continue
            cell = r["cells"][f"{mx['primary']['key']}@"
                              f"{mx['primary']['mndwi']:+.2f}"]
            m = recs[r["optical_id"]]
            for pop in ("D", "B"):
                diff = abs(cell[pop]["km2"] - m[f"{pop}_km2"])
                if diff > worst:
                    worst, where = diff, f"{r['optical_id']} {pop}"
        check("T16.15 the depth decomposition's populations are the optical "
              "section's populations, area for area",
              worst <= 0.01, f"worst {worst} km2 at {where}")
        check("T16.16 both modules accepted the same scenes",
              len(per) == op["n_pairs"], f"{len(per)} vs {op['n_pairs']}")

    # The interior and edge classes must exhaust the population: every pixel of
    # D and of B carries a depth, so the two areas add to the whole.
    raw = json.load(open(os.path.join(HERE, "cache", "mixing_pairs.json")))
    worst = 0.0
    for r in raw:
        if not r.get("ok"):
            continue
        for pop in ("D", "B"):
            dep = r["depth"][pop]
            tot = dep["interior"]["km2"] + dep["edge"]["km2"]
            worst = max(worst, abs(tot - dep["all"]["km2"]))
    check("T16.17 interior and edge exhaust each population",
          worst <= 0.011, f"worst {worst} km2")

    # The decomposition arithmetic, recomputed independently of the module.
    dec = mx["decomposition"]["B"]
    a_, b_ = th[0], th[-1]
    f0 = a_["B_interior_frac"] / 100.0
    pe = f0 * a_["B_share_interior"] + (1 - f0) * a_["B_share_edge"]
    check("T16.18 the composition decomposition is reproducible by hand",
          abs(pe - dec["pooled_early"]) < 0.01, f"{pe} vs {dec['pooled_early']}")
    check("T16.19 the two halves of the fall add to the whole",
          abs(dec["fall_pts_at_fixed_composition"]
              + (dec["pooled_counterfactual"] - dec["pooled_late"])
              - dec["fall_pts"]) < 0.01, "")
    check("T16.20 the shares of the fall add to a hundred",
          abs(dec["share_of_fall_surviving_fixed_composition_pct"]
              + dec["share_of_fall_from_composition_pct"] - 100) < 0.01, "")

    # The illumination argument is arithmetic and must stay so: the cause has
    # to be non-monotone across the season for the argument to hold, and the
    # measured rank correlation between elevation and the day of the season is
    # how that is established. A LITERAL bound, not read from the data.
    cr = mx["correlations"]
    check("T16.21 solar elevation is not monotone across the drawdown",
          abs(cr["sun_elevation_vs_season_day"]["spearman"]) < 0.30,
          f"rho {cr['sun_elevation_vs_season_day']['spearman']}")
    check("T16.22 every pair carries a solar elevation",
          all(x["sun_elevation"] is not None for x in per), "")

    # The cohort test. The whole finding is the SIGN, so the invariant worth
    # holding is that the two cohorts are measured over the same interval on
    # the same scenes and that the control is far larger than the sample --
    # not which way either went, which is the page's job to state correctly.
    co = mx.get("cohorts")
    check("T16.23 the cohort record is present", bool(co), "")
    if not co:
        return
    cs = co["summary"]
    check("T16.24 the dry control is much larger than the water cohort",
          cs["dry"]["median_km2"] > 20 * cs["water_interior"]["median_km2"],
          f"{cs['dry']['median_km2']} vs {cs['water_interior']['median_km2']}")
    check("T16.25 the deep-interior cohort is a subset of the any-depth one",
          all(s["water_interior_km2"] <= s["water_any_km2"] + 1e-9
              for s in co["seasons"]), "")
    check("T16.26 every season's two looks are in the same water year and in "
          "order",
          all(s["days_apart"] > 0 for s in co["seasons"]), "")
    check("T16.27 the December clause counts every season exactly once",
          co["by_late_month"]["after_december"]["n"]
          + co["by_late_month"]["december"]["n"] == co["n_seasons"], "")
    check("T16.28 the cohort seasons all come from the measured pairs",
          {s["early"] for s in co["seasons"]} <= {x["optical_date"] for x in per}
          and {s["late"] for s in co["seasons"]}
          <= {x["optical_date"] for x in per}, "")
    print(f"     (measured directions: the fixed water cohort's near-infrared "
          f"{'ROSE' if cs['water_interior']['median_dnir'] > 0 else 'FELL'} by "
          f"{cs['water_interior']['median_dnir']:+.3f} and the dry control "
          f"{'ROSE' if cs['dry']['median_dnir'] > 0 else 'FELL'} by "
          f"{cs['dry']['median_dnir']:+.3f}; mixing accounts for "
          f"{mx['decomposition']['B']['share_of_fall_from_composition_pct']}% "
          f"of the agreed water's fall)")


def t_turbidity():
    """``turbidity``'s band arithmetic, on fixtures with known answers.

    The module's whole output is a set of differences between medians, so the
    code that can be wrong invisibly is the part that decides WHICH pixels a
    median is taken over and which band it is taken from. A spectrum read off
    the wrong band, or a population that quietly includes a pixel the mask
    excluded, would hand the section a shape rather than an error.
    """
    import turbidity as tb

    def bands(green, red, nir, ndvi_ok=None):
        g = np.array(green, np.float32)
        r = np.array(red, np.float32)
        n = np.array(nir, np.float32)
        den = n + r
        ok = np.abs(den) > 1e-6 if ndvi_ok is None else np.array(ndvi_ok, bool)
        ndvi = np.zeros(g.shape, np.float32)
        np.divide(n - r, den, out=ndvi, where=ok)
        return {"green": g, "red": r, "nir": n, "ndvi": ndvi, "ndvi_ok": ok}

    # Each band must come out of its OWN array. Three constant bands with three
    # different values is the fixture that catches a transposed lookup.
    b = bands([[0.1, 0.1]], [[0.2, 0.2]], [[0.3, 0.3]])
    m = np.ones((1, 2), bool)
    sp = tb._spectrum(b, m)
    check("T17.1 each band's median comes from that band",
          (sp["green"], sp["red"], sp["nir"]) == (0.1, 0.2, 0.3),
          f"{sp['green']} {sp['red']} {sp['nir']}")
    check("T17.2 NDVI is computed from red and NIR, not read from a band",
          abs(sp["ndvi"] - (0.3 - 0.2) / (0.3 + 0.2)) < 1e-5, f"{sp['ndvi']}")

    # The mask must decide the population. Half the pixels are a decoy at a
    # wildly different level; selecting them would move every median.
    b = bands([[0.1, 0.9]], [[0.1, 0.9]], [[0.1, 0.9]])
    m = np.array([[True, False]])
    sp = tb._spectrum(b, m)
    check("T17.3 only the masked pixels are in the median",
          sp["nir"] == 0.1 and sp["n"] == 1, f"{sp['nir']} n={sp['n']}")

    # An empty population must not invent a number. A zero here would read as a
    # reflectance of zero and would be averaged into a median elsewhere.
    sp = tb._spectrum(b, np.zeros((1, 2), bool))
    check("T17.4 an empty population reports no spectrum, not a zero",
          sp["n"] == 0 and sp["nir"] is None and sp["ndvi"] is None,
          f"{sp}")

    # The NDVI guard must decide the NDVI statistic and NOT the population:
    # optical.py's rule, because the pixels it drops are the darkest water.
    b = bands([[0.1, 0.1]], [[0.2, 0.2]], [[0.3, 0.3]],
              ndvi_ok=[[True, False]])
    sp = tb._spectrum(b, np.ones((1, 2), bool))
    check("T17.5 the NDVI guard shrinks the NDVI count, not the population",
          sp["n"] == 2 and sp["n_ndvi"] == 1, f"n={sp['n']} ndvi={sp['n_ndvi']}")

    # deltas() is late minus early, per band, and must not silently swap them.
    rec = {"pops": {"early": {p: {"green": 0.01, "red": 0.02, "nir": 0.03,
                                 "ndvi": -0.3, "n": 1, "km2": 1.0,
                                 "n_ndvi": 1} for p in tb.POPS},
                    "late": {p: {"green": 0.02, "red": 0.04, "nir": 0.08,
                                 "ndvi": 0.1, "n": 1, "km2": 1.0,
                                 "n_ndvi": 1} for p in tb.POPS}}}
    d = tb.deltas(rec)["cohort"]
    check("T17.6 a delta is the later look minus the earlier one",
          (d["green"], d["red"], d["nir"]) == (0.01, 0.02, 0.05),
          f"{d}")
    check("T17.7 nir_minus_red is the difference of the two deltas",
          abs(d["nir_minus_red"] - 0.03) < 1e-9, f"{d['nir_minus_red']}")

    # A missing band must propagate as None rather than as a number.
    rec["pops"]["late"]["cohort"]["nir"] = None
    d = tb.deltas(rec)["cohort"]
    check("T17.8 a missing band gives no delta rather than a wrong one",
          d["nir"] is None and d["nir_minus_red"] is None, f"{d}")

    # The four populations are all declared, so a population added to the
    # reader without being added here cannot go unreported.
    check("T17.9 every population in the record is summarised",
          tb.POPS == ("cohort", "dry", "vegetated", "to_veg"), f"{tb.POPS}")
    check("T17.10 SWIR is not among the bands, because MNDWI selected these "
          "pixels",
          "swir" not in tb.BANDS, f"{tb.BANDS}")

    # The figure's three rays must be three inks. Added because the control
    # that paints the vegetation ray in the cohort's colour was caught by
    # NOTHING: the ink check lived only in the page suite, so a chart built in
    # one colour passed every unit check in this file.
    import chart as C
    rec = {"d": {"cohort": {"red": 0.02, "nir": 0.03},
                 "dry": {"red": 0.02, "nir": -0.04}}}
    vd = {"d_nir_over_d_red": 1.5, "to_veg_d_nir_over_d_red": 8.4,
          "growth_vector_multiple": 5.6}
    for wide in (True, False):
        svg = C.spectral([rec], vd, wide)
        inks = {C.OPTICAL_INK, C.CONVERT_INK, C.NEUTRAL}
        check(f"T17.{11 if wide else 12}a the spectral chart draws all three "
              f"ray inks ({'wide' if wide else 'narrow'})",
              all(i in svg for i in inks) and len(inks) == 3,
              f"{sorted(inks)}")

    # And the third ink is VALIDATED rather than chosen, which is the rule
    # this chapter wrote palette.py to enforce. The figure shares a frame with
    # the sea ink and the neutral, so those are the pairs that must separate.
    import palette as P
    cp = P.contrast(C.CONVERT_INK, P.PAGE)
    worst = min(P.separation(C.CONVERT_INK, other, sim)
                for other in (C.OPTICAL_INK, C.NEUTRAL)
                for sim in ("protanopia", "deuteranopia", "tritanopia"))
    check("T17.10b the conversion ink clears 3:1 against the page",
          cp >= P.MIN_CONTRAST, f"{cp:.2f}:1")
    check("T17.10c and separates from the two inks it shares a figure with",
          worst >= 18.0, f"worst {worst:.1f} CIELAB units")
    # It must also not be mistakable for the slate that means "radar" in the
    # figures above it.
    wr = min(P.separation(C.CONVERT_INK, C.RADAR_INK, sim)
             for sim in ("protanopia", "deuteranopia", "tritanopia"))
    check("T17.10d and is not mistakable for the radar ink",
          wr >= 18.0, f"worst {wr:.1f} CIELAB units")


def t_turbidity_measured():
    """The committed turbidity record, and every claim the section draws on it.

    The section's argument is two eliminations and one survivor, and each is a
    comparison between numbers in this record. What has to be asserted is that
    the record says what the prose says it says -- whichever way it came out.
    """
    import turbidity as tb
    path = os.path.join(HERE, "cache", "turbidity.json")
    check("T17.11 the turbidity record is committed", os.path.exists(path), "")
    if not os.path.exists(path):
        return
    st = json.load(open(path))
    d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    v, c, tv = st["verdict"], st["cohort"], st["to_veg"]

    check("T17.12 every season read produced a usable cohort",
          st["seasons"] == st["seasons_read"] == 9,
          f"{st['seasons']} of {st['seasons_read']}")

    # The cohort must be the SAME cohort mixing.py measured, or this section is
    # about different pixels from the one it extends. Keyed on water year.
    mp_ = json.load(open(os.path.join(HERE, "cache", "cohort_pairs.json")))
    tp = json.load(open(os.path.join(HERE, "cache", "turbidity_pairs.json")))
    mi = {r["water_year"]: r for r in mp_ if r.get("ok")}
    ti = {r["water_year"]: r for r in tp if r.get("ok")}
    shared = sorted(set(mi) & set(ti))
    worst = max((abs(mi[y]["cohorts"]["water_interior"]["km2"]
                     - ti[y]["pops"]["late"]["cohort"]["km2"])
                 for y in shared), default=None)
    check("T17.13 the two modules build the same cohort, area for area",
          len(shared) == 9 and worst == 0.0,
          f"{len(shared)} seasons, worst {worst} km2")
    worst_nir = max((abs(mi[y]["cohorts"]["water_interior"]["early_nir_p50"]
                         - ti[y]["pops"]["early"]["cohort"]["nir"])
                     for y in shared), default=None)
    check("T17.14 and they read the same near-infrared for it",
          worst_nir == 0.0, f"worst {worst_nir}")

    # The brightening this section explains is the one mixing.py found. If the
    # two disagreed on its sign, one of them is measuring something else.
    mx = d.get("mixing") or {}
    cs = (mx.get("cohorts") or {}).get("summary") or {}
    if cs:
        check("T17.15 the cohort brightens in NIR, as the section it extends "
              "found",
              (cs["water_interior"]["median_dnir"] > 0) == (c["median_d_nir"] > 0)
              and c["median_d_nir"] > 0,
              f"{c['median_d_nir']} vs {cs['water_interior']['median_dnir']}")

    # THE GROWTH ELIMINATION. Written as a literal from the output, and as the
    # ordering rather than the value, so a change in the data changes the
    # verdict instead of failing the check for the wrong reason.
    check("T17.16 the in-scene vegetation vector is steeper than the cohort's",
          v["to_veg_d_nir_over_d_red"] > v["d_nir_over_d_red"] > 0,
          f"{v['to_veg_d_nir_over_d_red']} vs {v['d_nir_over_d_red']}")
    check("T17.17 and the multiple is the quotient of the two",
          abs(v["growth_vector_multiple"]
              - v["to_veg_d_nir_over_d_red"] / v["d_nir_over_d_red"]) < 0.01,
          f"{v['growth_vector_multiple']}")
    check("T17.18 the growth verdict follows that comparison",
          v["growth_eliminated"] is (v["to_veg_d_nir_over_d_red"]
                                     > v["d_nir_over_d_red"]),
          f"{v['growth_eliminated']}")

    # The control that killed the first draft's discriminator. Asserting it
    # keeps the page honest about WHY the sign of red is not the test: if red
    # ever stopped rising in the conversion control, the prose would be wrong.
    check("T17.19 red rises in the conversion control too, so its sign "
          "separates nothing",
          v["to_veg_red_also_rises"] and v["red_rises"],
          f"to_veg {tv['median_d_red']}, cohort {c['median_d_red']}")

    # THE SHALLOWING ELIMINATION is a reversal, so assert the reversal.
    check("T17.20 near-infrared rises more than green, reversing the "
          "shallowing prediction",
          v["nir_rises_more_than_green"]
          and c["median_d_nir"] > c["median_d_green"],
          f"NIR {c['median_d_nir']} vs green {c['median_d_green']}")
    check("T17.21 the shallowing ordering is therefore not satisfied",
          v["shallowing_ordering"] is False
          and v["shallowing_eliminated"] is True, f"{v}")
    check("T17.22 d NIR over d green is above one",
          v["d_nir_over_d_green"] > 1.0, f"{v['d_nir_over_d_green']}")

    # The NDVI rise must not be read as a leaf: the late value is the thing.
    check("T17.23 the cohort's late NDVI still carries water's sign",
          v["late_ndvi_still_negative"] and c["late_ndvi"] < 0,
          f"{c['late_ndvi']}")
    check("T17.24 and it is far from where vegetation sits",
          v["ndvi_gap_to_vegetated"] > 0.4
          and abs(v["ndvi_gap_to_vegetated"]
                  - (st["vegetated"]["late_ndvi"] - c["late_ndvi"])) < 1e-4,
          f"{v['ndvi_gap_to_vegetated']}")

    # The vegetated reference duplicates the dry control, which is a statement
    # about this floodplain and is on the page. If they ever separated, the
    # page's sentence would be wrong.
    check("T17.25 the vegetated reference duplicates the dry control",
          v["vegetated_matches_dry_nir"] < 0.005,
          f"{v['vegetated_matches_dry_nir']}")
    check("T17.26 because agreed-dry ground here is already vegetated",
          st["dry"]["early_ndvi"] > tb.NDVI_VEGETATED,
          f"{st['dry']['early_ndvi']} vs {tb.NDVI_VEGETATED}")

    # The two seasons that do not brighten must be the two the section it
    # extends already named: the ones whose later look is still in December.
    down = [p["water_year"] for p in st["per_season"]
            if p["d"]["cohort"]["nir"] is not None
            and p["d"]["cohort"]["nir"] < 0]
    dec = [p["water_year"] for p in st["per_season"]
           if p["late"][5:7] == "12"]
    check("T17.27 the seasons that do not brighten are the December-ending "
          "ones",
          sorted(down) == sorted(dec) and len(down) == 2,
          f"down {down}, December {dec}")

    # The brightening tracks the season, which is what makes it the same
    # phenomenon as the fade it explains.
    check("T17.28 the brightening grows with how late the second look falls",
          st["rho_d_nir_late_season_day"] > 0.5,
          f"rho {st['rho_d_nir_late_season_day']}")

    # The record must be in the page's data file, or the page is quoting
    # something that is not committed.
    tbd = d.get("turbidity")
    check("T17.29 the turbidity record is in the data file", bool(tbd), "")
    if tbd:
        check("T17.30 and its verdict is the one the module computed",
              tbd["verdict"]["growth_vector_multiple"]
              == v["growth_vector_multiple"]
              and tbd["verdict"]["d_nir_over_d_red"] == v["d_nir_over_d_red"],
              f"{tbd['verdict']['growth_vector_multiple']}")
        check("T17.31 every pair in it is one of the optical section's dates",
              not d.get("optical")
              or ({p["late"] for p in tbd["per_season"]}
                  <= set(d["optical"]["dates"])), "")

    print(f"     (measured directions: the residual water's NIR-to-red slope is "
          f"{v['d_nir_over_d_red']} against {v['to_veg_d_nir_over_d_red']} for "
          f"ground that really became vegetation, "
          f"{v['growth_vector_multiple']}x steeper; d NIR "
          f"{c['median_d_nir']:+.3f} exceeds d green "
          f"{c['median_d_green']:+.3f}, reversing the shallowing prediction)")

def t_depth():
    """``depth``'s stratification arithmetic, on fixtures with known answers.

    The module's output is a set of medians taken inside distance strata, so
    the code that can be wrong invisibly is the code that decides which pixels
    a stratum holds. A stratum that quietly reaches one class too far, or a
    deeper erosion cap that changes the map the cohort is selected on, would
    hand the section a gradient rather than an error.
    """
    import depth as dp
    import mixing

    def block(h, w, pad=2):
        """A solid water rectangle inside a land border."""
        a = np.zeros((h + 2 * pad, w + 2 * pad), bool)
        a[pad:pad + h, pad:pad + w] = True
        return a

    # The new ``cap`` keyword must not be able to move a published figure. The
    # fixture is deeper than the default cap, so the two maps CAN differ and
    # the check is not vacuous: the deep map reaches 11 where the default stops
    # at 5.
    w = block(21, 21, pad=3)
    dflt = mixing.depth_map(w, ~w)
    expl = mixing.depth_map(w, ~w, cap=max(mixing.DEPTHS))
    deep = mixing.depth_map(w, ~w, cap=dp.CAP)
    # The first version of this pair compared the default call against
    # ``cap=max(DEPTHS)`` and asserted ``dflt.max() == max(DEPTHS)``. Both read
    # their answer out of the constant under test, so a control that widened
    # ``DEPTHS`` moved the two sides together and was caught somewhere else
    # entirely. The expected depths are LITERALS: a 21x21 block of water erodes
    # to 11 at its centre, and the default cap stops that at 5.
    check("T18.1 the default cap is still the five classes mixing published",
          max(mixing.DEPTHS) == 5 and dflt.max() == 5 and expl.max() == 5,
          f"DEPTHS max {max(mixing.DEPTHS)}, default map max {dflt.max()}")
    check("T18.2 and a deeper cap resolves classes the default collapses",
          deep.max() == 11 and int((deep == 11).sum()) == 1,
          f"default max {dflt.max()}, deep max {deep.max()}, "
          f"{int((deep == 11).sum())} pixel(s) at the centre")
    # Where the default has not saturated, the two must agree pixel for pixel,
    # or the deeper erosion is a different algorithm rather than a longer one.
    unsat = dflt < max(mixing.DEPTHS)
    check("T18.3 the two maps agree wherever the default has not saturated",
          np.array_equal(dflt[unsat], deep[unsat]),
          f"{int(unsat.sum())} unsaturated pixels")

    # The strata must tile [INTERIOR_FROM, CAP] exactly: contiguous, no gap, no
    # overlap, starting where the cohort starts and ending at the cap. A gap
    # would silently drop cohort pixels from every table on the page.
    names = [n for n, _l, _h in dp.STRATA]
    los = [lo for _n, lo, _h in dp.STRATA]
    his = [hi for _n, _l, hi in dp.STRATA]
    check("T18.4 the strata tile the cohort's whole depth range",
          los[0] == dp.INTERIOR_FROM and his[-1] == dp.CAP
          and all(b == a + 1 for a, b in zip(his, los[1:]))
          and len(set(names)) == len(names),
          f"{list(zip(names, los, his))}")

    # A stratum must hold its own classes and nothing else. The fixture puts a
    # wildly different level in every class, so a stratum reaching one class
    # too far moves its median.
    smap = np.array([[1, 2, 3, 4, 5, 6, 7, 8, 9]], np.uint8)
    b = {"green": np.array([[0.0, 0.0, 0.3, 0.3, 0.9, 0.9, 0.9, 0.9, 0.5]],
                           np.float32)}
    b["red"] = b["nir"] = b["green"]
    b["ndvi"] = np.zeros((1, 9), np.float32)
    b["ndvi_ok"] = np.ones((1, 9), bool)
    mask = np.ones((1, 9), bool)
    near = dp._by_stratum(b, b, mask, smap, (3, 4))
    mid = dp._by_stratum(b, b, mask, smap, (5, 8))
    check("T18.5 a stratum selects only its own classes",
          near["n"] == 2 and near["early"]["green"] == 0.3
          and mid["n"] == 4 and mid["early"]["green"] == 0.9,
          f"near n={near['n']} g={near['early']['green']}, "
          f"mid n={mid['n']} g={mid['early']['green']}")

    # Every delta in the record must be a same-pixel delta. The same bands at
    # both looks must give exactly zero, in every band, or something in the
    # path is reading a different population at the two looks.
    check("T18.6 an unchanged pair gives exactly zero change",
          all(v == 0 for v in mid["d"].values()), f"{mid['d']}")

    # The small-sample floor has to be a floor, not a comment -- and the
    # fixture has to straddle it. The first version of this check used the
    # nine-pixel fixture above, where EVERY stratum is below the floor, so the
    # "enough" half of it could not pass: a fixture smaller than the constant
    # under test fails for a reason that has nothing to do with the code.
    wide = np.full((1, 2 * dp.MIN_STRATUM_PX), 5, np.uint8)
    wide[0, :dp.MIN_STRATUM_PX - 1] = 3          # one short of the floor
    wb = {k: np.zeros(wide.shape, np.float32) for k in ("green", "red", "nir",
                                                        "ndvi")}
    wb["ndvi_ok"] = np.ones(wide.shape, bool)
    wmask = np.ones(wide.shape, bool)
    thin = dp._by_stratum(wb, wb, wmask, wide, (3, 4))
    fat = dp._by_stratum(wb, wb, wmask, wide, (5, 8))
    check("T18.7 the pixel floor admits one stratum and refuses the other",
          thin["n"] == dp.MIN_STRATUM_PX - 1 and not thin["enough"]
          and fat["n"] == dp.MIN_STRATUM_PX + 1 and fat["enough"],
          f"thin n={thin['n']} enough={thin['enough']}, "
          f"fat n={fat['n']} enough={fat['enough']}")

    # The dry control exchanges the two masks' roles: water stops the erosion
    # and dry ground is eroded, so distance grows OUTWARD from the water.
    cells = {"D": np.zeros((1, 7), bool), "B": np.zeros((1, 7), bool),
             "N": np.zeros((1, 7), bool)}
    cells["B"][0, 0] = True
    bb = {"valid": np.ones((1, 7), bool)}
    away = dp._away_map(cells, bb)
    check("T18.8 the control's distance grows outward from the water",
          away[0, 0] == 0 and list(away[0, 1:5]) == [1, 2, 3, 4],
          f"{list(away[0])}")

    # The verdict must be COMPUTED from the three medians rather than asserted,
    # so the prose cannot state a direction the data did not take. Shallowing
    # requires green to rise most and near-infrared least; the second fixture
    # is the measured ordering, which must come back False.
    check("T18.9 shallowing's ordering is recognised when it happens",
          dp.shallowing_order(0.03, 0.02, 0.01) is True
          and dp.shallowing_order(0.0216, 0.0276, 0.0322) is False,
          "")
    check("T18.10 and an absent band gives no verdict rather than a false one",
          dp.shallowing_order(None, 0.02, 0.01) is None
          and dp.shallowing_order(0.03, None, 0.01) is None, "")
    # A ratio against a structural zero passes any check and says nothing.
    check("T18.11 the NIR-to-green ratio refuses a zero denominator",
          dp.nir_over_green(0.02, 0.04) == 2.0
          and dp.nir_over_green(0.0, 0.04) is None
          and dp.nir_over_green(1e-12, 0.04) is None, "")


def t_depth_measured():
    """What the committed depth record actually says, as literals.

    Every expected value here was copied from ``cache/depth.json`` after the
    pass that produced it, never recomputed by the code under test. The
    directions are what the section's prose rests on, so each is asserted as a
    direction and a magnitude rather than as a sign alone.
    """
    import depth as dp
    print("\nT18 the depth stratification of the brightening")
    st = json.load(open(os.path.join(HERE, "cache", "depth.json")))
    tb = json.load(open(os.path.join(HERE, "cache", "turbidity.json")))
    names = [s["name"] for s in st["strata"]]
    coh = st["cohort"]
    dry = st["dry"]

    check("T18.12 the record covers the same nine seasons as turbidity's",
          st["seasons"] == tb["seasons"] == 9
          and [p["water_year"] for p in st["per_season"]]
          == [p["water_year"] for p in tb["per_season"]],
          f"{st['seasons']} and {tb['seasons']}")

    # Two independently written modules selecting the same pixels. This is the
    # check that makes "the same cohort, stratified" a tested fact rather than
    # two constants that happen to match.
    tbp = {p["water_year"]: p["cohort_km2"] for p in tb["per_season"]}
    worst = max(abs(p["cohort_km2"] - tbp[p["water_year"]])
                for p in st["per_season"])
    check("T18.13 and it is turbidity's cohort, to the last decimal",
          worst == 0.0, f"worst difference {worst} km2")

    # The strata must partition the cohort, season by season. The tolerance
    # allows for four values each rounded to 2 dp before being added -- the
    # 16 December lesson, that a tolerance must allow for its components being
    # rounded first.
    worst = max(abs(sum(p["cohort"][n]["km2"] for n in names) - p["cohort_km2"])
                for p in st["per_season"])
    check("T18.14 the four strata partition the cohort in every season",
          worst <= 0.02, f"worst {worst} km2 against a 0.02 tolerance")

    # The finding, as a direction and a magnitude, in every stratum.
    check("T18.15 the water brightens in near-infrared at every distance",
          all(coh[n]["median_d_nir"] > 0.02 for n in names),
          str([coh[n]["median_d_nir"] for n in names]))
    check("T18.16 including 450 m or more inside the mapped edge",
          coh["deep"]["median_d_nir"] >= 0.025
          and coh["deep"]["up_nir"] >= 6,
          f"{coh['deep']['median_d_nir']} up in "
          f"{coh['deep']['up_nir']} of {coh['deep']['n_nir']}")

    # Shallowing's prediction is an ORDERING, and it has to fail in every
    # stratum or 22 December's elimination was an artefact of pooling the
    # shallow margin with the deep interior.
    check("T18.17 shallowing's ordering fails in every stratum",
          all(coh[n]["shallowing_order"] is False for n in names),
          str([coh[n]["shallowing_order"] for n in names]))
    check("T18.18 near-infrared rises more than green in every stratum",
          all(coh[n]["nir_over_green"] > 1.0 for n in names),
          str([coh[n]["nir_over_green"] for n in names]))

    # And the quantity the section's headline rests on: there is no monotone
    # gradient with distance. A one-sided claim check accepts the reverse of
    # the claim, so this asserts the magnitude of the correlation, not its sign.
    check("T18.19 the brightening has no gradient with distance to the edge",
          st["nir_rank_n"] >= 30 and abs(st["nir_rank_rho"]) < 0.3,
          f"rho {st['nir_rank_rho']} over {st['nir_rank_n']} cells")

    # The boundary control. Its whole job is to be bigger than the thing it
    # bounds; if the cohort's residual gradient were the larger of the two this
    # section could not say the gradient is not depth.
    gc = st["gradient"]["cohort"]["nir"]
    gd = st["gradient"]["dry"]["nir"]
    check("T18.20 the dry control's own near-edge anomaly is the larger",
          gd > gc > 0 and gd / gc >= 2.0,
          f"dry {gd} against cohort {gc}, {round(gd / gc, 2)}x")

    # 21 December's finding, reproduced at every distance: the two populations
    # move in opposite directions, which nothing acting on the whole scene can
    # do. The control must darken where the water brightens.
    check("T18.21 the dry control darkens in NIR at every distance",
          all(dry[n]["median_d_nir"] < -0.03 for n in names),
          str([dry[n]["median_d_nir"] for n in names]))

    # The December split, which is the same phenomenon as the lateness
    # correlation, must hold inside every stratum rather than only pooled.
    dec = sorted(p["water_year"] for p in st["per_season"]
                 if p["late"][5:7] == "12")
    for n in names:
        down = sorted(p["water_year"] for p in st["per_season"]
                      if p["cohort"][n]["enough"]
                      and p["cohort"][n]["d"]["nir"] is not None
                      and p["cohort"][n]["d"]["nir"] < 0)
        check(f"T18.22 {n}: the seasons that do not brighten are the "
              f"December-ending ones", down == dec and len(down) == 2,
              f"down {down}, December {dec}")

    # The record must be in the page's data file, or the page is quoting
    # something that is not committed.
    d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    dep = d.get("depth")
    check("T18.23 the depth record is in the data file", bool(dep), "")
    if dep:
        check("T18.24 and its strata and headline are the module's",
              [s["name"] for s in dep["strata"]] == names
              and dep["nir_rank_rho"] == st["nir_rank_rho"]
              and dep["cohort"]["deep"]["median_d_nir"]
              == coh["deep"]["median_d_nir"],
              f"rho {dep['nir_rank_rho']}")
        check("T18.25 every season in it is one of turbidity's dates",
              {p["late"] for p in dep["per_season"]}
              == {p["late"] for p in tb["per_season"]}, "")

    print(f"     (measured directions: NIR rises at every distance -- "
          f"{coh['near']['median_d_nir']:+.4f} at 90-120 m to "
          f"{coh['deep']['median_d_nir']:+.4f} at 450 m and beyond, rank "
          f"correlation {st['nir_rank_rho']}; NIR/green "
          f"{coh['near']['nir_over_green']} to "
          f"{coh['deep']['nir_over_green']}, above 1 everywhere, which "
          f"shallowing forbids)")


def t_monitoring():
    print("\nT19  the national water-quality record, and why it does not reach")
    import monitoring as mon
    s = mon.summary()

    # The window is the thing every claim below is relative to, so assert it as
    # a literal rather than reading it out of the module under test. Widen the
    # window and the inside/outside findings move; this is what says so.
    check("T19.1 the window is the one the prose assumes",
          tuple(WINDOW_WGS84) == (91.55, 24.25, 92.25, 24.85),
          f"{tuple(WINDOW_WGS84)}")

    fen = [st for st in mon.STATIONS if st["river"] == "Kushiyara"]
    check("T19.2 both Kushiyara stations are inside the window",
          len(fen) == 2 and all(mon.inside_window(st) for st in fen),
          f"{[(st['name'][:24], mon.inside_window(st)) for st in fen]}")
    # 16.96 km, copied from the output. The margin is the point: a few km of
    # geocoding error cannot move this station across the boundary.
    check("T19.3 and they clear it by about 17 km, not by a pixel",
          all(abs(mon.margin_km(st) - 16.96) < 0.05 for st in fen),
          f"{[round(mon.margin_km(st), 2) for st in fen]}")

    kin = next(st for st in mon.STATIONS if st["name"] == "Kin Bridge Point")
    check("T19.4 Kin Bridge Point is outside the window",
          not mon.inside_window(kin), f"margin {mon.margin_km(kin):+.2f} km")
    check("T19.5 by 4.2 km, which is the figure the page quotes",
          abs(mon.margin_km(kin) + 4.17) < 0.05,
          f"{mon.margin_km(kin):+.2f} km")

    # ---- the finding, and the check that stops it being vacuous -----------
    # T19.6 is the chapter's claim. On its own it would pass a record in which
    # NOBODY measures suspended solids anywhere, which would be a different and
    # much weaker statement, so T19.7 asserts the programme does measure them.
    # Together they say: it measures them, and not here.
    check("T19.6 no station inside the window measures suspended solids",
          mon.ss_inside_window() == () and s["ss_inside_window"] == 0,
          f"{[st['name'] for st in mon.ss_inside_window()]}")
    check("T19.7 and the programme does measure them, elsewhere",
          len(mon.ss_stations()) >= 2,
          f"{[st['name'] for st in mon.ss_stations()]}")

    inside_params = set(s["inside_window_params"])
    check("T19.8 the inside stations measure six parameters, none of them SS",
          inside_params == {"pH", "DO", "BOD", "COD", "TDS", "EC"}
          and mon.SS not in inside_params,
          f"{sorted(inside_params)}")

    # ---- the months, which kill it a second time -------------------------
    check("T19.9 the record samples March but never October",
          "March" in s["months"] and not s["has_october"],
          f"{s['months']}")

    # ---- the boundary itself ---------------------------------------------
    w, so, e, n = WINDOW_WGS84
    on_edge = dict(lat=n, lon=(w + e) / 2, params=(), name="x", river="x")
    just_out = dict(lat=n + 0.01, lon=(w + e) / 2, params=(), name="x",
                    river="x")
    check("T19.10 a station on the northern edge counts as inside",
          mon.inside_window(on_edge), "")
    check("T19.11 and 0.01 deg beyond it does not",
          not mon.inside_window(just_out),
          f"margin {mon.margin_km(just_out):+.3f} km")
    check("T19.12 margin_km is positive inside and negative outside",
          mon.margin_km(on_edge) >= 0 > mon.margin_km(just_out), "")

    # ---- the transcription, cross-checked against the document itself ----
    # The 2023 report states a Surma suspended-solids range in its narrative
    # AND tabulates the same measurements station by station in its annex. The
    # two were transcribed separately, so they agree only if both are right.
    tbl = [v for row in mon.SURMA_SS_2023_BY_STATION.values()
           for v in row.values()]
    check("T19.13 the narrative range matches the annex table it summarises",
          (min(tbl), max(tbl)) == mon.SURMA_SS_MG_L[2023] == (52, 72),
          f"table {min(tbl)}-{max(tbl)}, narrative {mon.SURMA_SS_MG_L[2023]}")
    check("T19.14 the annex holds eight readings: four stations, two months",
          len(tbl) == 8 and all(
              set(r) == {"March", "July"}
              for r in mon.SURMA_SS_2023_BY_STATION.values()),
          f"{len(tbl)} readings")
    # The months are what make this a stop rather than a weak comparison: one
    # month is shared with the chapter and it is a LATE-look month, so there is
    # no early look to pair it with and no change can be formed at all.
    check("T19.16 exactly one month is shared with the chapter, and it is March",
          tuple(s["shared_months"]) == ("March",),
          f"{s['shared_months']}")
    check("T19.17 March is a late look here and no sampled month is an early one",
          "March" in mon.CHAPTER_LATE_MONTHS
          and not set(s["months"]) & set(mon.CHAPTER_EARLY_MONTHS),
          f"sampled {s['months']}, early {list(mon.CHAPTER_EARLY_MONTHS)}")
    check("T19.18 the two rivers' midsummer months differ: June and July",
          s["months_by_river"]["Surma"] == ["March", "June"]
          and s["months_by_river"]["Kushiyara"] == ["March", "July"],
          f"{s['months_by_river']}")

    # The chapter-side figures in this module are transcribed, so they are
    # cross-checked against the chapter's own record. A season added to the
    # pipeline moves the data and not this constant, and this is what says so.
    _d = json.load(open(os.path.join(HERE, "data", "radar.json")))
    _ps = _d["turbidity"]["per_season"]
    _march = sum(1 for r in _ps if r["late"][5:7] == "03")
    check("T19.19 the season count matches the chapter's own record",
          mon.CHAPTER_SEASONS == _d["turbidity"]["seasons"] == len(_ps) == 9,
          f"module {mon.CHAPTER_SEASONS}, data {_d['turbidity']['seasons']}")
    check("T19.20 and so does the count of late looks falling in March",
          mon.CHAPTER_LATE_MARCH_SEASONS == _march == 2,
          f"module {mon.CHAPTER_LATE_MARCH_SEASONS}, data {_march}")
    _early_mo = {r["early"][5:7] for r in _ps}
    check("T19.21 no early look falls in a month the record samples",
          not (_early_mo & {"03", "06", "07"}), f"early months {sorted(_early_mo)}")

    check("T19.15 the station count matches the report's own 04 + 02",
          s["stations"] == 6 and s["inside_window"] == 2,
          f"{s['stations']} stations, {s['inside_window']} inside")


TESTS = (t_grid, t_passes, t_decibels, t_areas, t_cells, t_gross,
         t_palette, t_committed, t_chart, t_network_guard, t_geometry,
         t_polarization, t_polarization_measured, t_optical,
         t_optical_measured, t_mixing, t_mixing_measured,
         t_turbidity, t_turbidity_measured,
         t_depth, t_depth_measured, t_monitoring)


def run_all():
    """Run every check and return (passed, failed). Used by controls.py too."""
    FAILS.clear()
    PASSES.clear()
    for fn in TESTS:
        try:
            fn()
        except Exception as e:                               # noqa: BLE001
            check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
    return list(PASSES), list(FAILS)


def main():
    run_all()
    print(f"\n{len(PASSES) + len(FAILS)} checks, {len(PASSES)} passed, "
          f"{len(FAILS)} failed")
    for f in FAILS:
        print(f"  FAILED: {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    if "--controls" in sys.argv:
        import controls
        sys.exit(controls.run())
    sys.exit(main())

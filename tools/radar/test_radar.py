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
          src.count("mix(SLATE, AMBER") == 1 and "GOLD" not in src)
    # A deliberately broken palette must fail the audit -- otherwise the audit
    # is a function that returns True.
    saved = dict(palette.MARKS)
    try:
        palette.MARKS["amber (dark only late)"] = palette.MARKS[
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
          and chart.ASC_INK in palette.MARKS.values()
          and chart.DESC_INK in palette.MARKS.values(),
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


TESTS = (t_grid, t_passes, t_decibels, t_areas, t_cells, t_gross,
         t_palette, t_committed, t_chart, t_network_guard, t_geometry)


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

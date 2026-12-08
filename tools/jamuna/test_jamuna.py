"""Checks for the "when" measurement behind chapter one.

    python3 tools/jamuna/test_jamuna.py            # the checks
    python3 tools/jamuna/test_jamuna.py --controls # break it on purpose, six ways

WHAT MAKES THIS SUITE DIFFERENT FROM THE OTHER CHAPTERS'. Their imagery caches
are not in the repository, so their unit suites check the measurement code
against synthetic rasters and then check invariants of a committed result file
they cannot regenerate. This chapter's cache IS in the repository -- it is the
chars cache, already committed -- so section D recomputes two seasons from the
imagery and compares them with the committed data. That closes a gap the other
chapters have to leave open: a change to the measurement code that nobody
reruns the pipeline for cannot pass here.

The controls are the point. Each one breaks the pipeline in a named way and
then reports WHICH CHECKS IT DOES NOT FAIL, because a check that passes against
a broken pipeline is not evidence that the pipeline works. One control in this
file is recorded as finding nothing, and the reason is given rather than hidden.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure as M          # noqa: E402
import fetch_s2              # noqa: E402

D = json.load(open(os.path.join(M.DATA, "when.json")))

# Chapter one's own published figures, copied from the page. The series is
# compared against these because reproducing them is what makes the comparison
# with chapter one meaningful rather than two unrelated measurements.
PUB = {"river_1988_km2": 83.3, "river_2026_km2": 62.4, "overlap_pct": 11.0,
       "d_east_m": -1365.0, "width_1988_km": 6.6, "width_2026_km": 4.2,
       "n_transects": 38, "extent_km": (31.1, 33.9)}

_checks = []


def chk(name, ok, detail=""):
    _checks.append((name, bool(ok), detail))
    return bool(ok)


def near(a, b, tol):
    return abs(a - b) <= tol


def run():
    _checks.clear()
    g = D["grid"]
    win = D["window_px"]
    seasons = {s["year"]: s for s in D["seasons"]}
    y0, y1 = D["years_measured"][0], D["years_measured"][-1]

    # --- A. the grid and the window -------------------------------------
    # The literal 15, not grid.PHASE: a check that reads its expectation out of
    # the constant it exists to verify moves with the constant and proves
    # nothing. This repository has made that exact mistake once.
    chk("A1 Landsat C2 grid phase is 15 m",
        M.chars_grid.PHASE == 15.0, f"PHASE={M.chars_grid.PHASE}")
    chk("A2 grid is 30 m in EPSG:32645",
        g["res_m"] == 30.0 and g["epsg"] == 32645, f"{g['res_m']} m, {g['epsg']}")
    chk("A3 window is inside the chars grid",
        win == list(M.window()), f"{win}")
    chk("A4 window reproduces chapter one's stated extent to 50 m",
        near(g["width_km"], PUB["extent_km"][0], 0.05)
        and near(g["height_km"], PUB["extent_km"][1], 0.05),
        f"{g['width_km']} x {g['height_km']} km vs stated {PUB['extent_km']}")
    chk("A5 transect spacing gives chapter one's 38 transects",
        all(s["n_transects"] == PUB["n_transects"] for s in D["seasons"]),
        f"{sorted({s['n_transects'] for s in D['seasons']})}")

    # --- B. the measurement primitives, on synthetic rasters -------------
    r = np.zeros((90, 60), bool)
    r[:, 20:31] = True
    bk = M.banks(r)
    chk("B1 banks read the first and last river pixel",
        all(b[1] == 600.0 and b[2] == 900.0 for b in bk),
        f"{bk[0] if bk else None}")
    r2 = r.copy()
    r2[30, :] = False
    chk("B2 a transect with no river is omitted, not recorded as zero",
        len(M.banks(r2)) == len(bk) - 1, f"{len(M.banks(r2))} vs {len(bk)}")
    chk("B3 centroid of a symmetric channel is its centre",
        near(M.centroid_m(r), 25 * 30.0, 1e-6), f"{M.centroid_m(r)}")
    chk("B4 area_beyond counts only what is east of the line",
        near(M.area_beyond(r, 24 * 30.0), 90 * 6 * M.PIXEL_KM2, 1e-9),
        f"{M.area_beyond(r, 720.0)}")
    chk("B5 edge contact is zero for a channel clear of the edges",
        M.edge_contact(r) == (0.0, 0.0), f"{M.edge_contact(r)}")
    r3 = r.copy()
    r3[:, 0] = True
    chk("B6 edge contact is detected when the channel touches the edge",
        M.edge_contact(r3)[0] > 0, f"{M.edge_contact(r3)}")

    # river(): largest component wins, and the corridor forbids seeding outside
    m = np.full((40, 40), -1.0, np.float32)
    m[2:6, 2:6] = 1.0          # small blob
    m[10:30, 10:30] = 1.0      # large blob
    v = np.ones((40, 40), bool)
    riv, _ = M.river(m, v, 0.0, None)
    chk("B7 river is the largest water body, not the first found",
        riv[15, 15] and not riv[3, 3], f"{int(riv.sum())} px")
    corr = np.zeros((40, 40), bool)
    corr[2:6, 2:6] = True
    riv2, _ = M.river(m, v, 0.0, corr)
    chk("B8 a corridor stops the river being seeded outside it",
        riv2[3, 3] and not riv2[15, 15], f"{int(riv2.sum())} px")

    # --- C. invariants of the committed measurement ----------------------
    chk("C1 35 seasons measured, 4 years named as missing",
        len(D["years_measured"]) == 35 and len(D["years_missing"]) == 4,
        f"{len(D['years_measured'])} seasons, missing {sorted(D['years_missing'])}")
    chk("C2 no season's channel touches the window edge",
        all(s["touch_west_frac"] == 0 and s["touch_east_frac"] == 0
            for s in D["seasons"]),
        "a channel on the edge would make every bank a lower bound")
    # 1.5% because the measured disagreement with chapter one on the shared
    # 1988 Landsat scene is 0.6%; a round 5% would not be checking anything.
    chk("C3 1988 channel area reproduces chapter one within 1.5%",
        abs(seasons[y0]["river_km2"] - PUB["river_1988_km2"]) / PUB["river_1988_km2"] < 0.015,
        f"{seasons[y0]['river_km2']} vs published {PUB['river_1988_km2']} km2")
    chk("C4 overlap with 1988 reproduces chapter one's 11% within 1.5 pp",
        abs(D["overlap_1988_2026"]["share_of_union"] * 100 - PUB["overlap_pct"]) < 1.5,
        f"{D['overlap_1988_2026']['share_of_union']*100:.1f}% vs published {PUB['overlap_pct']}%")

    sat = D["saturation"]
    by = {p["year"]: p for p in sat["by_year"]}
    chk("C5 the 1988 channel is half gone within two years",
        sat["half_gone_by"] is not None and sat["half_gone_by"] <= 1990,
        f"half gone by {sat['half_gone_by']}")
    chk("C6 most of the 38-year loss happened by 1994",
        by[1994]["share_of_total_loss"] > 0.75,
        f"{by[1994]['share_of_total_loss']*100:.0f}% by 1994")
    # The curve wobbles -- 1993 is above 1992 -- so this asserts the band it
    # stays inside, not monotonicity it does not have. An earlier version of
    # this check asserted "never recovers above its 1992 level" and failed
    # against the real data, which is how the same false claim was found in the
    # page's prose.
    post_max = max(by[y]["surviving"] for y in D["years_measured"] if y > 1992)
    chk("C8 after 1992 survival stays in a band and never nears its first year",
        post_max < 0.40 and post_max > by[2026]["surviving"],
        f"max after 1992 = {post_max*100:.1f}%, 1989 was {by[1989]['surviving']*100:.1f}%")
    ch = D["churn"]
    chk("C9 consecutive seasons overlap by 35-60%, every one-year step",
        0.35 <= ch["min_iou"] and ch["max_iou"] <= 0.60,
        f"{ch['min_iou']*100:.1f}-{ch['max_iou']*100:.1f}%, median {ch['median_iou']*100:.1f}%")
    chk("C10 the churn is far larger than the net drift",
        ch["median_iou"] > 3 * D["overlap_1988_2026"]["share_of_union"],
        f"churn {ch['median_iou']*100:.0f}% vs 1988-2026 overlap "
        f"{D['overlap_1988_2026']['share_of_union']*100:.0f}%")

    # --- D. the cross-sensor finding -------------------------------------
    cs = D["cross_sensor"]
    chk("D1 the Sentinel-2 cache is present and carries three rules",
        cs is not None and len(cs["rows"]) == 3,
        f"{[r['rule'] for r in cs['rows']] if cs else None}")
    if cs:
        avg = [r for r in cs["rows"] if r["rule"] == "avg30"][0]
        chk("D2 the averaged Sentinel-2 mask reproduces chapter one's 2026 area within 1%",
            abs(avg["river_km2"] - PUB["river_2026_km2"]) / PUB["river_2026_km2"] < 0.01,
            f"{avg['river_km2']} vs published {PUB['river_2026_km2']} km2")
        chk("D3 it reproduces chapter one's westward bank displacement to 600 m",
            abs(avg["d_east_vs_1988_m"] - PUB["d_east_m"]) < 600,
            f"{avg['d_east_vs_1988_m']:+.0f} m vs published {PUB['d_east_m']:+.0f} m")
        chk("D4 the two satellites agree on the channel AREA",
            all(r["iou_vs_landsat_same_week"] > 0.85 for r in cs["rows"]),
            f"IoU {[round(r['iou_vs_landsat_same_week'],3) for r in cs['rows']]}")
        chk("D5 and disagree on the BANK by more than 2 km",
            max(r["east_bank_gap_vs_landsat_m"] for r in cs["rows"]) > 2000,
            f"gaps {[round(r['east_bank_gap_vs_landsat_m']) for r in cs['rows']]} m")
        chk("D6 the bank displacement does not agree on its own sign",
            cs["signs_disagree"] and cs["d_east_span_m"] > 4000,
            f"{cs['d_east_min_m']:+.0f} to {cs['d_east_max_m']:+.0f} m, "
            f"span {cs['d_east_span_m']:.0f} m")
        chk("D7 the overlap figure survives every sensor and rule",
            (cs["iou_max"] - cs["iou_min"]) < 0.02,
            f"{cs['iou_min']*100:.1f}-{cs['iou_max']*100:.1f}%")
        chk("D8 the direction of the Landsat series holds at every threshold",
            all(s["d_east_m"] > 0 for s in D["threshold_sweep"]),
            f"{[round(s['d_east_m']) for s in D['threshold_sweep']]} m")

    # --- E. recompute from the committed imagery -------------------------
    # The check the other chapters cannot write. Exact equality, because it is
    # the same code reading the same bytes: any tolerance here would only hide
    # a real change.
    win_t = M.window()
    corr_t, _ = M.corridor(win_t)
    for y in (y0, y1):
        s, _ = M.season(y, win_t, corr_t)
        same = all(s[k] == seasons[y][k] for k in
                   ("river_km2", "med_east_m", "med_west_m", "med_width_m",
                    "centroid_m", "n_transects"))
        chk(f"E{1 if y == y0 else 2} {y} recomputes from the cache exactly", same,
            f"river {s['river_km2']} vs {seasons[y]['river_km2']}, "
            f"east {s['med_east_m']} vs {seasons[y]['med_east_m']}")
    return list(_checks)


CONTROLS = {
    "phase_zeroed":
        "grid.PHASE set to 0, so the window lands half a pixel off the Landsat grid",
    "corridor_off":
        "the corridor removed, so the river may be seeded anywhere in the window",
    "banks_from_centroid":
        "banks() returns the channel centroid instead of its first and last pixel",
    "s2_masks_cloned":
        "all three Sentinel-2 masks replaced by the Landsat 2026 mask",
    "survival_flattened":
        "the survival curve replaced by a straight line from 1988 to 2026",
    "transects_halved":
        "transects placed every 1800 m instead of 900 m",
}


def apply_control(name):
    global D
    if name == "phase_zeroed":
        M.chars_grid.PHASE = 0.0
    elif name == "corridor_off":
        _orig = M.corridor
        def _all_true(win=None):
            w = win or M.window()
            _, meta = _orig(w)
            return np.ones((w[3] - w[2], w[1] - w[0]), bool), meta
        M.corridor = _all_true
    elif name == "banks_from_centroid":
        def _b(riv):
            out = []
            for y in M.transect_rows(riv.shape[0]):
                xs = np.nonzero(riv[y])[0]
                if xs.size == 0:
                    continue
                c = float(xs.mean() * M.RES)
                out.append((int(y), c, c))
            return out
        M.banks = _b
    elif name == "s2_masks_cloned":
        for r in D["cross_sensor"]["rows"]:
            r["med_east_m"] = D["cross_sensor"]["landsat_2026"]["med_east_m"]
            r["d_east_vs_1988_m"] = D["cross_sensor"]["landsat_2026"]["d_east_vs_1988_m"]
            r["east_bank_gap_vs_landsat_m"] = 0.0
            r["iou_vs_landsat_same_week"] = 1.0
        d = [r["d_east_vs_1988_m"] for r in D["cross_sensor"]["rows"]] \
            + [D["cross_sensor"]["landsat_2026"]["d_east_vs_1988_m"]]
        D["cross_sensor"]["d_east_span_m"] = max(d) - min(d)
        D["cross_sensor"]["signs_disagree"] = min(d) < 0 < max(d)
    elif name == "survival_flattened":
        yrs = D["years_measured"]
        a = D["saturation"]["by_year"][0]["surviving"]
        b = D["saturation"]["by_year"][-1]["surviving"]
        for p in D["saturation"]["by_year"]:
            f = (p["year"] - yrs[0]) / (yrs[-1] - yrs[0])
            p["surviving"] = round(a + (b - a) * f, 4)
            p["share_of_total_loss"] = round(f, 4)
        D["saturation"]["half_gone_by"] = next(
            (p["year"] for p in D["saturation"]["by_year"] if p["surviving"] <= 0.5), None)
    elif name == "transects_halved":
        M.TRANSECT_M = 1800.0
    else:
        raise SystemExit(f"unknown control {name}")


def main():
    # One control per process. An earlier version mutated module state and
    # reloaded `measure` between controls, which does not undo a change to
    # `grid.PHASE` in the module `measure` imports: every control after the
    # first inherited the first one's damage and four checks appeared in every
    # "caught by" list. A control harness that cannot isolate its controls
    # reports the wrong answer confidently, which is the failure mode this
    # whole file exists to avoid.
    import subprocess

    one = None
    if "--control" in sys.argv:
        i = sys.argv.index("--control")
        one = sys.argv[i + 1] if len(sys.argv) > i + 1 else None
        if one not in CONTROLS:
            raise SystemExit(f"unknown control {one!r}; have {sorted(CONTROLS)}")
        apply_control(one)

    base = run()
    passed = {n for n, ok, _ in base if ok}
    nfail = sum(1 for _, ok, _ in base if not ok)

    if one:
        # Machine-readable, for the parent process.
        print("CONTROL " + one)
        for n, ok, _ in base:
            print(("FAILED " if not ok else "PASSED ") + n.split()[0])
        return 0

    print(f"{len(base)} checks")
    for n, ok, d in base:
        print(f"  {'PASS' if ok else 'FAIL'}  {n}" + (f"   [{d}]" if d else ""))
    print(f"\n{len(base)} checks, {len(base)-nfail} passed, {nfail} failed")
    if "--controls" not in sys.argv:
        return 1 if nfail else 0
    if nfail:
        print("\nbaseline is red; controls are meaningless until it is green")
        return 1

    print("\nnegative controls -- each runs in its own process")
    dead = []
    for name, what in CONTROLS.items():
        r = subprocess.run([sys.executable, os.path.abspath(__file__),
                            "--control", name],
                           capture_output=True, text=True, timeout=900)
        broke, seen = [], False
        for line in r.stdout.splitlines():
            if line.startswith("CONTROL "):
                seen = True
            elif line.startswith("FAILED "):
                tag = line.split(None, 1)[1]
                if any(n.split()[0] == tag for n in passed):
                    broke.append(tag)
        print(f"\n  {name}: {what}")
        if not seen:
            dead.append(name)
            print(f"    control did not run: {r.stderr.strip().splitlines()[-1:] or r.returncode}")
            continue
        if broke:
            survived = sorted(n.split()[0] for n in passed if n.split()[0] not in set(broke))
            print(f"    caught by {len(broke)}: " + ", ".join(sorted(broke)))
            print(f"    does NOT fail {len(survived)}: " + ", ".join(survived))
        else:
            dead.append(name)
            print("    CAUGHT BY NOTHING -- this control tests nothing, or the "
                  "checks have a hole")
    print()
    if dead:
        print(f"{len(dead)} control(s) caught by nothing: {', '.join(dead)}")
        return 1
    print(f"all {len(CONTROLS)} controls caught, each in its own process")
    return 0


if __name__ == "__main__":
    sys.exit(main())

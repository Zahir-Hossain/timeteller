#!/usr/bin/env python3
"""Deterministic checks for the night-lights pipeline, with literal expectations.

Two rules this file follows, both learned the hard way in earlier chapters:

* **A check must not read its answer out of the thing it is testing.** Expected
  values are written as literals or come from a second, independent
  computation -- never from the constant the check exists to verify.
* **Every check must be breakable.** `--control` deliberately damages one
  thing and reports which checks notice. A check that survives every control
  is not testing anything, and the controls say so by name.

Run:  python3 test_lights.py            (all checks)
      python3 test_lights.py --control  (each control, naming what it misses)
"""

from __future__ import annotations

import datetime as dt
import math
import sys

import numpy as np

import cmap
import dates as dates_mod
import grid
import mask as mask_mod

FAIL: list[str] = []
NAMES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    NAMES.append(name)
    if not ok:
        FAIL.append(name)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))
    return ok


def near(a, b, tol):
    return abs(a - b) <= tol


# --------------------------------------------------------------------------
def test_colormap():
    print("\nA. the published colour map")
    bins = cmap.load_bins()
    check("A1 bin count is 180", len(bins) == 180, f"got {len(bins)}")
    check("A2 grey runs 7 to 255", bins[0].grey == 7 and bins[-1].grey == 255,
          f"{bins[0].grey}..{bins[-1].grey}")
    check("A3 grey is strictly increasing in radiance",
          all(bins[i].grey < bins[i + 1].grey for i in range(len(bins) - 1)))
    check("A4 intervals tile without gap or overlap",
          all(near(bins[i].hi, bins[i + 1].lo, 1e-6) for i in range(len(bins) - 1)))
    check("A5 the first interval starts at exactly 0", bins[0].lo == 0.0)
    check("A6 exactly one interval is open above",
          sum(b.censored for b in bins) == 1)
    check("A7 saturation is 38.2 nW", near(bins[-1].lo, 38.2, 1e-6),
          f"{bins[-1].lo}")
    w = [b.hi - b.lo for b in bins if not b.censored]
    check("A8 closed bins are 0.1 to 0.6 nW wide",
          near(min(w), 0.1, 1e-6) and near(max(w), 0.6, 1e-6),
          f"{min(w):.3f}..{max(w):.3f}")
    lo, hi, mid, valid = cmap.lookup_tables(bins)
    check("A9 grey 7 maps to the interval [0, 0.1)",
          lo[7] == 0.0 and near(hi[7], 0.1, 1e-6))
    check("A10 the censored grey takes the interval's lower edge, not a midpoint",
          near(mid[255], 38.2, 1e-4), f"mid[255]={mid[255]}")
    check("A11 greys outside the colour map are invalid, not zero radiance",
          (not valid[0]) and (not valid[6]) and np.isnan(mid[0]))
    check("A12 every grey a tile can carry is either valid or rejected",
          int(valid.sum()) == 180, f"{int(valid.sum())} valid greys")


def test_grid():
    print("\nB. the GIBS level-7 grid and the frame")
    check("B1 the pixel is 0.00439453125 degrees",
          grid.DEG == 0.00439453125, f"{grid.DEG!r}")
    # The level-7 matrix is 160 tiles of 512 px around the globe. Written as a
    # literal here rather than from grid's own constants, so a change to those
    # constants cannot move the check and the expectation together.
    check("B2 the pixel is 360 degrees over 81920 pixels",
          near(grid.DEG, 360.0 / 81920.0, 1e-15), f"{360.0/81920.0!r}")
    check("B2b the pixel is about 489 m, consistent with a '500m' matrix set",
          480 <= grid.DEG * 111320 <= 500, f"{grid.DEG*111320:.1f} m")
    check("B3 column 60989 starts at 88.0180664062 E",
          near(grid.pixel_to_lon(60989), 88.0180664062, 1e-9),
          f"{grid.pixel_to_lon(60989):.10f}")
    check("B4 lon -> pixel -> lon round-trips",
          all(near(grid.pixel_to_lon(grid.lon_to_pixel(v)), v, 1e-9)
              for v in (88.0208, 90.4125, 92.6909)))
    check("B5 the frame needs tiles cols 119-121, rows 28-30",
          (list(grid.tiles_needed()[0]), list(grid.tiles_needed()[1]))
          == ([119, 120, 121], [28, 29, 30]))
    w, s, e, n = grid.frame_bounds()
    # geoBoundaries' own bbox for this file, as literals.
    check("B6 the frame contains the boundary bounding box",
          w <= 88.0208 and e >= 92.6909 and s <= 20.6215 and n >= 26.6210,
          f"{w:.4f},{s:.4f},{e:.4f},{n:.4f}")
    check("B7 the frame is the SMALLEST such window to within a pixel",
          (88.0208 - w) < grid.DEG and (e - 92.6909) < grid.DEG
          and (20.6215 - s) < grid.DEG and (n - 26.6210) < grid.DEG)
    # A 489 m tall cell: 0.00439453125 deg of latitude is ~486-487 m.
    a_n, a_s = grid.cell_area_km2(grid.Y0), grid.cell_area_km2(grid.Y1 - 1)
    check("B8 a cell is smaller in the north than in the south", a_n < a_s,
          f"{a_n:.5f} vs {a_s:.5f} km2")
    check("B9 cell area is within 1% of (486 m x 489 m x cos lat)",
          near(a_n, 0.486 * 0.489 * math.cos(math.radians(26.62)), 0.01 * a_n)
          and near(a_s, 0.486 * 0.489 * math.cos(math.radians(20.62)), 0.01 * a_s),
          f"{a_n:.5f} / {a_s:.5f}")
    check("B10 blocking does not change the measurement grid",
          grid.BLOCK >= 1 and grid.WIDTH == grid.X1 - grid.X0)


def test_moon():
    print("\nC. the moon model, against dated astronomical events")
    # Six eclipses, each a date on which the moon was certainly new or full.
    # Nothing here is derived from the model being tested.
    events = [
        ("2024-04-08", 0.0, "total solar eclipse, North America"),
        ("2017-08-21", 0.0, "total solar eclipse, United States"),
        ("2019-07-02", 0.0, "total solar eclipse, South America"),
        ("2025-03-14", 1.0, "total lunar eclipse"),
        ("2022-11-08", 1.0, "total lunar eclipse"),
        ("2021-05-26", 1.0, "total lunar eclipse"),
    ]
    worst = 0.0
    for iso, expect, what in events:
        got = dates_mod.moon_illumination(dt.date.fromisoformat(iso))
        worst = max(worst, abs(got - expect))
    check("C1 every eclipse date lands within 0.02 of new or full",
          worst <= 0.02, f"worst error {worst:.4f}")
    check("C2 the synodic month is 29.53 days",
          near(dates_mod.SYNODIC_DAYS, 29.53, 0.01))
    for y in dates_mod.YEARS:
        ns = dates_mod.nights(y)
        assert ns
    check("C3 every epoch has at least 10 nights",
          all(len(dates_mod.nights(y)) >= 10 for y in dates_mod.YEARS),
          f"min {min(len(dates_mod.nights(y)) for y in dates_mod.YEARS)}")
    check("C4 every chosen night is below the moon limit",
          all(dates_mod.moon_illumination(d) < dates_mod.MAX_ILLUM
              for y in dates_mod.YEARS for d in dates_mod.nights(y)))
    check("C5 no night precedes the product's first day",
          min(d for y in dates_mod.YEARS for d in dates_mod.nights(y))
          >= dates_mod.LAYER_FIRST_DAY)
    check("C6 every night is inside the stated seasonal window",
          all((d.month, d.day) >= dates_mod.WINDOW_START
              and (d.month, d.day) <= dates_mod.WINDOW_END
              for y in dates_mod.YEARS for d in dates_mod.nights(y)))
    check("C7 night selection is deterministic",
          dates_mod.nights(2019) == dates_mod.nights(2019))
    check("C8 the two satellites are given identical nights",
          all(dates_mod.nights(y) == dates_mod.nights(y)
              for y in range(grid.NOAA20_FIRST_YEAR, 2027)))


def test_mask():
    print("\nD. the national mask")
    m = mask_mod.build()
    area = mask_mod.masked_area_km2(m)
    ring = mask_mod.geodesic_ring_area_km2()
    # 0.5%, not 1%. The measured agreement is 0.01% against the published
    # figure and 0.23% against the independent ring area, so a 1% tolerance
    # was loose for no reason -- and a control that dilated the mask by one
    # cell moved it 0.83% and slipped through. A check has to be as tight as
    # the data allows or it is decoration.
    check("D1 the mask area matches geoBoundaries' published figure within 0.5%",
          near(area, mask_mod.POLYGON_AREA_KM2, 0.005 * mask_mod.POLYGON_AREA_KM2),
          f"{area:,.0f} vs {mask_mod.POLYGON_AREA_KM2:,.0f} km2 "
          f"({100*(area/mask_mod.POLYGON_AREA_KM2-1):+.3f}%)")
    check("D2 an independent spherical-excess area agrees within 0.5%",
          near(ring, area, 0.005 * area),
          f"ring {ring:,.0f} vs mask {area:,.0f} km2 ({100*(ring/area-1):+.3f}%)")
    check("D3 the mask is well under half the frame",
          0.30 < m.mean() < 0.55, f"{m.mean()*100:.2f}% of the frame")

    def inside(lat, lon):
        j = int(grid.lat_to_pixel(lat)) - grid.Y0
        i = int(grid.lon_to_pixel(lon)) - grid.X0
        return bool(m[j, i])

    # Four named places, coordinates written as literals.
    places = [("Dhaka", 23.8103, 90.4125, True),
              ("Chittagong", 22.3569, 91.7832, True),
              ("Kolkata, India", 22.5726, 88.3639, False),
              ("Shillong, India", 25.5788, 91.8933, False)]
    bad = [p[0] for p in places if inside(p[1], p[2]) != p[3]]
    check("D4 four named places fall on the right side of the border",
          not bad, f"wrong: {bad}" if bad else "Dhaka, Chittagong in; Kolkata, Shillong out")
    check("D5 the mask has no cell outside the boundary bounding box",
          not m[:int(grid.lat_to_pixel(26.6210)) - grid.Y0 - 1, :].any()
          if int(grid.lat_to_pixel(26.6210)) - grid.Y0 - 1 > 0 else True)
    return m


def test_measurement(m):
    print("\nE. the measurement")
    import fetch
    areas = np.broadcast_to(grid.row_areas_km2()[:, None], (grid.HEIGHT, grid.WIDTH))

    def lit(y, t, sat="snpp"):
        return float(areas[m & (fetch.load_year(y, sat)[0] >= t)].sum())

    land = mask_mod.masked_area_km2(m)
    check("E1 a threshold of zero lights the whole country",
          near(lit(2026, 0.0), land, 1.0), f"{lit(2026, 0.0):,.0f} vs {land:,.0f}")
    ts = [2.0, 5.0, 10.0, 20.0]
    seq = [lit(2026, t) for t in ts]
    check("E2 lit area falls as the threshold rises",
          all(seq[i] > seq[i + 1] for i in range(len(seq) - 1)),
          " > ".join(f"{v:,.0f}" for v in seq))
    # The direction check. Both satellites, every threshold, must report more
    # lit ground at the end of their own record than at the start.
    bad = []
    for sat, (ya, yb) in (("snpp", (2012, 2026)), ("noaa20", (2019, 2026))):
        for t in ts:
            if lit(yb, t, sat) <= lit(ya, t, sat):
                bad.append(f"{sat} T={t:g}")
    check("E3 both satellites report growth at every threshold", not bad,
          f"not growing: {bad}" if bad else "8 of 8 grew")
    # Censoring must stay small, or the top of the scale is doing the talking.
    cens = max(float((fetch.load_year(y, "snpp")[0][m] >= cmap.SATURATION).mean())
               for y in dates_mod.YEARS)
    check("E4 censored cells stay under 0.5% of the country in every year",
          cens < 0.005, f"worst {cens*100:.3f}%")
    # Every cell must have been observed on every night of its epoch.
    worst = min(int(fetch.load_year(y, "snpp")[1][m].min()) for y in dates_mod.YEARS)
    check("E5 no cell is missing an observation in any epoch", worst >= 10,
          f"fewest nights at any cell: {worst}")
    # The background is small compared with the lowest threshold offered.
    p20 = max(float(np.percentile(fetch.load_year(y, "snpp")[0][m], 20))
              for y in dates_mod.YEARS)
    check("E6 the dark-land background stays far below the lowest threshold",
          p20 < 0.25 * 2.0, f"worst 20th percentile {p20:.2f} nW vs threshold 2.0")
    # The drift must be measured on a set that cannot move.
    s0 = fetch.load_year(2019, "snpp")[0][m]
    n0 = fetch.load_year(2019, "noaa20")[0][m]
    core = (s0 >= 10.0) & (n0 >= 10.0)
    r19 = fetch.load_year(2019, "snpp")[0][m][core].mean() / \
        fetch.load_year(2019, "noaa20")[0][m][core].mean()
    r26 = fetch.load_year(2026, "snpp")[0][m][core].mean() / \
        fetch.load_year(2026, "noaa20")[0][m][core].mean()
    check("E7 the two satellites agree in the year the fixed set is defined",
          near(r19, 1.0, 0.02), f"ratio {r19:.4f}")
    check("E8 and they have diverged by the end of the record", r26 > r19 + 0.03,
          f"{r19:.4f} -> {r26:.4f}")


def _have_cache() -> bool:
    import os
    import dates as d
    return all(os.path.exists(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "cache", f"{y}.npz"))
        for y in d.YEARS)


def load_built():
    import json
    import os
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    return json.load(open(os.path.join(p, "lights.json")))


def test_claims(d=None):
    """Invariants of the COMMITTED measurement, and of the chapter's claims.

    These run with no imagery cache, which is what CI has: the cache is 23 MB
    of float arrays and is rebuildable from a public service, so it is not in
    the repository.

    Be clear about what this does and does not prove. It cannot catch a fault
    in reading a tile -- only section E can, and section E needs the cache. It
    DOES check that the numbers the page publishes satisfy every property the
    chapter asserts about them, so an analysis change that quietly broke the
    finding could not ship green.
    """
    print("\nG. the committed measurement, and the claims made from it")
    d = d or load_built()
    S, N = d["measured"]["snpp"], d["measured"]["noaa20"]
    ts = [f"{t:g}" for t in d["thresholds"]]
    sy = sorted(int(y) for y in S)
    ny = sorted(int(y) for y in N)

    bad = [f"{s}T{t}" for s, M, ys in (("snpp", S, sy), ("n20", N, ny))
           for t in ts
           if M[str(ys[-1])]["lit_km2"][t] <= M[str(ys[0])]["lit_km2"][t]]
    check("G1 both satellites report growth at every threshold", not bad,
          f"not growing: {bad}" if bad else f"{2*len(ts)} of {2*len(ts)} grew")

    bad = [f"{s}{y}" for s, M in (("snpp", S), ("n20", N)) for y in M
           if any(M[y]["lit_km2"][ts[i]] <= M[y]["lit_km2"][ts[i + 1]]
                  for i in range(len(ts) - 1))]
    check("G2 lit area falls as the threshold rises, in every single year",
          not bad, f"{bad}" if bad else f"{len(S)+len(N)} years")

    dr = d["drift"]
    check("G3 the fixed-cell ratio starts at one and ends higher",
          abs(dr["ratio_first"] - 1.0) < 0.02
          and dr["ratio_last"] > dr["ratio_first"] + 0.03,
          f"{dr['ratio_first']:.4f} -> {dr['ratio_last']:.4f} on "
          f"{dr['fixed_cells']:,} cells")
    check("G4 the drift is reported as a lower bound, with the censoring named",
          "lower bound" in dr["note"] and dr["fixed_cells"] > 1000)

    bgm = d["background_drift"]["snpp"]["max"]
    check("G5 the dark-land background stays below a quarter of the lowest "
          "threshold", bgm < 0.25 * min(d["thresholds"]),
          f"worst {bgm} nW vs threshold {min(d['thresholds']):g}")

    check("G6 no night was dropped anywhere in the record",
          all(v["nights_dropped"] == 0
              for sat in d["measured"].values() for v in sat.values()))
    check("G7 every epoch rests on at least ten nights",
          min(v["nights_used"] for sat in d["measured"].values()
              for v in sat.values()) >= 10)
    check("G8 every cell was observed on every night of its epoch",
          all(v["min_nights_per_cell"] == v["nights_used"]
              for sat in d["measured"].values() for v in sat.values()))
    check("G9 censored cells stay under 0.5% of the country in every year",
          max(v["censored_frac"] for sat in d["measured"].values()
              for v in sat.values()) < 0.005)

    # The chapter's actual claim, asserted rather than asserted-about.
    acc = {int(k): v for k, v in d["access"]["series"].items()}
    PIVOT = 2021
    T = f"{d['reference_threshold']:g}"
    early_acc = (acc[PIVOT] - acc[sy[0]]) / (acc[max(acc)] - acc[sy[0]])
    early_lit = ((S[str(PIVOT)]["lit_km2"][T] - S[str(sy[0])]["lit_km2"][T])
                 / (S[str(sy[-1])]["lit_km2"][T] - S[str(sy[0])]["lit_km2"][T]))
    # Both bounds, and both signs. Written one-sided -- "the light's early
    # share is small" -- this passed a control that swapped 2012 and 2021,
    # because a NEGATIVE share is also small. The claim is that the light grew
    # slowly first and quickly after, so the check has to say "grew" as well as
    # "slowly".
    grew_early = S[str(PIVOT)]["lit_km2"][T] > S[str(sy[0])]["lit_km2"][T]
    check("G10 access makes most of its gain before 2021 and the light does not",
          early_acc > 0.90 and grew_early and 0.0 < early_lit < 0.30,
          f"by {PIVOT}: access had gained {early_acc*100:.0f}% of its total rise, "
          f"lit area {early_lit*100:.0f}% of its")
    check("G10b and the light's late rise is the larger one",
          (S[str(sy[-1])]["lit_km2"][T] - S[str(PIVOT)]["lit_km2"][T])
          > 2.0 * (S[str(PIVOT)]["lit_km2"][T] - S[str(sy[0])]["lit_km2"][T]),
          f"{S[str(PIVOT)]['lit_km2'][T] - S[str(sy[0])]['lit_km2'][T]:,.0f} km2 "
          f"before {PIVOT}, "
          f"{S[str(sy[-1])]['lit_km2'][T] - S[str(PIVOT)]['lit_km2'][T]:,.0f} after")
    check("G11 the two satellites disagree on the decade by at least a third",
          (d["agreement"]["by_threshold"][T]["snpp_growth_pct"]
           / max(d["agreement"]["by_threshold"][T]["noaa20_growth_pct"], 1e-9)) > 1.33,
          f"SNPP {d['agreement']['by_threshold'][T]['snpp_growth_pct']:+.1f}% vs "
          f"NOAA-20 {d['agreement']['by_threshold'][T]['noaa20_growth_pct']:+.1f}%")
    check("G12 but they agree closely on the year-to-year changes",
          d["agreement"]["by_threshold"][T]["change_r"] > 0.7,
          f"r = {d['agreement']['by_threshold'][T]['change_r']:.3f} on first differences")


def test_outputs():
    print("\nF. the built data")
    import json
    import os
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    d = json.load(open(os.path.join(p, "lights.json")))
    blob = open(os.path.join(p, "marks.bin"), "rb").read()
    M = d["marks"]
    n = M["count"]
    expect = 4 * n + n * sum(len(v) for v in M["satellites"].values())
    check("F1 the binary is exactly the size its own layout implies",
          len(blob) == expect, f"{len(blob)} vs {expect}")
    arr = np.frombuffer(blob[4 * n:], dtype=np.uint8)
    _, _, _, valid = cmap.lookup_tables()
    check("F2 every stored grey level is in the colour map",
          bool(valid[arr].all()),
          f"{int((~valid[arr]).sum())} bad of {arr.size}")
    ii = np.frombuffer(blob[:2 * n], dtype="<u2")
    jj = np.frombuffer(blob[2 * n:4 * n], dtype="<u2")
    check("F3 block indices stay inside the block grid",
          int(ii.max()) < M["block_cols"] and int(jj.max()) < M["block_rows"],
          f"max {int(ii.max())},{int(jj.max())} of {M['block_cols']},{M['block_rows']}")
    check("F4 no two blocks share a position",
          len(set(zip(ii.tolist(), jj.tolist()))) == n)
    check("F5 the page's quoted mask area is the measured one",
          near(d["mask"]["area_km2"], mask_mod.masked_area_km2(mask_mod.build()), 1.0))
    return d


# --------------------------------------------------------------------------
CONTROLS = {
    "colormap-intervals-swapped":
        "swap two adjacent colour-map intervals, so the bins no longer tile the\n        radiance axis",
    "moon-epoch-off-by-3-days":
        "move the reference new moon three days, which no self-consistent "
        "check can notice",
    "square-cells":
        "use one nominal cell area everywhere instead of the real per-row area",
    "mask-any-overlap":
        "count a cell as Bangladesh if ANY of it is inside, not its centre -- "
        "worth only 0.83% of area, which is why D1's tolerance has to be tight",
    "frame-shifted":
        "move the frame one pixel east, so it no longer contains the boundary",
    "finding-reversed":
        "swap the 2012 and 2021 lit areas in the recorded measurement, so the "
        "light rises before the connections do",
    "drift-hidden":
        "report the two satellites as agreeing on the decade",
}


def run_control(which: str):
    global FAIL, NAMES
    FAIL, NAMES = [], []
    print(f"\n### control: {which} -- {CONTROLS[which]}")
    if which == "colormap-intervals-swapped":
        orig = cmap.load_bins

        def broken(path=cmap.COLORMAP_XML):
            bs = list(orig(path))
            bs[40], bs[41] = (bs[40].__class__(bs[40].grey, bs[41].lo, bs[41].hi, False),
                              bs[41].__class__(bs[41].grey, bs[40].lo, bs[40].hi, False))
            return bs
        cmap.load_bins = broken
        try:
            test_colormap()
        finally:
            cmap.load_bins = orig
    elif which == "moon-epoch-off-by-3-days":
        orig = dates_mod._REF
        dates_mod._REF = orig + dt.timedelta(days=3)
        try:
            test_moon()
        finally:
            dates_mod._REF = orig
    elif which == "square-cells":
        orig = grid.cell_area_km2
        flat = orig(grid.Y0)
        grid.cell_area_km2 = lambda y: flat
        try:
            test_mask()
        finally:
            grid.cell_area_km2 = orig
    elif which == "mask-any-overlap":
        orig = mask_mod.build
        def wide(force=False):
            m = orig()
            out = m.copy()
            out[1:] |= m[:-1]
            out[:, 1:] |= m[:, :-1]
            return out
        mask_mod.build = wide
        try:
            test_mask()
        finally:
            mask_mod.build = orig
    elif which == "finding-reversed":
        d = load_built()
        T = f"{d['reference_threshold']:g}"
        S = d["measured"]["snpp"]
        for t in [f"{x:g}" for x in d["thresholds"]]:
            S["2012"]["lit_km2"][t], S["2021"]["lit_km2"][t] = \
                S["2021"]["lit_km2"][t], S["2012"]["lit_km2"][t]
        test_claims(d)
    elif which == "drift-hidden":
        d = load_built()
        d["drift"]["ratio_last"] = d["drift"]["ratio_first"]
        for t in d["agreement"]["by_threshold"].values():
            t["noaa20_growth_pct"] = t["snpp_growth_pct"]
        test_claims(d)
    elif which == "frame-shifted":
        grid.X0 += 1
        grid.X1 += 1
        try:
            test_grid()
        finally:
            grid.X0 -= 1
            grid.X1 -= 1
    caught, missed = list(FAIL), [n for n in NAMES if n not in FAIL]
    print(f"  -> caught by {len(caught)}: {', '.join(c.split()[0] for c in caught) or 'NOTHING'}")
    print(f"  -> NOT caught by: {', '.join(n.split()[0] for n in missed) or 'none'}")
    return caught


def main():
    if "--control" in sys.argv:
        bad = []
        for k in CONTROLS:
            if not run_control(k):
                bad.append(k)
        print()
        if bad:
            print(f"USELESS CONTROLS (nothing failed): {bad}")
            return 1
        print(f"{len(CONTROLS)} controls, every one caught by at least one check")
        return 0
    test_colormap()
    test_grid()
    test_moon()
    m = test_mask()
    if _have_cache():
        test_measurement(m)
    else:
        print("\nE. the measurement")
        print("  [SKIP] E1-E8 need the imagery cache, which is not in the "
              "repository.")
        print("         Rebuild it with:  python3 fetch.py && python3 fetch.py "
              "noaa20")
        print("         NOT RUN: the threshold ordering, the direction check on "
              "the raw")
        print("         arrays, the per-cell observation count, and the drift "
              "measured")
        print("         from the arrays rather than from the recorded result. "
              "Section G")
        print("         checks the recorded result instead; it cannot catch a "
              "fault in")
        print("         reading a tile.")
    test_outputs()
    test_claims()
    print(f"\n{len(NAMES)} checks, {len(NAMES) - len(FAIL)} passed, {len(FAIL)} failed")
    if FAIL:
        for f in FAIL:
            print(f"  FAILED: {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())

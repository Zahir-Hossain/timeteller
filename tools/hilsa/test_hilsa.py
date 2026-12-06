#!/usr/bin/env python3
"""Checks on the hilsa pipeline, each with a control that must break it.

Run: python3 tools/hilsa/test_hilsa.py

A check that cannot fail proves nothing, so every check here is run again
against a deliberately broken pipeline, and the run exits non-zero if a check
fails on the real one OR if a control slips past every check. The report names,
for each control, which checks it did NOT disturb.

Nothing here touches the network or the 100 MB imagery cache. The geometry is
exercised on synthetic rasters built in the test, and the committed
data/hilsa.json and data/marks.bin are checked for their own invariants.
"""
import json
import math
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grid                      # noqa: E402
import measure as M              # noqa: E402
import sanctuaries as S          # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")


# ---------------------------------------------------------------- fixtures
def synth_river(n=240, w=3, pond=True):
    """A sinuous river three cells wide, with a pond beside it across land.

    The river's true centreline length is known exactly, so the construction's
    measured length can be checked against a number it was never given.
    """
    a = np.zeros((n, n), bool)
    pts = []
    for i in range(20, n - 20):
        c = int(n / 2 + 28 * math.sin(i / 26.0))
        pts.append((i, c))
        a[i, c - w:c + w + 1] = True
    if pond:                               # 18 cells of land away from the river
        a[n // 2 - 6:n // 2 + 6, 8:20] = True
    length = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                 for i in range(len(pts) - 1)) * M.CELL_KM
    return a, pts[0], pts[-1], length


def fake_sanctuary(a, b):
    """A sanctuary whose two limits are given as grid cells, for the synthetic
    rasters. lonlat_to_cell is stubbed by the caller."""
    return dict(key="synth", geometry="reach", length_km=0,
                points=[("A", 0.0, 0.0), ("B", 1.0, 1.0)])


class StubCells:
    """Make grid.lonlat_to_cell return fixed cells, so the construction can be
    exercised on a synthetic raster without inventing a projection for it."""
    def __init__(self, a, b):
        self.map = {(0.0, 0.0): a, (1.0, 1.0): b}
        self.old = None

    def __enter__(self):
        self.old = grid.lonlat_to_cell
        grid.lonlat_to_cell = lambda lon, lat: self.map[(lon, lat)]

    def __exit__(self, *e):
        grid.lonlat_to_cell = self.old


# ------------------------------------------------------------------ checks
def c_phase():
    """the measurement grid sits on the Collection 2 phase

    The literal 15 is written out here on purpose. The first version of this
    check compared the frame against grid.PHASE -- the constant it exists to
    verify -- so setting PHASE to zero moved the grid AND the expectation
    together and the check sailed through. A check that reads its own answer
    out of the thing under test is not a check.
    """
    x0, y0, x1, y1, nc, nr = grid.frame()
    return all(v % 30.0 == 15.0 for v in (x0, y0, x1, y1))


def c_dm():
    """degrees and decimal minutes convert as minutes, not as hundredths"""
    return (abs(S.dm(90, 37.12) - 90.618666) < 1e-5
            and abs(S.dm(22, 5.10) - 22.085) < 1e-6
            and S.dm(90, 30.0) == 90.5)


def c_endpoints_in_frame():
    """every published limit falls inside the measurement frame"""
    _, _, _, _, nc, nr = grid.frame()
    for s in S.SANCTUARIES:
        for _, lon, lat in s["points"]:
            r, c = grid.lonlat_to_cell(lon, lat)
            if not (0 <= r < nr and 0 <= c < nc):
                return False
    return True


def c_window_wraps():
    """a closure that crosses the new year includes December AND January"""
    import datetime as dt
    doy = lambda mm, dd: dt.date(2025, mm, dd).timetuple().tm_yday
    w = lambda mm, dd: S.day_in_window(doy(mm, dd), "11-01", "01-31", 2025)
    nw = lambda mm, dd: S.day_in_window(doy(mm, dd), "03-01", "04-30", 2025)
    return (w(12, 15) and w(1, 31) and w(11, 1) and not w(2, 1) and not w(6, 15)
            and nw(3, 1) and nw(4, 30) and not nw(5, 1) and not nw(12, 15))


def c_closure_days():
    """March-April is 61 days and November-January is 92"""
    got = {s["key"]: S.closure_days(s, 2025) for s in S.SANCTUARIES}
    return (got["meghna"] == 61 and got["tetulia"] == 61 and got["padma"] == 61
            and got["shahbazpur"] == 61 and got["andharmanik"] == 92)


def c_calendar_identity():
    """the days-all-open count is the year minus the union of the windows"""
    n = 365
    closed = set()
    for s in S.SANCTUARIES:
        closed |= {d for d in range(1, n + 1)
                   if any(S.day_in_window(d, a, b, 2025) for a, b in s["windows"])}
    allopen = sum(1 for d in range(1, n + 1)
                  if not any(any(S.day_in_window(d, a, b, 2025) for a, b in s["windows"])
                             for s in S.SANCTUARIES))
    allclosed = sum(1 for d in range(1, n + 1)
                    if all(any(S.day_in_window(d, a, b, 2025) for a, b in s["windows"])
                           for s in S.SANCTUARIES))
    return allopen == n - len(closed) and allopen == 212 and allclosed == 0


def c_length_is_the_polyline():
    """the reach length is the route's own length, not its cost integral

    This is the regression guard for the defect that produced a 163 km reach
    where the law says 100: find_costs integrates the COST array, so every
    land cell a route crosses adds LAND_COST to a number then read as a
    distance. The synthetic river here has a deliberate gap in it, so the two
    statistics differ by a lot, and only one of them is the length.
    """
    a, p0, p1, true_km = synth_river()
    a[117:122, :] = False                  # sever it: the route must cross land
    with StubCells(p0, p1):
        _, inf = M.reach_cells(a, fake_sanctuary(p0, p1), 1.0)
    return (abs(inf["along_water_km"] - true_km) / true_km < 0.10
            and inf["cost_distance_km"] > inf["along_water_km"] * 1.5
            and inf["land_fraction_on_route"] > 0)


def c_pond_excluded():
    """a pond beside the river, across land, is not in the sanctuary"""
    a, p0, p1, _ = synth_river()
    n = a.shape[0]
    with StubCells(p0, p1):
        sel, _ = M.reach_cells(a, fake_sanctuary(p0, p1), 4.0)
    pond = np.zeros_like(a)
    pond[n // 2 - 6:n // 2 + 6, 8:20] = True
    # the pond is 4.0 km away in a straight line but LAND_COST km through water
    return sel.sum() > 0 and not (sel & pond).any()


def c_corridor_monotone():
    """a wider corridor never selects fewer cells"""
    a, p0, p1, _ = synth_river()
    got = []
    with StubCells(p0, p1):
        for r in (0.5, 1.0, 2.0, 4.0):
            sel, _ = M.reach_cells(a, fake_sanctuary(p0, p1), r)
            got.append(int(sel.sum()))
    return all(got[i] <= got[i + 1] for i in range(len(got) - 1)) and got[0] > 0


def c_reach_is_bounded_by_the_corridor():
    """no cell of the reach is further than the corridor from the route

    This is the guarantee the construction actually makes, and it is what
    stops a reach running the length of whatever open water its limit opens
    into. It is stated as the bound rather than as a shape because the earlier
    version of this check tested a square cut whose direction was estimated
    from the route's first kilometre -- and that estimate was the defect.
    """
    n = 200
    a = np.zeros((n, n), bool)
    a[20:120, 98:103] = True               # a channel
    a[120:190, 20:180] = True              # opening into a sea
    p0, p1 = (22, 100), (118, 100)
    R = 0.6                                # km, 20 cells: small against the sea
    with StubCells(p0, p1):
        sel, _ = M.reach_cells(a, fake_sanctuary(p0, p1), R)
    if not sel[22:118, 98:103].any():
        return False
    # every selected cell within R of the channel, measured as a plain
    # distance here because the synthetic route is a straight line
    ys, xs = np.nonzero(sel)
    far = (ys > 118 + R / M.CELL_KM + 2) | (np.abs(xs - 100) > R / M.CELL_KM + 4)
    sea = np.zeros_like(a); sea[120:190, 20:180] = True
    return not far.any() and (sel & sea).sum() < 0.25 * sea.sum()


def c_threshold_monotone():
    """a stricter water threshold never finds more water"""
    rng = np.random.default_rng(7)
    m = rng.uniform(-1, 1, (300, 300)).astype(np.float32)
    m[rng.random((300, 300)) < 0.1] = np.nan
    got = [int(M.water_mask(m, t).sum()) for t in sorted(M.THRESHOLDS)]
    return all(got[i] >= got[i + 1] for i in range(len(got) - 1))


def c_nan_is_not_water():
    """an invalid cell is not water at any threshold, including negative ones

    Collection 2 fill is DN 0, which the Level-2 scaling maps to -0.2 in every
    band and so to an MNDWI of exactly 0.0. A mask tested only at a positive
    threshold would never notice.
    """
    m = np.full((8, 8), np.nan, np.float32)
    return not any(M.water_mask(m, t).any() for t in (-0.9, -0.2, 0.0, 0.3))


def c_payload_round_trip():
    """the committed marks file decodes to what the committed json claims"""
    d = json.load(open(os.path.join(DATA, "hilsa.json")))
    raw = open(os.path.join(DATA, "marks.bin"), "rb").read()
    rec = struct.Struct("<HHBB")
    if len(raw) != d["marks"] * rec.size:
        return False
    nsanc = len(d["sanctuaries"])
    seen = set()
    for i in range(0, len(raw), rec.size):
        x, y, sid, rad = rec.unpack_from(raw, i)
        if sid > nsanc or (rad != 255 and rad >= len(d["radii_km"])):
            return False
        if x >= d["frame"]["nb_col"] or y >= d["frame"]["nb_row"]:
            return False
        if (x, y) in seen:
            return False
        seen.add((x, y))
        if sid == 0 and rad != 255:
            return False
    return True


def c_published_lengths_agree():
    """each constructed reach is within half of the length the law states

    A loose bound on purpose. The construction is never told the published
    length, so this is an independent check that the route followed the right
    channel, not a target anything was tuned to.
    """
    d = json.load(open(os.path.join(DATA, "hilsa.json")))
    for s in d["sanctuaries"]:
        ml = s["measured_length_km"]
        if ml is None:
            continue
        if not (0.5 <= ml / s["published_length_km"] <= 1.5):
            return False
    return True


def c_sensitivity_monotone():
    """in the committed table, a wider corridor never protects less"""
    d = json.load(open(os.path.join(DATA, "hilsa.json")))
    for t in d["thresholds"]:
        row = [next(x["protected_km2"] for x in d["sensitivity"]
                    if x["threshold"] == t and x["radius_km"] == r)
               for r in d["radii_km"]]
        if any(row[i] > row[i + 1] + 1e-6 for i in range(len(row) - 1)):
            return False
    return True


def c_unmapped_is_blank():
    """the sanctuary with no published coordinates carries no geometry"""
    d = json.load(open(os.path.join(DATA, "hilsa.json")))
    if not d["unmapped"]:
        return False
    for u in d["unmapped"]:
        if u["points"] or u["geometry"] or u["windows"] or u["window_text"]:
            return False
        if not u.get("why_not_drawn"):
            return False
    keys = {s["key"] for s in d["sanctuaries"]}
    return all(u["key"] not in keys for u in d["unmapped"])


CHECKS = [
    ("grid sits on the Collection 2 phase", c_phase),
    ("degrees and decimal minutes are minutes", c_dm),
    ("every published limit is inside the frame", c_endpoints_in_frame),
    ("a closure crossing the new year wraps", c_window_wraps),
    ("March-April is 61 days, November-January 92", c_closure_days),
    ("the all-open count is the year minus the union", c_calendar_identity),
    ("reach length is the polyline, not the cost", c_length_is_the_polyline),
    ("a pond across land is not in the sanctuary", c_pond_excluded),
    ("a wider corridor never selects fewer cells", c_corridor_monotone),
    ("the reach is bounded by the corridor", c_reach_is_bounded_by_the_corridor),
    ("a stricter threshold never finds more water", c_threshold_monotone),
    ("an invalid cell is not water at any threshold", c_nan_is_not_water),
    ("the marks file matches the json", c_payload_round_trip),
    ("constructed lengths agree with the law", c_published_lengths_agree),
    ("a wider corridor never protects less", c_sensitivity_monotone),
    ("the undrawn sanctuary carries no geometry", c_unmapped_is_blank),
]


# ---------------------------------------------------------------- controls
def _break_phase():
    old = grid.PHASE
    grid.PHASE = 0.0
    return lambda: setattr(grid, "PHASE", old)


def _break_dm():
    old = S.dm
    S.dm = lambda d, m: d + m / 100.0
    return lambda: setattr(S, "dm", old)


def _break_wrap():
    old = S.day_in_window

    def bad(doy, start, end, year=2025):
        import datetime as dt
        s = dt.date(year, int(start[:2]), int(start[3:])).timetuple().tm_yday
        e = dt.date(year, int(end[:2]), int(end[3:])).timetuple().tm_yday
        return s <= doy <= e            # the wrap case, dropped
    S.day_in_window = bad
    return lambda: setattr(S, "day_in_window", old)


def _break_length_statistic():
    """report the cost integral as the length, the original defect"""
    old = M.reach_cells

    def bad(water, sanc, radius_km):
        sel, inf = old(water, sanc, radius_km)
        if inf.get("cost_distance_km") is not None:
            inf["along_water_km"] = inf["cost_distance_km"]
        return sel, inf
    M.reach_cells = bad
    return lambda: setattr(M, "reach_cells", old)


def _break_land_cost():
    """land is nearly free, so the corridor leaks across fields"""
    old = M.LAND_COST
    M.LAND_COST = 1.02
    return lambda: setattr(M, "LAND_COST", old)


def _break_payload():
    """claim one more mark than the file holds"""
    p = os.path.join(DATA, "hilsa.json")
    orig = open(p).read()
    d = json.loads(orig)
    d["marks"] += 1
    open(p, "w").write(json.dumps(d))
    return lambda: open(p, "w").write(orig)


def _break_frame():
    old = grid.FRAME_LONLAT
    grid.FRAME_LONLAT = (90.30, 22.50, 90.60, 23.00)      # too small to hold them
    return lambda: setattr(grid, "FRAME_LONLAT", old)


def _break_corridor_sense():
    """the corridor test inverted, so a wider setting selects less"""
    old = M.reach_cells

    def bad(water, sanc, radius_km):
        sel, inf = old(water, sanc, radius_km)
        other, _ = old(water, sanc, max(M.RADII_KM) + 1.0)
        return (other & ~sel) if sanc["geometry"] != "polygon" else sel, inf
    M.reach_cells = bad
    return lambda: setattr(M, "reach_cells", old)


def _break_nan_is_water():
    old = M.water_mask
    M.water_mask = lambda m, thr: np.nan_to_num(m, nan=9.0) > thr
    return lambda: setattr(M, "water_mask", old)


def _break_threshold_sense():
    old = M.water_mask
    M.water_mask = lambda m, thr: np.nan_to_num(m, nan=-9.0) > -thr
    return lambda: setattr(M, "water_mask", old)


def _break_json_length():
    p = os.path.join(DATA, "hilsa.json")
    orig = open(p).read()
    d = json.loads(orig)
    for s_ in d["sanctuaries"]:
        if s_["measured_length_km"]:
            s_["measured_length_km"] *= 4.0
            break
    open(p, "w").write(json.dumps(d))
    return lambda: open(p, "w").write(orig)


def _break_json_sensitivity():
    p = os.path.join(DATA, "hilsa.json")
    orig = open(p).read()
    d = json.loads(orig)
    wide = max(d["radii_km"])
    for x in d["sensitivity"]:
        if x["radius_km"] == wide:
            x["protected_km2"] = 0.0
    open(p, "w").write(json.dumps(d))
    return lambda: open(p, "w").write(orig)


def _break_unmapped():
    p = os.path.join(DATA, "hilsa.json")
    orig = open(p).read()
    d = json.loads(orig)
    d["unmapped"][0]["points"] = [dict(name="guessed", lon=90.4, lat=22.8)]
    d["unmapped"][0]["window_text"] = "March-April"
    open(p, "w").write(json.dumps(d))
    return lambda: open(p, "w").write(orig)


CONTROLS = [
    ("grid phase set to zero", _break_phase),
    ("the frame shrunk below the limits", _break_frame),
    ("decimal minutes read as hundredths", _break_dm),
    ("the year-crossing window not wrapped", _break_wrap),
    ("cost integral reported as the length", _break_length_statistic),
    ("land made almost as cheap as water", _break_land_cost),
    ("the json claims one mark too many", _break_payload),
    ("the corridor test inverted", _break_corridor_sense),
    ("an invalid cell treated as water", _break_nan_is_water),
    ("the threshold comparison sign flipped", _break_threshold_sense),
    ("a measured length inflated in the json", _break_json_length),
    ("the widest corridor zeroed in the json", _break_json_sensitivity),
    ("the undrawn sanctuary given a guessed point", _break_unmapped),
]


def run_all():
    return {name: bool(fn()) for name, fn in CHECKS}


def main():
    print("Hilsa pipeline checks\n")
    base = {}
    for name, fn in CHECKS:
        try:
            base[name] = bool(fn())
        except Exception as e:                     # a check that throws has failed
            base[name] = False
            print(f"  EXC  {name}: {type(e).__name__}: {e}")

    missed, blindspots = [], {}
    for cname, mk in CONTROLS:
        undo = mk()
        try:
            got = {}
            for name, fn in CHECKS:
                try:
                    got[name] = bool(fn())
                except Exception:
                    got[name] = False
        finally:
            undo()
        broke = [n for n in base if base[n] and not got[n]]
        blind = [n for n in base if base[n] and got[n]]
        blindspots[cname] = (broke, blind)
        if not broke:
            missed.append(cname)

    caught = {}
    for cname, (broke, _) in blindspots.items():
        for n in broke:
            caught.setdefault(n, []).append(cname)
    for name, _ in CHECKS:
        tag = "ok  " if base[name] else "FAIL"
        note = (f"  [caught: {', '.join(caught[name])}]" if name in caught
                else "  [no control breaks this one]")
        print(f"  {tag} {name}{note}")

    print()
    for cname, (broke, blind) in blindspots.items():
        print(f"  control {cname}:")
        print(f"      breaks       [{', '.join(broke) or 'NOTHING'}]")
        print(f"      blind to     [{', '.join(blind)}]")

    nfail = sum(1 for v in base.values() if not v)
    print(f"\n{len(base)} checks, {len(base)-nfail} passed")
    print("failures:", ", ".join(n for n in base if not base[n]) or "none")
    print("controls nothing noticed:", ", ".join(missed) or "none")
    return 1 if (nfail or missed) else 0


if __name__ == "__main__":
    sys.exit(main())

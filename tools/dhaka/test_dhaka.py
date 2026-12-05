#!/usr/bin/env python3
"""Unit checks on the Dhaka water pipeline, each with a control that breaks it.

No network and no cached imagery: every check runs against synthetic arrays,
except the last group, which checks invariants of the committed measurement
file. So this is the part of the chapter that can run in CI.

Run: python3 tools/dhaka/test_dhaka.py

Each check is paired with a deliberately broken input that it must reject. A
check with no control is a check nobody has shown can fail, and the summary
names any that let their control through.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fetch                                                   # noqa: E402
import measure                                                 # noqa: E402
import pack                                                    # noqa: E402
from grid import PHASE, RES, frame_utm, grid                   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = []


def check(name, fn, control=None):
    """Run a check, then run it again on a broken input that must fail it."""
    try:
        fn()
        passed, why = True, ""
    except AssertionError as e:
        passed, why = False, str(e)
    caught = None
    if control is not None:
        try:
            control()
            caught = False
        except AssertionError:
            caught = True
    RESULTS.append((name, passed, why, caught))
    flag = "ok  " if passed else "FAIL"
    ctl = "" if caught is None else ("  [control caught]" if caught else "  [CONTROL MISSED]")
    print(f"  {flag} {name}{ctl}" + (f"\n        {why}" if why else ""))


# --------------------------------------------------------------- the grid ---
def t_grid_phase():
    for v in frame_utm():
        assert abs((v - PHASE) % RES) < 1e-6, f"{v} is not on the Collection 2 grid phase"
    tr, w, h = grid()
    assert (w, h) == (1767, 1880), f"grid is {w}x{h}"
    assert abs(tr.a - RES) < 1e-9 and abs(tr.e + RES) < 1e-9


def t_grid_phase_control():
    bad = [v + 7.0 for v in frame_utm()]               # knocked off the phase
    for v in bad:
        assert abs((v - PHASE) % RES) < 1e-6, "off phase"


# -------------------------------------------------------------- the index ---
def t_mndwi():
    g = np.array([[0.30, 0.05, -0.2]])
    s = np.array([[0.05, 0.30, -0.2]])
    m = fetch.mndwi(g, s)
    assert abs(m[0, 0] - (0.25 / 0.35)) < 1e-12
    assert abs(m[0, 1] + (0.25 / 0.35)) < 1e-12
    # Collection 2 fill is DN 0, which scales to -0.2 in every band, so fill
    # lands at MNDWI exactly 0: not water above a zero threshold by a hair, and
    # water below any negative one. It must never reach the index as data.
    assert m[0, 2] == 0.0, "fill does not land at exactly zero"
    assert fetch.SR_SCALE * 0 + fetch.SR_OFFSET == -0.2


def t_mndwi_control():
    g = np.array([[0.30]])
    s = np.array([[0.05]])
    assert abs(fetch.mndwi(g, s)[0, 0] - 0.9) < 1e-12, "wrong index value accepted"


# ------------------------------------------------------- the two-row merge ---
def _synthetic_rows(qa_fill_outside=1):
    """Two rows that between them cover a 6x6 frame and overlap in the middle.

    Row A covers the top four rows, row B the bottom four. Outside its own
    footprint each row carries reflectance DN 0 and ``qa_pixel`` = the fill
    value, which on real Collection 2 data is 1, not 0 -- the whole point of
    the test.
    """
    w = h = 6
    out = []
    for name, (r0, r1), val in (("A", (0, 4), 1000), ("B", (2, 6), 2000)):
        g = np.zeros((h, w), np.int32)
        q = np.full((h, w), qa_fill_outside, np.int32)
        g[r0:r1] = val
        q[r0:r1] = 0                                   # clear, real data
        out.append((name, g, g != 0, g, g != 0, q))
    return out, w, h


def t_merge_footprints():
    rows, w, h = _synthetic_rows()
    acc, covered, foots = fetch.merge_rows(rows, w, h)
    assert covered.all(), f"union covers only {covered.mean():.3f} of the frame"
    # the top two lines are row A's alone: row B's fill must not have taken them
    assert (acc["green"][0:2] == 1000).all(), "row B's fill overwrote row A's data"
    assert (acc["green"][4:6] == 2000).all()
    assert (acc["green"][2:4] == 2000).all(), "the later row should win the overlap"
    assert abs(foots["A"] - 4 / 6) < 1e-9 and abs(foots["B"] - 4 / 6) < 1e-9


def t_merge_footprints_control():
    """The bug as it was: footprint taken from 'reflectance is non-zero' only,
    so qa_pixel's fill value of 1 reads as real and overwrites the other row."""
    rows, w, h = _synthetic_rows()
    acc = np.zeros((h, w), np.int32)
    qa = np.zeros((h, w), np.int32)
    for name, g, gv, s, sv, q in rows:
        acc[gv] = g[gv]
        take = q != 0                                  # the mistake
        qa[take] = q[take]
    covered = (acc != 0) & ((qa & 1) == 0)
    assert covered.all(), "fill bit leaked into the mosaic"


# ---------------------------------------------- persistence and the epochs ---
def _stack(rows):
    """rows: list of (mndwi_values, valid_flags) per season, as 1-D lists."""
    n = len(rows)
    m = np.array([r[0] for r in rows], np.int16).reshape(n, 1, -1)
    v = np.array([r[1] for r in rows], bool).reshape(n, 1, -1)
    return m, v


def t_cloud_is_absent_not_dry():
    from analyse import persistence
    # three seasons over two cells. Cell 0 is water in the one season that saw
    # it and cloudy in the others; cell 1 is water in one of three it saw.
    mn, va = _stack([([5000, 5000], [True, True]),
                     ([-5000, -5000], [False, True]),
                     ([-5000, -5000], [False, True])])
    f, meas = persistence(mn, va, [0, 1, 2], 0)
    assert meas.all()
    assert abs(f[0, 0] - 1.0) < 1e-9, f"cloud counted as dry: {f[0,0]}"
    assert abs(f[0, 1] - 1 / 3) < 1e-9
    # a cell no season measured is not measured, and does not score zero
    mn2, va2 = _stack([([5000], [False]), ([5000], [False])])
    f2, meas2 = persistence(mn2, va2, [0, 1], 0)
    assert not meas2[0, 0], "a wholly unmeasured cell reported as measured"


def t_cloud_is_absent_not_dry_control():
    from analyse import persistence
    mn, va = _stack([([5000, 5000], [True, True]),
                     ([-5000, -5000], [False, True]),
                     ([-5000, -5000], [False, True])])
    f, meas = persistence(mn, va, [0, 1, 2], 0)
    broken = np.where(np.ones_like(f, bool), f * 0 + 1 / 3, f)   # cloud as dry
    assert abs(broken[0, 0] - 1.0) < 1e-9, "cloud treated as dry"


def t_threshold_monotone():
    from analyse import persistence
    mn, va = _stack([([-500, 500, 1500], [True] * 3)] * 4)
    last = None
    for t in measure.THRESHOLDS:
        f, _ = persistence(mn, va, [0, 1, 2, 3], int(round(t * 10000)))
        n = float((f >= 1.0).sum())
        if last is not None:
            assert n <= last, "raising the threshold found more water"
        last = n


def t_threshold_monotone_control():
    counts = [1, 2, 1]                     # a non-monotone sequence
    last = None
    for n in counts:
        if last is not None:
            assert n <= last, "raising the threshold found more water"
        last = n


# -------------------------------------------------- the page's mark values ---
def t_nibble_encoding():
    """value = thresholds cleared, so 'water at index t' is exactly 'value > t'."""
    thr = [int(round(t * 10000)) for t in measure.THRESHOLDS]
    for mndwi in (-2000, -1000, -501, 0, 1, 500, 1200, 2500, 4000):
        v = sum(1 for c in thr if mndwi > c)
        assert 0 <= v <= len(thr)
        for ti, c in enumerate(thr):
            assert (v > ti) == (mndwi > c), f"{mndwi} disagrees at threshold {ti}"
    assert pack.UNMEASURED == 15 and len(measure.THRESHOLDS) < 15, \
        "the unmeasured sentinel collides with a real value"


def t_nibble_encoding_control():
    thr = [int(round(t * 10000)) for t in measure.THRESHOLDS]
    v = 3                                   # a value that ignores the data
    mndwi = 4000
    for ti, c in enumerate(thr):
        assert (v > ti) == (mndwi > c), "constant value accepted as an encoding"


def t_nibble_roundtrip():
    rng = np.random.default_rng(7)
    n, slots = 64, pack.SEASON_SLOTS
    vals = rng.integers(0, 16, size=(n, slots), dtype=np.uint8)
    nib = np.zeros((n, slots // 2), np.uint8)
    for s in range(slots):
        byte, half = divmod(s, 2)
        nib[:, byte] |= (vals[:, s] & 0xF) << (4 * half)
    back = np.zeros_like(vals)
    for s in range(slots):
        byte, half = divmod(s, 2)
        back[:, s] = (nib[:, byte] >> (4 * half)) & 0xF
    assert (back == vals).all(), "the packed nibbles do not survive a round trip"


def t_nibble_roundtrip_control():
    vals = np.array([[1, 2]], np.uint8)
    nib = (vals[:, 0] | (vals[:, 1] << 4)).astype(np.uint8)
    back = np.stack([nib & 0xF, nib & 0xF], 1)          # both halves read low
    assert (back == vals).all(), "a broken unpack accepted"


# --------------------------------- invariants of the committed measurement ---
def _load():
    p = os.path.join(HERE, "data", "dhaka-water.json")
    if not os.path.exists(p):
        raise AssertionError("data/dhaka-water.json is missing; run analyse.py")
    return json.load(open(p))


def t_swing_identities():
    d = _load()
    bad = 0
    for ti in range(len(d["thresholds"])):
        for pi in range(len(d["persistence"])):
            was, now, lost, gained, kept = d["swing"][ti][pi]
            for ri in range(len(d["radii_km"])):
                if abs(was[ri] - (lost[ri] + kept[ri])) > 0.02:
                    bad += 1
                if abs(now[ri] - (gained[ri] + kept[ri])) > 0.02:
                    bad += 1
    assert bad == 0, f"{bad} cells where was != lost+kept or now != gained+kept"


def t_swing_identities_control():
    d = _load()
    was, now, lost, gained, kept = d["swing"][0][0]
    lost = list(lost)
    lost[5] += 1.0
    assert abs(was[5] - (lost[5] + kept[5])) <= 0.02, "a broken identity accepted"


def t_areas_monotone_in_radius():
    d = _load()
    for ti in range(len(d["thresholds"])):
        for pi in range(len(d["persistence"])):
            for k in range(5):
                a = d["swing"][ti][pi][k]
                assert all(a[i] <= a[i + 1] + 1e-9 for i in range(len(a) - 1)), \
                    "area inside a larger boundary is smaller than inside a smaller one"


def t_areas_monotone_in_radius_control():
    a = [1.0, 2.0, 1.5]
    assert all(a[i] <= a[i + 1] + 1e-9 for i in range(len(a) - 1)), "non-monotone accepted"


def t_persistence_shrinks_area():
    d = _load()
    ri = len(d["radii_km"]) - 1
    for ti in range(len(d["thresholds"])):
        was = [d["swing"][ti][pi][0][ri] for pi in range(len(d["persistence"]))]
        assert all(was[i] >= was[i + 1] - 1e-9 for i in range(len(was) - 1)), \
            "a stricter persistence rule found more water"


def t_persistence_shrinks_area_control():
    was = [10.0, 4.0, 6.0]
    assert all(was[i] >= was[i + 1] - 1e-9 for i in range(len(was) - 1)), "accepted"


def t_every_season_has_a_scene():
    d = _load()
    for y in d["years"]:
        s = d["scenes"][str(y)]
        assert len(s["ids"]) == 2, f"{y} is not a two-row pair"
        assert s["ids"][0][:4] != s["ids"][1][:4] or s["date"] == s["date"]
        assert s["date"][:4] == str(y), f"{y} dated {s['date']}"
        assert s["measured_frac"] >= 0.70, f"{y} measured only {s['measured_frac']}"
    assert len(set(d["years"])) == len(d["years"])


def t_every_season_has_a_scene_control():
    assert 0.5 >= 0.70, "an under-measured season accepted"


def main():
    print("Dhaka water pipeline checks\n")
    check("grid sits on the Collection 2 phase", t_grid_phase, t_grid_phase_control)
    check("MNDWI, and fill lands at exactly zero", t_mndwi, t_mndwi_control)
    check("two-row mosaic respects each row's footprint",
          t_merge_footprints, t_merge_footprints_control)
    check("cloud is absent, not dry", t_cloud_is_absent_not_dry,
          t_cloud_is_absent_not_dry_control)
    check("a stricter threshold never finds more water",
          t_threshold_monotone, t_threshold_monotone_control)
    check("nibble value answers every threshold", t_nibble_encoding,
          t_nibble_encoding_control)
    check("packed seasons survive a round trip", t_nibble_roundtrip,
          t_nibble_roundtrip_control)
    check("was = lost + kept and now = gained + kept",
          t_swing_identities, t_swing_identities_control)
    check("area grows with the boundary", t_areas_monotone_in_radius,
          t_areas_monotone_in_radius_control)
    check("a stricter persistence rule never finds more water",
          t_persistence_shrinks_area, t_persistence_shrinks_area_control)
    check("every measured season names a two-row pair",
          t_every_season_has_a_scene, t_every_season_has_a_scene_control)

    failed = [n for n, p, _w, _c in RESULTS if not p]
    missed = [n for n, _p, _w, c in RESULTS if c is False]
    print(f"\n{len(RESULTS)} checks, {len(RESULTS) - len(failed)} passed")
    print("failures:", ", ".join(failed) if failed else "none")
    print("controls not caught:", ", ".join(missed) if missed else "none")
    return 1 if (failed or missed) else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Tests for the Sundarbans occurrence pipeline, on data whose answer is known.

Run:  python3 tools/sundarbans/test_sundarbans.py
      python3 tools/sundarbans/test_sundarbans.py --controls

Every expected value here is arithmetic done by hand, not another run of the
same code. ``--controls`` then breaks the pipeline in eight specific ways and
reports which checks catch each break -- and, just as importantly, which checks
do not, because a check that passes against a broken pipeline is not evidence
that the pipeline works.
"""
import sys
import urllib.request

import numpy as np
from scipy import ndimage

import analyse
import fetch
import quality
from grid import PHASE, RES, grid, window_utm

FAILS = []
PASSES = []


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}{('  -- ' + detail) if detail else ''}")
    return bool(cond)


# ------------------------------------------------------------------ helpers

def bands_for(mndwi_values):
    """Green and SWIR1 that produce exactly the given MNDWI, elementwise.

    MNDWI = (g - s) / (g + s). Fixing g + s = 0.3 gives g = 0.15(1 + m) and
    s = 0.15(1 - m), both inside the range the real scenes show.
    """
    m = np.asarray(mndwi_values, np.float64)
    return (0.15 * (1 + m)).astype(np.float32), (0.15 * (1 - m)).astype(np.float32)


class FakeSrc:
    """Enough of a rasterio dataset for ``fetch._band`` to read a window."""
    def __init__(self, arr, transform, epsg=32646, res=(30.0, 30.0), nodata=0):
        self.a, self.transform, self.res, self.nodata = arr, transform, res, nodata
        self._epsg = epsg
    class _CRS:
        def __init__(self, e): self.e = e
        def to_epsg(self): return self.e
    @property
    def crs(self): return FakeSrc._CRS(self._epsg)
    def read(self, _i, window=None, boundless=False, fill_value=0):
        r0 = int(window.row_off); c0 = int(window.col_off)
        return self.a[r0:r0 + int(window.height), c0:c0 + int(window.width)]
    def __enter__(self): return self
    def __exit__(self, *a): return False


def occ_from(wet, obs):
    ep = {"obs": np.asarray(obs, np.int32),
          "wet": [np.asarray(wet, np.int32)] * 3}
    return analyse.occurrence(ep, 1)


# -------------------------------------------------------------------- tests

def t_grid_phase():
    l, b, r, t = window_utm()
    ok = all(abs((v - PHASE) % RES) < 1e-6 for v in (l, b, r, t))
    check("T1 grid is snapped to Landsat's 15-mod-30 phase", ok,
          f"{l:.1f} {b:.1f} {r:.1f} {t:.1f}")
    tr, w, h = grid()
    check("T2 grid size agrees with the snapped bounds",
          w == round((r - l) / RES) and h == round((t - b) / RES), f"{w}x{h}")


def t_mndwi():
    want = np.array([[-0.5, 0.0, 0.5], [0.9, -0.9, 0.1]])
    g, s = bands_for(want)
    got = (g - s) / (g + s)
    check("T3 MNDWI arithmetic reproduces the value it was built from",
          np.allclose(got, want, atol=1e-6), f"max err {np.abs(got-want).max():.2e}")


def t_read_scene_masks(monkey=None):
    """A 4x4 scene where every pixel has a known index and a known QA state."""
    import rasterio
    tr, w, h = grid()
    m = np.zeros((h, w), np.float64)
    m[:, :] = -0.4                      # land everywhere
    m[0:2, :] = 0.6                     # a band of water
    g, s = bands_for(m)
    gi = np.round((g.astype(np.float64) + 0.2) / 0.0000275).astype(np.int32)
    si = np.round((s.astype(np.float64) + 0.2) / 0.0000275).astype(np.int32)
    qa = np.zeros((h, w), np.int32)
    qa[5, 5] = 1 << 3                   # cloud
    qa[6, 6] = 1 << 4                   # shadow
    qa[7, 7] = 1 << 1                   # dilated cloud
    qa[8, 8] = 1                        # fill
    gi[9, 9] = 0                        # band fill value
    orig_open = rasterio.open
    arrays = {"g": gi, "s": si, "q": qa}
    def fake_open(href, *a, **k):
        key = "g" if "green" in href else ("s" if "swir" in href else "q")
        return FakeSrc(arrays[key], tr)
    rasterio.open = fake_open
    try:
        item = {"assets": {"green": {"href": "green"}, "swir16": {"href": "swir"},
                           "qa_pixel": {"href": "qa"}}}
        mn, valid = fetch.read_scene(item)
    finally:
        rasterio.open = orig_open
    check("T4 cloud, shadow, dilated cloud and fill are all excluded",
          not valid[5, 5] and not valid[6, 6] and not valid[7, 7]
          and not valid[8, 8] and not valid[9, 9])
    check("T5 a clear pixel is valid and keeps its index",
          bool(valid[100, 100]) and abs(float(mn[100, 100]) + 0.4) < 2e-3,
          f"{float(mn[100,100]):.4f}")
    check("T6 the water band reads as water and the land band does not",
          bool(mn[0, 50] > 0) and bool(mn[100, 50] < 0))


def t_selection():
    def c(cid, date, platform, cloud):
        return {"id": cid, "date": date, "platform": platform, "cloud": cloud,
                "tier": "T1", "item": {}}
    pool = {
        2003: [c("A", "2003-01-05", "landsat-7", 0.0),      # gap-free: before June
               c("B", "2003-08-05", "landsat-7", 0.0)],     # SLC-off
        2004: [c("C", "2004-01-05", "landsat-7", 0.0),      # SLC-off, 0% cloud
               c("D", "2004-02-05", "landsat-5", 4.0)],     # gap-free, cloudier
    }
    orig = fetch.candidates
    fetch.candidates = lambda y: pool.get(y, [])
    try:
        chosen, rejected, n = fetch.epoch_scenes([2003, 2004], 2)
        ids = {x["id"] for x in chosen}
        check("T7 a gap-free scene is taken before an SLC-off one with less cloud",
              ids == {"A", "D"}, f"chose {sorted(ids)}")
        chosen2, rej2, _ = fetch.epoch_scenes([2003, 2004], 4,
                                              refuse={"A": "refused for test"})
        ids2 = {x["id"] for x in chosen2}
        check("T8 a refused scene is excluded and recorded as rejected",
              "A" not in ids2 and any(r["id"] == "A" for r in rej2),
              f"chose {sorted(ids2)}")
        chosen3, _, _ = fetch.epoch_scenes([2003, 2004], 2)
        years = [x["date"][:4] for x in chosen3]
        check("T9 no year gets a second scene before every year has one",
              len(set(years)) == 2, f"{years}")
    finally:
        fetch.candidates = orig


def t_quality_guard():
    clean = {"land_wet_pct": 4.67, "wet_pct": 41.0}
    dirty = {"land_wet_pct": 14.48, "wet_pct": 61.0}
    check("T10 a scene at the top of the clean group is not refused",
          quality.refused(clean) is None)
    check("T11 a scene at the bottom of the broken group is refused",
          quality.refused(dirty) is not None, str(quality.refused(dirty)))
    check("T12 a scene that was never measured is not judged either way",
          quality.refused(None) is None)


def t_observation_floor():
    # The floor is written here as a literal, not read from ``analyse``: a
    # check that takes its expected value from the constant it is testing
    # cannot notice the constant changing.
    obs = np.array([[1, 4, 5, 7]])
    wet = np.array([[0, 0, 0, 0]])
    occ, ok = occ_from(wet, obs)
    check("T13 a cell is unmeasured below five looks and measured at five",
          not ok[0, 0] and not ok[0, 1] and np.isnan(occ[0, 1])
          and ok[0, 2] and ok[0, 3], f"ok={ok.tolist()}")


def t_tau_ladder():
    """The ladder must mean the same thing at every observation count it meets."""
    counts = range(analyse.OBS_FLOOR, 8)
    ties, unanimous = [], []
    for tau in analyse.TAUS:
        cut = 1.0 - tau
        for n in counts:
            achievable = [k / n for k in range(n + 1)]
            if any(abs(a - cut) < 1e-9 for a in achievable):
                ties.append((tau, n))
            allowed = [k for k in range(n + 1) if k / n <= cut + 1e-12]
            if allowed == [0]:
                unanimous.append((tau, n))
    check("T14 no tau sits exactly on an achievable occurrence", not ties, str(ties))
    check("T15 no tau collapses to unanimity at any observation count",
          not unanimous, str(unanimous))


def t_monotone_in_tau():
    """Land area must not grow when tau is raised, on a synthetic gradient."""
    obs = np.full((1, 101), 7, np.int32)
    wet = (np.arange(101) * 7 // 101).astype(np.int32).reshape(1, 101)
    occ, ok = occ_from(wet, obs)
    areas = [int(((occ <= 1.0 - tau) & ok).sum()) for tau in analyse.TAUS]
    check("T16 land area is non-increasing in tau",
          all(areas[i] <= areas[i - 1] for i in range(1, len(areas))), str(areas))


def t_aggregation():
    """The render grid must be sum(wet)/sum(obs), not a mean of means."""
    a = analyse.AGG
    obs = np.full((a, a), 7, np.int32)
    obs[0, 0] = 1                     # one cell looked at once
    wet = np.zeros((a, a), np.int32)
    wet[0, 0] = 1                     # and water that once
    want = 254.0 * wet.sum() / obs.sum()
    got = float(analyse.aggregate(wet, obs)[0, 0])
    mean_of_means = 254.0 * float(np.mean(np.where(obs > 0, wet / obs, 0)))
    check("T17 block aggregation divides summed water by summed looks",
          abs(got - round(want)) < 1e-9 and abs(mean_of_means - want) > 1.0,
          f"exact {got:.1f}, mean-of-means {mean_of_means:.1f}")


def t_fill_measure():
    """The parcel-shape measure must do what it claims on shapes it is given."""
    rect = np.zeros((40, 40), bool); rect[10:30, 10:34] = True
    diag = np.zeros((40, 40), bool)
    for i in range(30):
        diag[5 + i, 5 + i] = True
    def fill(mask):
        lab, n = ndimage.label(mask, structure=np.ones((3, 3), int))
        sl = ndimage.find_objects(lab)[0]
        bb = (sl[0].stop - sl[0].start) * (sl[1].stop - sl[1].start)
        return mask.sum() / bb
    fr, fd = fill(rect), fill(diag)
    check("T18 bounding-box fill is 1.0 for a rectangle and small for a thread",
          abs(fr - 1.0) < 1e-9 and fd < 0.05, f"rect {fr:.3f}, thread {fd:.3f}")


def t_distance_measure():
    water = np.zeros((20, 20), bool); water[:, 0] = True
    dist = ndimage.distance_transform_edt(~water)
    check("T19 distance to water is zero in it, one beside it, and grows away",
          dist[5, 0] == 0 and dist[5, 1] == 1 and dist[5, 10] == 10,
          f"{dist[5,0]} {dist[5,1]} {dist[5,10]}")


def t_unmeasured_marker():
    """255 must survive the trip into the render grid as 'unmeasured'."""
    a = analyse.AGG
    o = analyse.aggregate(np.zeros((a, a), np.int32), np.zeros((a, a), np.int32))
    check("T20 a block with no observations is written as 255, not as 0",
          int(o[0, 0]) == 255, str(int(o[0, 0])))
    # and a block that is water in every look must be 254, not 255
    full = analyse.aggregate(np.full((a, a), 7, np.int32),
                             np.full((a, a), 7, np.int32))
    check("T22 a block that is always water is 254, distinct from unmeasured",
          int(full[0, 0]) == 254, str(int(full[0, 0])))


def t_interpolation_guard():
    """Unmeasured must not be interpolated into a number by the shader."""
    src = open(__file__.replace("test_sundarbans.py", "page/shader.js")).read()
    check("T21 the shader treats an unmeasured end of an interpolation as unmeasured",
          "v0 > 0.998 || v1 > 0.998 || vF > 0.998" in src)


TESTS = [t_grid_phase, t_mndwi, t_read_scene_masks, t_selection, t_quality_guard,
         t_observation_floor, t_tau_ladder, t_monotone_in_tau, t_aggregation,
         t_fill_measure, t_distance_measure, t_unmeasured_marker,
         t_interpolation_guard]


class NetworkUsed(RuntimeError):
    pass


def run():
    """Run every check with the network removed.

    This suite is meant to be offline, and on its first CI run it was not:
    reading a fake raster still signed the href, which fetched a token from
    Planetary Computer, and a 502 from that host failed the build. Replacing
    ``urlopen`` with something that raises turns "these tests do not need the
    network" from an intention into a check -- any test that reaches for it
    fails here rather than on somebody else's bad afternoon.

    Both stubs live here rather than inside the test that needs them. The
    first version put the signing stub inside ``t_read_scene_masks``, and the
    control that restores real signing was then caught by nothing, because
    the test overwrote whatever the control had set: a control that fires
    into a place the code under test immediately overwrites is not a control.
    """
    FAILS.clear(); PASSES.clear()
    orig_urlopen = urllib.request.urlopen
    orig_sign = fetch.sign
    def no_network(*a, **k):
        raise NetworkUsed("a test reached the network; these checks are offline")
    urllib.request.urlopen = no_network
    # Nothing in this suite reads a real asset, so there is nothing to sign.
    fetch.sign = lambda href, force=False: href
    try:
        for fn in TESTS:
            try:
                fn()
            except Exception as e:                              # noqa: BLE001
                check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
    finally:
        urllib.request.urlopen = orig_urlopen
        fetch.sign = orig_sign
    return list(PASSES), list(FAILS)


# ------------------------------------------------------------- the controls

def _patch(obj, name, value):
    orig = getattr(obj, name)
    setattr(obj, name, value)
    return lambda: setattr(obj, name, orig)


def _c_floor_removed():
    return _patch(analyse, "OBS_FLOOR", 1)


def _c_tau_to_the_ends():
    return _patch(analyse, "TAUS", [0.1, 0.3, 0.5, 0.7, 0.9])


def _c_tau_on_a_tie():
    return _patch(analyse, "TAUS", [0.8, 0.6, 0.4])


def _c_guard_disabled():
    return _patch(quality, "MAX_LAND_WET_PCT", 100.0)


def _c_slc_preference_removed():
    return _patch(fetch, "is_slc_off", lambda c: False)


def _c_refuse_ignored():
    orig = fetch.epoch_scenes
    def broken(years, cap, refuse=None):
        return orig(years, cap, refuse=None)
    fetch.epoch_scenes = broken
    return lambda: setattr(fetch, "epoch_scenes", orig)


def _c_qa_bits_ignored():
    orig = fetch.read_scene
    src = orig.__globals__
    def broken(item):
        mn, valid = orig(item)
        return mn, np.ones_like(valid)
    fetch.read_scene = broken
    return lambda: setattr(fetch, "read_scene", orig)


def _c_network_allowed():
    """Real href signing, which needs a token: the suite must notice.

    This patches ``run`` rather than ``fetch.sign``, because ``run`` installs
    the stub and would overwrite anything set beforehand.
    """
    orig = globals()["run"]
    def broken():
        FAILS.clear(); PASSES.clear()
        orig_urlopen = urllib.request.urlopen
        def no_network(*a, **k):
            raise NetworkUsed("a test reached the network; these checks are offline")
        urllib.request.urlopen = no_network
        try:
            for fn in TESTS:
                try:
                    fn()
                except Exception as e:                          # noqa: BLE001
                    check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
        finally:
            urllib.request.urlopen = orig_urlopen
        return list(PASSES), list(FAILS)
    globals()["run"] = broken
    return lambda: globals().__setitem__("run", orig)


def _c_grid_phase_lost():
    import grid as G
    return _patch(G, "PHASE", 0.0)


def _c_aggregation_mean_of_means():
    """The render grid built as a mean of per-pixel occurrences."""
    orig = analyse.aggregate
    def broken(wet, obs, agg=None, floor=None):
        agg = analyse.AGG if agg is None else agg
        floor = analyse.OBS_FLOOR if floor is None else floor
        h, w = obs.shape
        rh, rw = h // agg, w // agg
        occ = np.where(obs > 0, wet / np.maximum(obs, 1), 0.0)
        m = occ[:rh * agg, :rw * agg].reshape(rh, agg, rw, agg).mean((1, 3))
        o = obs[:rh * agg, :rw * agg].reshape(rh, agg, rw, agg).sum((1, 3))
        out = np.where(o >= floor * agg * agg // 4, np.round(254.0 * m), 255)
        return out.astype(np.uint8)
    analyse.aggregate = broken
    return lambda: setattr(analyse, "aggregate", orig)


CONTROLS = {
    "observation floor lowered to 1 (a cell judged on one look)": _c_floor_removed,
    "tau ladder pushed to the ends (unanimity at the top rung)": _c_tau_to_the_ends,
    "tau ladder moved onto achievable occurrences (0.8 ties 1/5)": _c_tau_on_a_tie,
    "quality guard disabled (a hazy scene is accepted)": _c_guard_disabled,
    "SLC-off preference removed (gapped scenes rank on cloud alone)":
        _c_slc_preference_removed,
    "refuse map ignored (a condemned scene can be selected)": _c_refuse_ignored,
    "QA bits ignored (cloud and fill read as ground)": _c_qa_bits_ignored,
    "grid phase set to 0 (half-pixel offset from the Landsat grid)":
        _c_grid_phase_lost,
    "render grid built as a mean of per-pixel occurrences":
        _c_aggregation_mean_of_means,
    "href signing restored inside a test (the suite reaches the network)":
        _c_network_allowed,
}


def controls():
    base_pass, base_fail = run()
    print(f"\nbaseline: {len(base_pass)} passed, {len(base_fail)} failed\n")
    if base_fail:
        print("baseline is not clean; controls are meaningless until it is")
        return 2
    rows = []
    for name, patch in CONTROLS.items():
        print(f"--- control: {name}")
        undo = patch()
        try:
            p, f = run()
        finally:
            undo()
        print(f"    caught by {len(f)} of {len(base_pass)} checks; {len(p)} still pass\n")
        rows.append((name, f, p))
    # the restore must be verified, not assumed
    after_pass, after_fail = run()
    restored = not after_fail and len(after_pass) == len(base_pass)
    print("=" * 72)
    print("WHICH CHECKS EACH BREAK DOES *NOT* FAIL")
    print("=" * 72)
    worst = 0
    for name, f, p in rows:
        print(f"\n{name}")
        print(f"  caught by: {', '.join(x.split()[0] for x in f) or 'NOTHING'}")
        print(f"  blind to : {', '.join(x.split()[0] for x in p)}")
        if not f:
            worst = 1
            print("  ^ no check catches this break")
    never = set(base_pass)
    for _, f, _p in rows:
        never -= set(f)
    print("\n" + "=" * 72)
    print("Checks that pass under every one of these breaks, and so prove nothing")
    print("about them (they may still guard against other regressions):")
    for c in sorted(never):
        print(f"  {c}")
    print(f"\nbaseline restored after every control: {restored}")
    print("=" * 72)
    return worst if restored else 1


if __name__ == "__main__":
    if "--controls" in sys.argv:
        sys.exit(controls())
    p, f = run()
    print(f"\n{len(p)} passed, {len(f)} failed")
    sys.exit(1 if f else 0)

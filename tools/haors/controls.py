"""Negative controls for the haor pipeline's unit suite.

Each control breaks the pipeline in one specific way, re-runs every check, and
reports which checks the break does **not** fail -- because a check that passes
against a broken pipeline is not evidence that the pipeline works.

Each patch returns an undo, and the baseline is re-run at the end and compared,
so a control that fails to restore what it mutated is reported rather than
quietly poisoning everything after it.

    python3 tools/haors/test_haors.py --controls
"""
import urllib.request

import numpy as np

import analyse
import fetch
import grid
import reference
import test_haors as T


def _c_season_boundary_lost():
    """October stops belonging to the season it opens."""
    orig = fetch.SEASON_START
    fetch.SEASON_START = (1, 1)
    return lambda: setattr(fetch, "SEASON_START", orig)


def _c_stages_overlap():
    """Two stages claim the same days, so a scene is counted twice."""
    orig = fetch.STAGES
    fetch.STAGES = (("october", (0, 40)), ("november", (31, 60)),
                    ("december", (61, 91)), ("january", (92, 122)),
                    ("february", (123, 150)), ("march", (151, 181)))
    return lambda: setattr(fetch, "STAGES", orig)


def _c_stages_leave_a_gap():
    """A week of the season belongs to no stage at all."""
    orig = fetch.STAGES
    fetch.STAGES = (("october", (0, 30)), ("november", (38, 60)),
                    ("december", (61, 91)), ("january", (92, 122)),
                    ("february", (123, 150)), ("march", (151, 181)))
    return lambda: setattr(fetch, "STAGES", orig)


def _c_key_stages_detached():
    """The ledger's two stages stop being stages of the series."""
    orig = (fetch.FULL, fetch.EMPTY)
    fetch.FULL, fetch.EMPTY = (20, 50), (160, 175)
    def undo():
        fetch.FULL, fetch.EMPTY = orig
    return undo


def _c_cloud_limit_removed():
    """Every scene becomes usable, however cloudy."""
    orig = fetch.MAX_CLOUD
    fetch.MAX_CLOUD = 100.0
    return lambda: setattr(fetch, "MAX_CLOUD", orig)


def _c_season_bound_removed():
    """A monsoon scene stops being outside the drawdown season."""
    orig = fetch.SEASON_DAYS
    fetch.SEASON_DAYS = 366
    return lambda: setattr(fetch, "SEASON_DAYS", orig)


def _c_slc_boundary_moved():
    """Landsat 7 is treated as gap-free for two more years."""
    orig = fetch.is_slc_off
    fetch.is_slc_off = lambda c: (c["platform"] == "landsat-7"
                                  and c["date"] > "2005-05-31")
    return lambda: setattr(fetch, "is_slc_off", orig)


def _c_slc_preference_removed():
    """Gap-free scenes stop being read before SLC-off ones."""
    orig = fetch.ordered
    fetch.ordered = lambda cands: sorted(cands, key=lambda c: c["date"])
    return lambda: setattr(fetch, "ordered", orig)


def _c_qa_bits_ignored():
    """Cloud, shadow and fill are read as ground."""
    orig = fetch.read_scene

    def patched(item):
        mndwi, valid = orig(item)
        return mndwi, np.ones_like(valid)
    fetch.read_scene = patched
    return lambda: setattr(fetch, "read_scene", orig)


def _c_fill_bit_inverted():
    """A present pixel is read as absent and an absent one as present."""
    import rasterio
    orig = fetch.read_scene

    def patched(item):
        bnd = grid.window_utm()
        a = item["assets"]

        def band(name):
            with rasterio.open(fetch.sign(a[name]["href"])) as ds:
                from rasterio.windows import from_bounds
                w = from_bounds(*bnd, transform=ds.transform)
                return ds.read(1, window=w.round_offsets().round_lengths())
        green = band("green").astype(np.float32) * fetch.SR_SCALE + fetch.SR_OFFSET
        swir = band("swir16").astype(np.float32) * fetch.SR_SCALE + fetch.SR_OFFSET
        qa = band("qa_pixel").astype(np.uint16)
        bad = ((qa & 1) == 0)          # inverted: 0 now means absent
        den = green + swir
        valid = (~bad) & (np.abs(den) > 1e-6)
        mndwi = np.zeros(green.shape, dtype=np.float32)
        np.divide(green - swir, den, out=mndwi, where=valid)
        return mndwi, valid
    fetch.read_scene = patched
    return lambda: setattr(fetch, "read_scene", orig)


def _c_reflectance_scaled_twice():
    """The Collection 2 offset is applied a second time."""
    orig = fetch.SR_OFFSET
    fetch.SR_OFFSET = orig * 2
    return lambda: setattr(fetch, "SR_OFFSET", orig)


def _c_grid_phase_lost():
    """The measurement grid is half a pixel off the Landsat grid."""
    orig = grid.PHASE
    grid.PHASE = 0.0
    return lambda: setattr(grid, "PHASE", orig)


def _c_window_moved_off_the_subject():
    """The window slides away from the haors it is named for."""
    orig = grid.WINDOW_WGS84
    grid.WINDOW_WGS84 = (90.95, 24.25, 91.50, 24.85)
    return lambda: setattr(grid, "WINDOW_WGS84", orig)


def _c_guard_disabled():
    """A hazy scene that calls permanent land water is accepted."""
    orig = analyse.MAX_LAND_WET_PCT
    analyse.MAX_LAND_WET_PCT = 100.0
    return lambda: setattr(analyse, "MAX_LAND_WET_PCT", orig)


def _c_guard_message_imprecise():
    """The refusal prints a number a reader cannot tell from the limit."""
    orig = analyse.refusal

    def patched(rec):
        if rec.get("land_wet_pct") is None:
            return None
        if rec["land_wet_pct"] > analyse.MAX_LAND_WET_PCT:
            return (f"calls {rec['land_wet_pct']:.1f}% of reference land water "
                    f"(limit {analyse.MAX_LAND_WET_PCT:.0f}%)")
        return None
    analyse.refusal = patched
    return lambda: setattr(analyse, "refusal", orig)


def _c_reference_agreement_unanimous():
    """Reference land requires unanimity, which one hazy look can deny."""
    orig = reference.AGREE
    reference.AGREE = 1.0
    return lambda: setattr(reference, "AGREE", orig)


def _c_reference_obs_floor_removed():
    """A single look is enough to call a pixel permanent land."""
    orig = reference.MIN_OBS
    reference.MIN_OBS = 1
    return lambda: setattr(reference, "MIN_OBS", orig)


def _c_accumulators_too_narrow():
    """The accumulators become a type the biggest stage can overflow."""
    orig = analyse._blank

    def patched():
        acc = orig()
        return {k: v.astype(np.uint16) for k, v in acc.items()}
    analyse._blank = patched
    return lambda: setattr(analyse, "_blank", patched and orig)


def _c_stage_accumulators_merged():
    """Two of the six stages share one accumulator."""
    orig = analyse.WINDOWS
    analyse.WINDOWS = tuple(list(fetch.STAGES)[:5])
    return lambda: setattr(analyse, "WINDOWS", orig)


def _c_area_rounding_coarsened():
    """Areas are rounded so coarsely that the arithmetic stops being checkable."""
    orig = fetch.AREA_DP
    fetch.AREA_DP = -2
    return lambda: setattr(fetch, "AREA_DP", orig)


def _c_network_allowed():
    """Real href signing is restored, so the suite can reach the network.

    The stub this fights lives in ``test_haors.run_all`` and not in any single
    test, because a control that fires into a place the code under test
    immediately overwrites is not a control.
    """
    orig = T.run_all

    def patched():
        T.FAILS.clear(); T.PASSES.clear()
        for fn in T.TESTS:
            try:
                fn()
            except Exception as e:                              # noqa: BLE001
                T.check(f"{fn.__name__} raised", False,
                        f"{type(e).__name__}: {e}")
        return list(T.PASSES), list(T.FAILS)
    T.run_all = patched
    return lambda: setattr(T, "run_all", orig)


CONTROLS = {
    "the season boundary moved to 1 January": _c_season_boundary_lost,
    "two stages overlap (a scene counted twice)": _c_stages_overlap,
    "the stages leave a week of the season unclaimed": _c_stages_leave_a_gap,
    "the ledger's two months detached from the stage list": _c_key_stages_detached,
    "the cloud limit removed (every scene usable)": _c_cloud_limit_removed,
    "the season bound removed (a monsoon scene becomes usable)":
        _c_season_bound_removed,
    "the SLC-off boundary moved two years late": _c_slc_boundary_moved,
    "the gap-free-first preference removed": _c_slc_preference_removed,
    "QA bits ignored (cloud and fill read as ground)": _c_qa_bits_ignored,
    "the fill bit inverted (present and absent swapped)": _c_fill_bit_inverted,
    "the reflectance offset applied twice": _c_reflectance_scaled_twice,
    "grid phase set to 0 (half a pixel off the Landsat grid)": _c_grid_phase_lost,
    "the window moved off the haors it is named for":
        _c_window_moved_off_the_subject,
    "the land guard disabled (a hazy scene accepted)": _c_guard_disabled,
    "the refusal message rounded to one decimal": _c_guard_message_imprecise,
    "reference agreement raised to unanimity": _c_reference_agreement_unanimous,
    "the reference observation floor lowered to one look":
        _c_reference_obs_floor_removed,
    "the accumulators widened past what uint8 would allow":
        _c_accumulators_too_narrow,
    "one stage dropped from the accumulation": _c_stage_accumulators_merged,
    "area rounding coarsened to hundreds of km2": _c_area_rounding_coarsened,
    "href signing restored (the suite can reach the network)": _c_network_allowed,
}


def main():
    base_pass, base_fail = T.run_all()
    print(f"\nbaseline: {len(base_pass)} passed, {len(base_fail)} failed\n")
    if base_fail:
        print("baseline is not clean; controls are meaningless until it is")
        return 2
    rows = []
    for name, patch in CONTROLS.items():
        print(f"--- control: {name}")
        undo = patch()
        try:
            p, f = T.run_all()
        finally:
            undo()
        print(f"    caught by {len(f)} of {len(base_pass)} checks; "
              f"{len(p)} still pass\n")
        rows.append((name, f, p))

    after_pass, after_fail = T.run_all()
    restored = not after_fail and len(after_pass) == len(base_pass)

    print("=" * 74)
    print("WHICH CHECKS EACH BREAK DOES *NOT* FAIL")
    print("=" * 74)
    worst = 0
    for name, f, p in rows:
        print(f"\n{name}")
        print(f"  caught by: {', '.join(x.split()[0] for x in f) or 'NOTHING'}")
        print(f"  blind to : {', '.join(x.split()[0] for x in p)}")
        if not f:
            worst = 1
            print("  ^ NO CHECK CATCHES THIS BREAK")
    never = set(base_pass)
    for _n, f, _p in rows:
        never -= set(f)
    print("\n" + "=" * 74)
    print("Checks that pass under every one of these breaks, and so prove")
    print("nothing about them (they may still guard other regressions):")
    for c in sorted(never):
        print(f"  {c}")
    print(f"\nbaseline restored after every control: {restored}")
    print("=" * 74)
    return worst if restored else 1

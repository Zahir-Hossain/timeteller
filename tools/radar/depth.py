"""Does the brightening depend on how deep inside the water body a pixel sits?

22 December eliminated two of the three mechanisms that could explain why the
water surviving the drawdown gets **brighter in near-infrared**. Aquatic growth
died on a slope measured in the same scenes -- real vegetation gains 8.43 units
of NIR per unit of red, the residual water 1.50. Shallowing over a reflecting
bed died on an *ordering*: water absorbs steeply more as wavelength rises, so a
bed seen through a thinning column must brighten green most and NIR least, and
the measurement is the reverse (green +0.024 < red +0.026 < NIR +0.040).
Suspended sediment was left standing, and the page says plainly that being the
survivor of two eliminations is not a measurement of sediment.

**Both of those verdicts were computed on the cohort pooled.** That is the gap
this module exists to close. The cohort is every pixel at least three cells
inside the mapped water body at both looks -- which runs from 90 m inside the
edge to the middle of a beel kilometres across. If the shallow margin and the
deep interior behave differently, a pooled ordering can be the average of two
different spectra and the elimination rests on an artefact of pooling.

So: stratify the same cohort by **distance to the mapped water edge at the late
look**, and ask the shallowing question again inside each stratum.

## What distance to the edge is, and what it is not

It is a horizontal erosion count in 30 m pixels, not a depth. A beel's bed is
not a cone; these basins hold deep central pools and broad shallow fringes, and
nothing in this archive measures bathymetry. What the count supports is weaker
and still useful: **a pixel 600 m inside a shrinking water body is very unlikely
to be the few centimetres deep that bed reflectance in near-infrared needs**,
because NIR attenuation of order 2-10 per metre extinguishes a bed within
centimetres. Distance to the edge is therefore a one-sided instrument. It cannot
say a near-edge pixel is shallow. It can say a deep-interior pixel is not
ankle-deep, and that is the half the shallowing hypothesis needs.

## The strata, derived from the distribution rather than chosen

Measured over the nine seasons first, as this project's own rule requires -- a
ramp whose data occupies a sixth of it is a ramp doing no work. Pooled cohort
pixels by erosion class at the late look: 20.9% at class 3, 13.3% at 4, then a
long decay, with 10.8% in the "20 or deeper" cap. Four strata split that into
roughly equal parts rather than into equal widths:

| stratum | classes | distance inside the edge | share of cohort |
|---|---|---|---|
| ``near`` | 3-4 | 90-120 m | 34.2% |
| ``mid`` | 5-8 | 150-240 m | 29.4% |
| ``far`` | 9-14 | 270-420 m | 18.5% |
| ``deep`` | 15+ | 450 m and more | 17.9% |

``t_depth_strata_cover`` asserts the four are contiguous, start at
``INTERIOR_FROM`` and end at the cap, so no cohort pixel can fall outside them
and none can be counted twice.

## The control, and why this module needs one of its own

A gradient with distance to the edge has a second explanation that has nothing
to do with water: **the edge itself moves between the two looks.** A cohort
pixel near the late-look edge had more water around it at the early look and
more dry ground around it at the late look, and a 30 m Landsat pixel's response
is not confined to its own 30 m -- the point spread function reaches a pixel or
two either side. Dry ground is far brighter than water in near-infrared, so
land encroaching on a pixel's neighbourhood raises its late NIR whether or not
anything happened in the water. That would produce exactly the gradient
shallowing predicts, in the same band, decaying over the same few cells.

The control is the mirror image, built out of the same scenes: **ground both
instruments call dry at both looks, stratified by distance *outward* from the
late-look water**, on the same class boundaries. A dry pixel near the late-look
edge had more water nearby early and less late, so the same leakage moves its
NIR the other way. If the near-edge anomaly is comparable in size on both sides
of the boundary, the cohort's gradient is a boundary artefact and not depth.

NDVI is carried for the dry control as well, because it has a second candidate
explanation specific to this basin: **boro paddy follows the receding water**,
so ground near the late-look edge may be under a younger crop than ground far
from it. A near-edge NDVI *rise* against the far ground would say so.

## What this module cannot do

* It cannot measure depth, and it does not claim to. See above.
* It cannot separate sediment from a shallowing contribution. Nothing here
  does; that needs bathymetry or a water-quality record and neither is in this
  archive. What it can do is say whether the pooled elimination of shallowing
  holds inside every stratum, which is a different and answerable question.
* Green and red come off the same platform through the same correction as the
  index that selected these pixels. A third description, not a third
  instrument -- this chapter's standing caveat, unchanged.
* The dry control is a control for the *boundary*, not for everything. It
  cannot rule out a mechanism that acts on open water alone.
"""
import datetime as dt
import json
import multiprocessing as mp
import pathlib
import sys
import time

import numpy as np

DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))

from compare import KEYS, _load_haors_fetch, _stac_item  # noqa: E402
from fetch import THRESHOLDS_DB, read_vv, to_db  # noqa: E402
from grid import PIXEL_KM2, assert_same_grid  # noqa: E402
from mixing import (COHORT_MIN_PAIRS, INTERIOR_FROM, depth_map,  # noqa: E402
                    season_day, spearman, water_year)
from optical import (PRIMARY_KEY, PRIMARY_MNDWI, confusion,  # noqa: E402
                     read_optical_bands)
from turbidity import BANDS, MIN_COHORT_KM2, REFL_DP  # noqa: E402

CACHE = DIR / "cache"

AREA_DP = 2

# The erosion cap for this module. ``mixing.DEPTHS`` stops at 5 because two
# classes -- edge and interior -- are all its argument needs; here distance is
# the variable, and at a cap of 5 nearly four fifths of the cohort lands in one
# bucket. 20 classes reach 600 m, which is past the point where any bed could
# contribute to near-infrared.
CAP = 20

# (name, first class, last class). Contiguous, starting at INTERIOR_FROM and
# ending at CAP, so every cohort pixel falls in exactly one.
STRATA = (("near", 3, 4),
          ("mid", 5, 8),
          ("far", 9, 14),
          ("deep", 15, CAP))

STRATA_M = {"near": "90-120 m", "mid": "150-240 m",
            "far": "270-420 m", "deep": "450 m and more"}

# A stratum with fewer pixels than this in a season is not reported for that
# season: a median over a few hundred pixels of a 5.3 Mpx window is noise. The
# smallest stratum of the smallest qualifying season holds about 1,100.
MIN_STRATUM_PX = 400


def _pctl50(v):
    return round(float(np.percentile(v, 50)), REFL_DP) if v.size else None


def shallowing_order(d_green, d_red, d_nir):
    """Did this stratum take the ordering shallowing over a bed requires?

    Water's absorption rises steeply with wavelength, so a bed seen through a
    thinning column must brighten green most and near-infrared least. The
    prediction is ``d_green > d_red > d_nir``. Returned rather than asserted,
    so the prose can be written from the answer instead of stating a direction
    the data did not take -- 18 December's lesson, that a check written to the
    answer you expect fails against correct code.
    """
    if None in (d_green, d_red, d_nir):
        return None
    return bool(d_green > d_red > d_nir)


def nir_over_green(d_green, d_nir):
    """How many units of NIR rise per unit of green rise.

    Above 1 the stratum rose more in near-infrared than in green, which is the
    reverse of what a brightening bed can do. ``None`` when green did not move,
    because a ratio against a structural zero passes any check and says
    nothing -- 18 December again.
    """
    if d_green is None or d_nir is None or abs(d_green) < 1e-9:
        return None
    return round(d_nir / d_green, 3)


def _spectrum(b, mask):
    """Median green, red, NIR and NDVI over one population of one scene."""
    n = int(mask.sum())
    rec = {"n": n, "km2": round(n * PIXEL_KM2, AREA_DP)}
    if not n:
        for name in BANDS:
            rec[name] = None
        rec["ndvi"] = None
        rec["n_ndvi"] = 0
        return rec
    for name in BANDS:
        rec[name] = _pctl50(b[name][mask])
    # NDVI carries its own validity, exactly as optical.py insists: the guard
    # decides who is in the NDVI statistic and must never decide who is in the
    # population, because the pixels it would drop are the darkest water.
    okm = mask & b["ndvi_ok"]
    rec["n_ndvi"] = int(okm.sum())
    rec["ndvi"] = _pctl50(b["ndvi"][okm])
    return rec


def _read_state(job):
    """Bands, confusion cells, the capped depth map and the deep one."""
    hf = _load_haors_fetch()
    item = _stac_item(hf, job["optical_id"])
    b = read_optical_bands(item)
    a, rvalid = read_vv(job["radar_vv"])
    db = to_db(a, rvalid)
    both = b["valid"] & rvalid
    thr = dict(zip(KEYS, THRESHOLDS_DB))[PRIMARY_KEY]
    cells = confusion(b["mndwi"], db, both, PRIMARY_MNDWI, thr)
    ow = cells["D"] | cells["B"]
    land = both & ~ow
    # The capped map is the one mixing.py and turbidity.py select the cohort
    # with, and it is read here rather than recomputed from the deep one so the
    # cohort cannot drift from theirs. t_depth_cohort_matches asserts it.
    return b, cells, depth_map(ow, land), depth_map(ow, land, cap=CAP)


def _away_map(cells, b):
    """Distance OUTWARD from the late-look water, for the dry control.

    The roles of the two masks are exchanged: dry ground is eroded and water is
    what stops an erosion. Pixels that are neither -- cloud, scan gaps, the
    radar's own invalid ground -- are absent, the same treatment ``depth_map``
    gives them on the water side.
    """
    ow = cells["D"] | cells["B"]
    dryish = b["valid"] & ~ow
    return depth_map(dryish, ow, cap=CAP)


def _by_stratum(b1, b2, mask, smap, lo_hi):
    """Early and late spectra of one population inside one stratum."""
    lo, hi = lo_hi
    m = mask & (smap >= lo) & (smap <= hi)
    n = int(m.sum())
    rec = {"n": n, "km2": round(n * PIXEL_KM2, AREA_DP),
           "enough": n >= MIN_STRATUM_PX}
    rec["early"] = _spectrum(b1, m)
    rec["late"] = _spectrum(b2, m)
    rec["d"] = {}
    for name in list(BANDS) + ["ndvi"]:
        e, l = rec["early"][name], rec["late"][name]
        rec["d"][name] = (None if e is None or l is None
                          else round(l - e, REFL_DP))
    return rec


def _one(job_a, job_b):
    t0 = time.time()
    try:
        b1, c1, d1, dd1 = _read_state(job_a)
        b2, c2, d2, dd2 = _read_state(job_b)
    except Exception as exc:                            # noqa: BLE001
        return {"water_year": water_year(job_a["optical_date"]),
                "early": job_a["optical_date"], "late": job_b["optical_date"],
                "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}

    # Identical in construction to mixing.py's water_interior and to
    # turbidity.py's cohort: the same pixels, water and deep interior at both
    # looks, selected on the CAPPED map. t_depth_cohort_matches asserts the
    # three agree on its size.
    cohort = (c1["B"] & c2["B"]
              & (d1 >= INTERIOR_FROM) & (d2 >= INTERIOR_FROM))
    dry = c1["N"] & c2["N"]
    away = _away_map(c2, b2)

    rec = {"water_year": water_year(job_a["optical_date"]), "ok": True,
           "early": job_a["optical_date"], "late": job_b["optical_date"],
           "early_id": job_a["optical_id"], "late_id": job_b["optical_id"],
           "early_platform": job_a["optical_platform"],
           "late_platform": job_b["optical_platform"],
           "early_season_day": season_day(job_a["optical_date"]),
           "late_season_day": season_day(job_b["optical_date"]),
           "days_apart": (dt.date.fromisoformat(job_b["optical_date"])
                          - dt.date.fromisoformat(job_a["optical_date"])).days,
           "cohort_km2": round(int(cohort.sum()) * PIXEL_KM2, AREA_DP),
           "cohort": {}, "dry": {}, "secs": None}

    for name, lo, hi in STRATA:
        # The cohort is stratified by distance INWARD from the late-look edge:
        # the hypothesis is about the water column at the late look, which is
        # the thinner of the two.
        rec["cohort"][name] = _by_stratum(b1, b2, cohort, dd2, (lo, hi))
        # The control is stratified by distance OUTWARD from the same edge, on
        # the same class boundaries, so the two tables are comparable.
        rec["dry"][name] = _by_stratum(b1, b2, dry, away, (lo, hi))
    rec["secs"] = round(time.time() - t0, 1)
    return rec


def _jobs():
    """The same seasons turbidity.py and mixing.py's cohort test use."""
    assert_same_grid()
    import mixing
    return mixing._cohort_jobs()


def run(workers=4):
    jobs = _jobs()
    print(f"{len(jobs)} seasons with at least {COHORT_MIN_PAIRS} tight pairs",
          flush=True)
    recs = []
    with mp.Pool(workers) as pool:
        for i, rec in enumerate(pool.starmap(_one, jobs), 1):
            recs.append(rec)
            print(f"  {i}/{len(jobs)} {rec['water_year']} "
                  f"{rec['early']}..{rec['late']} "
                  + (f"ok {rec['secs']}s {rec['cohort_km2']} km2"
                     if rec.get("ok") else str(rec.get("error"))), flush=True)
    recs.sort(key=lambda r: r["water_year"])
    (CACHE / "depth_pairs.json").write_text(json.dumps(recs, indent=1))
    print(f"{sum(1 for r in recs if r.get('ok'))} of {len(recs)} ok", flush=True)
    return recs


def load(path=None):
    recs = json.loads((path or CACHE / "depth_pairs.json").read_text())
    ok = [r for r in recs
          if r.get("ok") and r["cohort_km2"] >= MIN_COHORT_KM2]
    return recs, ok


def _median(vals):
    v = [x for x in vals if x is not None]
    return round(float(np.median(v)), REFL_DP) if v else None


def summarise(recs=None, ok=None):
    """Pooled medians per stratum, for the cohort and for the dry control."""
    if recs is None:
        recs, ok = load()
    if ok is None:
        ok = [r for r in recs if r.get("ok")]
    if not ok:
        raise ValueError("depth_pairs.json holds no usable season")

    st = {"seasons": len(ok), "seasons_read": len(recs),
          "cap": CAP, "interior_from": INTERIOR_FROM,
          "strata": [{"name": n, "lo": lo, "hi": hi, "metres": STRATA_M[n]}
                     for n, lo, hi in STRATA],
          "min_stratum_px": MIN_STRATUM_PX}

    for pop in ("cohort", "dry"):
        out = {}
        for name, _lo, _hi in STRATA:
            rows = [r[pop][name] for r in ok if r[pop][name]["enough"]]
            rec = {"seasons": len(rows),
                   "km2": _median([x["km2"] for x in rows])}
            for band in list(BANDS) + ["ndvi"]:
                vals = [x["d"][band] for x in rows]
                rec[f"median_d_{band}"] = _median(vals)
                good = [v for v in vals if v is not None]
                rec[f"up_{band}"] = sum(1 for v in good if v > 0)
                rec[f"down_{band}"] = sum(1 for v in good if v < 0)
                rec[f"n_{band}"] = len(good)
                # The level, not only the change -- 22 December's lesson, that
                # a ratio climbing off a low floor moves without arriving.
                for tag in ("early", "late"):
                    rec[f"{tag}_{band}"] = _median(
                        [x[tag][band] for x in rows])
            # Shallowing's forbidden ordering, inside this stratum: it requires
            # green to rise most and NIR least. This records which way the
            # stratum actually went, so the prose cannot assert it.
            g, r_, n_ = (rec["median_d_green"], rec["median_d_red"],
                         rec["median_d_nir"])
            rec["shallowing_order"] = shallowing_order(g, r_, n_)
            rec["nir_over_green"] = nir_over_green(g, n_)
            out[name] = rec
        st[pop] = out

    # The gradient itself, as one number per band and population: the near
    # stratum's median change minus the deep one's.
    st["gradient"] = {}
    for pop in ("cohort", "dry"):
        st["gradient"][pop] = {}
        for band in list(BANDS) + ["ndvi"]:
            a = st[pop]["near"][f"median_d_{band}"]
            b = st[pop]["deep"][f"median_d_{band}"]
            st["gradient"][pop][band] = (None if a is None or b is None
                                         else round(a - b, REFL_DP))

    # Per-season, so the pooled medians can be checked against the records they
    # came from, and so a reader can see how many seasons agree with the sign.
    st["per_season"] = [
        {"water_year": r["water_year"], "early": r["early"], "late": r["late"],
         "late_season_day": r["late_season_day"],
         "cohort_km2": r["cohort_km2"],
         "cohort": {n: {"km2": r["cohort"][n]["km2"],
                        "enough": r["cohort"][n]["enough"],
                        "d": r["cohort"][n]["d"]} for n, _l, _h in STRATA},
         "dry": {n: {"km2": r["dry"][n]["km2"],
                     "enough": r["dry"][n]["enough"],
                     "d": r["dry"][n]["d"]} for n, _l, _h in STRATA}}
        for r in ok]

    # Does the cohort's NIR change fall with distance inside the edge? Ranked
    # over every (season, stratum) cell that has enough pixels, so a single
    # season cannot carry it.
    xs, ys = [], []
    for i, (name, _lo, _hi) in enumerate(STRATA):
        for r in ok:
            cell = r["cohort"][name]
            if cell["enough"] and cell["d"]["nir"] is not None:
                xs.append(i)
                ys.append(cell["d"]["nir"])
    st["nir_rank_rho"] = (round(spearman(xs, ys), 3) if len(xs) > 2 else None)
    st["nir_rank_n"] = len(xs)
    return st


def verify_from_pairs():
    """Recompute depth.json from the committed per-pair record, with no network.

    The per-pair record is 40 KB of medians -- no imagery -- so a runner can
    redo every published figure in this section from it and diff the result.
    The standing caveat, a fourth time: this catches a published number
    drifting from the record it was measured from. It does not catch the
    populations being built wrongly, because that needs the scenes. That is
    covered by T18.1 to T18.11 on fixtures with hand-computed answers, and
    above all by T18.13, which asserts that this module's cohort is the cohort
    ``turbidity.py`` measured, area for area, keyed on the water year.
    """
    fresh = summarise()
    have = json.loads((CACHE / "depth.json").read_text())
    if fresh != have:
        raise SystemExit("depth.json differs from a recompute from "
                         "depth_pairs.json")
    print("depth.json recomputes from depth_pairs.json: no differences",
          flush=True)
    return True


def write(st=None):
    if st is None:
        st = summarise()
    (CACHE / "depth.json").write_text(json.dumps(st, indent=1))
    return st


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["run", "summarise", "verify"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.action == "verify":
        verify_from_pairs()
        raise SystemExit(0)
    if a.action == "run":
        run(a.workers)
    st = write()
    print(json.dumps({k: v for k, v in st.items()
                      if k not in ("per_season",)}, indent=1))

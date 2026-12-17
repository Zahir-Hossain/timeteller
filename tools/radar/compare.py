"""Two instruments over the same ground, within a day of each other.

This is the chapter's spine and the reason it is worth building. Chapter nine
measured water in this basin with an optical index (MNDWI) on 312 cloud-free
Landsat scenes, and could only ever see the drained half of the year. Chapter ten
measures it with radar backscatter and can see all twelve months. Before the
radar record is allowed to say anything about the months the optical record
cannot reach, it has to be asked how well it agrees with the optical record in
the months where **both** instruments saw this ground.

The comparison is built on *near-coincident* acquisitions, not on averages.
A draining basin has no single "November state" -- chapter nine found two
cloud-free Novembers eight days apart disagreeing by 352 km2 -- so pairing an
epoch mean with an epoch mean would hide the disagreement being measured inside
the disagreement of the dates. Pairs are formed between one Landsat scene and
one Sentinel-1 pass:

* ``TIGHT_DAYS`` = 1. The headline set. One day apart or less, so the basin has
  had at most one day to move between the two looks.
* ``NEAR_DAYS`` = 4. A wider set, reported separately and never mixed into the
  headline, because at four days the basin's own movement is part of the
  residual.

Two things are measured.

1. **Area against area**, for every pair, from the two pipelines' own per-scene
   records. Costs nothing: no imagery is read. This answers "do the two
   instruments rise and fall together".
2. **Pixel against pixel**, for the tight pairs, by re-reading both scenes onto
   the shared 30 m grid. This answers the question that matters -- *where* they
   disagree, and in which direction. A radar flood map is expected to
   **under-report** water under vegetation, because water beneath standing reeds
   or paddy double-bounces off the stems and the surface and comes back bright,
   not dark. If that is happening here, it appears as optical-water pixels that
   radar calls dry, concentrated at the vegetated margins rather than scattered.

Nothing here calibrates radar against truth. Neither instrument is truth. What
it produces is a statement of how far apart two independent measurements of the
same thing are, and a defensible choice of decibel rung.
"""
import datetime as dt
import importlib.util
import json
import multiprocessing as mp
import pathlib
import sys
import time

import numpy as np

DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))

import fetch as radar_fetch  # noqa: E402
from fetch import THRESHOLDS_DB, read_vv, to_db  # noqa: E402
from grid import HAORS_DIR, PIXEL_KM2, assert_same_grid  # noqa: E402

CACHE = DIR / "cache"
TIGHT_DAYS = 1
NEAR_DAYS = 4
KEYS = ("w20", "w18", "w16")


def _load_haors_fetch():
    """Load ``tools/haors/fetch.py`` without its ``grid`` import hitting ours.

    Both chapters call their grid module ``grid.py``. ``haors/fetch.py`` does a
    module-level ``from grid import ...``, so ``grid`` must name *its* grid for
    the duration of that exec and ours again afterwards. Names already bound in
    this module are unaffected, because an import binds a name once.
    """
    gspec = importlib.util.spec_from_file_location("haors_grid2",
                                                   HAORS_DIR / "grid.py")
    hg = importlib.util.module_from_spec(gspec)
    gspec.loader.exec_module(hg)
    saved = sys.modules.get("grid")
    sys.modules["grid"] = hg
    try:
        fspec = importlib.util.spec_from_file_location("haors_fetch",
                                                       HAORS_DIR / "fetch.py")
        hf = importlib.util.module_from_spec(fspec)
        sys.modules["haors_fetch"] = hf
        fspec.loader.exec_module(hf)
    finally:
        if saved is not None:
            sys.modules["grid"] = saved
        else:
            sys.modules.pop("grid", None)
    return hf


def _d(s):
    return dt.date.fromisoformat(s[:10])


def build_pairs(max_days=NEAR_DAYS):
    """Every (optical scene, radar pass) pair within ``max_days``.

    A Landsat scene may match at most one radar pass inside 4 days, because the
    orbit's revisit here is 12 days; where two optical scenes of the same date
    exist (two platforms), both are kept as separate pairs.
    """
    opt = json.loads((HAORS_DIR / "cache" / "series.json").read_text())
    rad = [r for r in json.loads((CACHE / "series.json").read_text())
           if r.get("ok") and r.get("accepted")]
    rbyd = {r["date"]: r for r in rad}
    rdates = sorted(rbyd)
    pairs = []
    for o in opt:
        if not rdates:
            break
        od = _d(o["date"])
        best = min(rdates, key=lambda r: (abs((_d(r) - od).days), r))
        gap = abs((_d(best) - od).days)
        if gap > max_days:
            continue
        r = rbyd[best]
        pairs.append({
            "optical_id": o["id"], "optical_date": o["date"],
            "optical_platform": o["platform"], "optical_cloud": o["cloud"],
            "radar_id": r["id"], "radar_date": r["date"],
            "radar_platform": r["platform"],
            "gap_days": gap, "month": int(o["date"][5:7]),
            "optical_km2": {t: o[f"water_km2@{t:+.2f}"]
                            for t in (-0.10, 0.00, 0.10)},
            "radar_km2": {k: r[f"km2_{k}"] for k in KEYS},
        })
    return pairs


def area_agreement(pairs):
    """How closely the two instruments' areas track, per rung and per index."""
    out = {}
    for tight in (True, False):
        sub = [p for p in pairs if (p["gap_days"] <= TIGHT_DAYS) == tight]
        if len(sub) < 3:
            continue
        name = "tight" if tight else "near_only"
        rec = {"n_pairs": len(sub),
               "dates": [p["optical_date"] for p in sub]}
        for k in KEYS:
            r = np.array([p["radar_km2"][k] for p in sub], float)
            for t in (-0.10, 0.00, 0.10):
                o = np.array([p["optical_km2"][t] for p in sub], float)
                # Pearson r on the areas, plus the median ratio. The ratio is the
                # number that says which instrument reports more water, and by
                # how much; the correlation says whether they move together.
                rr = float(np.corrcoef(r, o)[0, 1])
                rec[f"{k}@{t:+.2f}"] = {
                    "pearson_r": round(rr, 4),
                    "median_ratio_radar_over_optical":
                        round(float(np.median(r / np.maximum(o, 1e-9))), 4),
                    "median_optical_km2": round(float(np.median(o)), 1),
                    "median_radar_km2": round(float(np.median(r)), 1),
                }
        out[name] = rec
    return out


def _pixel_one(job):
    """Confusion between one optical scene and one radar pass, pixel by pixel."""
    hf = _load_haors_fetch()
    t0 = time.time()
    try:
        item = _stac_item(hf, job["optical_id"])
        mndwi, ovalid = hf.read_scene(item)
        a, rvalid = read_vv(job["radar_vv"])
    except Exception as exc:                            # noqa: BLE001
        return {**job, "ok": False,
                "error": f"{type(exc).__name__}: {exc}"[:300]}
    db = to_db(a, rvalid)
    both = ovalid & rvalid
    rec = {"optical_date": job["optical_date"], "radar_date": job["radar_date"],
           "gap_days": job["gap_days"], "month": job["month"],
           "optical_platform": job["optical_platform"], "ok": True,
           "both_valid_km2": round(float(both.sum()) * PIXEL_KM2, 2),
           "secs": round(time.time() - t0, 1), "cells": {}}
    for ti, t in enumerate((-0.10, 0.00, 0.10)):
        ow = both & (mndwi > t)
        for k, thr in zip(KEYS, THRESHOLDS_DB):
            rw = both & (db < thr)
            tp = int((ow & rw).sum())
            fn = int((ow & ~rw).sum())          # optical water, radar dry
            fp = int((~ow & rw).sum())          # radar water, optical dry
            tn = int((~ow & ~rw).sum())
            rec["cells"][f"{k}@{t:+.2f}"] = {
                "both_water_km2": round(tp * PIXEL_KM2, 2),
                "optical_only_km2": round(fn * PIXEL_KM2, 2),
                "radar_only_km2": round(fp * PIXEL_KM2, 2),
                "both_dry_km2": round(tn * PIXEL_KM2, 2),
            }
    return rec


def _stac_item(hf, scene_id):
    """Re-fetch one Landsat STAC item by id, for its signed asset hrefs."""
    import urllib.request
    url = ("https://planetarycomputer.microsoft.com/api/stac/v1/collections/"
           f"landsat-c2-l2/items/{scene_id}")
    with urllib.request.urlopen(url, timeout=120) as f:
        return json.load(f)


def pixel_pass(workers=4, max_pairs=None):
    assert_same_grid()
    pairs = [p for p in build_pairs() if p["gap_days"] <= TIGHT_DAYS]
    rad = {r["id"]: r for r in json.loads((CACHE / "series.json").read_text())}
    scenes = {s["id"]: s for s in json.loads(
        (DIR / "data" / "scenes.json").read_text())}
    bydate = {}
    for s in scenes.values():
        bydate.setdefault(s["date"], []).append(s)
    jobs = []
    for p in pairs:
        g = bydate.get(p["radar_date"], [])
        if len(g) != 1:
            # A two-slice pass needs both hrefs mosaicked; the pixel comparison
            # takes only single-slice passes so that one read is one pass.
            continue
        jobs.append({**p, "radar_vv": g[0]["vv"]})
    if max_pairs:
        jobs = jobs[:max_pairs]
    print(f"{len(jobs)} tight single-slice pairs", flush=True)
    out = []
    with mp.Pool(workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(_pixel_one, jobs), 1):
            out.append(rec)
            print(f"  {i}/{len(jobs)} {rec['optical_date']} "
                  f"{'ok' if rec.get('ok') else rec.get('error')}", flush=True)
    out.sort(key=lambda r: r["optical_date"])
    (CACHE / "pixel_pairs.json").write_text(json.dumps(out, indent=1))
    return out


def summarise_pixels():
    """Collapse the per-pair confusion matrices into the figures the page cites.

    Medians, not means: one atypical date -- and July 2022 sits weeks after a
    catastrophic Sylhet flood -- should not set a headline. The direction of the
    disagreement is reported as both halves, never as a single error figure,
    because "optical says water, radar says dry" and its reverse have completely
    different causes and only one of them is the vegetation effect.
    """
    pairs = [p for p in json.loads((CACHE / "pixel_pairs.json").read_text())
             if p.get("ok")]
    if not pairs:
        return None
    key = f"w18@+0.00"
    oo = np.array([p["cells"][key]["optical_only_km2"] for p in pairs], float)
    ro = np.array([p["cells"][key]["radar_only_km2"] for p in pairs], float)
    bw = np.array([p["cells"][key]["both_water_km2"] for p in pairs], float)
    out = {
        "n_pairs": len(pairs), "rung": "-18 dB", "mndwi": 0.00,
        "median_optical_only_km2": round(float(np.median(oo)), 1),
        "median_radar_only_km2": round(float(np.median(ro)), 1),
        "median_both_water_km2": round(float(np.median(bw)), 1),
        "pairs_optical_only_larger": int((oo > ro).sum()),
        "median_both_valid_km2": round(float(np.median(
            [p["both_valid_km2"] for p in pairs])), 1),
        "by_rung": {},
    }
    for k in KEYS:
        for t in (-0.10, 0.00, 0.10):
            kk = f"{k}@{t:+.2f}"
            a = np.array([p["cells"][kk]["optical_only_km2"] for p in pairs])
            b = np.array([p["cells"][kk]["radar_only_km2"] for p in pairs])
            c = np.array([p["cells"][kk]["both_water_km2"] for p in pairs])
            # Which rung comes closest to the optical map: the rung whose total
            # disagreement is smallest. Stated as a comparison between two
            # measurements, NOT as a calibration against truth.
            out["by_rung"][kk] = {
                "median_optical_only_km2": round(float(np.median(a)), 1),
                "median_radar_only_km2": round(float(np.median(b)), 1),
                "median_both_water_km2": round(float(np.median(c)), 1),
                "median_disagreement_km2": round(float(np.median(a + b)), 1),
            }
    best = min(out["by_rung"], key=lambda k: out["by_rung"][k]["median_disagreement_km2"])
    out["closest_rung_at_mndwi_0"] = min(
        [k for k in out["by_rung"] if k.endswith("@+0.00")],
        key=lambda k: out["by_rung"][k]["median_disagreement_km2"])
    out["closest_overall"] = best
    (CACHE / "pixel_summary.json").write_text(json.dumps(out, indent=1))
    return out


# ---------------------------------------------------------------------------
# The second geometry
# ---------------------------------------------------------------------------
#
# Everything above compares radar against an optical index. This compares the
# radar against *itself from the other side*.
#
# Sentinel-1 looks sideways. Relative orbit 41 crosses this basin ascending,
# looking east; relative orbit 77 crosses it descending, looking west, at a
# different incidence angle. Backscatter depends on both, so the two orbits are
# two instruments in every sense that matters here, which is exactly why orbit
# 77 was held out of the measurement series rather than mixed into it. Pooled on
# its own it answers the one question a single-geometry record cannot: **is the
# annual cycle a property of this basin, or of one look direction?**
#
# Three things are measured, none of which reads imagery -- the two pooled
# files and the two per-pass records carry everything:
#
# 1. **The twelve-month curve from each orbit**, at every rung. Shape first:
#    peak month, trough month and the peak-to-trough ratio. The ratio is the
#    figure that should survive a change of instrument if the basin is really
#    doing this; the level is the figure that should not be expected to.
# 2. **Pixel against pixel**, per month, over pixels both orbits observed enough
#    times to be worth comparing. A cycle that agrees in total while disagreeing
#    everywhere in place would be an agreement by coincidence.
# 3. **Near-coincident passes between the two orbits.** The two cross this
#    ground on different days of the 12-day cycle, but they come within a day of
#    each other often enough to give a set of pairs with no pooling in them at
#    all -- the cleanest form of the question, and the one with the basin's own
#    movement almost removed.
#
# What this can and cannot settle: agreement does not make either geometry
# right. Both share the same physics, so both under-report flooded vegetation in
# the same direction, and a shared bias is precisely what a shared instrument
# family cannot find. Disagreement, on the other hand, would be decisive.

# Two days, not one, and the number is a measurement rather than a preference.
# The optical/radar pairs above use one day because Landsat and Sentinel-1 are
# unrelated missions whose ground tracks coincide whenever they coincide. These
# two orbits are not independent in that way: both are Sentinel-1, and over this
# window they sit at a **fixed offset of two days** in the repeat cycle. Of 315
# accepted ascending passes, 233 have a descending pass exactly two days away
# and **not one has a descending pass any closer** -- the minimum gap over the
# whole twelve-year record is 2. A one-day window therefore yields zero pairs,
# which is a fact about where the satellite is and not about this code, and
# T11.6 asserts it so nobody reads the zero as a bug. The cost is stated with
# the result: in a rising monsoon the basin itself moves within two days, so
# the residual is the look direction plus two days of weather.
GEOM_PAIR_DAYS = 2
MIN_PIXEL_OBS = 5          # per month, per orbit, to enter the pixel comparison


def _pooled(which):
    name = "pooled.npz" if which == "main" else "pooled_check.npz"
    f = CACHE / name
    if not f.exists():
        raise SystemExit(f"{f} not found -- run accumulate.py ... {which}")
    return np.load(f)


def _series(which):
    name = "series.json" if which == "main" else "series_check.json"
    return [r for r in json.loads((CACHE / name).read_text())
            if r.get("ok") and r.get("accepted")]


def _occ(pooled, key, m):
    """Per-pixel low-backscatter occurrence in one month, and its observed mask."""
    obs = pooled[f"n{m:02d}"].astype(np.int64)
    wet = pooled[f"{key}{m:02d}"].astype(np.int64)
    occ = np.zeros(obs.shape, np.float64)
    np.divide(wet, obs, out=occ, where=obs > 0)
    return occ, obs


def geometry_curves():
    """The twelve-month curve from each orbit, at each rung, with its shape."""
    import summarise as S
    out = {}
    for which in ("main", "check"):
        pooled = _pooled(which)
        rec = {}
        for key, thr in zip(KEYS, THRESHOLDS_DB):
            ma = S.month_areas(pooled, key)
            peak = max(S.MONTHS, key=lambda m: ma[m]["dark_km2"])
            trough = min(S.MONTHS, key=lambda m: ma[m]["dark_km2"])
            rec[key] = {
                "db": thr,
                "month_km2": {str(m): ma[m]["dark_km2"] for m in S.MONTHS},
                "peak_month": peak, "trough_month": trough,
                "peak_km2": ma[peak]["dark_km2"],
                "trough_km2": ma[trough]["dark_km2"],
                "ratio": round(ma[peak]["dark_km2"]
                               / max(ma[trough]["dark_km2"], 1e-9), 2),
                "monsoon_km2": round(float(np.mean(
                    [ma[m]["dark_km2"] for m in S.MONSOON])), 1),
                "mean_obs_per_month": {str(m): ma[m]["mean_obs"]
                                       for m in S.MONTHS},
            }
        ser = _series(which)
        rec["passes"] = len(ser)
        rec["first"], rec["last"] = ser[0]["date"], ser[-1]["date"]
        rec["orbit"] = (radar_fetch.ORBIT if which == "main"
                        else radar_fetch.CHECK_ORBIT)
        rec["orbit_state"] = (radar_fetch.ORBIT_STATE if which == "main"
                              else radar_fetch.CHECK_ORBIT_STATE)
        # Asserted here rather than trusted: a pooled file is just an array, so
        # the only guard against pooling the wrong scene list into the wrong
        # name is to check the per-pass record it was written beside.
        scenes = json.loads((DIR / "data" / (
            "scenes.json" if which == "main" else "scenes_check.json")).read_text())
        orbits = {x["relative_orbit"] for x in scenes}
        if orbits != {rec["orbit"]}:
            raise AssertionError(
                f"{which} scene list holds orbits {sorted(orbits)}, "
                f"expected {rec['orbit']}")
        out[which] = rec
    # Shape agreement between the two curves, rung by rung.
    import summarise as S2
    agree = {}
    for key in KEYS:
        a = np.array([out["main"][key]["month_km2"][str(m)] for m in S2.MONTHS])
        b = np.array([out["check"][key]["month_km2"][str(m)] for m in S2.MONTHS])
        agree[key] = {
            "pearson_r": round(float(np.corrcoef(a, b)[0, 1]), 4),
            # Rank correlation, because the claim is about the SHAPE of the
            # year: a curve scaled by a constant has r = 1 and also keeps every
            # month's rank, but a curve whose peak has moved loses both.
            "spearman_rho": round(float(np.corrcoef(
                np.argsort(np.argsort(a)), np.argsort(np.argsort(b)))[0, 1]), 4),
            "median_ratio_check_over_main": round(
                float(np.median(b / np.maximum(a, 1e-9))), 4),
            "same_peak_month": out["main"][key]["peak_month"]
                               == out["check"][key]["peak_month"],
            "same_trough_month": out["main"][key]["trough_month"]
                                 == out["check"][key]["trough_month"],
            "ratio_main": out["main"][key]["ratio"],
            "ratio_check": out["check"][key]["ratio"],
        }
    out["shape_agreement"] = agree
    return out


def geometry_pixels(key="w18"):
    """Per-pixel occurrence agreement, month by month, over co-observed pixels."""
    import summarise as S
    A, B = _pooled("main"), _pooled("check")
    rows = {}
    for m in S.MONTHS:
        oa, na = _occ(A, key, m)
        ob, nb = _occ(B, key, m)
        both = (na >= MIN_PIXEL_OBS) & (nb >= MIN_PIXEL_OBS)
        if not both.any():
            continue
        x, y = oa[both], ob[both]
        d = y - x
        # A correlation over pixels that are nearly all zero in a dry month is
        # dominated by the dry ground, so the mean absolute difference is
        # reported beside it and the wet subset separately.
        wet = (x > 0.5) | (y > 0.5)
        rows[str(m)] = {
            "co_observed_km2": round(float(both.sum()) * PIXEL_KM2, 1),
            "pearson_r": round(float(np.corrcoef(x, y)[0, 1]), 4)
                         if x.std() > 0 and y.std() > 0 else None,
            "mean_abs_diff": round(float(np.abs(d).mean()), 4),
            "mean_diff_check_minus_main": round(float(d.mean()), 4),
            "either_wet_km2": round(float(wet.sum()) * PIXEL_KM2, 1),
            "both_wet_km2": round(float(((x > 0.5) & (y > 0.5)).sum())
                                  * PIXEL_KM2, 1),
            "main_only_wet_km2": round(float(((x > 0.5) & (y <= 0.5)).sum())
                                       * PIXEL_KM2, 1),
            "check_only_wet_km2": round(float(((x <= 0.5) & (y > 0.5)).sum())
                                        * PIXEL_KM2, 1),
        }
    # The duration map -- how many months of the year a pixel is dark at all --
    # is what the page's colour carries, so it is the map that has to agree.
    da = np.zeros(A["n01"].shape, np.int16)
    db_ = np.zeros(A["n01"].shape, np.int16)
    seen = np.ones(A["n01"].shape, bool)
    for m in S.MONTHS:
        oa, na = _occ(A, key, m)
        ob, nb = _occ(B, key, m)
        seen &= (na >= MIN_PIXEL_OBS) & (nb >= MIN_PIXEL_OBS)
        da += (oa > S.ONSET).astype(np.int16)
        db_ += (ob > S.ONSET).astype(np.int16)
    x, y = da[seen].astype(float), db_[seen].astype(float)
    dur = {
        "co_observed_all_months_km2": round(float(seen.sum()) * PIXEL_KM2, 1),
        "pearson_r": round(float(np.corrcoef(x, y)[0, 1]), 4),
        "mean_months_main": round(float(x.mean()), 3),
        "mean_months_check": round(float(y.mean()), 3),
        "ever_dark_main_km2": round(float((x > 0).sum()) * PIXEL_KM2, 1),
        "ever_dark_check_km2": round(float((y > 0).sum()) * PIXEL_KM2, 1),
        "ever_dark_both_km2": round(float(((x > 0) & (y > 0)).sum())
                                    * PIXEL_KM2, 1),
        "all_twelve_main_km2": round(float((x >= 12).sum()) * PIXEL_KM2, 1),
        "all_twelve_check_km2": round(float((y >= 12).sum()) * PIXEL_KM2, 1),
        "within_one_month_frac": round(float((np.abs(x - y) <= 1).mean()), 4),
    }
    return {"rung": key, "min_pixel_obs": MIN_PIXEL_OBS,
            "by_month": rows, "duration": dur}


def geometry_pairs(max_days=GEOM_PAIR_DAYS):
    """Accepted passes of the two orbits within ``max_days`` of each other.

    No pooling and almost no time between the two looks, so what is left is the
    look direction. Each main pass is matched to its nearest check pass and a
    check pass is used at most once, so one unusually central date cannot carry
    several pairs.
    """
    a, b = _series("main"), _series("check")
    bb = sorted(b, key=lambda r: r["date"])
    used, pairs = set(), []
    for r in sorted(a, key=lambda r: r["date"]):
        cand = [(abs((_d(x["date"]) - _d(r["date"])).days), x) for x in bb
                if x["id"] not in used]
        if not cand:
            break
        gap, best = min(cand, key=lambda t: (t[0], t[1]["date"]))
        if gap > max_days:
            continue
        used.add(best["id"])
        pairs.append({
            "main_date": r["date"], "check_date": best["date"], "gap_days": gap,
            "month": int(r["date"][5:7]),
            "main_km2": {k: r[f"km2_{k}"] for k in KEYS},
            "check_km2": {k: best[f"km2_{k}"] for k in KEYS},
            "main_p50_db": r.get("p50_db"), "check_p50_db": best.get("p50_db"),
        })
    out = {"max_days": max_days, "n_pairs": len(pairs), "pairs": pairs}
    if len(pairs) >= 3:
        for k in KEYS:
            x = np.array([p["main_km2"][k] for p in pairs], float)
            y = np.array([p["check_km2"][k] for p in pairs], float)
            out[k] = {
                "pearson_r": round(float(np.corrcoef(x, y)[0, 1]), 4),
                "median_ratio_check_over_main": round(
                    float(np.median(y / np.maximum(x, 1e-9))), 4),
                "median_main_km2": round(float(np.median(x)), 1),
                "median_check_km2": round(float(np.median(y)), 1),
                "pairs_check_larger": int((y > x).sum()),
            }
        p50a = np.array([p["main_p50_db"] for p in pairs
                         if p["main_p50_db"] is not None], float)
        p50b = np.array([p["check_p50_db"] for p in pairs
                         if p["check_p50_db"] is not None], float)
        if len(p50a) and len(p50b):
            # The median backscatter of the whole window is the plainest
            # statement of "one geometry is brighter than the other", and it is
            # independent of any rung.
            out["median_p50_db_main"] = round(float(np.median(p50a)), 2)
            out["median_p50_db_check"] = round(float(np.median(p50b)), 2)
            out["median_p50_db_offset"] = round(
                float(np.median(p50b) - np.median(p50a)), 2)
    return out


def geometry():
    curves = geometry_curves()
    pix = geometry_pixels()
    pairs = geometry_pairs()
    out = {"curves": curves, "pixels": pix, "pairs": pairs}
    (CACHE / "geometry.json").write_text(json.dumps(out, indent=1))
    return out


# ---------------------------------------------------------------------------
# The second polarization, tested against the disagreement it is meant to explain
# ---------------------------------------------------------------------------
#
# ``vegetation.py`` defines a co-polarized brightening class and argues it is
# what a flooded canopy looks like. On its own that is a plausible story about a
# number. This section is the test of it, and the test is available only because
# the chapter already measured the thing the story is meant to explain: on near-
# coincident dates the optical index calls about 351 km2 per date water that the
# radar does not call dark, and the disagreement runs the same way in 32 of 32
# pairs.
#
# So: take those same pairs, read VH as well, and ask what fraction of the
# *disagreeing* pixels show the co-polarized signature -- against what fraction
# of the pixels the two instruments **agree** are dry land. The second number is
# the control, and it is not optional: a discriminator that fires on a third of
# the disagreement and a third of the dry land has discriminated nothing.
#
# Two limits, both stated on the page rather than here alone.
#
# * **Every tight pair falls between October and March.** Cloud is why the
#   optical record has no monsoon, which is the whole reason this chapter
#   exists, so the discriminator can only ever be tested in the drained half of
#   the year -- the half where there is least flooded vegetation to find. What
#   it does in July is an inference from what it does in November.
# * **The classification here is at pass level**, against the ten-year March
#   mean, so it carries a single pass's speckle where ``vegetation.py`` carries
#   a monthly mean's. That makes it noisier, not biased, and the control class
#   absorbs a symmetric noise floor.

POL_GAIN_DB = 2.0


def _pol_baseline():
    """The per-pixel March mean VV and VV/VH ratio, in hundredths of a decibel."""
    z = np.load(CACHE / "pooled_pol.npz")
    vv = z["vv03"].astype(np.int32)
    vh = z["vh03"].astype(np.int32)
    ok = (z["n03"] > 0) & (vv != -32768) & (vh != -32768)
    return vv, vv - vh, ok


def _pol_pixel_one(job):
    """One optical scene against one dual-polarization radar pass."""
    hf = _load_haors_fetch()
    t0 = time.time()
    try:
        bvv, bratio, bok = _pol_baseline()
        item = _stac_item(hf, job["optical_id"])
        mndwi, ovalid = hf.read_scene(item)
        a, v1 = read_vv(job["radar_vv"])
        h, v2 = read_vv(job["radar_vh"])
    except Exception as exc:                            # noqa: BLE001
        return {**{k: v for k, v in job.items() if not k.startswith("radar_v")},
                "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    rvalid = v1 & v2
    dvv = to_db(a, rvalid)
    dvh = to_db(h, rvalid)
    both = ovalid & rvalid & bok
    g = POL_GAIN_DB
    # Pass-level brightening against this pixel's own March mean. The baseline
    # is in hundredths of a decibel; convert it once rather than scaling the
    # pass, so the two sides of the comparison are the same quantity.
    up_vv = (dvv - bvv / 100.0)
    up_r = ((dvv - dvh) - bratio / 100.0)
    rec = {"optical_date": job["optical_date"], "radar_date": job["radar_date"],
           "gap_days": job["gap_days"], "month": job["month"], "ok": True,
           "gain_db": g,
           "both_valid_km2": round(float(both.sum()) * PIXEL_KM2, 2),
           "secs": round(time.time() - t0, 1), "cells": {}}
    copol = both & (up_vv >= g) & (up_r >= g)
    depol = both & (up_vv >= g) & (up_r <= -g)
    for t in (-0.10, 0.00, 0.10):
        ow = both & (mndwi > t)
        for k, thr in zip(KEYS, THRESHOLDS_DB):
            rw = both & (dvv < thr)
            miss = ow & ~rw            # optical water, radar not dark
            agree_dry = ~ow & ~rw      # both call it dry land
            rec["cells"][f"{k}@{t:+.2f}"] = {
                "miss_km2": round(float(miss.sum()) * PIXEL_KM2, 2),
                "miss_copol_km2": round(float((miss & copol).sum()) * PIXEL_KM2, 2),
                "miss_depol_km2": round(float((miss & depol).sum()) * PIXEL_KM2, 2),
                "dry_km2": round(float(agree_dry.sum()) * PIXEL_KM2, 2),
                "dry_copol_km2": round(float((agree_dry & copol).sum()) * PIXEL_KM2, 2),
                "dry_depol_km2": round(float((agree_dry & depol).sum()) * PIXEL_KM2, 2),
            }
    return rec


def polarization_pixels(workers=3, max_pairs=None):
    """Re-read every tight single-slice pair in both polarizations."""
    assert_same_grid()
    if not (CACHE / "pooled_pol.npz").exists():
        raise SystemExit("run pol.py first: cache/pooled_pol.npz is missing")
    pairs = [p for p in build_pairs() if p["gap_days"] <= TIGHT_DAYS]
    scenes = json.loads((DIR / "data" / "scenes.json").read_text())
    bydate = {}
    for s in scenes:
        bydate.setdefault(s["date"], []).append(s)
    jobs, skipped = [], []
    for p in pairs:
        g = bydate.get(p["radar_date"], [])
        if len(g) != 1:
            skipped.append((p["radar_date"], "two slices"))
            continue
        if not g[0].get("vh"):
            skipped.append((p["radar_date"], "single polarization"))
            continue
        jobs.append({**p, "radar_vv": g[0]["vv"], "radar_vh": g[0]["vh"]})
    if max_pairs:
        jobs = jobs[:max_pairs]
    print(f"{len(jobs)} tight single-slice dual-pol pairs; "
          f"{len(skipped)} skipped {skipped}", flush=True)
    out = []
    with mp.Pool(workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(_pol_pixel_one, jobs), 1):
            out.append(rec)
            print(f"  {i}/{len(jobs)} {rec['optical_date']} "
                  f"{'ok' if rec.get('ok') else rec.get('error')}", flush=True)
    out.sort(key=lambda r: r["optical_date"])
    (CACHE / "pol_pairs.json").write_text(json.dumps(out, indent=1))
    return out


def summarise_polarization():
    """Does the signature pick out the disagreement rather than the dry land?"""
    pairs = [p for p in json.loads((CACHE / "pol_pairs.json").read_text())
             if p.get("ok")]
    out = {"n_pairs": len(pairs), "gain_db": POL_GAIN_DB,
           "months": sorted({p["month"] for p in pairs}),
           "first": min(p["optical_date"] for p in pairs),
           "last": max(p["optical_date"] for p in pairs), "by_cell": {}}
    for cell in pairs[0]["cells"]:
        ms, ds, pr = [], [], []
        for p in pairs:
            c = p["cells"][cell]
            if c["miss_km2"] > 0:
                ms.append(c["miss_copol_km2"] / c["miss_km2"])
            if c["dry_km2"] > 0:
                ds.append(c["dry_copol_km2"] / c["dry_km2"])
            if c["miss_km2"] > 0 and c["dry_km2"] > 0:
                pr.append((c["miss_copol_km2"] / c["miss_km2"])
                          - (c["dry_copol_km2"] / c["dry_km2"]))
        out["by_cell"][cell] = {
            "median_miss_km2": round(float(np.median(
                [p["cells"][cell]["miss_km2"] for p in pairs])), 2),
            "median_miss_copol_km2": round(float(np.median(
                [p["cells"][cell]["miss_copol_km2"] for p in pairs])), 2),
            "median_copol_share_of_miss": round(float(np.median(ms)), 4)
            if ms else None,
            "median_copol_share_of_agreed_dry": round(float(np.median(ds)), 4)
            if ds else None,
            "median_share_difference": round(float(np.median(pr)), 4)
            if pr else None,
            "pairs_with_miss_share_above_dry_share":
                int(sum(1 for x in pr if x > 0)),
            "pairs_compared": len(pr),
            "median_depol_share_of_miss": round(float(np.median(
                [p["cells"][cell]["miss_depol_km2"]
                 / p["cells"][cell]["miss_km2"] for p in pairs
                 if p["cells"][cell]["miss_km2"] > 0])), 4) if ms else None,
        }
    k = f"w18@+0.00"
    out["headline"] = out["by_cell"][k]
    (CACHE / "pol_agreement.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "areas"
    if what == "areas":
        pairs = build_pairs()
        (CACHE / "pairs.json").write_text(json.dumps(pairs, indent=1))
        ag = area_agreement(pairs)
        (CACHE / "area_agreement.json").write_text(json.dumps(ag, indent=1))
        print(f"{len(pairs)} pairs within {NEAR_DAYS} days; "
              f"{sum(1 for p in pairs if p['gap_days'] <= TIGHT_DAYS)} tight")
        for name, rec in ag.items():
            print(f"-- {name}: {rec['n_pairs']} pairs")
            for k in KEYS:
                r = rec[f"{k}@+0.00"]
                print(f"   {k:>4}  r={r['pearson_r']:+.3f}  "
                      f"radar/optical={r['median_ratio_radar_over_optical']:.3f}"
                      f"  median {r['median_radar_km2']} vs "
                      f"{r['median_optical_km2']} km2")
    elif what == "pixels":
        pixel_pass(int(sys.argv[2]) if len(sys.argv) > 2 else 4,
                   int(sys.argv[3]) if len(sys.argv) > 3 else None)
        s = summarise_pixels()
        print(json.dumps({k: v for k, v in s.items() if k != "by_rung"}, indent=1))
    elif what == "summarise":
        print(json.dumps(summarise_pixels(), indent=1)[:1200])
    elif what == "polarization":
        polarization_pixels(int(sys.argv[2]) if len(sys.argv) > 2 else 3,
                            int(sys.argv[3]) if len(sys.argv) > 3 else None)
        sp = summarise_polarization()
        h = sp["headline"]
        print(f"\n{sp['n_pairs']} pairs, {sp['first']}..{sp['last']}, "
              f"months {sp['months']}")
        print(f"  median disagreement      {h['median_miss_km2']} km2/date")
        print(f"  of which co-polarized    {h['median_miss_copol_km2']} km2 "
              f"({h['median_copol_share_of_miss']*100:.1f}%)")
        print(f"  same signature on ground both call dry: "
              f"{h['median_copol_share_of_agreed_dry']*100:.1f}%")
        print(f"  share difference {h['median_share_difference']*100:+.1f} "
              f"points; higher on the disagreement in "
              f"{h['pairs_with_miss_share_above_dry_share']}"
              f"/{h['pairs_compared']} pairs")
    elif what == "summarise-polarization":
        print(json.dumps(summarise_polarization()["headline"], indent=1))
    elif what == "geometry":
        g = geometry()
        c, sa = g["curves"], g["curves"]["shape_agreement"]
        for which in ("main", "check"):
            r = c[which]["w18"]
            print(f"-- {which}: {c[which]['passes']} passes "
                  f"{c[which]['first']}..{c[which]['last']}  peak "
                  f"{r['peak_month']:02d} {r['peak_km2']} km2, trough "
                  f"{r['trough_month']:02d} {r['trough_km2']} km2, "
                  f"ratio {r['ratio']}x, monsoon {r['monsoon_km2']} km2")
        for k in KEYS:
            a = sa[k]
            print(f"   {k:>4}  r={a['pearson_r']:+.3f} "
                  f"rho={a['spearman_rho']:+.3f} "
                  f"check/main={a['median_ratio_check_over_main']:.3f} "
                  f"same peak={a['same_peak_month']} "
                  f"ratios {a['ratio_main']}x vs {a['ratio_check']}x")
        d = g["pixels"]["duration"]
        print(f"   duration map r={d['pearson_r']:+.3f}, "
              f"within one month {d['within_one_month_frac']*100:.1f}% of "
              f"{d['co_observed_all_months_km2']} km2; ever dark "
              f"{d['ever_dark_main_km2']} vs {d['ever_dark_check_km2']} km2")
        p = g["pairs"]
        print(f"   {p['n_pairs']} cross-orbit pairs within {p['max_days']} day"
              + (f": r={p['w18']['pearson_r']:+.3f} "
                 f"check/main={p['w18']['median_ratio_check_over_main']:.3f}, "
                 f"p50 offset {p.get('median_p50_db_offset')} dB"
                 if p["n_pairs"] >= 3 else ""))

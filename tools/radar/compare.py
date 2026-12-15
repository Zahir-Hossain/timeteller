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

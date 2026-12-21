"""Why the residual water is brighter: sediment, shallowing, or something growing.

21 December established that the water which survives the drawdown gets
**brighter in near-infrared** while the dry ground around it darkens. Within one
water year, pixels that are agreed water *and* at least three cells inside the
mapped water body at **both** looks rose by a median **+0.040** in NIR, in 7 of 9
seasons, while a fixed cohort of ground both instruments call dry -- two orders
of magnitude larger, in the same scenes over the same interval -- **fell by
0.046**. Opposite signs, which no atmosphere, sun angle or calibration drift can
produce. ``mixing.py`` says so and says plainly that it does not know why.

Three mechanisms are consistent with water brightening in that band, and this
module tests them. It needs no new data: the same 31 near-coincident pairs, the
same cohorts, one band that was read and thrown away.

## The discriminator is the SHAPE of the change, not its size

Each mechanism predicts a different ordering across green, red and NIR, and the
orderings are far enough apart to be told apart by medians.

* **Aquatic growth** -- algae, macrophytes, a weed mat, or reed emerging inside
  the water body. A leaf's internal structure scatters NIR strongly while
  chlorophyll absorbs red, so the rise in NIR is **far steeper than the rise in
  red**: the red edge is the largest step in any common land spectrum.

  **The first draft of this module got this test wrong, and the control caught
  it.** It predicted that red would stay flat or *fall* under growth, because
  chlorophyll absorbs there -- which is true of vegetation against **soil** and
  false of vegetation against **water**. Water is darker in red than a leaf is,
  so a pixel going from water to canopy gets brighter in red too. Measured on
  ``to_veg``, ground in these very scenes that really did turn from water into
  crop: **red rose by +0.024**, almost exactly what the residual water did.
  **The sign of red separates nothing here.** What separates is the *steepness*,
  and the control supplies the scale: see below.

* **Suspended sediment.** Mineral particles in the water column scatter across
  the visible and into the NIR, more strongly at longer visible wavelengths. Red
  and NIR rise **together**, red by at least as much as NIR, and NDVI stays flat
  or falls.

* **Shallowing over a reflecting bed.** Here the arithmetic is unusually
  favourable, because water's absorption rises steeply with wavelength. The
  bottom's contribution is attenuated by roughly ``exp(-2 k z)``, and ``k`` for
  clear water is of order 0.05-0.1 per metre in green, 0.3-0.5 in red, and
  **2-10 in NIR**. For a bed to brighten NIR appreciably the water has to be a
  few centimetres deep -- and at that depth green and red would be brighter by a
  wide margin. **So shallowing predicts d_green > d_red >> d_NIR.** If NIR rises
  by as much as red or more, shallowing is dead for the same reason 21 December's
  illumination hypothesis was: an arithmetic mismatch, not a weak correlation.

| mechanism | d_green | d_red | d_NIR | d_NIR / d_red |
|---|---|---|---|---|
| aquatic growth | small + | + | **large +** | **steep** |
| suspended sediment | + | + | + | **shallow, order 1** |
| shallowing over a bed | **largest** | + | **smallest** | **below 1** |

So the two decisions rest on two quantities, and neither is a sign:

* **d_NIR / d_red** decides growth, and it is read against a scale measured in
  the same scenes rather than against a number from the literature. ``to_veg``
  is what a full transition from water to vegetation does to this ratio, on this
  ground, through this atmosphere, on these platforms. If the residual water
  were being colonised, its ratio should approach that one.
* **the ordering of d_green against d_NIR** decides shallowing, and here the
  arithmetic is unusually favourable, because the prediction is a *reversal*:
  shallowing requires green to rise most and NIR least. If NIR rises more than
  green, shallowing is dead the way 21 December's illumination hypothesis was --
  on a mismatch of shape, not on a weak correlation.

## The references, measured in the same scenes

A delta on its own has no scale, so the late cohort is placed against two
populations read from the very same pairs, the same design 20 December used:

* ``dry`` -- ground both instruments call dry at both looks. The **null**: it is
  whatever the scene as a whole did, on pixels that certainly did not change
  state. It is already known to move the other way in NIR.
* ``vegetated`` -- pixels agreed dry **and** at or above NDVI 0.20 at **both**
  looks. A level reference for where vegetation sits. It is very nearly a
  duplicate of ``dry``, and that is a measurement rather than a mistake: the dry
  floodplain of this basin *is* cropland, median NDVI about 0.74 in October, so
  "agreed dry" and "vegetated" are close to the same ground here. The page says
  so where the number is.
* ``to_veg`` -- the control the growth hypothesis actually needs: pixels that are
  **agreed water at the early look** and **agreed dry and vegetated at the late
  look**. Ground that really did turn from water into crop between the two
  dates, in these very scenes. Whatever "water becomes vegetation" does to a
  spectrum, it does it here. If the residual water were being colonised, its
  change should point along this vector; measuring the angle between them is
  better than quoting a textbook.

**Every population in the table is a fixed set of pixels measured at both
looks.** The first draft of this module defined ``vegetated`` at each look
separately, which made its "change" a mixture of a spectral change and a change
of which pixels were in it -- the precise defect the cohort design exists to
remove, reintroduced one population over. It was caught because the
single-look reference came out **larger than the dry control it is supposed to
sit inside**.

## What this cannot do

* **It cannot separate sediment from shallowing with confidence.** Both are
  mineral brightening and both raise red with NIR; the green-against-NIR
  ordering is suggestive and is reported as suggestive. Separating them properly
  needs depth, which no band here measures.
* **It is the same band family and the same platform**, so a shared bias is
  still invisible -- chapter ten's standing caveat, now in a third instrument's
  clothes.
* **No field data was consulted for this section**: there is no water-quality
  record for these beels on these dates, so nothing here is validated against a
  measurement of sediment or chlorophyll. The finding is a spectral shape and
  the mechanism attached to it is an inference from optics.
* **A cohort pixel is deep inside the MAPPED water body**, which bounds land
  mixing at the boundary and bounds nothing about vegetation growing *within*
  the water. Emergent reed inside a beel is spectrally growth and is counted as
  growth here, correctly.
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

from compare import KEYS, TIGHT_DAYS, _load_haors_fetch, _stac_item, build_pairs  # noqa: E402
from fetch import THRESHOLDS_DB, read_vv, to_db  # noqa: E402
from grid import PIXEL_KM2, assert_same_grid  # noqa: E402
from mixing import (COHORT_MIN_PAIRS, INTERIOR_FROM, depth_map,  # noqa: E402
                    season_day, spearman, water_year)
from optical import (NDVI_VEGETATED, PRIMARY_KEY, PRIMARY_MNDWI,  # noqa: E402
                     confusion, read_optical_bands)

CACHE = DIR / "cache"

AREA_DP = 2
REFL_DP = 5

# The bands whose change carries the argument. SWIR1 is deliberately NOT here:
# it is an input to MNDWI, which selected these pixels, so its change is not
# independent of the selection. Green is an MNDWI input too and is reported for
# the shallowing ordering only, never as independent corroboration -- the page
# says so where the number is.
BANDS = ("green", "red", "nir")

# Every population in the record, each a fixed set of pixels across both looks.
POPS = ("cohort", "dry", "vegetated", "to_veg")

# A cohort smaller than this is not reported: a median over a few hundred pixels
# of a 5.3 Mpx window is noise, and 21 December's smallest qualifying cohort was
# 18.6 km2, so this floor is far below anything the record actually contains.
MIN_COHORT_KM2 = 1.0


def _pctl50(v):
    return round(float(np.percentile(v, 50)), REFL_DP) if v.size else None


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
    """Bands plus the confusion cells and depth map for one pair."""
    hf = _load_haors_fetch()
    item = _stac_item(hf, job["optical_id"])
    b = read_optical_bands(item)
    a, rvalid = read_vv(job["radar_vv"])
    db = to_db(a, rvalid)
    both = b["valid"] & rvalid
    thr = dict(zip(KEYS, THRESHOLDS_DB))[PRIMARY_KEY]
    cells = confusion(b["mndwi"], db, both, PRIMARY_MNDWI, thr)
    ow = cells["D"] | cells["B"]
    dmap = depth_map(ow, both & ~ow)
    return b, cells, dmap


def _one(job_a, job_b):
    t0 = time.time()
    try:
        b1, c1, d1 = _read_state(job_a)
        b2, c2, d2 = _read_state(job_b)
    except Exception as exc:                            # noqa: BLE001
        return {"water_year": water_year(job_a["optical_date"]),
                "early": job_a["optical_date"], "late": job_b["optical_date"],
                "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}

    # The cohort, identical in construction to mixing.py's water_interior: the
    # same pixels, water and deep interior at both looks. t_cohort_matches
    # asserts the two modules agree on its size.
    cohort = (c1["B"] & c2["B"]
              & (d1 >= INTERIOR_FROM) & (d2 >= INTERIOR_FROM))
    dry = c1["N"] & c2["N"]

    rec = {"water_year": water_year(job_a["optical_date"]), "ok": True,
           "early": job_a["optical_date"], "late": job_b["optical_date"],
           "early_id": job_a["optical_id"], "late_id": job_b["optical_id"],
           "early_platform": job_a["optical_platform"],
           "late_platform": job_b["optical_platform"],
           "early_season_day": season_day(job_a["optical_date"]),
           "late_season_day": season_day(job_b["optical_date"]),
           "days_apart": (dt.date.fromisoformat(job_b["optical_date"])
                          - dt.date.fromisoformat(job_a["optical_date"])).days,
           "secs": round(time.time() - t0, 1), "pops": {}}

    # Both reference populations are fixed across the two looks, like the
    # cohort itself, so that every delta in the record is a same-pixel delta.
    veg1 = c1["N"] & b1["ndvi_ok"] & (b1["ndvi"] >= NDVI_VEGETATED)
    veg2 = c2["N"] & b2["ndvi_ok"] & (b2["ndvi"] >= NDVI_VEGETATED)
    veg = veg1 & veg2
    # Water at the first look, vegetated dry ground at the second: the pixels
    # that really did make the transition the growth hypothesis describes.
    to_veg = c1["B"] & veg2

    for tag, b in (("early", b1), ("late", b2)):
        rec["pops"][tag] = {"cohort": _spectrum(b, cohort),
                            "dry": _spectrum(b, dry),
                            "vegetated": _spectrum(b, veg),
                            "to_veg": _spectrum(b, to_veg)}
    return rec


def _jobs():
    """The same seasons mixing.py's cohort test uses, built the same way."""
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
                  f"{'ok ' + str(rec.get('secs')) + 's' if rec.get('ok') else rec.get('error')}",
                  flush=True)
    recs.sort(key=lambda r: r["water_year"])
    (CACHE / "turbidity_pairs.json").write_text(json.dumps(recs, indent=1))
    print(f"{sum(1 for r in recs if r.get('ok'))} of {len(recs)} ok", flush=True)
    return recs


def load(path=None):
    recs = json.loads((path or CACHE / "turbidity_pairs.json").read_text())
    ok = [r for r in recs
          if r.get("ok")
          and r["pops"]["early"]["cohort"]["km2"] >= MIN_COHORT_KM2
          and r["pops"]["late"]["cohort"]["km2"] >= MIN_COHORT_KM2]
    return recs, ok


def _median(vals):
    v = [x for x in vals if x is not None]
    return round(float(np.median(v)), REFL_DP) if v else None


def deltas(rec):
    """Late minus early, per band, per population, for one season."""
    out = {}
    for pop in POPS:
        e, l = rec["pops"]["early"][pop], rec["pops"]["late"][pop]
        d = {}
        for name in list(BANDS) + ["ndvi"]:
            d[name] = (None if e[name] is None or l[name] is None
                       else round(l[name] - e[name], REFL_DP))
        # The quantity that decides growth against the mineral explanations.
        d["nir_minus_red"] = (None if d["nir"] is None or d["red"] is None
                              else round(d["nir"] - d["red"], REFL_DP))
        out[pop] = d
    return out


def summarise(recs=None, ok=None):
    if recs is None:
        recs, ok = load()
    if ok is None:
        ok = [r for r in recs if r.get("ok")]
    if not ok:
        raise ValueError("turbidity_pairs.json holds no usable season")

    per = [{"water_year": r["water_year"], "early": r["early"],
            "late": r["late"], "days_apart": r["days_apart"],
            "early_platform": r["early_platform"],
            "late_platform": r["late_platform"],
            "cohort_km2": r["pops"]["late"]["cohort"]["km2"],
            "d": deltas(r)} for r in ok]

    st = {"seasons": len(ok), "seasons_read": len(recs), "per_season": per}

    for pop in POPS:
        rec = {}
        for name in list(BANDS) + ["ndvi", "nir_minus_red"]:
            vals = [p["d"][pop][name] for p in per]
            rec[f"median_d_{name}"] = _median(vals)
            good = [v for v in vals if v is not None]
            rec[f"up_{name}"] = sum(1 for v in good if v > 0)
            rec[f"down_{name}"] = sum(1 for v in good if v < 0)
            rec[f"n_{name}"] = len(good)
        # Levels, not just changes: where each population SITS at each look.
        for tag in ("early", "late"):
            for name in list(BANDS) + ["ndvi"]:
                rec[f"{tag}_{name}"] = _median(
                    [r["pops"][tag][pop][name] for r in ok])
            rec[f"{tag}_km2"] = _median(
                [r["pops"][tag][pop]["km2"] for r in ok])
        st[pop] = rec

    # The verdicts, each computed from the table above rather than asserted, so
    # the prose on the page cannot go stale -- 18 December's lesson, which cost
    # a red build on correct code. Each key names the discriminator that
    # actually separates the mechanism it is about, which the first draft of
    # this module got wrong: it tested d_NIR - d_red for GROWTH, a quantity that
    # is positive for turbid water as well, and would have reported the growth
    # hypothesis "consistent" on a record that eliminates it.
    c, v, tv = st["cohort"], st["vegetated"], st["to_veg"]
    st["verdict"] = {
        # GROWTH turns on the STEEPNESS of the NIR rise against red, calibrated
        # by to_veg. The sign of red does NOT carry this test: water is darker
        # in red than a leaf is, so red rises under growth too, and the first
        # draft of this verdict said otherwise until the control said no.
        "red_rises": bool(c["median_d_red"] is not None
                          and c["median_d_red"] > 0),
        "red_rises_in": c["up_red"],
        "red_of": c["n_red"],
        "to_veg_red_also_rises": bool(tv["median_d_red"] is not None
                                      and tv["median_d_red"] > 0),
        # SHALLOWING over a reflecting bed turns on the ORDERING. Water's
        # absorption climbs steeply with wavelength, so a bed seen through
        # centimetres of water raises green most and NIR least.
        "shallowing_ordering": bool(
            c["median_d_green"] is not None
            and c["median_d_green"] > c["median_d_red"] > c["median_d_nir"]),
        "nir_rises_more_than_green": bool(
            c["median_d_green"] is not None
            and c["median_d_nir"] > c["median_d_green"]),
        "d_nir_over_d_green": (
            None if not c["median_d_green"] else
            round(c["median_d_nir"] / c["median_d_green"], 3)),
        "d_nir_over_d_red": (
            None if not c["median_d_red"] else
            round(c["median_d_nir"] / c["median_d_red"], 3)),
        # SEDIMENT is what is left standing if red rises and the ordering is
        # the reverse of the shallowing one. It is not independently confirmed
        # by this record; it is the survivor of two eliminations.
        "sediment_survives": bool(
            c["median_d_red"] is not None and c["median_d_red"] > 0
            and c["median_d_nir"] is not None and c["median_d_nir"] > 0
            and c["median_d_nir"] > c["median_d_green"]),
        # The conversion control, and the growth test built on it.
        "to_veg_d_red": tv["median_d_red"],
        "to_veg_d_nir": tv["median_d_nir"],
        "to_veg_d_nir_over_d_red": (
            None if not tv["median_d_red"] else
            round(tv["median_d_nir"] / tv["median_d_red"], 3)),
        # The cohort's NDVI rise is a CONSEQUENCE of NIR climbing off a very low
        # floor, not evidence of a leaf: the late value is the thing to read,
        # and whether it still carries water's sign.
        "late_ndvi_still_negative": bool(c["late_ndvi"] is not None
                                         and c["late_ndvi"] < 0),
        "ndvi_gap_to_vegetated": (
            None if c["late_ndvi"] is None or v["late_ndvi"] is None
            else round(v["late_ndvi"] - c["late_ndvi"], REFL_DP)),
        # Whether the two reference populations are distinguishable at all.
        # They are not, and that is a measurement about this floodplain rather
        # than a defect: agreed-dry ground here IS cropland.
        "vegetated_matches_dry_nir": (
            None if v["late_nir"] is None or st["dry"]["late_nir"] is None
            else round(abs(v["late_nir"] - st["dry"]["late_nir"]), REFL_DP)),
    }
    # How many times steeper the in-scene vegetation vector is than the
    # cohort's. This is the growth elimination, and it is one division.
    cr = st["verdict"]["d_nir_over_d_red"]
    vr = st["verdict"]["to_veg_d_nir_over_d_red"]
    st["verdict"]["growth_vector_multiple"] = (
        None if not cr or not vr else round(vr / cr, 2))
    st["verdict"]["growth_eliminated"] = bool(
        cr and vr and vr > cr)
    st["verdict"]["shallowing_eliminated"] = bool(
        st["verdict"]["nir_rises_more_than_green"])

    # Does the brightening track the season, as the fade it explains does?
    xs = [r["late_season_day"] for r in ok]
    ys = [p["d"]["cohort"]["nir"] for p in per]
    pairs = [(x, y) for x, y in zip(xs, ys) if y is not None]
    st["rho_d_nir_late_season_day"] = (
        round(spearman([p[0] for p in pairs], [p[1] for p in pairs]), 3)
        if len(pairs) >= 3 else None)

    st["constants"] = {"interior_from": INTERIOR_FROM,
                       "ndvi_vegetated": NDVI_VEGETATED,
                       "min_cohort_km2": MIN_COHORT_KM2,
                       "mndwi_threshold": PRIMARY_MNDWI,
                       "rung": PRIMARY_KEY}
    return st


def verify_from_pairs():
    """Recompute turbidity.json from the committed per-pair record."""
    fresh = summarise()
    have = json.loads((CACHE / "turbidity.json").read_text())
    if fresh != have:
        raise SystemExit("turbidity.json differs from a recompute from "
                         "turbidity_pairs.json")
    print("turbidity.json recomputes from turbidity_pairs.json: "
          "no differences", flush=True)
    return True


def report(st=None):
    st = st or summarise()
    rows = [(n, st[n]) for n in POPS]
    print(f"{st['seasons']} seasons of {st['seasons_read']} read\n")
    print(f"{'':<12}{'d green':>10}{'d red':>10}{'d NIR':>10}"
          f"{'d NDVI':>10}{'dNIR-dred':>12}")
    for name, pop in rows:
        print(f"{name:<12}{pop['median_d_green']:>10}{pop['median_d_red']:>10}"
              f"{pop['median_d_nir']:>10}{pop['median_d_ndvi']:>10}"
              f"{pop['median_d_nir_minus_red']:>12}")
    print(f"\n{'':<12}{'NIR early':>11}{'NIR late':>11}"
          f"{'NDVI early':>12}{'NDVI late':>11}")
    for name, pop in rows:
        print(f"{name:<12}{pop['early_nir']:>11}{pop['late_nir']:>11}"
              f"{pop['early_ndvi']:>12}{pop['late_ndvi']:>11}")
    print()
    for k, val in st["verdict"].items():
        print(f"  {k}: {val}")
    print(f"  rho(d NIR, late season day): "
          f"{st['rho_d_nir_late_season_day']}")
    c = st["cohort"]
    print(f"\n  cohort d NIR up in {c['up_nir']} of {c['n_nir']}, "
          f"d red up in {c['up_red']} of {c['n_red']}, "
          f"d NDVI up in {c['up_ndvi']} of {c['n_ndvi']}")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--summarise", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if args.run:
        run(args.workers)
        out = summarise()
        (CACHE / "turbidity.json").write_text(json.dumps(out, indent=1))
        report(out)
    elif args.summarise:
        out = summarise()
        (CACHE / "turbidity.json").write_text(json.dumps(out, indent=1))
        report(out)
    elif args.verify:
        verify_from_pairs()
    elif args.report:
        report()
    else:
        ap.error("one of --run, --summarise, --verify, --report")


if __name__ == "__main__":
    main()

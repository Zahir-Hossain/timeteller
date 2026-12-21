"""The other half of chapter ten's instrument gap: is it the OPTICAL side?

Chapter ten measured a gap and then tested one explanation for it. On 32
near-coincident dates the optical index (MNDWI > 0 on Landsat) calls a median of
**351 km2 per date** water that the radar (Sentinel-1 VV < -18 dB) does not call
dark, in 32 of 32 pairs. The standard explanation is radar-side: water beneath
standing stems double-bounces and comes back bright, so radar under-reports
flood in vegetated ground. ``vegetation.py`` tested exactly that with the
VV/VH ratio on 18 December and the answer was negative -- the co-polarized
signature falls on **3.42%** of the disputed pixels against **6.42%** of ground
both instruments call dry, in all nine rung x index combinations. It does not
account for the gap.

That leaves the symmetric hypothesis, which has never been tested: **the optical
index is over-calling.** MNDWI is (green - SWIR1) / (green + SWIR1), and SWIR1 is
suppressed by anything damp, not only by standing water. Wet soil, a shaded
pixel, and a canopy with water under it can all push the ratio positive.

## The independent axis, and exactly how independent it is

The test needs a measurement that is not an input to either decision rule, and
there is one sitting unused in every scene chapter nine read:

* MNDWI uses **green** and **SWIR1**. It never looks at near-infrared.
* The radar rung uses **VV backscatter**. It never looks at any optical band.
* **Near-infrared reflectance is therefore an input to neither classifier**, and
  so is **red**, and so is NDVI = (NIR - red) / (NIR + red).

That is the sense in which this is an independent reference, and it is the only
sense claimed. **It is an independent BAND, not an independent INSTRUMENT.** It
comes off the same Landsat platform, through the same atmospheric correction, on
the same pixel grid as the index under test, so a geolocation error, a cloud the
QA mask missed, or an atmospheric-correction failure would move NIR and MNDWI
together and this test could not see it. This is chapter ten's own 17 December
caveat in the other instrument's clothes: *a shared bias is what a shared
instrument family cannot find.*

## Why NIR separates open water from the things that imitate it

Liquid water absorbs strongly beyond about 0.7 um, so open water is the darkest
thing in a near-infrared scene -- clear water a few percent reflectance or less.
The imitators are not:

* **Wet or damp bare soil** suppresses SWIR1 (which is what lifts MNDWI) but
  stays moderately bright in NIR, because soil is not water.
* **A canopy**, flooded or dry, is *bright* in NIR -- that is what NDVI is built
  on -- so a vegetated pixel cannot be dark in NIR however wet its ground is.
* **Shadow** is dark everywhere, so it is dark in NIR too; this test cannot tell
  shadow from water, and that limit is reported rather than papered over. What
  separates them is absolute brightness in green, which is recorded.
* **Turbid water** is the confound that runs the other way: suspended sediment
  raises NIR, so a heavily silted water body can reach 0.10 or beyond and would
  be scored here as *not* independently supported. The ceiling is therefore a
  ladder rather than one number, and the loosest rung is deliberately generous.

## The three populations, two of which are controls

Every pixel of every pair falls in one of four cells of the instruments'
confusion matrix. Three are used here:

* ``D`` -- **the disagreement**: optical says water, radar does not say dark.
  This is the population the chapter's gap is made of.
* ``B`` -- **both say water**. The positive control. These are pixels the
  optical index called water and an entirely separate instrument agreed with, so
  whatever an independently-supported open-water pixel looks like in NIR, it
  looks like this.
* ``N`` -- **both say dry**. The negative control.

The question is then a comparison and not a threshold: **does D look like B, or
does it look like N?** If D's NIR distribution sits with B's, the optical call
is independently supported and the radar is the instrument missing the water. If
it sits with N's, the optical index is calling water on ground that an unused
band says is not water, and the gap is at least partly optical.

Nothing here is truth. Neither instrument is truth and neither is this band. It
is a third description of the same ground, and the finding is wherever it falls.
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
from grid import HAORS_DIR, PIXEL_KM2, assert_same_grid  # noqa: E402

CACHE = DIR / "cache"

MNDWI_THRESHOLDS = (-0.10, 0.00, 0.10)
PRIMARY_KEY = "w18"
PRIMARY_MNDWI = 0.00

# The open-water ceiling in near-infrared surface reflectance, as a ladder. Clear
# open water is a few percent or less; the rungs run from a strict reading of
# that to a deliberately generous one that would admit heavily sediment-laden
# water. 0.10 is the primary, which is the LOOSE middle of the three: a pixel
# scored "water-like" at 0.10 has to be darker in NIR than almost any vegetated
# or bare surface, so the primary setting is the one that makes it HARDEST to
# find the optical index at fault. It is not fitted to anything.
NIR_CEILINGS = (0.05, 0.10, 0.15)
PRIMARY_NIR = 0.10

# The sign test. Open water reflects less in NIR than in red, so NDVI is
# negative; anything with a leaf in it is positive. 0.0 is the physical boundary
# and not a tuned value. The second rung is where a pixel is unambiguously
# vegetated rather than merely not-water.
NDVI_WATER = 0.0
NDVI_VEGETATED = 0.20

# Percentiles reported for every band in every population. The cache stores
# these rather than pixels: 32 pairs x 5.3 Mpx is not committable, and the
# page's claims are all distributional.
PCTL = (1, 5, 10, 25, 50, 75, 90, 95, 99)

# Shared NIR histogram bins, so the three populations can be drawn on one axis
# and so CI can recompute every published share from the committed counts.
NIR_BINS = np.round(np.arange(-0.02, 0.5001, 0.01), 4)

AREA_DP = 2


def _pctl(x):
    if x.size == 0:
        return {f"p{p}": None for p in PCTL}
    q = np.percentile(x, PCTL)
    return {f"p{p}": round(float(v), 5) for p, v in zip(PCTL, q)}


def _population(nir, ndvi, green, mndwi, mask, ndvi_ok=None):
    """Everything recorded about one population of pixels.

    ``mask`` decides membership and is chapter nine's own validity mask
    intersected with the radar's, so these populations are exactly the cells of
    the confusion matrix ``compare.py`` already publishes -- asserted, not
    assumed, by ``T14.10``.

    ``ndvi_ok`` is where NDVI is defined. Surface reflectance after atmospheric
    correction can be slightly negative, so red + NIR can approach zero over
    very dark ground and the ratio is then meaningless. The FIRST version of
    this module folded that guard into membership, which quietly removed those
    pixels from the populations -- and they are concentrated on the darkest
    water, which is precisely the thing being measured. **A denominator guard
    must not decide who is in the sample.** Every NDVI-based share below is
    therefore reported over its own denominator, and that denominator is
    recorded so a reader can see how much of the population it covers.
    """
    n = int(mask.sum())
    rec = {"n": n, "km2": round(n * PIXEL_KM2, AREA_DP)}
    if n == 0:
        rec.update({"nir": _pctl(np.array([])), "ndvi": _pctl(np.array([])),
                    "green": _pctl(np.array([])), "mndwi": _pctl(np.array([])),
                    "nir_hist": [0] * (len(NIR_BINS) - 1)})
        for c in NIR_CEILINGS:
            rec[f"nir_le_{c:.2f}"] = None
            rec[f"waterlike_{c:.2f}"] = None
        rec["ndvi_lt_0"] = None
        rec[f"ndvi_ge_{NDVI_VEGETATED:.2f}"] = None
        rec["n_ndvi"] = 0
        return rec
    v_nir, v_ndvi, v_green = nir[mask], ndvi[mask], green[mask]
    rec["nir"] = _pctl(v_nir)
    rec["ndvi"] = _pctl(v_ndvi)
    rec["green"] = _pctl(v_green)
    # The index's own value, which is a test INSIDE the index rather than
    # outside it: if MNDWI is over-calling, the over-called pixels should
    # cluster just above whichever threshold selected them, where the
    # agreed-water pixels should sit well clear of it. This costs nothing to
    # record and does not depend on the NIR argument being accepted.
    rec["mndwi"] = _pctl(mndwi[mask])
    rec["nir_hist"] = [int(c) for c in
                       np.histogram(v_nir, bins=NIR_BINS)[0]]
    # NIR is always defined, so its shares run over the whole population.
    for c in NIR_CEILINGS:
        rec[f"nir_le_{c:.2f}"] = round(float((v_nir <= c).mean()) * 100, 3)
    # The NDVI-based shares run over the pixels where NDVI exists.
    okm = (ndvi_ok[mask] if ndvi_ok is not None
           else np.ones(v_nir.shape, bool))
    nd = int(okm.sum())
    rec["n_ndvi"] = nd
    if nd == 0:
        rec["ndvi_lt_0"] = None
        rec[f"ndvi_ge_{NDVI_VEGETATED:.2f}"] = None
        for c in NIR_CEILINGS:
            rec[f"waterlike_{c:.2f}"] = None
        return rec
    o_ndvi, o_nir = v_ndvi[okm], v_nir[okm]
    neg = o_ndvi < NDVI_WATER
    for c in NIR_CEILINGS:
        # "Water-like" takes BOTH tests: dark in a band neither classifier uses
        # AND reflecting less there than in red, which is the sign only water
        # gives. Shadow passes the first and not reliably the second.
        rec[f"waterlike_{c:.2f}"] = round(
            float(((o_nir <= c) & neg).mean()) * 100, 3)
    rec["ndvi_lt_0"] = round(float(neg.mean()) * 100, 3)
    rec[f"ndvi_ge_{NDVI_VEGETATED:.2f}"] = round(
        float((o_ndvi >= NDVI_VEGETATED).mean()) * 100, 3)
    return rec


def read_optical(item):
    """(mndwi, ndvi, nir, green, valid, ndvi_ok) for one Landsat item.

    A thin wrapper over ``read_optical_bands``, kept with its original
    signature because three verified call sites unpack exactly these six. The
    red reflectance is read either way -- NDVI needs it -- and
    ``read_optical_bands`` is the way to get at it without a second copy of the
    scaling, the QA mask or the denominator guards. There is exactly one place
    in this chapter where a Landsat band becomes a reflectance.
    """
    b = read_optical_bands(item)
    return (b["mndwi"], b["ndvi"], b["nir"], b["green"], b["valid"],
            b["ndvi_ok"])


def read_optical_bands(item):
    """Every band and index this chapter uses, for one Landsat item.

    Returns a dict with ``green``, ``red``, ``nir``, ``swir``, ``mndwi``,
    ``ndvi``, ``valid`` and ``ndvi_ok``.

    Deliberately a separate function from ``haors/fetch.py::read_scene`` rather
    than an extension of it: that function is the chapter-nine measurement and
    is covered by chapter nine's checks, and widening it to five bands would
    change the inputs of a published pipeline for the sake of a new section.
    MNDWI is recomputed here from the same two bands with the same scaling, and
    ``t_mndwi_matches_chapter_nine`` asserts the two agree on real pixels.
    """
    import rasterio
    from rasterio.windows import from_bounds
    sys.path.insert(0, str(DIR.parent))
    import pcsas
    hf = _load_haors_fetch()
    bnd = hf.window_utm() if hasattr(hf, "window_utm") else None
    if bnd is None:
        from grid import window_utm
        bnd = window_utm()
    a = item["assets"]
    for name in ("green", "red", "nir08", "swir16", "qa_pixel"):
        if name not in a:
            raise KeyError(f"{item['id']} has no {name} asset")

    def band(name, force=False):
        with rasterio.open(pcsas.sign(a[name]["href"], "landsat-c2-l2",
                                      force=force)) as ds:
            w = from_bounds(*bnd, transform=ds.transform)
            w = w.round_offsets().round_lengths()
            return ds.read(1, window=w)

    def read5(force):
        return tuple(band(n, force) for n in
                     ("green", "red", "nir08", "swir16", "qa_pixel"))

    g_raw, r_raw, n_raw, s_raw, qa_raw = pcsas.with_retry(read5)
    S, O = hf.SR_SCALE, hf.SR_OFFSET
    green = g_raw.astype(np.float32) * S + O
    red = r_raw.astype(np.float32) * S + O
    nir = n_raw.astype(np.float32) * S + O
    swir = s_raw.astype(np.float32) * S + O
    qa = qa_raw.astype(np.uint16)
    bad = ((qa & 1) != 0) | ((qa & (1 << 1)) != 0) \
        | ((qa & (1 << 3)) != 0) | ((qa & (1 << 4)) != 0)

    den = green + swir
    valid = (~bad) & (np.abs(den) > 1e-6)
    mndwi = np.zeros(green.shape, dtype=np.float32)
    np.divide(green - swir, den, out=mndwi, where=valid)

    # NDVI needs its own denominator guard. It is returned SEPARATELY from
    # ``valid`` and never folded into it: see ``_population``.
    nden = nir + red
    ndvi_ok = valid & (np.abs(nden) > 1e-6)
    ndvi = np.zeros(green.shape, dtype=np.float32)
    np.divide(nir - red, nden, out=ndvi, where=ndvi_ok)
    return {"green": green, "red": red, "nir": nir, "swir": swir,
            "mndwi": mndwi, "ndvi": ndvi, "valid": valid, "ndvi_ok": ndvi_ok}


def confusion(mndwi, db, both, mndwi_t, db_thr):
    """The three populations, as masks over the pixels both instruments saw.

    Separated out because this is where the first version of this module was
    wrong, in a way that no figure would have shown. ``D`` and ``B`` are safe
    whatever you do, because the optical-water mask is already intersected with
    ``both``. ``N`` is not: written as ``~ow & ~rw`` it is *every pixel neither
    rule selected*, which includes every pixel outside the scene footprint,
    under cloud, or in a Landsat 7 scan gap. Those pixels have no reflectance
    to contribute and would have been counted into the negative control as
    though they did.

    ``t_optical`` asserts the three masks are disjoint, that each lies inside
    ``both``, and that the naive form of ``N`` differs from this one whenever
    the window holds an invalid pixel -- which is the control for the bug.
    """
    ow = both & (mndwi > mndwi_t)
    rw = both & (db < db_thr)
    return {"D": ow & ~rw, "B": ow & rw, "N": both & ~ow & ~rw}


def _one(job):
    t0 = time.time()
    try:
        item = _stac_item(_load_haors_fetch(), job["optical_id"])
        mndwi, ndvi, nir, green, ovalid, ndvi_ok = read_optical(item)
        a, rvalid = read_vv(job["radar_vv"])
    except Exception as exc:                            # noqa: BLE001
        return {**{k: job[k] for k in
                   ("optical_date", "radar_date", "gap_days", "month",
                    "optical_platform", "optical_id")},
                "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    db = to_db(a, rvalid)
    both = ovalid & rvalid
    rec = {"optical_date": job["optical_date"], "radar_date": job["radar_date"],
           "gap_days": job["gap_days"], "month": job["month"],
           "optical_platform": job["optical_platform"],
           "optical_id": job["optical_id"], "ok": True,
           "both_valid_km2": round(float(both.sum()) * PIXEL_KM2, AREA_DP),
           "ndvi_defined_km2": round(float((ndvi_ok & rvalid).sum())
                                     * PIXEL_KM2, AREA_DP),
           "secs": round(time.time() - t0, 1), "cells": {}}
    for t in MNDWI_THRESHOLDS:
        for k, thr in zip(KEYS, THRESHOLDS_DB):
            cell = {}
            for name, mask in confusion(mndwi, db, both, t, thr).items():
                cell[name] = _population(nir, ndvi, green, mndwi, mask,
                                         ndvi_ok)
            rec["cells"][f"{k}@{t:+.2f}"] = cell
    return rec


def run(workers=6, max_pairs=None):
    assert_same_grid()
    pairs = [p for p in build_pairs() if p["gap_days"] <= TIGHT_DAYS]
    scenes = {s["id"]: s for s in json.loads(
        (DIR / "data" / "scenes.json").read_text())}
    bydate = {}
    for s in scenes.values():
        bydate.setdefault(s["date"], []).append(s)
    jobs = []
    for p in pairs:
        g = bydate.get(p["radar_date"], [])
        if len(g) != 1:
            continue
        jobs.append({**p, "radar_vv": g[0]["vv"]})
    if max_pairs:
        jobs = jobs[:max_pairs]
    print(f"{len(jobs)} tight single-slice pairs, 5 optical bands each",
          flush=True)
    out = []
    with mp.Pool(workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(_one, jobs), 1):
            out.append(rec)
            print(f"  {i}/{len(jobs)} {rec['optical_date']} "
                  f"{'ok ' + str(rec.get('secs')) + 's' if rec.get('ok') else rec.get('error')}",
                  flush=True)
    out.sort(key=lambda r: r["optical_date"])
    CACHE.mkdir(exist_ok=True)
    (CACHE / "optical_pairs.json").write_text(json.dumps(out, indent=1))
    ok = [r for r in out if r.get("ok")]
    print(f"{len(ok)} of {len(out)} ok", flush=True)
    return out


def load(path=None):
    """The committed per-pair record. Raises rather than returning a partial."""
    path = pathlib.Path(path or (CACHE / "optical_pairs.json"))
    recs = json.loads(path.read_text())
    ok = [r for r in recs if r.get("ok")]
    if not ok:
        raise ValueError(f"{path} holds no successful pair")
    return recs, ok


def _median(vals):
    vals = [v for v in vals if v is not None]
    return round(float(np.median(vals)), 3) if vals else None


def summarise(recs=None, ok=None):
    """Every figure the page states, computed from the per-pair record.

    No network and no imagery: the per-pair record is 1.5 MB and committed, so
    CI recomputes all of this and diffs it. That catches a published number
    drifting from the measurement. It does not catch the measurement having
    been made wrongly -- the step from pixels to percentiles is covered by unit
    checks on fixtures instead, and this is said on the page as well as here.
    """
    if recs is None:
        recs, ok = load()
    settings = {}
    for k in KEYS:
        for t in MNDWI_THRESHOLDS:
            key = f"{k}@{t:+.2f}"
            rec = {}
            for pop in ("D", "B", "N"):
                cells = [r["cells"][key][pop] for r in ok]
                rec[pop] = {
                    "median_km2": _median([c["km2"] for c in cells]),
                    "median_nir_p50": _median([c["nir"]["p50"] for c in cells]),
                    "median_nir_p90": _median([c["nir"]["p90"] for c in cells]),
                    "median_mndwi_p50":
                        _median([c["mndwi"]["p50"] for c in cells]),
                    "median_green_p50":
                        _median([c["green"]["p50"] for c in cells]),
                    "median_ndvi_lt_0": _median([c["ndvi_lt_0"] for c in cells]),
                    "median_vegetated":
                        _median([c[f"ndvi_ge_{NDVI_VEGETATED:.2f}"]
                                 for c in cells]),
                }
                for c_ in NIR_CEILINGS:
                    rec[pop][f"median_nir_le_{c_:.2f}"] = _median(
                        [c[f"nir_le_{c_:.2f}"] for c in cells])
                    rec[pop][f"median_waterlike_{c_:.2f}"] = _median(
                        [c[f"waterlike_{c_:.2f}"] for c in cells])
            # The ordering claim, pair by pair rather than on the medians: a
            # median can be moved by one scene, a count of 31 cannot.
            for c_ in NIR_CEILINGS:
                for metric in ("nir_le", "waterlike"):
                    f = f"{metric}_{c_:.2f}"
                    pairs = [(r["cells"][key]["D"][f], r["cells"][key]["B"][f])
                             for r in ok]
                    pairs = [(a, b) for a, b in pairs
                             if a is not None and b is not None]
                    rec[f"pairs_D_below_B_{f}"] = sum(1 for a, b in pairs
                                                      if a < b)
                    rec[f"pairs_compared_{f}"] = len(pairs)
            settings[key] = rec
    primary = f"{PRIMARY_KEY}@{PRIMARY_MNDWI:+.2f}"

    # Pooled NIR histogram, every pixel of every pair, for the figure. Pooling
    # counts rather than averaging per-pair shares, so a pair contributes in
    # proportion to the area it actually holds.
    hist = {}
    for pop in ("D", "B", "N"):
        h = np.sum([r["cells"][primary][pop]["nir_hist"] for r in ok],
                   axis=0).astype(float)
        tot = float(h.sum())
        cum = np.cumsum(h) / max(tot, 1.0) * 100.0
        hist[pop] = {
            "counts": [int(x) for x in h],
            "total_px": int(tot),
            "cdf_pct": [round(float(x), 4) for x in cum],
            "pooled_below_primary": round(
                float(h[NIR_BINS[:-1] < PRIMARY_NIR].sum()) / max(tot, 1.0)
                * 100, 3),
        }

    bymonth = {}
    for m in sorted({r["month"] for r in ok}):
        sub = [r for r in ok if r["month"] == m]
        bymonth[str(m)] = {
            "n_pairs": len(sub),
            **{f"{pop}_{f}": _median(
                [r["cells"][primary][pop][src] for r in sub])
               for pop in ("D", "B")
               for f, src in (("km2", "km2"),
                              (f"nir_le_{PRIMARY_NIR:.2f}",
                               f"nir_le_{PRIMARY_NIR:.2f}"),
                              (f"waterlike_{PRIMARY_NIR:.2f}",
                               f"waterlike_{PRIMARY_NIR:.2f}"))},
        }

    failed = [{"optical_id": r["optical_id"], "optical_date": r["optical_date"],
               "error": r.get("error", "")[:200]}
              for r in recs if not r.get("ok")]
    out = {
        "n_pairs": len(ok),
        "n_pairs_attempted": len(recs),
        "failed": failed,
        "dates": [r["optical_date"] for r in ok],
        "months": sorted({r["month"] for r in ok}),
        "primary": {"key": primary, "db": -18.0, "mndwi": PRIMARY_MNDWI,
                    "nir_ceiling": PRIMARY_NIR},
        "nir_ceilings": list(NIR_CEILINGS),
        "ndvi_water": NDVI_WATER, "ndvi_vegetated": NDVI_VEGETATED,
        "nir_bins": [round(float(b), 4) for b in NIR_BINS],
        "settings": settings,
        "hist": hist,
        "by_month": bymonth,
    }
    return out


def verify_from_pairs():
    """Recompute every published figure from the committed per-pair record."""
    recs, ok = load()
    fresh = summarise(recs, ok)
    have = json.loads((CACHE / "optical.json").read_text())
    bad = []

    def walk(a, b, path=""):
        if isinstance(a, dict):
            if set(a) != set(b):
                bad.append(f"{path}: key set differs")
                return
            for k2 in a:
                walk(a[k2], b[k2], f"{path}/{k2}")
        elif isinstance(a, list):
            if len(a) != len(b):
                bad.append(f"{path}: length {len(a)} != {len(b)}")
                return
            for i, (x, y) in enumerate(zip(a, b)):
                walk(x, y, f"{path}[{i}]")
        elif isinstance(a, float) or isinstance(b, float):
            if a is None or b is None:
                if a is not b:
                    bad.append(f"{path}: {a} != {b}")
            elif abs(float(a) - float(b)) > 1e-6:
                bad.append(f"{path}: {a} != {b}")
        elif a != b:
            bad.append(f"{path}: {a!r} != {b!r}")

    walk(fresh, have)
    if bad:
        for b in bad[:20]:
            print("  DIFF", b)
        raise SystemExit(f"{len(bad)} differences between optical.json and a "
                         f"recompute from optical_pairs.json")
    print(f"optical.json recomputes from optical_pairs.json: "
          f"{fresh['n_pairs']} pairs, no differences")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-pairs", type=int, default=None)
    ap.add_argument("--summarise", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if args.verify:
        verify_from_pairs()
    elif args.summarise:
        out = summarise()
        (CACHE / "optical.json").write_text(json.dumps(out, indent=1))
        pk = out["primary"]["key"]
        st = out["settings"][pk]
        c = f"{PRIMARY_NIR:.2f}"
        print(f"{out['n_pairs']} of {out['n_pairs_attempted']} pairs, {pk}, "
              f"NIR ceiling {PRIMARY_NIR}")
        for pop in ("D", "B", "N"):
            print(f"  {pop}: {st[pop]['median_km2']:>8} km2  "
                  f"NIR<={c} {st[pop][f'median_nir_le_{c}']:>7}%  "
                  f"water-like {st[pop][f'median_waterlike_{c}']:>7}%  "
                  f"vegetated {st[pop]['median_vegetated']:>6}%  "
                  f"MNDWI p50 {st[pop]['median_mndwi_p50']:+.3f}")
        print(f"  pairs with D below B: "
              f"{st[f'pairs_D_below_B_nir_le_{c}']} of "
              f"{st[f'pairs_compared_nir_le_{c}']}")
    else:
        t0 = time.time()
        run(args.workers, args.max_pairs)
        print(f"{(time.time() - t0) / 60:.1f} min", flush=True)

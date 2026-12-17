"""What the dark-water test misses: the co-polarized brightening signature.

Chapter ten counts water as **dark VV backscatter** and says on its own page
that this under-reports flood where water stands under reed or paddy, because a
flooded canopy double-bounces off the stems and the surface and comes back
bright. ``pol.py`` reads the second polarization; this module turns that
sentence into an area.

## The discriminator, and why it has a direction

Two things can brighten a pixel between March and the monsoon.

* **Water arrives under a vertical scatterer.** The dominant return becomes a
  **double bounce** off the surface and the stem. A double bounce is
  co-polarized: it raises VV strongly and VH much less, so the ratio VV/VH
  **rises**.
* **The canopy grows.** The dominant return becomes **volume scattering**
  through the canopy, which depolarizes: it raises VH relative to VV, so the
  ratio **falls**.

Both brighten VV. They move the ratio in opposite directions. So this module
classifies a pixel, in each calendar month, against **its own March**:

| class | VV | VV/VH ratio |
|---|---|---|
| ``dark`` | below the decibel rung | -- |
| ``copol`` -- the flooded-canopy candidate | brighter than March by >= G | **higher** than March by >= G |
| ``depol`` -- the grown-canopy class | brighter than March by >= G | **lower** than March by >= G |
| ``other`` | anything else | |

``depol`` is not padding. It is this measurement's own control: if the
discriminator were merely picking out *whatever brightened*, the two classes
would be about the same size and would run through the year together. They do
not have to, and whether they do is reported rather than asserted.

## What this is not

* **It is not a flood map, and ``copol`` is not water.** A co-polarized
  brightening is consistent with a flooded canopy; it is also consistent with
  anything else that adds a specular floor under a vertical scatterer, and with
  a change in the canopy's own structure. The page says this.
* **It is not additive with the dark-water area.** ``copol`` is measured over
  pixels the dark test *excludes*, so the two do not overlap -- but adding them
  would produce a "total flood" figure that neither instrument measured.
* **The baseline is March, which is dry but not empty.** 33 km2 of this window
  is dark in March at the primary rung. A pixel that is already flooded in March
  has a flooded baseline, so permanent water is invisible to this method by
  construction, which is correct: it is already counted by the dark test.

## The thresholds

``G``, the enhancement in decibels a pixel must show in **both** VV and the
ratio, is carried as a ladder of three -- 1.0, 2.0 and 3.0 dB -- with **2.0 dB**
the default. Reported double-bounce enhancement from flooded herbaceous
vegetation sits in the low single figures of decibels, well below the 3-10 dB
quoted for flooded forest, so a ladder spanning 1 to 3 dB spans the plausible
range. **No rung is fitted to anything.** As with the chapter's decibel rungs,
the default is the middle of the range and not the one that gives the most
agreeable answer, and a negative control exists for exactly that.

Run as ``python3 -u vegetation.py`` after ``pol.py``. Writes
``cache/polarization.json`` and the committed derived cache
``cache/pol_classes.npz``; ``summarise.py`` folds the first into
``data/radar.json``.
"""
import json
import pathlib
import sys

import numpy as np

DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))

from fetch import PRIMARY_DB, THRESHOLDS_DB  # noqa: E402
from grid import PIXEL_KM2, assert_same_grid  # noqa: E402

CACHE = DIR / "cache"
DATA = DIR / "data"
KEYS = ("w20", "w18", "w16")
MONTHS = list(range(1, 13))
MONSOON = (6, 7, 8, 9)

# The dry baseline every pixel is compared with. March, because both orbit
# geometries independently measured it as this basin's driest month.
BASE_MONTH = 3

# Decibels of brightening required in VV *and* in the VV/VH ratio. A ladder, as
# with the decibel rungs; the default is the middle and is not fitted.
GAINS_DB = (1.0, 2.0, 3.0)
PRIMARY_GAIN = 2.0

NODATA_DB = -32768


def load(path=None):
    """The pooled cube: per month, mean VV and VH in hundredths of a decibel."""
    z = np.load(path or (CACHE / "pooled_pol.npz"))
    out = {}
    for m in MONTHS:
        out[m] = {
            "vv": z[f"vv{m:02d}"].astype(np.int32),
            "vh": z[f"vh{m:02d}"].astype(np.int32),
            "n": z[f"n{m:02d}"],
        }
    return out


def classify(pool, gain_db=PRIMARY_GAIN, db=PRIMARY_DB, base_month=BASE_MONTH):
    """Per month, the four classes as boolean masks over the measurement grid.

    Everything is in hundredths of a decibel until the comparison is done, so
    the arithmetic is integer and a rounding step cannot drift between the map
    and the number printed beside it.
    """
    g = int(round(gain_db * 100))
    thr = int(round(db * 100))
    b = pool[base_month]
    bok = (b["n"] > 0) & (b["vv"] != NODATA_DB) & (b["vh"] != NODATA_DB)
    bvv, bratio = b["vv"], b["vv"] - b["vh"]
    out = {}
    for m in MONTHS:
        p = pool[m]
        ok = bok & (p["n"] > 0) & (p["vv"] != NODATA_DB) & (p["vh"] != NODATA_DB)
        dark = ok & (p["vv"] < thr)
        dvv = p["vv"] - bvv
        dr = (p["vv"] - p["vh"]) - bratio
        bright = ok & ~dark & (dvv >= g)
        out[m] = {
            "ok": ok,
            "dark": dark,
            "copol": bright & (dr >= g),
            "depol": bright & (dr <= -g),
        }
    return out


def _km2(mask):
    return round(float(mask.sum()) * PIXEL_KM2, 2)


def monthly(pool, gain_db=PRIMARY_GAIN, db=PRIMARY_DB):
    """Area in each class, month by month, plus the basin-level backscatter."""
    cls = classify(pool, gain_db, db)
    rows = {}
    for m in MONTHS:
        c = cls[m]
        p = pool[m]
        ok = c["ok"]
        vv = p["vv"][ok] / 100.0
        vh = p["vh"][ok] / 100.0
        rows[m] = {
            "observed_km2": _km2(ok),
            # Dark in the month's MEAN backscatter. This is NOT the chapter's
            # published dark-water area, which is the sum of each pixel's own
            # per-pass occurrence -- a pixel dark on a third of the month's
            # passes contributes a third of a pixel there and nothing here. The
            # two are different constructions of "how much was dark in July" and
            # the page must never print one as the other.
            "dark_in_monthly_mean_km2": _km2(c["dark"]),
            "copol_km2": _km2(c["copol"]),
            "depol_km2": _km2(c["depol"]),
            # Co-polarized ground whose March baseline was itself dark -- open
            # water in March that is bright by this month. Physically that is
            # the clearest case the method can see (a specular floor acquiring a
            # vertical scatterer) but it is also the case most likely to be
            # something else, so it is reported separately rather than buried.
            "copol_from_dark_march_km2": _km2(c["copol"] & cls[BASE_MONTH]["dark"]),
            "median_vv_db": round(float(np.median(vv)), 2),
            "median_vh_db": round(float(np.median(vh)), 2),
            "median_ratio_db": round(float(np.median(vv - vh)), 2),
            "passes_min": int(p["n"].min()),
            "passes_max": int(p["n"].max()),
        }
    return rows, cls


def duration(cls):
    """In how many months of the year is a pixel in the co-polarized class.

    The same statistic the chapter's own colour ramp carries for dark water, so
    the two are directly comparable: a cell dark for nine months is permanent
    water, a cell co-polarized for three is a field that floods.
    """
    n = None
    for m in MONTHS:
        c = cls[m]["copol"].astype(np.uint8)
        n = c if n is None else n + c
    hist = {int(k): _km2(n == k) for k in range(0, 13)}
    return n, hist


def subset_cost():
    """What restricting to the dual-polarization era costs the VV cycle.

    Every figure in this module comes from the 2017-2026 dual-polarization
    subset, and every published water figure of this chapter comes from the
    whole 2014-2026 series. Before the two are discussed on one page, the VV
    cycle is recomputed on the subset alone from the **committed per-pass
    record**, so the restriction's cost is measured rather than assumed
    negligible.
    """
    full = json.loads((CACHE / "series.json").read_text())
    acc = [r for r in full if r.get("ok") and r.get("accepted")]
    sub = json.loads((CACHE / "series_pol.json").read_text())
    subdates = {r["date"] for r in sub
                if r.get("ok") and r.get("accepted")}
    out = {}
    for key in KEYS:
        a = {}
        for m in MONTHS:
            fm = [r[f"km2_{key}"] for r in acc if int(r["date"][5:7]) == m]
            sm = [r[f"km2_{key}"] for r in acc
                  if int(r["date"][5:7]) == m and r["date"] in subdates]
            a[str(m)] = {
                "full_mean_km2": round(float(np.mean(fm)), 1) if fm else None,
                "subset_mean_km2": round(float(np.mean(sm)), 1) if sm else None,
                "full_passes": len(fm), "subset_passes": len(sm),
            }
        pf = [a[str(m)]["full_mean_km2"] for m in MONTHS]
        ps = [a[str(m)]["subset_mean_km2"] for m in MONTHS]
        out[key] = {
            "months": a,
            "full_peak_month": MONTHS[int(np.argmax(pf))],
            "subset_peak_month": MONTHS[int(np.argmax(ps))],
            "full_trough_month": MONTHS[int(np.argmin(pf))],
            "subset_trough_month": MONTHS[int(np.argmin(ps))],
            "full_swing": round(max(pf) / max(min(pf), 1e-9), 2),
            "subset_swing": round(max(ps) / max(min(ps), 1e-9), 2),
            "pearson_r": round(float(np.corrcoef(pf, ps)[0, 1]), 3),
        }
    return out


def consistency():
    """The per-pass VV areas, read twice, must agree.

    ``pol.py`` re-reads the same VV href ``accumulate.py`` already read, so for
    every date in both records the area below each rung is two independent
    measurements of one number. They must be identical; anything else means one
    of the two reads is not reading what it says it is.
    """
    full = {r["date"]: r for r in json.loads((CACHE / "series.json").read_text())
            if r.get("ok") and r.get("accepted")}
    sub = [r for r in json.loads((CACHE / "series_pol.json").read_text())
           if r.get("ok") and r.get("accepted")]
    worst, n = 0.0, 0
    for r in sub:
        f = full.get(r["date"])
        if not f:
            continue
        n += 1
        for key in KEYS:
            worst = max(worst, abs(f[f"km2_{key}"] - r[f"km2_{key}"]))
    return {"dates_compared": n, "max_abs_diff_km2": round(worst, 3)}


def verify_from_classes():
    """Recompute the published areas from the committed class masks.

    The pooled dual-polarization cube is about 190 MB, which is too large to
    version, so unlike this chapter's other caches the classification itself
    cannot be recomputed on a runner with no network. What *is* committed is
    ``pol_classes.npz``: the class masks at the primary setting, bit-packed,
    plus the duration map. Every area this section publishes at that setting is
    the sum of one of those masks, so they can be recomputed here and diffed --
    which closes the gap between the page and the pipeline for the numbers,
    though not for the step that produced the masks. That step is covered by
    unit checks on fixtures instead, and the chapter record says so rather than
    implying this cache gives the same guarantee as the others.
    """
    z = np.load(CACHE / "pol_classes.npz")
    H, W = (int(x) for x in z["shape"])
    pz = json.loads((CACHE / "polarization.json").read_text())
    pk = pz["settings"][f"{PRIMARY_GAIN:.1f}"]
    bad = []

    def unpack(name, m):
        return np.unpackbits(z[f"{name}{m:02d}"],
                             count=H * W).reshape(H, W).astype(bool)

    for m in MONTHS:
        want = pk["months"][str(m)]
        for key, name in (("observed_km2", "ok"),
                          ("dark_in_monthly_mean_km2", "dark"),
                          ("copol_km2", "copol"),
                          ("depol_km2", "depol")):
            got = _km2(unpack(name, m))
            if got != want[key]:
                bad.append(f"month {m} {key}: {got} != {want[key]}")
    dur = z["duration"]
    for k in range(0, 13):
        got = _km2(dur == k)
        want = pk["duration_km2"][str(k)]
        if got != want:
            bad.append(f"duration {k}: {got} != {want}")
    return bad


def main():
    assert_same_grid()
    pool = load()
    out = {
        "base_month": BASE_MONTH,
        "primary_gain_db": PRIMARY_GAIN,
        "gains_db": list(GAINS_DB),
        "primary_db": PRIMARY_DB,
        "first_dual_date": None,
        "consistency": consistency(),
        "subset_cost": subset_cost(),
        "settings": {},
    }
    sub = [r for r in json.loads((CACHE / "series_pol.json").read_text())
           if r.get("ok") and r.get("accepted")]
    out["first_dual_date"] = min(r["date"] for r in sub)
    out["last_dual_date"] = max(r["date"] for r in sub)
    out["passes_accepted"] = len(sub)
    out["median_ratio_db_whole_window"] = round(float(np.median(
        [r["p50_ratio_db"] for r in sub])), 2)
    out["median_ratio_db_dark"] = round(float(np.median(
        [r["p50_ratio_db_dark"] for r in sub
         if r.get("p50_ratio_db_dark") is not None])), 2)
    out["median_ratio_db_bright"] = round(float(np.median(
        [r["p50_ratio_db_bright"] for r in sub
         if r.get("p50_ratio_db_bright") is not None])), 2)

    keep = {}
    for gain in GAINS_DB:
        rows, cls = monthly(pool, gain, PRIMARY_DB)
        dur, hist = duration(cls)
        peak = max(MONTHS, key=lambda m: rows[m]["copol_km2"])
        out["settings"][f"{gain:.1f}"] = {
            "gain_db": gain,
            "months": {str(m): rows[m] for m in MONTHS},
            "peak_month": peak,
            "peak_copol_km2": rows[peak]["copol_km2"],
            "march_copol_km2": rows[BASE_MONTH]["copol_km2"],
            "monsoon_copol_km2": round(float(np.mean(
                [rows[m]["copol_km2"] for m in MONSOON])), 1),
            "peak_depol_km2": max(rows[m]["depol_km2"] for m in MONTHS),
            "peak_depol_month": max(MONTHS,
                                    key=lambda m: rows[m]["depol_km2"]),
            "monsoon_depol_km2": round(float(np.mean(
                [rows[m]["depol_km2"] for m in MONSOON])), 1),
            "duration_km2": {str(k): v for k, v in hist.items()},
            "ever_copol_km2": round(sum(
                v for k, v in hist.items() if k >= 1), 2),
        }
        if gain == PRIMARY_GAIN:
            keep = {"cls": cls, "dur": dur}

    # The committed derived cache. The pooled cube itself is about 190 MB -- too
    # large to version -- so what is committed is what every published number is
    # computed from: the class masks at the primary setting, the per-month
    # observation counts, and the duration map. CI recomputes the areas in
    # data/radar.json from this and diffs them. The classification step from raw
    # backscatter is covered by unit checks on fixtures instead, which is a
    # weaker guarantee than the chapter's other caches give and is said plainly
    # in the chapter record.
    store = {"duration": keep["dur"]}
    for m in MONTHS:
        for name in ("ok", "dark", "copol", "depol"):
            store[f"{name}{m:02d}"] = np.packbits(keep["cls"][m][name])
    store["shape"] = np.array(keep["dur"].shape, dtype=np.int32)
    np.savez_compressed(CACHE / "pol_classes.npz", **store)

    (CACHE / "polarization.json").write_text(json.dumps(out, indent=1))
    pk = out["settings"][f"{PRIMARY_GAIN:.1f}"]
    print(f"accepted passes      {out['passes_accepted']}  "
          f"{out['first_dual_date']} .. {out['last_dual_date']}")
    print(f"VV read twice, worst {out['consistency']['max_abs_diff_km2']} km2 "
          f"over {out['consistency']['dates_compared']} dates")
    print(f"ratio dB  window {out['median_ratio_db_whole_window']}  "
          f"dark {out['median_ratio_db_dark']}  "
          f"bright {out['median_ratio_db_bright']}")
    print(f"co-pol  peak month {pk['peak_month']} "
          f"{pk['peak_copol_km2']} km2   March {pk['march_copol_km2']} km2   "
          f"monsoon mean {pk['monsoon_copol_km2']} km2")
    print(f"de-pol  peak month {pk['peak_depol_month']} "
          f"{pk['peak_depol_km2']} km2   monsoon mean "
          f"{pk['monsoon_depol_km2']} km2")
    print(f"ever co-pol {pk['ever_copol_km2']} km2")
    print("subset cost w18: r=" + str(out['subset_cost']['w18']['pearson_r'])
          + f"  swing {out['subset_cost']['w18']['full_swing']} -> "
          + str(out['subset_cost']['w18']['subset_swing']))
    print(f"pol_classes.npz "
          f"{(CACHE/'pol_classes.npz').stat().st_size/1e6:.1f} MB")


if __name__ == "__main__":
    if "--verify" in sys.argv:
        problems = verify_from_classes()
        for x in problems:
            print("  MISMATCH " + x)
        print(f"{'FAILED' if problems else 'ok'}: published areas recomputed "
              f"from cache/pol_classes.npz"
              + (f", {len(problems)} mismatches" if problems else
                 " and all agree"))
        sys.exit(1 if problems else 0)
    main()

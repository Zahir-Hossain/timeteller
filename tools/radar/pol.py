"""The second polarization: VH, and what the VV/VH ratio can say about reeds.

Chapter ten measures water as **dark VV backscatter**, and states on its own
page that this under-reports flood in exactly the ground a haor basin is made
of: water standing under reed or paddy double-bounces off the stems and the
surface and comes back *bright*, so a low-backscatter test calls it land. That
sentence was a caveat. This module is the attempt to turn it into a number.

The discriminator is the standard one. Scattering from a flooded canopy is a
**double bounce**, which is co-polarized: it raises VV strongly and VH much
less. Scattering from a *dry* canopy is volume scattering, which depolarizes,
raising VH relative to VV. So the two cases move the **VV/VH ratio in opposite
directions**, and a pixel that brightens in VV while its ratio *also* rises is
behaving like a surface that has acquired a specular floor under a vertical
scatterer; a pixel that brightens in VV while its ratio *falls* is behaving
like a canopy that has grown.

Neither of those is a measurement of water. What this module produces is an
area of ground showing the **co-polarized brightening signature**, month by
month, relative to that same ground's own driest month -- which is a third
answer, not a flood map, and the page must say so.

Four things here are choices rather than conveniences.

* **The record is ten years, not twelve.** Of the 340 acquisitions of relative
  orbit 41 over this window, **52 are single-polarization VV** -- every pass
  from 2014-11-01 to 2017-02-06 -- and carry no VH asset at all. That is the
  mission's acquisition plan over Bangladesh, not a gap in this pipeline. The
  dual-polarization record runs 2017-02-18 to 2026-12-11 and covers all twelve
  calendar months 21 to 25 times. Every figure derived here is therefore from a
  **subset** of the series the chapter's water figures come from, and
  ``compare.py polarization`` reports the VV cycle on this subset beside the
  VV cycle on the whole series so a reader can see what the restriction cost.

* **The monthly composite averages LINEAR power, then converts once.** Gamma
  nought is linear power; averaging decibels averages logarithms. The same
  argument the chapter already makes for the 3x3 spatial average applies to the
  temporal one, and ``test_radar.py`` asserts the arithmetic.

* **The ratio is of the mean powers, not the mean of the ratios.** Per pixel
  per month: mean linear VV, mean linear VH, each converted to dB once, then
  subtracted. A mean of per-pass ratios would weight a noisy pass equally with
  a clean one.

* **March is the baseline, because the chapter measured it as the driest
  month** -- from both orbit geometries independently. The baseline is
  per-pixel: each cell is compared with its own March, never with the basin's
  average, so a reed bed is not judged against open water.

Run as ``python3 -u pol.py [workers] [limit]``. Progress to
``cache/progress_pol.json`` after every pass, because polling an artefact beats
polling a buffered log.
"""
import json
import multiprocessing as mp
import pathlib
import sys
import time

import numpy as np

DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))

from fetch import MIN_VALID, PRIMARY_DB, THRESHOLDS_DB, read_vv, to_db  # noqa: E402
from grid import PIXEL_KM2, assert_same_grid  # noqa: E402

CACHE = DIR / "cache"
DATA = DIR / "data"
KEYS = ("w20", "w18", "w16")

# The first dual-polarization pass of this orbit over this window. Written as a
# literal so a check can assert it against the scene list rather than deriving
# it from the same data it is testing.
FIRST_DUAL = "2017-02-18"


def dual_passes(scenes):
    """Dual-polarization acquisitions, grouped into passes by date.

    Slices of one datatake are seconds apart on one orbit and are combined, as
    everywhere else in this chapter. A date is usable only if **every** slice of
    it carries a VH asset; over this window the single-polarization era is
    purely temporal so that never splits a date, but it is asserted rather than
    assumed.
    """
    out = {}
    for s in scenes:
        out.setdefault(s["date"], []).append(s)
    keep = []
    for d in sorted(out):
        g = out[d]
        has = [bool(s.get("vh")) for s in g]
        if any(has) and not all(has):
            raise ValueError(f"{d}: slices disagree on polarization {has}")
        if all(has):
            keep.append(g)
    return keep


def one(group):
    """Read one pass in both polarizations and return its two mean fields.

    Both bands of every slice are read. A pixel is valid only where **both**
    polarizations are valid, so the VH record can never be larger than the VV
    record it is paired with.
    """
    t0 = time.time()
    try:
        acc = {"vv": None, "vh": None}
        cnt = None
        valid = None
        for s in group:
            got = {}
            for band in ("vv", "vh"):
                a, v = read_vv(s[band])
                got[band] = (a, v)
            v = got["vv"][1] & got["vh"][1]
            if valid is None:
                valid = v.copy()
                cnt = v.astype(np.uint8)
                for band in ("vv", "vh"):
                    acc[band] = np.where(v, got[band][0], 0.0).astype(np.float32)
            else:
                valid = valid | v
                cnt = cnt + v.astype(np.uint8)
                for band in ("vv", "vh"):
                    acc[band] = acc[band] + np.where(
                        v, got[band][0], 0.0).astype(np.float32)
        den = np.maximum(cnt, 1)
        for band in ("vv", "vh"):
            acc[band] = np.divide(acc[band], den, dtype=np.float32)
    except Exception as exc:                      # noqa: BLE001
        return {"id": group[0]["id"], "date": group[0]["date"], "ok": False,
                "slices": len(group),
                "error": f"{type(exc).__name__}: {exc}"[:300]}
    vf = float(valid.mean())
    row = {"id": group[0]["id"], "date": group[0]["date"],
           "datetime": group[0]["datetime"], "platform": group[0]["platform"],
           "slices": len(group), "valid_frac": round(vf, 6), "ok": True,
           "accepted": vf >= MIN_VALID, "secs": round(time.time() - t0, 1)}
    if not row["accepted"]:
        return row
    dvv = to_db(acc["vv"], valid)
    dvh = to_db(acc["vh"], valid)
    ratio = dvv - dvh
    # Per-pass summary. The VV areas below each rung are recomputed here from
    # an independent read of the same href, so they can be checked against the
    # committed series.json for the same date -- a consistency check between two
    # passes over the same data that costs nothing.
    for key, thr in zip(KEYS, THRESHOLDS_DB):
        row[f"km2_{key}"] = round(float((valid & (dvv < thr)).sum())
                                  * PIXEL_KM2, 2)
    dark = valid & (dvv < PRIMARY_DB)
    row["p50_vv_db"] = round(float(np.nanpercentile(dvv[valid], 50)), 2)
    row["p50_vh_db"] = round(float(np.nanpercentile(dvh[valid], 50)), 2)
    row["p50_ratio_db"] = round(float(np.nanpercentile(ratio[valid], 50)), 2)
    row["p50_ratio_db_dark"] = (
        round(float(np.nanpercentile(ratio[dark], 50)), 2)
        if int(dark.sum()) else None)
    row["p50_ratio_db_bright"] = (
        round(float(np.nanpercentile(ratio[valid & ~dark], 50)), 2)
        if int((valid & ~dark).sum()) else None)
    row["_vv"] = acc["vv"]
    row["_vh"] = acc["vh"]
    row["_valid"] = np.packbits(valid)
    return row


def main(workers=6, limit=None):
    tr, W, H = assert_same_grid()
    scenes = json.loads((DATA / "scenes.json").read_text())
    groups = dual_passes(scenes)
    first = groups[0][0]["date"]
    if first != FIRST_DUAL:
        raise SystemExit(f"first dual pass {first} != {FIRST_DUAL}")
    if limit:
        groups = groups[:limit]
    CACHE.mkdir(exist_ok=True)
    n = {m: np.zeros((H, W), np.uint8) for m in range(1, 13)}
    svv = {m: np.zeros((H, W), np.float32) for m in range(1, 13)}
    svh = {m: np.zeros((H, W), np.float32) for m in range(1, 13)}
    rows, done, t0 = [], 0, time.time()
    with mp.Pool(workers) as pool:
        for row in pool.imap_unordered(one, groups, chunksize=1):
            done += 1
            if row.get("ok") and row.get("accepted"):
                m = int(row["date"][5:7])
                v = np.unpackbits(row.pop("_valid"),
                                  count=H * W).reshape(H, W).astype(bool)
                vv = row.pop("_vv")
                vh = row.pop("_vh")
                n[m] += v
                svv[m] += np.where(v, vv, 0.0)
                svh[m] += np.where(v, vh, 0.0)
                del v, vv, vh
            for k in ("_vv", "_vh", "_valid"):
                row.pop(k, None)
            rows.append(row)
            el = time.time() - t0
            (CACHE / "progress_pol.json").write_text(json.dumps({
                "done": done, "total": len(groups), "elapsed_s": round(el),
                "rate_s_per_pass": round(el / done, 1),
                "eta_s": round(el / done * (len(groups) - done)),
                "failed": sum(1 for r in rows if not r.get("ok")),
                "rejected": sum(1 for r in rows
                                if r.get("ok") and not r.get("accepted")),
            }))
            if done % 10 == 0:
                print(f"  {done}/{len(groups)}  {el/done:.1f}s/pass  "
                      f"eta {el/done*(len(groups)-done)/60:.0f} min", flush=True)
    rows.sort(key=lambda r: r["date"])
    (CACHE / "series_pol.json").write_text(json.dumps(rows, indent=1))
    # Mean linear power per pixel per month, converted to dB once. Stored as
    # int16 hundredths of a decibel: 0.01 dB is far finer than the 1 dB steps
    # this analysis turns on, and the whole cube fits in a cache small enough to
    # commit. A cell with no observation in a month is NODATA_DB.
    NODATA_DB = -32768
    out = {}
    for m in range(1, 13):
        seen = n[m] > 0
        for name, s in (("vv", svv), ("vh", svh)):
            db = np.full((H, W), NODATA_DB, dtype=np.int16)
            if seen.any():
                mean = np.divide(s[m], np.maximum(n[m], 1), dtype=np.float32)
                ok = seen & (mean > 0)
                db[ok] = np.round(
                    10.0 * np.log10(mean[ok]) * 100.0).astype(np.int16)
            out[f"{name}{m:02d}"] = db
        out[f"n{m:02d}"] = n[m]
    np.savez_compressed(CACHE / "pooled_pol.npz", **out)
    ok = [r for r in rows if r.get("ok") and r.get("accepted")]
    print(f"\n{len(ok)} accepted of {len(groups)}; "
          f"{sum(1 for r in rows if not r.get('ok'))} failed, "
          f"{sum(1 for r in rows if r.get('ok') and not r.get('accepted'))} "
          f"partly observed")
    print(f"pooled_pol.npz {(CACHE/'pooled_pol.npz').stat().st_size/1e6:.1f} MB")
    print(f"total {(time.time()-t0)/60:.1f} min")


if __name__ == "__main__":
    args = sys.argv[1:]
    main(int(args[0]) if len(args) > 0 else 6,
         int(args[1]) if len(args) > 1 else None)

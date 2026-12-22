"""Why chapter ten's corroborated share falls through the drawdown.

`timeteller/optical-side.md` §6 recorded a gradient and deliberately did not
explain it. Both the disagreement's and the agreed water's near-infrared
corroboration fall steadily from October to March, so *the whole scene becomes
less water-like as the basin empties*, and the record's own guess was "mixed
pixels, a shrinking water body, or something about the sensor". That guess was
never tested, and §11 left it as the top open item.

This module tests it. Three candidate explanations, each with a prediction that
can fail:

**H1, mixed pixels.** A 30 m Landsat pixel straddling a water edge carries both
surfaces. Dry ground here is about 0.25 in near-infrared against water's 0.02,
so a half-and-half pixel lands near 0.13 -- across the 0.10 ceiling -- while in
green the same mixture moves from 0.055 to about 0.065, barely at all. As the
basin drains from 240 km2 to 20 km2 the mapped water collapses into channels and
beels, its perimeter-to-area ratio rises, and the share of water pixels that are
edge pixels rises with it.

  *Prediction.* The fall must be concentrated in the edge classes. The
  corroborated share **within the deep interior** -- pixels three or more cells
  from any mapped edge, whose 30 m footprint cannot contain dry ground unless
  the mask is wrong -- must be much flatter through the season than the pooled
  share. If the deep interior falls as steeply as everything else, H1 is not the
  explanation however well the geometry itself changes.

**H2, the platform.** Three of the four worst dates are Landsat 7, and 17
February 2022 carries both a Landsat 7 and a Landsat 9 scene of the same ground
on the same day -- a natural experiment that needs no model.

  *Prediction.* If the platform is the cause, the two scenes of 17 February 2022
  disagree at fixed depth class, not only in the pooled share.

**H3, illumination.** Landsat 7's orbit drifted through its mission, so its late
scenes cross hours earlier with the sun much lower; and the solstice sits in the
middle of this season.

  *Prediction.* The share tracks solar elevation. **This one is already dead and
  is kept because it is dead:** solar elevation at overpass is U-shaped across
  the drawdown (51.9 degrees in October, 37.0 at the solstice, 56.9 in late
  March) while the gradient is monotone, so the rank correlation between the two
  is +0.04 over 31 pairs. A monotone effect cannot be driven by a U-shaped
  cause. The scene with the lowest sun in the whole set -- 26 November 2023,
  Landsat 7, 07:51 local, elevation 18.7 degrees -- carries one of the highest
  corroborated shares, 97.3%. Recorded per pair here so a reader can check it.

## What "depth" means, and the one choice that could bias this

Depth is iterated 4-connected erosion of the **optical water mask**, inside the
pixels both instruments observed. A water pixel is depth 1 if any of its four
neighbours is valid-and-not-water; depth 2 if it is not depth 1 but touches one;
and so on. Depth is a property of the mapped water body's geometry, so it is
defined over all of ``ow`` and each of ``D`` and ``B`` inherits it.

**Invalid neighbours -- cloud, Landsat 7 scan gaps, the window's own edge -- are
not counted as land in the primary treatment.** That choice is deliberate and it
is the conservative one for the claim being tested: a water pixel that really
does touch land through a scan gap is then mis-called interior, which
*contaminates the interior class with edge pixels* and makes the interior look
worse than it is. H1 needs the interior to look better, so the treatment that
could manufacture the answer is the other one. It is computed too, as
``depth_land``, where every invalid neighbour counts as land; both are recorded
and the page quotes the primary.

Nothing here reads a band either classifier uses for anything it was not already
read for: the populations are ``optical.confusion``'s, asserted against the
committed per-pair record pixel for pixel in ``T16.4``.
"""
import datetime as dt
import json
import multiprocessing as mp
import pathlib
import sys
import time
import urllib.request

import numpy as np

DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(DIR))

from compare import KEYS, TIGHT_DAYS, _load_haors_fetch, _stac_item, build_pairs  # noqa: E402
from fetch import THRESHOLDS_DB, read_vv, to_db  # noqa: E402
from grid import PIXEL_KM2, assert_same_grid  # noqa: E402
from optical import (PRIMARY_KEY, PRIMARY_MNDWI, PRIMARY_NIR, NIR_CEILINGS,  # noqa: E402
                     confusion, read_optical)

CACHE = DIR / "cache"

# Depth classes in pixels. 30 m each, so class 3 is a pixel whose centre is at
# least 60 m inside the mapped water edge: its own 30 m footprint cannot hold
# dry ground unless the mask itself is wrong. "5+" is everything deeper.
DEPTHS = (1, 2, 3, 4, 5)
INTERIOR_FROM = 3

PCTL = (10, 25, 50, 75, 90)
AREA_DP = 2
SHARE_DP = 3


def depth_map(water, land, outside=False, cap=None):
    """Iterated 4-connected erosion depth of ``water``, capped at ``cap``.

    Returns uint8: 0 off the mask, 1 for an edge pixel, up to ``cap`` for
    everything that survives that many erosions. ``land`` says which
    neighbours end an erosion; anything that is neither water nor land is
    treated as absent, which is what makes the two treatments differ.

    ``cap`` defaults to ``max(DEPTHS)``, which is every caller in this module
    and in ``turbidity.py``. ``depth.py`` asks for a deeper one, because it
    needs distance-to-edge as a *variable* rather than as the two classes
    "edge" and "interior", and at the default cap 79% of the cohort lands in
    one bucket. ``t_depth_cap_default`` asserts that passing the default
    explicitly reproduces the capped map exactly, so the deeper cap cannot
    change a published figure.

    Written with slicing rather than ``scipy.ndimage`` on purpose: the only
    third-party import in this chapter's pipelines is numpy and rasterio, and a
    4-connected erosion is six lines. ``t_depth_map`` checks it against hand
    figures on fixtures, including a one-pixel island, a 1-pixel-wide channel
    (which has no interior at any depth), and a solid block whose centre reaches
    the cap.
    """
    cap = max(DEPTHS) if cap is None else int(cap)
    out = np.zeros(water.shape, np.uint8)
    cur = water.copy()
    for d in range(1, cap + 1):
        if not cur.any():
            break
        # A pixel of ``cur`` is on this iteration's boundary if any 4-neighbour
        # is land, or is outside ``cur`` while being land-or-eroded. Erosion
        # proceeds inward, so "already eroded" is exactly ``out != 0``.
        stop = land | ((out != 0) & ~cur)
        nb = np.zeros(water.shape, bool)
        nb[1:, :] |= stop[:-1, :]
        nb[:-1, :] |= stop[1:, :]
        nb[:, 1:] |= stop[:, :-1]
        nb[:, :-1] |= stop[:, 1:]
        if outside:
            nb[0, :] = True
            nb[-1, :] = True
            nb[:, 0] = True
            nb[:, -1] = True
        edge = cur & nb
        if d == cap:
            edge = cur                      # everything left is "cap or deeper"
        out[edge] = d
        cur = cur & ~edge
    return out


def _stats(nir, green, mndwi, mask):
    n = int(mask.sum())
    rec = {"n": n, "km2": round(n * PIXEL_KM2, AREA_DP)}
    if n == 0:
        rec["nir"] = {f"p{p}": None for p in PCTL}
        rec["green_p50"] = None
        rec["mndwi_p50"] = None
        for c in NIR_CEILINGS:
            rec[f"nir_le_{c:.2f}"] = None
        return rec
    v = nir[mask]
    q = np.percentile(v, PCTL)
    rec["nir"] = {f"p{p}": round(float(x), 5) for p, x in zip(PCTL, q)}
    rec["green_p50"] = round(float(np.percentile(green[mask], 50)), 5)
    rec["mndwi_p50"] = round(float(np.percentile(mndwi[mask], 50)), 5)
    for c in NIR_CEILINGS:
        rec[f"nir_le_{c:.2f}"] = round(float((v <= c).mean()) * 100, SHARE_DP)
    return rec


def _by_depth(nir, green, mndwi, pop_mask, dmap):
    rec = {}
    for d in DEPTHS:
        rec[str(d)] = _stats(nir, green, mndwi, pop_mask & (dmap == d))
    rec["interior"] = _stats(nir, green, mndwi,
                             pop_mask & (dmap >= INTERIOR_FROM) & (dmap > 0))
    rec["edge"] = _stats(nir, green, mndwi,
                         pop_mask & (dmap > 0) & (dmap < INTERIOR_FROM))
    rec["all"] = _stats(nir, green, mndwi, pop_mask)
    return rec


def _sun(scene_id):
    url = ("https://planetarycomputer.microsoft.com/api/stac/v1/collections/"
           f"landsat-c2-l2/items/{scene_id}")
    with urllib.request.urlopen(url, timeout=120) as f:
        p = json.load(f)["properties"]
    stamp = p.get("datetime")
    local = None
    if stamp:
        t = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        local = (t + dt.timedelta(hours=6)).strftime("%H:%M")
    return {"sun_elevation": p.get("view:sun_elevation"),
            "sun_azimuth": p.get("view:sun_azimuth"),
            "overpass_utc": stamp, "overpass_local": local,
            "cloud_cover_land": p.get("landsat:cloud_cover_land")}


def _one(job):
    t0 = time.time()
    try:
        hf = _load_haors_fetch()
        item = _stac_item(hf, job["optical_id"])
        mndwi, _ndvi, nir, green, ovalid, _ok = read_optical(item)
        a, rvalid = read_vv(job["radar_vv"])
        sun = _sun(job["optical_id"])
    except Exception as exc:                            # noqa: BLE001
        return {**{k: job[k] for k in
                   ("optical_date", "radar_date", "gap_days", "month",
                    "optical_platform", "optical_id")},
                "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    db = to_db(a, rvalid)
    both = ovalid & rvalid
    thr = dict(zip(KEYS, THRESHOLDS_DB))[PRIMARY_KEY]
    cells = confusion(mndwi, db, both, PRIMARY_MNDWI, thr)
    ow = cells["D"] | cells["B"]
    land_strict = both & ~ow                   # primary: invalid is not land
    land_loose = ~ow                           # sensitivity: invalid is land
    dmap = depth_map(ow, land_strict)
    dmap_l = depth_map(ow, land_loose, outside=True)
    rec = {k: job[k] for k in ("optical_date", "radar_date", "gap_days",
                               "month", "optical_platform", "optical_id")}
    rec.update({
        "ok": True, "secs": round(time.time() - t0, 1), **sun,
        "both_valid_km2": round(float(both.sum()) * PIXEL_KM2, AREA_DP),
        "ow_km2": round(float(ow.sum()) * PIXEL_KM2, AREA_DP),
        "perimeter_px": int((dmap == 1).sum()),
        "depth": {pop: _by_depth(nir, green, mndwi, cells[pop], dmap)
                  for pop in ("D", "B")},
        "depth_land": {pop: _by_depth(nir, green, mndwi, cells[pop], dmap_l)
                       for pop in ("D", "B")},
        "N_all": _stats(nir, green, mndwi, cells["N"]),
    })
    return rec


def run(workers=6, max_pairs=None):
    assert_same_grid()
    pairs = [p for p in build_pairs() if p["gap_days"] <= TIGHT_DAYS]
    scenes = json.loads((DIR / "data" / "scenes.json").read_text())
    bydate = {}
    for s in scenes:
        bydate.setdefault(s["date"], []).append(s)
    jobs = []
    for p in pairs:
        g = bydate.get(p["radar_date"], [])
        if len(g) != 1:
            continue
        jobs.append({**p, "radar_vv": g[0]["vv"]})
    if max_pairs:
        jobs = jobs[:max_pairs]
    print(f"{len(jobs)} tight single-slice pairs, depth decomposition",
          flush=True)
    out = []
    with mp.Pool(workers) as pool:
        for i, rec in enumerate(pool.imap_unordered(_one, jobs), 1):
            out.append(rec)
            print(f"  {i}/{len(jobs)} {rec['optical_date']} "
                  f"{'ok ' + str(rec.get('secs')) + 's' if rec.get('ok') else rec.get('error')}",
                  flush=True)
    out.sort(key=lambda r: (r["optical_date"], r["optical_id"]))
    CACHE.mkdir(exist_ok=True)
    (CACHE / "mixing_pairs.json").write_text(json.dumps(out, indent=1))
    print(f"{sum(1 for r in out if r.get('ok'))} of {len(out)} ok", flush=True)
    return out


def load(path=None):
    path = pathlib.Path(path or (CACHE / "mixing_pairs.json"))
    recs = json.loads(path.read_text())
    ok = [r for r in recs if r.get("ok")]
    if not ok:
        raise ValueError(f"{path} holds no successful pair")
    return recs, ok


def season_day(date):
    """Days since 1 June of the water year the date belongs to."""
    d = dt.date.fromisoformat(date)
    return (d - dt.date(d.year if d.month >= 6 else d.year - 1, 6, 1)).days


def spearman(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.size < 3:
        return None
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    return round(float(np.corrcoef(ra, rb)[0, 1]), 3)


def summarise(recs=None, ok=None, treatment="depth"):
    """Every figure the page states, from the committed per-pair record.

    No network and no imagery, so CI recomputes it and diffs, exactly as
    ``optical.summarise`` is recomputed.
    """
    if recs is None:
        recs, ok = load()
    c = f"{PRIMARY_NIR:.2f}"
    field = f"nir_le_{c}"
    per = []
    for r in ok:
        row = {"optical_date": r["optical_date"],
               "optical_id": r["optical_id"],
               "optical_platform": r["optical_platform"],
               "month": r["month"],
               "season_day": season_day(r["optical_date"]),
               "sun_elevation": r["sun_elevation"],
               "overpass_local": r["overpass_local"],
               "ow_km2": r["ow_km2"]}
        for pop in ("D", "B"):
            dep = r[treatment][pop]
            tot = dep["all"]["n"]
            row[f"{pop}_km2"] = dep["all"]["km2"]
            row[f"{pop}_share_all"] = dep["all"][field]
            row[f"{pop}_share_edge"] = dep["edge"][field]
            row[f"{pop}_share_interior"] = dep["interior"][field]
            row[f"{pop}_interior_frac"] = (
                round(dep["interior"]["n"] / tot * 100, SHARE_DP)
                if tot else None)
            row[f"{pop}_interior_km2"] = dep["interior"]["km2"]
            row[f"{pop}_nir_p50_interior"] = dep["interior"]["nir"]["p50"]
            row[f"{pop}_nir_p50_edge"] = dep["edge"]["nir"]["p50"]
        row["N_green_p50"] = r["N_all"]["green_p50"]
        per.append(row)
    per.sort(key=lambda x: (x["season_day"], x["optical_id"]))

    def col(name, rows=None):
        rows = rows if rows is not None else per
        return [x[name] for x in rows if x[name] is not None]

    def paired(xn, yn, rows=None):
        rows = rows if rows is not None else per
        xs = [(x[xn], x[yn]) for x in rows
              if x[xn] is not None and x[yn] is not None]
        return [a for a, _ in xs], [b for _, b in xs]

    corr = {}
    for pop in ("D", "B"):
        for what in ("share_all", "share_edge", "share_interior",
                     "interior_frac"):
            x, y = paired("season_day", f"{pop}_{what}")
            corr[f"{pop}_{what}_vs_season_day"] = {
                "spearman": spearman(x, y), "n": len(x)}
        x, y = paired("ow_km2", f"{pop}_share_all")
        corr[f"{pop}_share_all_vs_ow_km2"] = {"spearman": spearman(x, y),
                                              "n": len(x)}
        x, y = paired("sun_elevation", f"{pop}_share_all")
        corr[f"{pop}_share_all_vs_sun_elevation"] = {"spearman": spearman(x, y),
                                                     "n": len(x)}
    x, y = paired("season_day", "sun_elevation")
    corr["sun_elevation_vs_season_day"] = {"spearman": spearman(x, y),
                                           "n": len(x)}
    x, y = paired("season_day", "ow_km2")
    corr["ow_km2_vs_season_day"] = {"spearman": spearman(x, y), "n": len(x)}

    # Thirds of the season, by rank, so the comparison does not depend on
    # month boundaries that hold two pairs in one month and four in another.
    n = len(per)
    cut = [per[:n // 3], per[n // 3: 2 * n // 3], per[2 * n // 3:]]
    thirds = []
    for i, grp in enumerate(cut):
        t = {"index": i, "n_pairs": len(grp),
             "season_day_from": grp[0]["season_day"],
             "season_day_to": grp[-1]["season_day"],
             "date_from": grp[0]["optical_date"],
             "date_to": grp[-1]["optical_date"]}
        for pop in ("D", "B"):
            for what in ("share_all", "share_edge", "share_interior",
                         "interior_frac", "km2", "interior_km2"):
                v = col(f"{pop}_{what}", grp)
                t[f"{pop}_{what}"] = (round(float(np.median(v)), SHARE_DP)
                                      if v else None)
        thirds.append(t)

    # The same-day two-platform pair: a natural experiment for H2.
    bydate = {}
    for x in per:
        bydate.setdefault(x["optical_date"], []).append(x)
    twoplat = [{"optical_date": d,
                "scenes": [{k: s[k] for k in
                            ("optical_id", "optical_platform", "sun_elevation",
                             "overpass_local", "B_km2", "B_share_all",
                             "B_share_interior", "B_interior_frac",
                             "D_share_all", "D_share_interior")}
                           for s in sorted(v, key=lambda s: s["optical_id"])]}
               for d, v in sorted(bydate.items()) if len(v) > 1]

    # The decomposition the section's headline rests on: how much of the fall
    # in the pooled share is composition -- more edge pixels, fewer interior
    # ones -- and how much survives holding the composition fixed. Computed
    # here rather than written into the prose, so the sentence cannot go stale
    # and CI recomputes it.
    #
    # pooled = f * s_interior + (1 - f) * s_edge. Compare the first and last
    # third of the season, then ask what the last third's pooled share would
    # have been with the FIRST third's composition and its own two shares.
    decomp = {}
    a, b = thirds[0], thirds[-1]
    for pop in ("D", "B"):
        fa = a[f"{pop}_interior_frac"]
        need = (fa, a[f"{pop}_share_interior"], a[f"{pop}_share_edge"],
                b[f"{pop}_interior_frac"], b[f"{pop}_share_interior"],
                b[f"{pop}_share_edge"])
        if any(v is None for v in need):
            decomp[pop] = None
            continue
        f0 = fa / 100.0
        f1 = b[f"{pop}_interior_frac"] / 100.0
        p_early = f0 * a[f"{pop}_share_interior"] \
            + (1 - f0) * a[f"{pop}_share_edge"]
        p_late = f1 * b[f"{pop}_share_interior"] \
            + (1 - f1) * b[f"{pop}_share_edge"]
        p_cf = f0 * b[f"{pop}_share_interior"] \
            + (1 - f0) * b[f"{pop}_share_edge"]
        fall = p_early - p_late
        decomp[pop] = {
            "pooled_early": round(p_early, SHARE_DP),
            "pooled_late": round(p_late, SHARE_DP),
            "pooled_counterfactual": round(p_cf, SHARE_DP),
            "fall_pts": round(fall, SHARE_DP),
            "fall_pts_at_fixed_composition": round(p_early - p_cf, SHARE_DP),
            "share_of_fall_surviving_fixed_composition_pct":
                round((p_early - p_cf) / fall * 100, SHARE_DP)
                if abs(fall) > 1e-9 else None,
            "share_of_fall_from_composition_pct":
                round((p_cf - p_late) / fall * 100, SHARE_DP)
                if abs(fall) > 1e-9 else None,
        }

    # The platform question, answered by leaving Landsat 7 out entirely rather
    # than by modelling it. Three of the four worst dates are Landsat 7 and its
    # orbit had drifted by then, so if it were the cause the gradient would go
    # with it.
    strata = {}
    for name, sub in (("all", per),
                      ("landsat_8_9",
                       [x for x in per if x["optical_platform"] != "landsat-7"]),
                      ("landsat_7",
                       [x for x in per if x["optical_platform"] == "landsat-7"])):
        if len(sub) < 3:
            strata[name] = {"n": len(sub)}
            continue
        sub = sorted(sub, key=lambda x: x["season_day"])
        k = max(len(sub) // 3, 1)
        early, late = sub[:k], sub[-k:]
        e = {"n": len(sub), "n_early": len(early), "n_late": len(late)}
        for pop in ("D", "B"):
            for what in ("share_all", "share_interior", "interior_frac"):
                x, y = paired("season_day", f"{pop}_{what}", sub)
                e[f"{pop}_{what}_rho"] = spearman(x, y)
            for what in ("share_all", "share_interior"):
                ve = col(f"{pop}_{what}", early)
                vl = col(f"{pop}_{what}", late)
                e[f"{pop}_{what}_early"] = (round(float(np.median(ve)), SHARE_DP)
                                            if ve else None)
                e[f"{pop}_{what}_late"] = (round(float(np.median(vl)), SHARE_DP)
                                           if vl else None)
        strata[name] = e

    # The page says the share "holds above X through December and falls away
    # after"; X is measured here rather than written into the sentence. The
    # split is the calendar, not a quantile, so it cannot be tuned: dates whose
    # month is October, November or December against the rest.
    halves = {}
    for name, months_ in (("through_december", (10, 11, 12)),
                          ("january_onward", (1, 2, 3))):
        sub = [x for x in per if x["month"] in months_]
        h = {"n": len(sub), "months": list(months_)}
        for pop in ("D", "B"):
            for what in ("share_all", "share_interior"):
                v = col(f"{pop}_{what}", sub)
                h[f"{pop}_{what}_min"] = (round(float(min(v)), SHARE_DP)
                                          if v else None)
                h[f"{pop}_{what}_median"] = (round(float(np.median(v)),
                                                   SHARE_DP) if v else None)
        halves[name] = h

    out = {
        "treatment": treatment,
        "n_pairs": len(ok),
        "n_pairs_attempted": len(recs),
        "failed": [{"optical_id": r["optical_id"],
                    "optical_date": r["optical_date"],
                    "error": r.get("error", "")[:200]}
                   for r in recs if not r.get("ok")],
        "primary": {"key": PRIMARY_KEY, "mndwi": PRIMARY_MNDWI,
                    "nir_ceiling": PRIMARY_NIR},
        "depths": list(DEPTHS), "interior_from": INTERIOR_FROM,
        "per_pair": per, "correlations": corr, "thirds": thirds,
        "decomposition": decomp, "strata": strata, "halves": halves,
        "two_platform_dates": twoplat,
    }
    return out


def verify_from_pairs():
    recs, ok = load()
    bad = []
    for treatment in ("depth", "depth_land"):
        fresh = summarise(recs, ok, treatment)
        name = ("mixing.json" if treatment == "depth"
                else "mixing_land.json")
        have = json.loads((CACHE / name).read_text())

        def walk(a, b, path=""):
            if isinstance(a, dict):
                if set(a) != set(b):
                    bad.append(f"{name}{path}: key set differs")
                    return
                for k in a:
                    walk(a[k], b[k], f"{path}/{k}")
            elif isinstance(a, list):
                if len(a) != len(b):
                    bad.append(f"{name}{path}: length {len(a)} != {len(b)}")
                    return
                for i, (x, y) in enumerate(zip(a, b)):
                    walk(x, y, f"{path}[{i}]")
            elif isinstance(a, float) or isinstance(b, float):
                if a is None or b is None:
                    if a is not b:
                        bad.append(f"{name}{path}: {a} != {b}")
                elif abs(float(a) - float(b)) > 1e-6:
                    bad.append(f"{name}{path}: {a} != {b}")
            elif a != b:
                bad.append(f"{name}{path}: {a!r} != {b!r}")
        walk(fresh, have)
    if bad:
        for b in bad[:20]:
            print("  DIFF", b)
        raise SystemExit(f"{len(bad)} differences between the committed "
                         f"summaries and a recompute from mixing_pairs.json")
    print(f"mixing.json and mixing_land.json recompute from mixing_pairs.json: "
          f"{len(ok)} pairs, no differences")


# ---------------------------------------------------------------------------
# The cohort test: the same pixels, twice in one season.
# ---------------------------------------------------------------------------
#
# The depth decomposition above kills the mixing explanation but leaves the
# sample itself as a candidate: the agreed-water population is not the same
# ground in March as in October -- 20 km2 of residual beels and river against
# 240 km2 of flooded basin -- so a fall in its corroborated share could be a
# change of WHICH water is being looked at rather than a change in the water.
#
# A fixed cohort removes that. Within one water year, take the earliest and
# latest pair, and keep only pixels that are agreed water AND deep interior on
# BOTH dates. Those pixels are water at both looks, cannot be edge-mixed at
# either, and are the same ground by construction. If their near-infrared rises
# between the two looks, no sampling or geometry argument is available.
#
# The control is the same construction on ground both instruments call dry at
# both looks: it measures whatever the scene as a whole is doing, on pixels that
# certainly did not change state. If the dry cohort moves as much as the water
# cohort, the effect is the scene; if it does not, it is the water.

COHORT_MIN_PAIRS = 2


def water_year(date):
    d = dt.date.fromisoformat(date)
    return d.year if d.month >= 6 else d.year - 1


def _read_state(job):
    """(mndwi, nir, green, B, N, dmap) for one pair, on the shared grid."""
    hf = _load_haors_fetch()
    item = _stac_item(hf, job["optical_id"])
    mndwi, _ndvi, nir, green, ovalid, _ok = read_optical(item)
    a, rvalid = read_vv(job["radar_vv"])
    db = to_db(a, rvalid)
    both = ovalid & rvalid
    thr = dict(zip(KEYS, THRESHOLDS_DB))[PRIMARY_KEY]
    cells = confusion(mndwi, db, both, PRIMARY_MNDWI, thr)
    ow = cells["D"] | cells["B"]
    dmap = depth_map(ow, both & ~ow)
    return mndwi, nir, green, cells["B"], cells["N"], dmap


def _cohort(job_a, job_b):
    t0 = time.time()
    try:
        m1, n1, g1, b1, x1, d1 = _read_state(job_a)
        m2, n2, g2, b2, x2, d2 = _read_state(job_b)
    except Exception as exc:                            # noqa: BLE001
        return {"water_year": water_year(job_a["optical_date"]),
                "early": job_a["optical_date"], "late": job_b["optical_date"],
                "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    inter1 = d1 >= INTERIOR_FROM
    inter2 = d2 >= INTERIOR_FROM
    sets = {
        "water_interior": b1 & b2 & inter1 & inter2,
        "water_any": b1 & b2,
        "dry": x1 & x2,
    }
    rec = {"water_year": water_year(job_a["optical_date"]), "ok": True,
           "early": job_a["optical_date"], "late": job_b["optical_date"],
           "early_id": job_a["optical_id"], "late_id": job_b["optical_id"],
           "early_platform": job_a["optical_platform"],
           "late_platform": job_b["optical_platform"],
           "days_apart": (dt.date.fromisoformat(job_b["optical_date"])
                          - dt.date.fromisoformat(job_a["optical_date"])).days,
           "secs": round(time.time() - t0, 1), "cohorts": {}}
    for name, mask in sets.items():
        n = int(mask.sum())
        c = {"n": n, "km2": round(n * PIXEL_KM2, AREA_DP)}
        if n:
            for tag, nir_, grn_, mnd_ in (("early", n1, g1, m1),
                                          ("late", n2, g2, m2)):
                v = nir_[mask]
                c[f"{tag}_nir_p50"] = round(float(np.percentile(v, 50)), 5)
                c[f"{tag}_nir_p90"] = round(float(np.percentile(v, 90)), 5)
                c[f"{tag}_green_p50"] = round(
                    float(np.percentile(grn_[mask], 50)), 5)
                c[f"{tag}_mndwi_p50"] = round(
                    float(np.percentile(mnd_[mask], 50)), 5)
                for cl in NIR_CEILINGS:
                    c[f"{tag}_nir_le_{cl:.2f}"] = round(
                        float((v <= cl).mean()) * 100, SHARE_DP)
        rec["cohorts"][name] = c
    return rec


def _cohort_jobs():
    assert_same_grid()
    pairs = [p for p in build_pairs() if p["gap_days"] <= TIGHT_DAYS]
    scenes = json.loads((DIR / "data" / "scenes.json").read_text())
    bydate = {}
    for s in scenes:
        bydate.setdefault(s["date"], []).append(s)
    ok_ids = {r["optical_id"] for r in load()[1]}
    jobs = []
    for p in pairs:
        g = bydate.get(p["radar_date"], [])
        if len(g) != 1 or p["optical_id"] not in ok_ids:
            continue
        jobs.append({**p, "radar_vv": g[0]["vv"]})
    season = {}
    for j in jobs:
        season.setdefault(water_year(j["optical_date"]), []).append(j)
    out = []
    for yr, js in sorted(season.items()):
        if len(js) < COHORT_MIN_PAIRS:
            continue
        js.sort(key=lambda j: j["optical_date"])
        out.append((js[0], js[-1]))
    return out


def run_cohorts(workers=4):
    jobs = _cohort_jobs()
    print(f"{len(jobs)} seasons with at least {COHORT_MIN_PAIRS} tight pairs",
          flush=True)
    recs = []
    with mp.Pool(workers) as pool:
        for i, rec in enumerate(pool.starmap(_cohort, jobs), 1):
            recs.append(rec)
            print(f"  {i}/{len(jobs)} {rec['water_year']} "
                  f"{rec['early']}..{rec['late']} "
                  f"{'ok ' + str(rec.get('secs')) + 's' if rec.get('ok') else rec.get('error')}",
                  flush=True)
    recs.sort(key=lambda r: r["water_year"])
    (CACHE / "cohort_pairs.json").write_text(json.dumps(recs, indent=1))
    print(f"{sum(1 for r in recs if r.get('ok'))} of {len(recs)} ok",
          flush=True)
    return recs


def summarise_cohorts(recs=None):
    if recs is None:
        recs = json.loads((CACHE / "cohort_pairs.json").read_text())
    ok = [r for r in recs if r.get("ok")]
    if not ok:
        raise ValueError("cohort_pairs.json holds no successful season")
    c = f"{PRIMARY_NIR:.2f}"
    out = {"n_seasons": len(ok), "n_seasons_attempted": len(recs),
           "interior_from": INTERIOR_FROM, "nir_ceiling": PRIMARY_NIR,
           "seasons": [], "summary": {}}
    for r in ok:
        row = {k: r[k] for k in ("water_year", "early", "late", "days_apart",
                                 "early_platform", "late_platform")}
        for name in ("water_interior", "water_any", "dry"):
            co = r["cohorts"][name]
            row[f"{name}_km2"] = co["km2"]
            if co["n"]:
                row[f"{name}_nir_early"] = co["early_nir_p50"]
                row[f"{name}_nir_late"] = co["late_nir_p50"]
                row[f"{name}_dnir"] = round(co["late_nir_p50"]
                                            - co["early_nir_p50"], 5)
                row[f"{name}_share_early"] = co[f"early_nir_le_{c}"]
                row[f"{name}_share_late"] = co[f"late_nir_le_{c}"]
                row[f"{name}_dshare"] = round(co[f"late_nir_le_{c}"]
                                              - co[f"early_nir_le_{c}"], 3)
                row[f"{name}_green_early"] = co["early_green_p50"]
                row[f"{name}_green_late"] = co["late_green_p50"]
                row[f"{name}_dgreen"] = round(co["late_green_p50"]
                                              - co["early_green_p50"], 5)
            else:
                for f in ("nir_early", "nir_late", "dnir", "share_early",
                          "share_late", "dshare", "green_early", "green_late",
                          "dgreen"):
                    row[f"{name}_{f}"] = None
        out["seasons"].append(row)
    # Which seasons rise is not asserted, it is computed and then named: the
    # two that do not are the two whose later look is still in December, which
    # is a clause about where in the drawdown the effect lives and would be a
    # false generalisation if it were written by hand.
    late_after_dec = [s for s in out["seasons"]
                      if int(s["late"][5:7]) in (1, 2, 3)]
    late_in_dec = [s for s in out["seasons"] if int(s["late"][5:7]) == 12]
    out["by_late_month"] = {
        "after_december": {
            "n": len(late_after_dec),
            "n_rising": sum(1 for s in late_after_dec
                            if (s["water_interior_dnir"] or 0) > 0),
            "median_dnir": (round(float(np.median(
                [s["water_interior_dnir"] for s in late_after_dec])), 5)
                if late_after_dec else None)},
        "december": {
            "n": len(late_in_dec),
            "n_rising": sum(1 for s in late_in_dec
                            if (s["water_interior_dnir"] or 0) > 0),
            "dates": [s["late"] for s in late_in_dec],
            "median_dnir": (round(float(np.median(
                [s["water_interior_dnir"] for s in late_in_dec])), 5)
                if late_in_dec else None)},
    }
    for name in ("water_interior", "water_any", "dry"):
        d = [s[f"{name}_dnir"] for s in out["seasons"]
             if s[f"{name}_dnir"] is not None]
        ds = [s[f"{name}_dshare"] for s in out["seasons"]
              if s[f"{name}_dshare"] is not None]
        dg = [s[f"{name}_dgreen"] for s in out["seasons"]
              if s[f"{name}_dgreen"] is not None]
        out["summary"][name] = {
            "n": len(d),
            "median_dnir": round(float(np.median(d)), 5) if d else None,
            "n_rising": sum(1 for x in d if x > 0),
            "median_dshare": round(float(np.median(ds)), 3) if ds else None,
            "n_share_falling": sum(1 for x in ds if x < 0),
            "median_dgreen": round(float(np.median(dg)), 5) if dg else None,
            "median_km2": round(float(np.median(
                [s[f"{name}_km2"] for s in out["seasons"]])), AREA_DP),
        }
    return out


def verify_cohorts():
    fresh = summarise_cohorts()
    have = json.loads((CACHE / "cohorts.json").read_text())
    if json.dumps(fresh, sort_keys=True) != json.dumps(have, sort_keys=True):
        raise SystemExit("cohorts.json differs from a recompute from "
                         "cohort_pairs.json")
    print(f"cohorts.json recomputes from cohort_pairs.json: "
          f"{fresh['n_seasons']} seasons, no differences")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-pairs", type=int, default=None)
    ap.add_argument("--summarise", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--cohorts", action="store_true")
    ap.add_argument("--summarise-cohorts", action="store_true")
    args = ap.parse_args()
    if args.verify:
        verify_from_pairs()
        verify_cohorts()
    elif args.cohorts:
        t0 = time.time()
        run_cohorts(args.workers)
        print(f"{(time.time() - t0) / 60:.1f} min", flush=True)
    elif args.summarise_cohorts:
        out = summarise_cohorts()
        (CACHE / "cohorts.json").write_text(json.dumps(out, indent=1))
        print(f"{out['n_seasons']} seasons")
        for s_ in out["seasons"]:
            print(f"  {s_['water_year']} {s_['early']}..{s_['late']} "
                  f"({s_['days_apart']}d)  interior {s_['water_interior_km2']} km2  "
                  f"NIR {s_['water_interior_nir_early']} -> "
                  f"{s_['water_interior_nir_late']}  "
                  f"share {s_['water_interior_share_early']} -> "
                  f"{s_['water_interior_share_late']}  "
                  f"| dry {s_['dry_km2']} km2 NIR {s_['dry_nir_early']} -> "
                  f"{s_['dry_nir_late']} green {s_['dry_green_early']} -> "
                  f"{s_['dry_green_late']}")
        for k, v in out["summary"].items():
            print(f"  {k}: n={v['n']} median dNIR {v['median_dnir']} "
                  f"({v['n_rising']} rising)  median dshare {v['median_dshare']} "
                  f"({v['n_share_falling']} falling)  "
                  f"median dgreen {v['median_dgreen']}  "
                  f"median {v['median_km2']} km2")
    elif args.summarise:
        for treatment, name in (("depth", "mixing.json"),
                                ("depth_land", "mixing_land.json")):
            out = summarise(treatment=treatment)
            (CACHE / name).write_text(json.dumps(out, indent=1))
            print(f"=== {name} ({out['n_pairs']} pairs) ===")
            for t in out["thirds"]:
                print(f"  third {t['index']} ({t['date_from']}..{t['date_to']}, "
                      f"n={t['n_pairs']}): "
                      f"B all {t['B_share_all']}%  edge {t['B_share_edge']}%  "
                      f"interior {t['B_share_interior']}%  "
                      f"interior frac {t['B_interior_frac']}%  "
                      f"B {t['B_km2']} km2")
            c = out["correlations"]
            for k in ("B_share_all_vs_season_day",
                      "B_share_interior_vs_season_day",
                      "B_interior_frac_vs_season_day",
                      "B_share_all_vs_sun_elevation",
                      "sun_elevation_vs_season_day"):
                print(f"  rho {k} = {c[k]['spearman']} (n={c[k]['n']})")
    else:
        t0 = time.time()
        run(args.workers, args.max_pairs)
        print(f"{(time.time() - t0) / 60:.1f} min", flush=True)

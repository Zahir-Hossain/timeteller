"""Measure every cached epoch and write the chapter's data.

Everything the chapter states as a number is computed here, at the sensor's own
30 m pixel, for every setting the page offers. The page's render grid is coarser
-- 240 m, so that a browser can draw it -- and the page says so, because a
statistic measured on an aggregated grid is a different statistic.

The reader is given two of the three choices that decide the answer:

* **the MNDWI cut-off** -- what counts as water in a single image
* **tau** -- the share of an epoch's dry-season observations in which a cell
  must be dry to count as land

The third, which is not a knob, is the epoch itself: a five-year window of
dry-season scenes rather than one morning. That is the choice that makes the
other two meaningful, because on a tidal coast a single image answers a
question about a tide.

    python3 tools/sundarbans/analyse.py
"""
import glob
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
DATA = os.path.join(HERE, "data")

RES_M = 30.0
PIXEL_KM2 = (RES_M * RES_M) / 1e6
AGG = 8                       # render-grid aggregation: 8 px = 240 m
# Fewest valid observations a cell may be judged on. Five, not three, because
# the tau ladder below has to mean the same thing at every observation count.
OBS_FLOOR = 5

# The tau ladder. Two things decide it, and both are about the fact that an
# occurrence computed from n observations can only take n+1 values:
#
# * **No tau may collapse to unanimity.** With seven looks, tau = 0.9 means
#   "water in no observation at all", and unanimity is easier to reach with
#   five looks than with seven -- so a cell in a Landsat 7 gap would gain land
#   purely by having been seen less often. In the first pass of this pipeline
#   that artefact put +1,102 km2 of land gain on a coast that is losing land.
# * **No tau may land exactly on an achievable occurrence.** 1/5 = 0.200 sits
#   exactly on the cut for tau = 0.8, where a floating-point comparison decides
#   the answer. Every cut below is strictly between two achievable values for
#   every n from 5 to 7.
TAUS = [0.25, 0.35, 0.45, 0.55, 0.65, 0.75]
BAND_KM = 10.0                # width of the distance-from-the-south-edge bands
UNCERTAIN = (0.10, 0.90)      # occurrence bounds of the band that is neither


def load_epochs():
    out = []
    for f in sorted(glob.glob(os.path.join(CACHE, "occ_*.npz"))):
        z = np.load(f)
        meta = json.loads(str(z["meta"]))
        out.append({"a": meta["epoch"][0], "b": meta["epoch"][1], "meta": meta,
                    "obs": z["obs"].astype(np.int32),
                    "wet": [z["wet0"].astype(np.int32),
                            z["wet1"].astype(np.int32),
                            z["wet2"].astype(np.int32)]})
    return out


def aggregate(wet, obs, agg=None, floor=None):
    """One block of the render grid: summed water over summed looks.

    Summing numerator and denominator over the block is exact. A mean of the
    block's per-pixel occurrences is not the same number -- it weights a pixel
    seen once as heavily as a pixel seen seven times -- so this is written as
    its own function and tested against that mistake rather than inlined.
    A block with too few looks in total is written as 255: unmeasured.
    """
    agg = AGG if agg is None else agg
    floor = OBS_FLOOR if floor is None else floor
    h, w = obs.shape
    rh, rw = h // agg, w // agg
    o = obs[:rh * agg, :rw * agg].reshape(rh, agg, rw, agg).sum((1, 3))
    t = wet[:rh * agg, :rw * agg].reshape(rh, agg, rw, agg).sum((1, 3))
    out = np.where(o >= floor * agg * agg // 4,
                   np.round(254.0 * t / np.maximum(o, 1)), 255)
    return out.astype(np.uint8)


def occurrence(ep, k):
    """Water occurrence and the measured mask for one epoch and cut-off."""
    obs = ep["obs"]
    ok = obs >= OBS_FLOOR
    occ = np.full(obs.shape, np.nan, np.float32)
    np.divide(ep["wet"][k], np.maximum(obs, 1), out=occ, where=ok)
    return occ, ok


def main():
    os.makedirs(DATA, exist_ok=True)
    eps = load_epochs()
    if len(eps) != 8:
        raise RuntimeError(f"expected eight epochs, found {len(eps)}")
    h, w = eps[0]["obs"].shape
    thresholds = eps[0]["meta"]["mndwi_thresholds"]

    # distance north of the window's southern edge, per pixel row
    row_km = ((h - 1 - np.arange(h)) * RES_M) / 1000.0
    band_of_row = np.floor(row_km / BAND_KM).astype(np.int32)
    n_bands = int(band_of_row.max()) + 1

    stats = {"epochs": [], "settings": [], "bands": [], "grid": {
        "width": w, "height": h, "res_m": RES_M, "epsg": 32646,
        "obs_floor": OBS_FLOOR, "agg": AGG,
        "render_width": w // AGG, "render_height": h // AGG,
        "render_res_m": RES_M * AGG}}

    for ep in eps:
        occ, ok = occurrence(ep, 1)
        unc = ok & (occ > UNCERTAIN[0]) & (occ < UNCERTAIN[1])
        stats["epochs"].append({
            "a": ep["a"], "b": ep["b"],
            "label": f"{ep['a']}–{ep['b']}",
            "scenes": ep["meta"]["scenes"],
            "n_scenes": len(ep["meta"]["scenes"]),
            "n_usable_candidates": ep["meta"]["n_usable_candidates"],
            "n_slc_off": sum(1 for s in ep["meta"]["scenes"] if s["slc_off"]),
            "platforms": sorted({s["platform"] for s in ep["meta"]["scenes"]}),
            "obs_median": int(np.median(ep["obs"])),
            "obs_min": int(ep["obs"].min()),
            "unmeasured_km2": round(float((~ok).sum()) * PIXEL_KM2, 2),
            "uncertain_km2": round(float(unc.sum()) * PIXEL_KM2, 2)})

    # the full statistics table: every cut-off x every tau
    for k, thr in enumerate(thresholds):
        occs = [occurrence(ep, k) for ep in eps]
        for tau in TAUS:
            cut = 1.0 - tau
            lands, measured = [], []
            for occ, ok in occs:
                lands.append(ok & (occ <= cut))
                measured.append(ok)
            both = measured[0] & measured[-1]
            first, last = lands[0] & both, lands[-1] & both
            lost = first & ~last
            gained = ~first & last
            stable = first & last
            net = (last.sum() - first.sum()) * PIXEL_KM2
            row = {"mndwi": thr, "tau": tau,
                   "land_km2": [round(float(l.sum()) * PIXEL_KM2, 2) for l in lands],
                   "comparable_km2": round(float(both.sum()) * PIXEL_KM2, 2),
                   "net_km2": round(float(net), 2),
                   "lost_km2": round(float(lost.sum()) * PIXEL_KM2, 2),
                   "gained_km2": round(float(gained.sum()) * PIXEL_KM2, 2),
                   "stable_land_km2": round(float(stable.sum()) * PIXEL_KM2, 2)}
            # the same ledger against every epoch, not only the last, so the
            # page's readout can follow the scrubber from the measured grid
            # rather than from the coarse grid it draws
            row["lost_by_epoch_km2"] = [round(float((first & ~(l & both)).sum())
                                              * PIXEL_KM2, 2) for l in lands]
            row["gained_by_epoch_km2"] = [round(float((~first & (l & both)).sum())
                                                * PIXEL_KM2, 2) for l in lands]
            row["gross_km2"] = round(row["lost_km2"] + row["gained_km2"], 2)
            row["gross_over_net"] = (round(row["gross_km2"] / abs(row["net_km2"]), 1)
                                     if abs(row["net_km2"]) > 1e-9 else None)
            stats["settings"].append(row)
            if k == 1 and abs(tau - 0.45) < 1e-9:
                for bi in range(n_bands):
                    m = band_of_row == bi
                    stats["bands"].append({
                        "band": bi,
                        "from_km": round(bi * BAND_KM, 1),
                        "to_km": round(min((bi + 1) * BAND_KM, row_km.max()), 1),
                        "area_km2": round(float(m.sum() * w) * PIXEL_KM2, 2),
                        "land_first_km2": round(float(first[m].sum()) * PIXEL_KM2, 2),
                        "land_last_km2": round(float(last[m].sum()) * PIXEL_KM2, 2),
                        "lost_km2": round(float(lost[m].sum()) * PIXEL_KM2, 2),
                        "gained_km2": round(float(gained[m].sum()) * PIXEL_KM2, 2)})
                for b in stats["bands"]:
                    b["net_km2"] = round(b["land_last_km2"] - b["land_first_km2"], 2)

    # Comparability of the number of looks. The tau ladder is a proportion, so
    # it only means the same thing in two epochs if the two epochs looked a
    # similar number of times at the same ground. This reports, not assumes it:
    # the land area at the middle setting recomputed on the pixels where every
    # epoch has the FULL complement of observations, beside the figure on every
    # pixel that clears the floor.
    full = None
    for ep in eps:
        f = ep["obs"] >= ep["meta"]["scenes_per_epoch_cap"]
        full = f if full is None else (full & f)
    mid = [r for r in stats["settings"]
           if r["mndwi"] == 0.0 and abs(r["tau"] - 0.45) < 1e-9][0]
    occs_mid = [occurrence(ep, 1) for ep in eps]
    full_land = []
    for occ, ok in occs_mid:
        full_land.append(round(float(((occ <= 0.55) & ok & full).sum()) * PIXEL_KM2, 2))
    stats["looks"] = {
        "full_complement_km2": round(float(full.sum()) * PIXEL_KM2, 2),
        "full_complement_share": round(float(full.mean()), 4),
        "land_km2_all_pixels": mid["land_km2"],
        "land_km2_full_complement": full_land,
        "net_km2_all_pixels": mid["net_km2"],
        "net_km2_full_complement": round(full_land[-1] - full_land[0], 2),
        # An absolute area cannot be compared between a subset and the whole,
        # because the subset holds less land to begin with. The rate can.
        "net_pct_all_pixels": round(100.0 * mid["net_km2"] / mid["land_km2"][0], 3),
        "net_pct_full_complement": (round(100.0 * (full_land[-1] - full_land[0])
                                          / full_land[0], 3) if full_land[0] else None),
        "obs_cap": [ep["meta"]["scenes_per_epoch_cap"] for ep in eps]}

    # Observations per band, so that a band cannot be found to change more than
    # its neighbours simply because it was looked at less often.
    for b in stats["bands"]:
        m = band_of_row == b["band"]
        o = [float(ep["obs"][m].mean()) for ep in eps]
        b["obs_mean_min"] = round(min(o), 2)
        b["obs_mean_max"] = round(max(o), 2)

    # What was lost, and how close it was to water to begin with.
    #
    # Two very different things turn ground into standing water here, and the
    # chapter must not guess between them. Erosion happens at a margin: the
    # channel widens into the ground already beside it. Excavation -- a pond,
    # an embanked enclosure -- does not need a margin. So the distance from
    # lost ground to the water of the FIRST epoch is a well-posed question
    # that distinguishes them, where the shape of a parcel turned out not to:
    # see ``fill`` below, which is reported because it was measured and not
    # because it settled anything.
    #
    # ``fill`` is a parcel's area over its bounding box. It separates a
    # rectangle from a sliver, which is what it was added for, and the
    # synthetic control in ``test_sundarbans.py`` shows it does. On this data
    # it does not separate the bands, because 8-connected components run for
    # kilometres along a channel and a bounding box around a long thread is
    # mostly empty whatever the thread's shape. It is left in, with its result,
    # rather than quietly dropped.
    from scipy import ndimage
    lost_mid = (lands_mid_first := None)
    occ0, ok0 = occs_mid[0]
    occL, okL = occs_mid[-1]
    bothm = ok0 & okL
    lf = (occ0 <= 0.55) & bothm
    ll = (occL <= 0.55) & bothm
    lost_mid = lf & ~ll
    lab, n = ndimage.label(lost_mid, structure=np.ones((3, 3), int))
    objs = ndimage.find_objects(lab)
    sizes = ndimage.sum(lost_mid, lab, range(1, n + 1))
    shapes = []
    MIN_PARCEL_PX = 56          # 5.04 ha: below this a bounding box is noise
    for i, sl in enumerate(objs):
        a = sizes[i]
        if a < MIN_PARCEL_PX:
            continue
        bb = (sl[0].stop - sl[0].start) * (sl[1].stop - sl[1].start)
        rows = np.arange(sl[0].start, sl[0].stop)
        shapes.append({"band": int(np.floor(((h - 1 - rows.mean()) * RES_M / 1000)
                                            / BAND_KM)),
                       "area_km2": float(a) * PIXEL_KM2,
                       "fill": float(a) / float(bb)})
    stats["lost_parcels"] = {
        "n_total": int(n), "n_measured": len(shapes),
        "min_parcel_px": MIN_PARCEL_PX,
        "min_parcel_ha": round(MIN_PARCEL_PX * RES_M * RES_M / 1e4, 2)}
    for b in stats["bands"]:
        f = [s["fill"] for s in shapes if s["band"] == b["band"]]
        b["lost_parcels"] = len(f)
        b["lost_fill_median"] = round(float(np.median(f)), 3) if f else None
    # distance from lost ground to the first epoch's water, in pixels
    water_first = bothm & (occ0 > 0.55)
    dist_px = ndimage.distance_transform_edt(~water_first)
    for b in stats["bands"]:
        m = (band_of_row == b["band"])[:, None] & np.ones((1, w), bool)
        lb = lost_mid & m
        tot = int(lb.sum())
        b["lost_px"] = tot
        for r in (1, 3, 10):
            key = f"lost_within_{int(r*RES_M)}m_pct"
            b[key] = (round(100.0 * float((dist_px[lb] <= r).sum()) / tot, 1)
                      if tot else None)
        b["lost_dist_median_m"] = (round(float(np.median(dist_px[lb])) * RES_M, 1)
                                   if tot else None)

    far = [s["fill"] for s in shapes if s["band"] >= 7]      # 70 km and beyond
    near = [s["fill"] for s in shapes if s["band"] <= 4]     # up to 50 km
    stats["lost_parcels"]["fill_median_landward_70km_plus"] = (
        round(float(np.median(far)), 3) if far else None)
    stats["lost_parcels"]["fill_median_seaward_under_50km"] = (
        round(float(np.median(near)), 3) if near else None)
    stats["lost_parcels"]["n_landward"] = len(far)
    stats["lost_parcels"]["n_seaward"] = len(near)

    # monotonicity: raising tau makes land stricter, so land area must not grow
    viol = []
    for k, thr in enumerate(thresholds):
        rows = [r for r in stats["settings"] if r["mndwi"] == thr]
        rows.sort(key=lambda r: r["tau"])
        for i in range(1, len(rows)):
            for e in range(len(eps)):
                if rows[i]["land_km2"][e] > rows[i - 1]["land_km2"][e] + 1e-6:
                    viol.append({"mndwi": thr, "tau": rows[i]["tau"], "epoch": e,
                                 "prev": rows[i - 1]["land_km2"][e],
                                 "this": rows[i]["land_km2"][e]})
    stats["monotonic_in_tau"] = not viol
    stats["monotonicity_violations"] = viol[:20]

    # a cut-off that calls more water must not call more land either
    viol2 = []
    for tau in TAUS:
        rows = [r for r in stats["settings"] if abs(r["tau"] - tau) < 1e-9]
        rows.sort(key=lambda r: r["mndwi"])
        for i in range(1, len(rows)):
            for e in range(len(eps)):
                if rows[i]["land_km2"][e] < rows[i - 1]["land_km2"][e] - 1e-6:
                    viol2.append({"tau": tau, "mndwi": rows[i]["mndwi"], "epoch": e})
    stats["monotonic_in_mndwi"] = not viol2
    stats["mndwi_monotonicity_violations"] = viol2[:20]

    # How far apart two images of the same coast can be. Every scene's
    # window-wide water share is recorded by ``run.py``; the spread between two
    # scenes of one epoch is a lower bound on what a single-image shoreline is
    # subject to, because within an epoch the ground has had five years at most
    # to change while the tide has had a fortnight to go round.
    window_km2 = float(w * h) * PIXEL_KM2
    pairs = []
    for ep in eps:
        ws = [(s["wet_pct_at_0"], s["date"], s["platform"], s["id"])
              for s in ep["meta"]["scenes"]]
        lo, hi = min(ws), max(ws)
        pairs.append({"epoch": f"{ep['a']}\u2013{ep['b']}",
                      "spread_pct": round(hi[0] - lo[0], 2),
                      "spread_km2": round((hi[0] - lo[0]) / 100.0 * window_km2, 1),
                      "low": {"pct": lo[0], "date": lo[1], "platform": lo[2], "id": lo[3]},
                      "high": {"pct": hi[0], "date": hi[1], "platform": hi[2], "id": hi[3]}})
    widest = max(pairs, key=lambda p: p["spread_pct"])
    stats["window_km2"] = round(window_km2, 1)
    stats["scene_spread"] = {"per_epoch": pairs, "widest": widest,
                             "widest_over_net": (round(widest["spread_km2"]
                                                       / abs(mid["net_km2"]), 1)
                                                 if abs(mid["net_km2"]) > 1e-9 else None)}

    qpath = os.path.join(CACHE, "quality.json")
    if os.path.exists(qpath):
        reg = json.load(open(qpath))
        vals = sorted(r["land_wet_pct"] for r in reg.values())
        stats["quality"] = {
            "n_scenes_measured": len(reg),
            "p50": round(float(np.percentile(vals, 50)), 2),
            "p90": round(float(np.percentile(vals, 90)), 2),
            "max": round(float(max(vals)), 2),
            "refused": sorted(k for k, r in reg.items() if r["land_wet_pct"] > 5.0),
            "refused_detail": [{"id": k, "land_wet_pct": r["land_wet_pct"],
                                "wet_pct": r["wet_pct"], "cloud": r["cloud"],
                                "date": r["date"], "platform": r["platform"]}
                               for k, r in sorted(reg.items())
                               if r["land_wet_pct"] > 5.0]}

    with open(os.path.join(DATA, "sundarbans.json"), "w") as f:
        json.dump(stats, f, indent=1)

    # the render grid: occurrence aggregated as sum(wet)/sum(obs) over each
    # 8x8 block, which is exact, and 255 for a block with too few observations.
    rh, rw = h // AGG, w // AGG
    cells = np.zeros((3, len(eps), rh, rw), np.uint8)
    for k in range(3):
        for i, ep in enumerate(eps):
            cells[k, i] = aggregate(ep["wet"][k], ep["obs"])
    cells.tofile(os.path.join(DATA, "cells.u8"))
    print(f"grid {w} x {h} px   render {rw} x {rh} = {rw*rh:,} cells")
    print(f"cells.u8 {os.path.getsize(os.path.join(DATA,'cells.u8')):,} bytes")
    print(f"monotonic in tau: {stats['monotonic_in_tau']}   "
          f"in mndwi: {stats['monotonic_in_mndwi']}")
    base = mid
    print("\nat MNDWI 0.00, tau 0.45:")
    for e, s in zip(stats["epochs"], base["land_km2"]):
        print(f"  {s:8.1f} km2 land   {e['label']}  "
              f"{e['n_scenes']} scenes  uncertain {e['uncertain_km2']:7.1f} km2")
    print(f"  net {base['net_km2']:+.1f}   lost {base['lost_km2']:.1f}   "
          f"gained {base['gained_km2']:.1f}   gross/net {base['gross_over_net']}")
    L = stats["looks"]
    print(f"\nfull complement of looks on {L['full_complement_share']*100:.1f}% of the window:")
    print(f"  every measured pixel:   land {L['land_km2_all_pixels'][0]:7.1f} -> "
          f"{L['land_km2_all_pixels'][-1]:7.1f} km2  net {L['net_pct_all_pixels']:+.2f}%")
    print(f"  full complement only:   land {L['land_km2_full_complement'][0]:7.1f} -> "
          f"{L['land_km2_full_complement'][-1]:7.1f} km2  net {L['net_pct_full_complement']:+.2f}%")
    W = stats["scene_spread"]["widest"]
    print(f"\nwidest spread within one epoch: {W['epoch']}  "
          f"{W['low']['pct']:.2f}% -> {W['high']['pct']:.2f}% of the window water")
    print(f"  {W['low']['date']} vs {W['high']['date']}  "
          f"= {W['spread_km2']:.0f} km2, {stats['scene_spread']['widest_over_net']}x "
          f"the 38-year net change of {abs(mid['net_km2']):.1f} km2")
    P = stats["lost_parcels"]
    print(f"\nlost parcels over {P['min_parcel_ha']} ha: {P['n_measured']} of {P['n_total']}")
    print(f"  bounding-box fill, median:  seaward (<50 km) {P['fill_median_seaward_under_50km']} "
          f"(n={P['n_seaward']})   landward (>=70 km) {P['fill_median_landward_70km_plus']} "
          f"(n={P['n_landward']})")
    print("\nband   obs mean      lost km2  within 30m  90m  300m  median dist")
    for b in stats["bands"]:
        print(f"  {b['from_km']:3.0f}-{b['to_km']:3.0f}  {b['obs_mean_min']:.2f}..{b['obs_mean_max']:.2f}"
              f"  {b['lost_km2']:7.1f}  {str(b['lost_within_30m_pct']):>6}"
              f" {str(b['lost_within_90m_pct']):>6} {str(b['lost_within_300m_pct']):>6}"
              f"   {b['lost_dist_median_m']} m")


if __name__ == "__main__":
    main()

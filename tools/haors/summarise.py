"""Turn the cached pass into the page's data: ``data/haors.json`` + ``cells.u8``.

Nothing here reads imagery. Everything is derived from ``cache/series.json``
(one row per accepted scene) and ``cache/pooled.npz`` (per-pixel observation and
water counts for each of the six stages of the drawdown), so the whole set of
figures can be recomputed from the committed cache and diffed.

Two quantities carry the picture, and the page states both:

* **Height** is the cell's *water occurrence at the stage being shown* -- the
  share of that cell's pixel-observations, in that month of the season, that
  were water. It is not a depth. Nobody measured a depth.
* **Colour** is the *swing*: the cell's occurrence in November minus its
  occurrence in March. Near zero means the cell answers the same way all season,
  whether that is always dry or always wet; large means the water goes away.

Permanent water and permanent land both have a swing near zero and are therefore
the same colour. What separates them is **height, across the animation**: ground
that is always wet is tall in every stage, ground that is always dry is flat in
every stage, and the ghost lake is tall in November and flat in March. The time
axis does the work a second colour would have done.

The display grid is coarser than the measurement grid: ``BLOCK`` x ``BLOCK``
pixels of 30 m become one cell of 240 m. A cell's value is the share of the
*block's* pixel-observations that were water, which is a weighted mean of the
pixels' occurrences and not a resampled image. A cell whose block has fewer than
``MIN_CELL_OBS`` pixel-observations in a stage is written as 255 and drawn in its
own colour, and the page never interpolates across it.
"""
import json
import os
import sys

import numpy as np

import fetch
from grid import PIXEL_KM2, RES, WINDOW_WGS84, grid

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
DATA = os.path.join(HERE, "data")

BLOCK = 8                      # 8 x 30 m = 240 m display cells
MIN_CELL_OBS = 8               # pixel-observations a cell needs in a stage
UNMEASURED = 255
SCALE = 250                    # occurrence 0..1 maps to byte 0..250

STAGE_NAMES = [n for n, _ in fetch.STAGES]


def _blocks(a):
    """Sum a 2-D array over BLOCK x BLOCK blocks, dropping any ragged edge."""
    h, w = a.shape
    bh, bw = h // BLOCK, w // BLOCK
    return (a[:bh * BLOCK, :bw * BLOCK].astype(np.int64)
            .reshape(bh, BLOCK, bw, BLOCK).sum(axis=(1, 3)))


def cells(pooled, threshold):
    """(bytes, rows, cols) -- occurrence per display cell for every stage."""
    out, rows, cols = [], None, None
    for name in STAGE_NAMES:
        obs = _blocks(pooled[f"{name}_obs"])
        wet = _blocks(pooled[f"{name}_wet{threshold:+.2f}"])
        rows, cols = obs.shape
        occ = np.where(obs >= MIN_CELL_OBS,
                       np.rint(np.clip(wet / np.maximum(obs, 1), 0, 1) * SCALE),
                       UNMEASURED).astype(np.uint8)
        out.append(occ)
    return np.stack(out), rows, cols


def stage_areas(pooled, threshold):
    """Water area per stage, at the 30 m measurement grid, with its observed area."""
    out = {}
    for name in STAGE_NAMES:
        obs = pooled[f"{name}_obs"].astype(np.int64)
        wet = pooled[f"{name}_wet{threshold:+.2f}"].astype(np.int64)
        seen = obs > 0
        # Expected water area: each pixel contributes its own occurrence, so a
        # pixel observed three times and wet twice contributes two thirds of a
        # pixel. A pixel never observed in this stage contributes nothing and is
        # reported separately as unobserved, never as land.
        occ = np.zeros(obs.shape, np.float64)
        np.divide(wet, obs, out=occ, where=seen)
        out[name] = {
            "water_km2": round(float(occ.sum()) * PIXEL_KM2, 1),
            "observed_km2": round(float(seen.sum()) * PIXEL_KM2, 1),
            "unobserved_km2": round(float((~seen).sum()) * PIXEL_KM2, 1),
            "mean_obs": round(float(obs[seen].mean()), 2) if seen.any() else 0.0,
        }
    return out


def gross_swing(pooled, threshold):
    """How much water goes away, and how much arrives, between the two stages.

    The headline swing is a NET: November's water area minus March's. That hides
    the gross, exactly as it did on the Sundarbans coast. These two figures are
    threshold-free -- each cell contributes the size of its own move and nothing
    is classified -- so they can be read beside the net without a boundary to
    argue about.

    A cell unobserved in either stage contributes to neither and is reported
    separately, because an unobserved cell is not a cell that did not move.
    """
    out = {}
    fo = pooled[f"{fetch.FULL_STAGE}_obs"].astype(np.int64)
    eo = pooled[f"{fetch.EMPTY_STAGE}_obs"].astype(np.int64)
    fw = pooled[f"{fetch.FULL_STAGE}_wet{threshold:+.2f}"].astype(np.int64)
    ew = pooled[f"{fetch.EMPTY_STAGE}_wet{threshold:+.2f}"].astype(np.int64)
    both = (fo > 0) & (eo > 0)
    f_occ = np.zeros(fo.shape, np.float64)
    e_occ = np.zeros(eo.shape, np.float64)
    np.divide(fw, fo, out=f_occ, where=fo > 0)
    np.divide(ew, eo, out=e_occ, where=eo > 0)
    d = np.where(both, f_occ - e_occ, 0.0)
    out["dries_km2"] = round(float(np.clip(d, 0, None).sum()) * PIXEL_KM2, 1)
    out["wets_km2"] = round(float(np.clip(-d, 0, None).sum()) * PIXEL_KM2, 1)
    out["net_km2"] = round(out["dries_km2"] - out["wets_km2"], 1)
    out["unpaired_km2"] = round(float((~both).sum()) * PIXEL_KM2, 1)
    out["gross_over_net"] = round(
        (out["dries_km2"] + out["wets_km2"]) / max(abs(out["net_km2"]), 1e-9), 2)
    return out


def curve(series, threshold):
    """Every accepted scene as a point on the drawdown curve."""
    key = f"water_pct@{threshold:+.2f}"
    return [{"date": r["date"], "season": r["season"], "doy": r["doy"],
             "platform": r["platform"], "slc_off": r["slc_off"],
             "water_pct": r[key], "water_km2": r[f"water_km2@{threshold:+.2f}"],
             "valid_pct": r["valid_pct"]}
            for r in sorted(series, key=lambda r: r["doy"])]


def epoch_medians(series, threshold):
    """Median water percentage per stage per five-year epoch, for the trend.

    Medians rather than means, and per stage rather than per season, because the
    number of scenes a stage gets varies and a single hazy-but-accepted scene
    should not move an epoch. A cell with fewer than ``MIN_EPOCH_SCENES`` scenes
    is reported as null rather than as a number.
    """
    key = f"water_pct@{threshold:+.2f}"
    out = []
    for a, b in fetch.EPOCHS:
        row = {"from": a, "to": b, "stages": {}}
        for name, (lo, hi) in fetch.STAGES:
            vals = [r[key] for r in series
                    if a <= r["season"] <= b and lo <= r["doy"] <= hi]
            row["stages"][name] = {
                "n": len(vals),
                "median_pct": round(float(np.median(vals)), 2)
                if len(vals) >= MIN_EPOCH_SCENES else None}
        out.append(row)
    return out


MIN_EPOCH_SCENES = 3


def same_season_pairs(series, threshold):
    """The widest November-to-March fall measured inside one season."""
    key = f"water_km2@{threshold:+.2f}"
    best = None
    by_season = {}
    for r in series:
        by_season.setdefault(r["season"], []).append(r)
    for s, rows in by_season.items():
        nov = [r for r in rows if fetch.in_window(r["doy"], fetch.FULL)]
        mar = [r for r in rows if fetch.in_window(r["doy"], fetch.EMPTY)]
        if not nov or not mar:
            continue
        hi = max(nov, key=lambda r: r[key])
        lo = min(mar, key=lambda r: r[key])
        drop = hi[key] - lo[key]
        if best is None or drop > best["drop_km2"]:
            best = {"season": s, "drop_km2": round(drop, 1),
                    "high": {"date": hi["date"], "km2": hi[key],
                             "platform": hi["platform"], "doy": hi["doy"]},
                    "low": {"date": lo["date"], "km2": lo[key],
                            "platform": lo["platform"], "doy": lo["doy"]},
                    "days": int((np.datetime64(lo["date"])
                                 - np.datetime64(hi["date"])).astype(int))}
    return best


def within_window_spread(series, threshold, window):
    """The widest disagreement between two scenes in the SAME season and stage.

    This is the haor analogue of the Sundarbans tide problem: inside one month of
    one season the basin is still draining, so two scenes a fortnight apart are
    not two looks at the same state. The spread is reported rather than averaged
    away.
    """
    key = f"water_km2@{threshold:+.2f}"
    best = None
    by = {}
    for r in series:
        if fetch.in_window(r["doy"], window):
            by.setdefault(r["season"], []).append(r)
    for s, rows in by.items():
        if len(rows) < 2:
            continue
        hi, lo = max(rows, key=lambda r: r[key]), min(rows, key=lambda r: r[key])
        gap = hi[key] - lo[key]
        if best is None or gap > best["spread_km2"]:
            best = {"season": s, "spread_km2": round(gap, 1),
                    "high": {"date": hi["date"], "km2": hi[key],
                             "doy": hi["doy"], "platform": hi["platform"]},
                    "low": {"date": lo["date"], "km2": lo[key],
                            "doy": lo["doy"], "platform": lo["platform"]},
                    "days": abs(int((np.datetime64(hi["date"])
                                     - np.datetime64(lo["date"])).astype(int)))}
    return best


def main():
    series = json.load(open(os.path.join(CACHE, "series.json")))
    quality = json.load(open(os.path.join(CACHE, "quality.json")))
    pooled = np.load(os.path.join(CACHE, "pooled.npz"))
    cands = json.load(open(os.path.join(CACHE, "candidates.json")))
    _tr, gw, gh = grid()

    os.makedirs(DATA, exist_ok=True)
    settings, blobs = [], []
    rows = cols = None
    for t in fetch.MNDWI_THRESHOLDS:
        arr, rows, cols = cells(pooled, t)
        blobs.append(arr.tobytes())
        sa = stage_areas(pooled, t)
        settings.append({
            "mndwi": t,
            "stage_areas": sa,
            "gross": gross_swing(pooled, t),
            "swing_km2": round(sa[fetch.FULL_STAGE]["water_km2"]
                               - sa[fetch.EMPTY_STAGE]["water_km2"], 1),
            "swing_ratio": round(sa[fetch.FULL_STAGE]["water_km2"]
                                 / max(sa[fetch.EMPTY_STAGE]["water_km2"], 1e-9), 2),
            "epochs": epoch_medians(series, t),
            "widest_season_fall": same_season_pairs(series, t),
            "widest_november_spread": within_window_spread(series, t, fetch.FULL),
            "curve": curve(series, t),
        })
    open(os.path.join(DATA, "cells.u8"), "wb").write(b"".join(blobs))

    refused = [r for r in quality.values() if r["refused"]]
    lw = sorted(r["land_wet_pct"] for r in quality.values()
                if r["land_wet_pct"] is not None)
    kept = sorted(r["land_wet_pct"] for r in quality.values()
                  if r["land_wet_pct"] is not None and not r["refused"])
    gap = (min(r["land_wet_pct"] for r in refused) - max(kept)) if refused and kept else None

    out = {
        "window": {"wgs84": list(WINDOW_WGS84), "res_m": RES,
                   "px": [int(gw), int(gh)],
                   "area_km2": round(gw * gh * PIXEL_KM2, 0),
                   "path": fetch.WRS_PATH, "row": fetch.WRS_ROW},
        "display": {"block": BLOCK, "cell_m": BLOCK * RES, "rows": int(rows),
                    "cols": int(cols), "cells": int(rows) * int(cols),
                    "min_cell_obs": MIN_CELL_OBS, "scale": SCALE,
                    "unmeasured": UNMEASURED},
        "stages": [{"name": n, "label": fetch.STAGE_LABEL[n],
                    "from_day": a, "to_day": b,
                    "scenes": len([r for r in series if a <= r["doy"] <= b]),
                    "seasons": len({r["season"] for r in series
                                    if a <= r["doy"] <= b})}
                   for n, (a, b) in fetch.STAGES],
        "catalogue": {
            "scenes_in_seasons": len(cands),
            "usable": len([c for c in cands if c["excluded"] is None]),
            "measured": len(quality),
            "accepted": len(series),
            "refused": len(refused),
            "slc_off_accepted": len([r for r in series if r["slc_off"]]),
            "seasons": sorted({r["season"] for r in series}),
            "first": min(r["date"] for r in series),
            "last": max(r["date"] for r in series),
            "max_cloud_pct": fetch.MAX_CLOUD,
            "platforms": sorted({r["platform"] for r in series}),
        },
        "quality": {
            "limit_pct": analyse_limit(),
            "kept_max_pct": max(kept) if kept else None,
            "refused_min_pct": min(r["land_wet_pct"] for r in refused)
            if refused else None,
            "gap_pct": round(gap, 3) if gap is not None else None,
            "p50": round(float(np.percentile(lw, 50)), 3) if lw else None,
            "p90": round(float(np.percentile(lw, 90)), 3) if lw else None,
            "accepted_wet_pct_by_stage": {
                name: (round(float(np.median(
                    [r["wet_pct"] for r in quality.values()
                     if not r["refused"] and lo <= r["doy"] <= hi])), 2)
                    if any(not r["refused"] and lo <= r["doy"] <= hi
                           for r in quality.values()) else None)
                for name, (lo, hi) in fetch.STAGES},
            "refused_in_onset": len([r for r in refused
                                     if r["doy"] <= fetch.ONSET[1]]),
            "refused_scenes": sorted(
                [{"id": r["id"], "date": r["date"], "doy": r["doy"],
                  "cloud": r["cloud"], "land_wet_pct": r["land_wet_pct"],
                  "wet_pct": r["wet_pct"]} for r in refused],
                key=lambda r: -r["land_wet_pct"]),
        },
        "reference": reference_meta(),
        "monsoon": monsoon_census(),
        "settings": settings,
        "default": {"mndwi": 0.0, "stage": fetch.FULL_STAGE},
    }
    json.dump(out, open(os.path.join(DATA, "haors.json"), "w"), indent=1)
    return out


def analyse_limit():
    import analyse
    return analyse.MAX_LAND_WET_PCT


def monsoon_census():
    """The census behind the claim that the monsoon flood is not observable."""
    import monsoon
    m = monsoon.load()
    b = m["buckets"]["monsoon_jun_sep"]
    return {"from": m["from"], "to": m["to"],
            "scenes_total": m["scenes_total"],
            "monsoon_scenes": b["scenes"],
            "monsoon_clear": b["cloud_le_10"],
            "monsoon_empty_epochs": b["empty_epochs"],
            "monsoon_per_epoch": b["per_5yr_epoch"],
            "drawdown_clear": (m["buckets"]["post_oct_nov"]["cloud_le_10"]
                               + m["buckets"]["dry_dec_mar"]["cloud_le_10"])}


def reference_meta():
    import reference
    m = reference.meta()
    return {"n_scenes": m["n_scenes"], "agree": m["agree"],
            "min_obs": m["min_obs"],
            "land_km2": round(m["land_px"] * PIXEL_KM2, 1),
            "water_km2": round(m["water_px"] * PIXEL_KM2, 1)}


if __name__ == "__main__":
    d = main()
    s = d["settings"][1]
    print(f"window {d['window']['area_km2']:,.0f} km2, "
          f"{d['display']['cells']:,} display cells of {d['display']['cell_m']:.0f} m")
    print(f"catalogue: {d['catalogue']['usable']} usable, "
          f"{d['catalogue']['accepted']} accepted, {d['catalogue']['refused']} refused")
    print("\nstage water area at MNDWI > 0.00:")
    for st in d["stages"]:
        a = s["stage_areas"][st["name"]]
        print(f"  {st['label']:9s} {a['water_km2']:8.1f} km2   "
              f"{st['scenes']:3d} scenes / {st['seasons']:2d} seasons   "
              f"mean obs {a['mean_obs']:.1f}  unobserved {a['unobserved_km2']:.1f} km2")
    print(f"\nNovember minus March: {s['swing_km2']:,.1f} km2  "
          f"(ratio {s['swing_ratio']:.2f}x)")
    if s["widest_november_spread"]:
        w = s["widest_november_spread"]
        print(f"widest within-November spread: {w['spread_km2']:,.1f} km2 in "
              f"{w['season']}, {w['days']} days apart")
    print(f"quality: limit {d['quality']['limit_pct']}%, kept max "
          f"{d['quality']['kept_max_pct']}%, refused min "
          f"{d['quality']['refused_min_pct']}%, gap {d['quality']['gap_pct']}")

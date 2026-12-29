"""Turn the cached radar pass into the page's data: ``data/radar.json`` + ``cells.u8``.

Nothing here reads imagery. Everything comes from ``cache/series.json`` (one row
per accepted pass), ``cache/pooled.npz`` (per-pixel observation and
low-backscatter counts for each calendar month) and ``cache/*.json`` written by
``compare.py``, so every published figure can be recomputed from the committed
cache and diffed.

**The axis is the water year, April to March**, not the calendar year. April is
the driest month in this basin and March the end of the drawdown, so a year that
starts in April holds one flood from arrival to departure instead of splitting it
across two Januaries. Chapter nine could only measure the half of that year the
cloud lets an optical satellite see; this chapter's whole point is the other half.

Two quantities carry the picture, and the page states both:

* **Height** is the cell's *low-backscatter occurrence in the month being shown*
  -- the share of that cell's pixel-observations in that month that came back
  below the decibel rung. It is not a depth, and it is not a water fraction: it
  is how often the radar saw a dark surface there. Nobody measured a depth.
* **Colour** is *how many months of the water year the cell is dark in at all* --
  the count of months whose occurrence passes ``ONSET``. Slate-blue for ground
  dark in all twelve, through pale green for ground dark in only one, and near-black
  for ground never dark, which therefore draws only the shape of the basin.

  This was **onset month** first -- the house time ramp, as used for the year a
  building first appears and the year a light first appears -- and it was
  changed on a measurement. A flood is not a one-way change, and "when does the
  water first arrive" barely varies here: 73% of the ever-dark area onsets in
  June or July, two adjacent steps of a twelve-step ramp, and a page check
  counting pixels at the far end of that ramp found **five**. Duration varies
  across the whole range -- 70 km2 of the window is dark for one month of the
  year and 8 km2 in all twelve -- and that gradient is what a haor basin is
  made of.

The count is computed **in the page**, from the twelve monthly occurrences it
already carries, so moving the decibel rung moves the colour as well as the
height. A rung that changed the numbers but not the picture would be a control
that does not control anything.

The display grid is coarser than the measurement grid and is **chapter nine's
display grid exactly**: ``BLOCK`` x ``BLOCK`` pixels of 30 m become one cell of
240 m, 279 rows by 297 columns. A cell's value is the share of the block's
pixel-observations that were dark, which is a weighted mean of the pixels'
occurrences and not a resampled image. A cell with fewer than ``MIN_CELL_OBS``
pixel-observations in a month is written as 255, drawn in its own colour, and
never interpolated across.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from fetch import MIN_VALID, PRIMARY_DB, THRESHOLDS_DB  # noqa: E402
from grid import PIXEL_KM2, RES, WINDOW_WGS84, grid  # noqa: E402

CACHE = os.path.join(HERE, "cache")
DATA = os.path.join(HERE, "data")

BLOCK = 8                      # 8 x 30 m = 240 m display cells, as chapter nine
MIN_CELL_OBS = 8
UNMEASURED = 255
SCALE = 250
ONSET = 0.5                    # occurrence a cell must pass to count as "dark"

KEYS = ("w20", "w18", "w16")
# The water year, April to March. Index 0 is April.
MONTHS = (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3)
MONTH_LABELS = ("April", "May", "June", "July", "August", "September",
                "October", "November", "December", "January", "February",
                "March")
MONSOON = (6, 7, 8, 9)         # the months an optical satellite cannot see


def _blocks(a):
    h, w = a.shape
    bh, bw = h // BLOCK, w // BLOCK
    return (a[:bh * BLOCK, :bw * BLOCK].astype(np.int64)
            .reshape(bh, BLOCK, bw, BLOCK).sum(axis=(1, 3)))


def cells(pooled, key):
    out, rows, cols = [], None, None
    for m in MONTHS:
        obs = _blocks(pooled[f"n{m:02d}"])
        wet = _blocks(pooled[f"{key}{m:02d}"])
        rows, cols = obs.shape
        occ = np.where(obs >= MIN_CELL_OBS,
                       np.rint(np.clip(wet / np.maximum(obs, 1), 0, 1) * SCALE),
                       UNMEASURED).astype(np.uint8)
        out.append(occ)
    return np.stack(out), rows, cols


def month_areas(pooled, key):
    """Expected dark area per month, on the 30 m grid, with its observed area.

    Each pixel contributes its own occurrence, so a pixel observed 27 times and
    dark 9 of them contributes a third of a pixel. A pixel never observed in a
    month contributes nothing and is reported as unobserved, never as land.
    """
    out = {}
    for m in MONTHS:
        obs = pooled[f"n{m:02d}"].astype(np.int64)
        wet = pooled[f"{key}{m:02d}"].astype(np.int64)
        seen = obs > 0
        occ = np.zeros(obs.shape, np.float64)
        np.divide(wet, obs, out=occ, where=seen)
        out[m] = {
            "dark_km2": round(float(occ.sum()) * PIXEL_KM2, 1),
            "observed_km2": round(float(seen.sum()) * PIXEL_KM2, 1),
            "unobserved_km2": round(float((~seen).sum()) * PIXEL_KM2, 1),
            "mean_obs": round(float(obs[seen].mean()), 2) if seen.any() else 0.0,
        }
    return out


def gross(pooled, key, hi, lo):
    """Area that darkens and area that brightens between two months.

    The headline is a net -- the wettest month minus the driest -- and a net
    hides a gross, as it did on the Sundarbans coast. Both are threshold-free in
    the sense that no cell is classified: each contributes the size of its own
    move.
    """
    ho = pooled[f"n{hi:02d}"].astype(np.int64)
    lo_ = pooled[f"n{lo:02d}"].astype(np.int64)
    hw = pooled[f"{key}{hi:02d}"].astype(np.int64)
    lw = pooled[f"{key}{lo:02d}"].astype(np.int64)
    both = (ho > 0) & (lo_ > 0)
    h_occ = np.zeros(ho.shape, np.float64)
    l_occ = np.zeros(lo_.shape, np.float64)
    np.divide(hw, ho, out=h_occ, where=ho > 0)
    np.divide(lw, lo_, out=l_occ, where=lo_ > 0)
    d = np.where(both, h_occ - l_occ, 0.0)
    dries = round(float(np.clip(d, 0, None).sum()) * PIXEL_KM2, 1)
    wets = round(float(np.clip(-d, 0, None).sum()) * PIXEL_KM2, 1)
    net = round(dries - wets, 1)
    return {"dries_km2": dries, "wets_km2": wets, "net_km2": net,
            "gross_km2": round(dries + wets, 1),
            "gross_over_net": round((dries + wets) / abs(net), 2) if net else None,
            "unpaired_km2": round(float((~both).sum()) * PIXEL_KM2, 1)}


def main():
    tr, W, H = grid()
    pooled = np.load(os.path.join(CACHE, "pooled.npz"))
    series = json.load(open(os.path.join(CACHE, "series.json")))
    acc = [r for r in series if r.get("ok") and r.get("accepted")]
    rej = [r for r in series if r.get("ok") and not r.get("accepted")]
    bad = [r for r in series if not r.get("ok")]

    by_month = {}
    for r in acc:
        by_month.setdefault(int(r["date"][5:7]), []).append(r)

    settings = []
    for key, thr in zip(KEYS, THRESHOLDS_DB):
        ma = month_areas(pooled, key)
        peak = max(MONTHS, key=lambda m: ma[m]["dark_km2"])
        trough = min(MONTHS, key=lambda m: ma[m]["dark_km2"])
        settings.append({
            "db": thr, "key": key,
            "month_areas": {str(m): ma[m] for m in MONTHS},
            "peak_month": peak, "trough_month": trough,
            "peak_km2": ma[peak]["dark_km2"], "trough_km2": ma[trough]["dark_km2"],
            "ratio": round(ma[peak]["dark_km2"] / max(ma[trough]["dark_km2"], 1e-9), 2),
            "gross": gross(pooled, key, peak, trough),
            "monsoon_km2": round(float(np.mean(
                [ma[m]["dark_km2"] for m in MONSOON])), 1),
            "march_km2": ma[3]["dark_km2"],
        })

    raws = []
    rows = cols = None
    for key in KEYS:
        c, rows, cols = cells(pooled, key)
        raws.append(c)
    raw = np.stack(raws)                       # (rung, month, rows, cols)
    open(os.path.join(DATA, "cells.u8"), "wb").write(raw.tobytes())

    # The widest disagreement between two passes inside one month of one year --
    # the radar counterpart of chapter nine's 352 km2 between two Novembers eight
    # days apart. Reported so the page cannot present a monthly mean as a state.
    pk = next(s for s in settings if s["db"] == PRIMARY_DB)
    widest = None
    buckets = {}
    for r in acc:
        buckets.setdefault(r["date"][:7], []).append(r)
    for ym, rs in buckets.items():
        if len(rs) < 2:
            continue
        rs = sorted(rs, key=lambda r: r["km2_w18"])
        gap = rs[-1]["km2_w18"] - rs[0]["km2_w18"]
        if widest is None or gap > widest["spread_km2"]:
            import datetime as dt
            d0 = dt.date.fromisoformat(rs[0]["date"])
            d1 = dt.date.fromisoformat(rs[-1]["date"])
            widest = {"month": ym, "spread_km2": round(gap, 1),
                      "days_apart": abs((d1 - d0).days),
                      "low": {"date": rs[0]["date"], "km2": rs[0]["km2_w18"]},
                      "high": {"date": rs[-1]["date"], "km2": rs[-1]["km2_w18"]}}

    out = {
        "window": {"wgs84": list(WINDOW_WGS84), "res_m": RES, "px": [W, H],
                   "area_km2": round(W * H * PIXEL_KM2, 0),
                   "orbit": 41, "orbit_state": "ascending",
                   "collection": "sentinel-1-rtc", "polarization": "VV"},
        "display": {"block": BLOCK, "cell_m": RES * BLOCK, "rows": rows,
                    "cols": cols, "cells": rows * cols,
                    "min_cell_obs": MIN_CELL_OBS, "scale": SCALE,
                    "unmeasured": UNMEASURED, "onset": ONSET},
        "months": [{"m": m, "label": MONTH_LABELS[i],
                    "passes": len(by_month.get(m, [])),
                    "years": len({r["date"][:4] for r in by_month.get(m, [])}),
                    "monsoon": m in MONSOON}
                   for i, m in enumerate(MONTHS)],
        "catalogue": {
            "scenes_returned": len(json.load(open(
                os.path.join(DATA, "scenes.json")))),
            "passes": len(series), "accepted": len(acc),
            "partly_observed": len(rej), "failed": len(bad),
            "min_valid": MIN_VALID,
            "first": acc[0]["date"], "last": acc[-1]["date"],
            "platforms": sorted({r["platform"] for r in acc}),
            "two_slice_passes": sum(1 for r in acc if r.get("slices", 1) > 1),
        },
        "settings": settings,
        "widest_month_spread": widest,
        "default": {"db": PRIMARY_DB, "month": 7},
    }
    for name in ("area_agreement", "pixel_summary", "geometry"):
        p = os.path.join(CACHE, f"{name}.json")
        if os.path.exists(p):
            out[name] = json.load(open(p))
    # The second polarization. ``vegetation.py`` writes the monthly classes and
    # ``compare.py polarization`` writes the pixel-level validation of them;
    # both are folded in here so every number the page prints is asserted from
    # one committed data file.
    pz = os.path.join(CACHE, "polarization.json")
    if os.path.exists(pz):
        out["polarization"] = json.load(open(pz))
        ag = os.path.join(CACHE, "pol_agreement.json")
        if os.path.exists(ag):
            out["polarization"]["agreement"] = json.load(open(ag))
    # The optical-side test of the same gap. ``optical.py`` writes the per-pair
    # record and its own summary; only the summary belongs here, because the
    # per-pair record is 1.5 MB and the page states only pooled figures. The
    # histogram counts come with it, because the figure is drawn from them and
    # every share the prose states is recomputable from them.
    op = os.path.join(CACHE, "optical.json")
    if os.path.exists(op):
        out["optical"] = json.load(open(op))

    # Why that corroborated share fades through the drawdown. ``mixing.py``
    # writes three files and all three belong here, because the section states
    # a number from each: the depth decomposition under the primary treatment,
    # the same under the treatment that counts invalid neighbours as land (only
    # its summary rows -- the per-pair detail would double the block to say the
    # same thing), and the fixed-cohort test. All are small: 31 rows, 3 rows
    # and 9 rows.
    mx = os.path.join(CACHE, "mixing.json")
    if os.path.exists(mx):
        out["mixing"] = json.load(open(mx))
        ml = os.path.join(CACHE, "mixing_land.json")
        if os.path.exists(ml):
            land = json.load(open(ml))
            out["mixing"]["land_treatment"] = {
                "thirds": land["thirds"], "correlations": land["correlations"]}
        ch = os.path.join(CACHE, "cohorts.json")
        if os.path.exists(ch):
            out["mixing"]["cohorts"] = json.load(open(ch))

    # And what the brightening in that cohort is made of. ``turbidity.py``
    # writes one file: four fixed populations x two looks x nine seasons, plus
    # the verdicts derived from them. 9 rows, so the whole thing belongs here
    # rather than only its summary -- the figure draws the per-season records.
    tb = os.path.join(CACHE, "turbidity.json")
    if os.path.exists(tb):
        out["turbidity"] = json.load(open(tb))

    # And whether that answer survives being asked at each distance from the
    # mapped water edge. ``depth.py`` writes one file: the same cohort in four
    # distance strata, plus the dry control that bounds the boundary artefact.
    # 9 seasons x 4 strata x 2 populations, so the whole thing belongs here --
    # the figure draws the per-season records, not only the pooled medians.
    dpj = os.path.join(CACHE, "depth.json")
    if os.path.exists(dpj):
        out["depth"] = json.load(open(dpj))

    # The cross-orbit pair list is 233 rows and the page draws it from the
    # cache, the same way it draws the optical scatter from ``pairs.json``.
    # Only its summary belongs in the data file every number is asserted from.
    if "geometry" in out:
        out["geometry"]["pairs"].pop("pairs", None)
    json.dump(out, open(os.path.join(DATA, "radar.json"), "w"), indent=1)

    print(f"{len(acc)} accepted passes, {len(rej)} partly observed, "
          f"{len(bad)} failed")
    print(f"cells {rows} x {cols} = {rows*cols:,} x {len(MONTHS)} months "
          f"x {len(KEYS)} rungs = {raw.nbytes:,} bytes")
    for s in settings:
        print(f"  {s['db']:+.0f} dB: peak {MONTH_LABELS[MONTHS.index(s['peak_month'])]} "
              f"{s['peak_km2']:,} km2, trough "
              f"{MONTH_LABELS[MONTHS.index(s['trough_month'])]} "
              f"{s['trough_km2']:,} km2, ratio {s['ratio']}x, "
              f"monsoon mean {s['monsoon_km2']:,} km2")
    if widest:
        print(f"  widest spread inside one month: {widest['spread_km2']} km2 "
              f"({widest['month']}, {widest['days_apart']} days apart)")


if __name__ == "__main__":
    main()

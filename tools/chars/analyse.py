#!/usr/bin/env python3
"""Measure every cached epoch and write the chapter's data.

Run: python3 tools/chars/analyse.py

Writes ``data/chars.json`` (every number the page states, plus the diagnostics
that qualify them) and ``data/cells.json`` (the per-cell arrays the page draws).
"""
import json
import os

import numpy as np
from scipy import ndimage

import corridor as corridor_mod
import measure
from grid import PIXEL_M2, RES, grid, reach_utm

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
OUT = os.path.join(HERE, "data")

THRESHOLDS = (-0.10, -0.05, 0.00, 0.05, 0.10)
SURVIVAL_FRACS = (0.25, 0.50, 0.75)
BIN = 3                      # render cells are 3x3 grid pixels = 90 m
SIZE_CLASSES = ((10, 50), (50, 200), (200, 1000), (1000, 1e9))


def load(year):
    _, w, h = grid()
    z = np.load(os.path.join(CACHE, f"{year}.npz"))
    m = z["mndwi"].astype(np.float32) / 10000.0
    valid = np.unpackbits(z["valid"])[: h * w].reshape(h, w).astype(bool)
    cloudy = np.unpackbits(z["cloudy"])[: h * w].reshape(h, w).astype(bool)
    return m, valid, cloudy


CORRIDOR, CORRIDOR_META = corridor_mod.load()


def river_from_mndwi(m, valid, threshold):
    water = (m > threshold) & valid
    seedable = water & CORRIDOR
    lab, n = ndimage.label(seedable, structure=measure.WATER_CONN)
    if n == 0:
        return np.zeros_like(water), water
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    return lab == sizes.argmax(), water


def km2(mask):
    return round(float(mask.sum()) * PIXEL_M2 / 1e6, 2)


def classify(recs):
    out = []
    for lo, hi in SIZE_CLASSES:
        sel = [r for r in recs if lo <= r["ha"] < hi]
        out.append({"from_ha": lo, "to_ha": None if hi > 1e8 else hi,
                    "n": len(sel), "ha": round(sum(r["ha"] for r in sel), 1)})
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    log = json.load(open(os.path.join(CACHE, "fetch-log.json")))
    years = sorted(int(y) for y, v in log.items() if v["status"] == "ok")
    _, W, H = grid()

    epochs, labs = [], {}
    for y in years:
        m, valid, cloudy = load(y)
        river, water = river_from_mndwi(m, valid, measure.WATER_T)
        lab, recs = measure.chars(river)
        labs[y] = lab
        sens = {}
        for t in THRESHOLDS:
            r2, w2 = river_from_mndwi(m, valid, t)
            _, rec2 = measure.chars(r2)
            sens[f"{t:+.2f}"] = {"river_km2": km2(r2), "n": len(rec2),
                                 "ha": round(sum(r["ha"] for r in rec2), 1)}
        e = log[str(y)]
        epochs.append({
            "year": y, "date": e["date"], "scene": e["scene"],
            "platform": e["platform"], "cloud_pct": e["cloud"],
            "valid_frac": e["valid_frac"], "cloudy_frac": e["cloudy_frac"],
            "water_km2": km2(water), "river_km2": km2(river),
            "river_share_of_water": round(float(river.sum()) / max(int(water.sum()), 1), 4),
            "n_chars": len(recs),
            "char_ha": round(sum(r["ha"] for r in recs), 1),
            "largest_ha": round(max((r["ha"] for r in recs), default=0.0), 1),
            "median_ha": round(float(np.median([r["ha"] for r in recs])), 1) if recs else None,
            "size_classes": classify(recs),
            "size_spectrum": measure.size_spectrum(river),
            "edge_cut": measure.edge_touching(river),
            "corridor": measure.leakage(river, water, CORRIDOR),
            "threshold_sensitivity": sens,
            "chars": recs,
        })
        print(f"{y} {e['platform']:10s} river={km2(river):7.1f} km2  "
              f"chars={len(recs):3d}  {sum(r['ha'] for r in recs):8.0f} ha  "
              f"largest={max((r['ha'] for r in recs), default=0):7.0f} ha  "
              f"edge_cut={measure.edge_touching(river)['n']:2d}  "
              f"outside={measure.leakage(river, water, CORRIDOR)['outside_frac']:.2f}", flush=True)

    # ---- survival between consecutive measured epochs
    steps = []
    for a, b in zip(years, years[1:]):
        la, lb = labs[a], labs[b]
        recs_a = [r for r in next(e for e in epochs if e["year"] == a)["chars"]]
        row = {"from": a, "to": b, "gap_years": b - a}
        for f in SURVIVAL_FRACS:
            s = measure.survival(la, recs_a, lb, frac=f)
            row[f"frac_{f:g}"] = {k: s[k] for k in
                                  ("n", "survived", "rate", "ha", "ha_survived", "area_rate")}
        base = measure.survival(la, recs_a, lb, frac=0.5)
        by_frac = {}
        for f in SURVIVAL_FRACS:
            s = measure.survival(la, recs_a, lb, frac=f)
            rows_f = []
            for lo, hi in SIZE_CLASSES:
                sel = [c for c in s["chars"] if lo <= c["ha"] < hi]
                rows_f.append({"from_ha": lo, "to_ha": None if hi > 1e8 else hi,
                               "n": len(sel),
                               "survived": sum(1 for c in sel if c["survived"])})
            by_frac[f"{f:g}"] = rows_f
        row["by_size_by_frac"] = by_frac
        row["by_size"] = by_frac["0.5"]
        steps.append(row)
        print(f"  {a}->{b}  {base['survived']}/{base['n']} survive "
              f"({base['rate']})  area {base['area_rate']}", flush=True)

    # ---- the size ladder, pooled over consecutive one-year steps only, at
    # every overlap fraction, so that the shape of the ladder can be seen to
    # be a property of the islands and not of the one threshold chosen
    pooled = {}
    for f in SURVIVAL_FRACS:
        acc = {}
        for s in steps:
            if s["gap_years"] != 1:
                continue
            for b in s["by_size_by_frac"][f"{f:g}"]:
                k = (b["from_ha"], b["to_ha"])
                a = acc.setdefault(k, {"n": 0, "survived": 0})
                a["n"] += b["n"]
                a["survived"] += b["survived"]
        pooled[f"{f:g}"] = [
            {"from_ha": k[0], "to_ha": k[1], "n": v["n"], "survived": v["survived"],
             "rate": round(v["survived"] / v["n"], 4) if v["n"] else None}
            for k, v in sorted(acc.items())]
    n_one_year = sum(1 for s in steps if s["gap_years"] == 1)

    # ---- how much of the first epoch's island ground is island ground at the end
    first, last = years[0], years[-1]
    long_run = measure.survival(labs[first],
                                next(e for e in epochs if e["year"] == first)["chars"],
                                labs[last], frac=0.5)
    long_run.pop("chars")

    # ---- per-cell persistence, binned for rendering
    nb_h, nb_w = H // BIN, W // BIN
    stack = np.zeros((len(years), nb_h, nb_w), bool)
    river_ever = np.zeros((nb_h, nb_w), bool)
    for i, y in enumerate(years):
        c = (labs[y] > 0)[: nb_h * BIN, : nb_w * BIN]
        stack[i] = c.reshape(nb_h, BIN, nb_w, BIN).sum(axis=(1, 3)) >= (BIN * BIN + 1) // 2
        m, valid, _ = load(y)
        r, _w = river_from_mndwi(m, valid, measure.WATER_T)
        r = r[: nb_h * BIN, : nb_w * BIN]
        river_ever |= r.reshape(nb_h, BIN, nb_w, BIN).sum(axis=(1, 3)) >= (BIN * BIN + 1) // 2

    count = stack.sum(axis=0).astype(np.uint8)
    ys, xs = np.nonzero(count > 0)
    bits0 = np.zeros(len(ys), np.uint32)
    bits1 = np.zeros(len(ys), np.uint32)
    for i in range(len(years)):
        on = stack[i][ys, xs]
        if i < 32:
            bits0[on] |= np.uint32(1) << np.uint32(i)
        else:
            bits1[on] |= np.uint32(1) << np.uint32(i - 32)
    rys, rxs = np.nonzero(river_ever & (count == 0))

    hist = np.bincount(count[ys, xs], minlength=len(years) + 1).tolist()
    l, b, r_, t = reach_utm()
    cells = {
        "grid": {"nx": int(nb_w), "ny": int(nb_h), "cell_m": RES * BIN,
                 "width_km": round((r_ - l) / 1000, 3),
                 "height_km": round((t - b) / 1000, 3)},
        "years": years,
        "char": {"x": xs.astype(np.uint16).tolist(), "y": ys.astype(np.uint16).tolist(),
                 "count": count[ys, xs].tolist(),
                 "bits0": bits0.tolist(), "bits1": bits1.tolist()},
        "river_only": {"x": rxs.astype(np.uint16).tolist(),
                       "y": rys.astype(np.uint16).tolist()},
    }

    cell_ha = (RES * BIN) ** 2 / 1e4
    summary = {
        "reach": {"epsg": 32645, "res_m": RES, "grid_px": [int(W), int(H)],
                  "width_km": round((r_ - l) / 1000, 2),
                  "height_km": round((t - b) / 1000, 2),
                  "wrs2": "138/043"},
        "years_measured": years,
        "years_missing": {y: v["status"] for y, v in sorted(log.items())
                          if v["status"] != "ok"},
        "min_char_ha": measure.MIN_HA,
        "water_threshold": measure.WATER_T,
        "corridor": CORRIDOR_META,
        "cell_ha": round(cell_ha, 2),
        "persistence_histogram": hist,
        "n_char_cells": int(len(ys)),
        "n_river_only_cells": int(len(rxs)),
        "ever_char_km2": round(len(ys) * cell_ha / 100, 2),
        "survival_pooled_one_year_steps": {"n_steps": n_one_year, "by_frac": pooled},
        "long_run": {"from": first, "to": last, **long_run},
        "epochs": epochs,
        "survival_steps": steps,
    }
    json.dump(summary, open(os.path.join(OUT, "chars.json"), "w"), indent=1)
    json.dump(cells, open(os.path.join(OUT, "cells.json"), "w"))
    print(f"\nchar cells (ever an island): {len(ys)}  "
          f"river-only cells: {len(rxs)}  cell = {cell_ha:.2f} ha")
    print(f"persistence histogram (0..{len(years)}): {hist}")
    print(f"ever an island: {len(ys)*cell_ha/100:.1f} km2")
    for f, rows in pooled.items():
        print("ladder frac " + f + ": " + "  ".join(
            f"{r['from_ha']}-{r['to_ha'] or 'inf'}ha {r['rate']}" for r in rows))
    print(f"long run {first}->{last}: {long_run['survived']}/{long_run['n']} "
          f"chars, area rate {long_run['area_rate']}")


if __name__ == "__main__":
    main()

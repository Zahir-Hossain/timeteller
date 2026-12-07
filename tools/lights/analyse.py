"""Measure the record, and test it against a second satellite.

Two things come out of here: the numbers the page quotes, and the marks the
page draws.

THE MEASUREMENT is always at the native 500 m grid, inside the Bangladesh
mask, and is a count of cells above a radiance threshold converted to ground
area with the real per-row cell area.  "Lit area" is therefore a plain,
checkable quantity: how much of the country the Day/Night Band reports above
a stated radiance, on a stated set of nights.

THE INSTRUMENT CHECK is the reason this chapter can say anything at all.  A
single satellite's time series cannot distinguish a country lighting up from
a sensor drifting, because both produce a rising number.  Two satellites can.
Suomi NPP carries the whole record from 2012; NOAA-20 carries 2019 onward.
Read on the same nights, over the same cells, with the same threshold:

* their year-to-year movements agree closely, so the wiggles are real;
* their totals diverge steadily, so one of them is drifting.

The divergence is measured on a FIXED set of cells -- those at or above
10 nW/(cm^2 sr) on BOTH satellites in 2019 -- because a fixed cell set cannot
be moved by a change in background or in how many cells cross a threshold.
Censoring works against finding the drift, not for it: the brighter satellite
has more cells in the open top bin, and those are recorded at the bin's lower
edge, so the measured ratio is a LOWER bound on the divergence.

THE MARKS are blocked to BLOCK x BLOCK grid cells purely so the page can draw
them, and a block's value is the mean radiance of the cells inside it,
re-quantised into the same published colour-map bins the source pixels came
from.  No number quoted on the page is computed from the blocks.
"""

from __future__ import annotations

import json
import os
import struct

import numpy as np

import cmap
import dates as dates_mod
import fetch
import grid
import mask as mask_mod
import reference

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

# Radiance thresholds offered on the page, nW/(cm^2 sr).  The lowest is 2.0
# and not lower, for a reason the page states and `background_drift` below
# measures: the dark-land background on Suomi NPP moves between 0.05 and
# 0.35 nW/(cm^2 sr) across the record, so any threshold near it measures the
# atmosphere and the sensor rather than the country.
THRESHOLDS = [2.0, 5.0, 10.0, 20.0]
REFERENCE_THRESHOLD = 5.0

# The fixed set used for the drift test.
DRIFT_YEAR = 2019
DRIFT_FLOOR = 10.0

# Block quantisation: a block's mean radiance is mapped into the colour map's
# own bins, so the page inverts exactly one published quantisation and not two.
QUANT_FLOOR_GREY = cmap.FLOOR_GREY


def _grey_of(values: np.ndarray, los: np.ndarray, greys: np.ndarray) -> np.ndarray:
    """Quantise radiances into colour-map bins, returning grey levels."""
    idx = np.searchsorted(los, values, side="right") - 1
    np.clip(idx, 0, len(los) - 1, out=idx)
    return greys[idx]


def lit_area_km2(med: np.ndarray, m: np.ndarray, areas: np.ndarray,
                 t: float) -> float:
    return float(areas[m & (med >= t)].sum())


def measure(sat: str, years: list[int], m, areas) -> dict:
    out = {}
    for y in years:
        med, cnt = fetch.load_year(y, sat)
        v = med[m]
        with open(os.path.join(fetch.CACHE,
                               f"{y}{'' if sat == 'snpp' else '-' + sat}.json")) as fh:
            log = json.load(fh)
        out[str(y)] = {
            "lit_km2": {f"{t:g}": round(lit_area_km2(med, m, areas, t), 1)
                        for t in THRESHOLDS},
            "background": {p: round(float(np.percentile(v, p)), 3)
                           for p in (5, 10, 20, 50)},
            "censored_frac": round(float((v >= cmap.SATURATION).mean()), 6),
            "nights_used": len(log["nights_used"]),
            "nights_dropped": len(log["nights_dropped"]),
            "min_nights_per_cell": int(cnt[m].min()),
        }
    return out


def drift(m, years: list[int]) -> dict:
    """SNPP against NOAA-20 on a fixed set of cells bright on both."""
    s0 = fetch.load_year(DRIFT_YEAR, "snpp")[0][m]
    n0 = fetch.load_year(DRIFT_YEAR, "noaa20")[0][m]
    core = (s0 >= DRIFT_FLOOR) & (n0 >= DRIFT_FLOOR)
    rows = {}
    for y in years:
        s = fetch.load_year(y, "snpp")[0][m][core]
        n = fetch.load_year(y, "noaa20")[0][m][core]
        rows[str(y)] = {
            "snpp_mean": round(float(s.mean()), 4),
            "noaa20_mean": round(float(n.mean()), 4),
            "ratio": round(float(s.mean() / n.mean()), 5),
            "snpp_censored_frac": round(float((s >= cmap.SATURATION).mean()), 5),
            "noaa20_censored_frac": round(float((n >= cmap.SATURATION).mean()), 5),
        }
    r = np.array([rows[str(y)]["ratio"] for y in years])
    # Straight-line fit of the ratio against year, as a drift rate.
    yy = np.array(years, dtype=float)
    slope, intercept = np.polyfit(yy, r, 1)
    return {
        "fixed_cells": int(core.sum()),
        "fixed_cell_rule": (f"radiance >= {DRIFT_FLOOR:g} nW/(cm^2 sr) on BOTH "
                            f"satellites in {DRIFT_YEAR}"),
        "years": years,
        "per_year": rows,
        "ratio_first": round(float(r[0]), 5),
        "ratio_last": round(float(r[-1]), 5),
        "ratio_drift_per_year_pct": round(float(slope) * 100, 4),
        "note": ("the brighter satellite has more cells in the open top bin, "
                 "which are recorded at its lower edge, so this ratio is a "
                 "lower bound on the divergence"),
    }


def agreement(m, years: list[int], areas) -> dict:
    """How well the two satellites agree, year to year and cell by cell."""
    out = {}
    for t in THRESHOLDS:
        S = np.array([lit_area_km2(fetch.load_year(y, "snpp")[0], m, areas, t)
                      for y in years])
        N = np.array([lit_area_km2(fetch.load_year(y, "noaa20")[0], m, areas, t)
                      for y in years])
        # Correlation of year-on-year CHANGES, which is the real test of
        # whether the wiggles are shared: correlating levels would score well
        # on two unrelated rising lines.
        dS, dN = np.diff(S), np.diff(N)
        out[f"{t:g}"] = {
            "snpp_growth_pct": round(float(S[-1] / S[0] - 1) * 100, 2),
            "noaa20_growth_pct": round(float(N[-1] / N[0] - 1) * 100, 2),
            "level_r": round(float(np.corrcoef(S, N)[0, 1]), 4),
            "change_r": round(float(np.corrcoef(dS, dN)[0, 1]), 4),
        }
    y = years[-1]
    s = fetch.load_year(y, "snpp")[0]
    n = fetch.load_year(y, "noaa20")[0]
    cells = {}
    for t in THRESHOLDS:
        A, B = m & (s >= t), m & (n >= t)
        cells[f"{t:g}"] = {
            "both": int((A & B).sum()),
            "snpp_only": int((A & ~B).sum()),
            "noaa20_only": int((B & ~A).sum()),
            "jaccard": round(float((A & B).sum() / (A | B).sum()), 4),
        }
    return {"by_threshold": out, "cell_level_year": y, "cell_level": cells}


def background_drift(m, sat: str, years: list[int]) -> dict:
    p20 = [round(float(np.percentile(fetch.load_year(y, sat)[0][m], 20)), 3)
           for y in years]
    return {"years": years, "p20": p20,
            "min": min(p20), "max": max(p20), "range": round(max(p20) - min(p20), 3)}


def build_marks(m, sats: dict[str, list[int]]):
    """Block the grid for drawing.  Returns (manifest, bytes)."""
    B = grid.BLOCK
    bh, bw = grid.HEIGHT // B, grid.WIDTH // B
    msub = m[:bh * B, :bw * B].reshape(bh, B, bw, B)
    n_in = msub.sum(axis=(1, 3))                      # cells of Bangladesh per block
    keep = n_in >= (B * B + 1) // 2                   # a block is in if most of it is
    jj, ii = np.nonzero(keep)
    n = len(jj)

    bins = cmap.load_bins()
    los = np.array([b.lo for b in bins], dtype=np.float32)
    greys = np.array([b.grey for b in bins], dtype=np.uint8)

    series = {}
    for sat, years in sats.items():
        rows = []
        for y in years:
            med = fetch.load_year(y, sat)[0]
            sub = med[:bh * B, :bw * B].reshape(bh, B, bw, B)
            # Mean over the cells of the block that are inside Bangladesh.
            tot = (sub * msub).sum(axis=(1, 3))
            cnt = np.maximum(n_in, 1)
            meanr = (tot / cnt)[keep]
            rows.append(_grey_of(meanr.astype(np.float32), los, greys))
        series[sat] = np.stack(rows, axis=0)           # (epochs, n) uint8

    # Latitude of each block centre, for the page's own geography.
    lat = 90.0 - grid.DEG * (grid.Y0 + (jj * B + B / 2.0))
    lon = -180.0 + grid.DEG * (grid.X0 + (ii * B + B / 2.0))

    blob = bytearray()
    blob += np.ascontiguousarray(ii.astype("<u2")).tobytes()
    blob += np.ascontiguousarray(jj.astype("<u2")).tobytes()
    for sat, years in sats.items():
        blob += np.ascontiguousarray(series[sat]).tobytes()

    lo_t, hi_t, mid_t, valid_t = cmap.lookup_tables(bins)
    manifest = {
        "count": int(n),
        "block": B,
        "block_cells_inside_min": int((B * B + 1) // 2),
        "block_km": round(grid.DEG * B * 111.32 * np.cos(np.radians(lat.mean())), 3),
        "block_rows": int(bh), "block_cols": int(bw),
        "lon_range": [round(float(lon.min()), 5), round(float(lon.max()), 5)],
        "lat_range": [round(float(lat.min()), 5), round(float(lat.max()), 5)],
        "layout": (["ii:u16", "jj:u16"]
                   + [f"{s}:u8[{len(y)}x{n}]" for s, y in sats.items()]),
        "satellites": {s: y for s, y in sats.items()},
        "grey_to_radiance_mid": [None if np.isnan(x) else round(float(x), 4)
                                 for x in mid_t],
        "grey_to_radiance_lo": [None if np.isnan(x) else round(float(x), 4)
                                for x in lo_t],
        "saturation": cmap.SATURATION,
    }
    return manifest, bytes(blob)


def main():
    os.makedirs(DATA, exist_ok=True)
    m = mask_mod.build()
    areas = np.broadcast_to(grid.row_areas_km2()[:, None],
                            (grid.HEIGHT, grid.WIDTH))
    snpp_years = dates_mod.YEARS
    n20_years = [y for y in snpp_years if y >= grid.NOAA20_FIRST_YEAR]
    overlap = n20_years

    out = {
        "subject": "Bangladesh",
        "product": {
            "snpp": grid.LAYERS["snpp"],
            "noaa20": grid.LAYERS["noaa20"],
            "service": "NASA GIBS WMTS, EPSG:4326, tile matrix set 500m, level 7",
            "grid_deg": grid.DEG,
            "colormap": ("https://gibs.earthdata.nasa.gov/colormaps/v1.3/"
                         "VIIRS_DayNightBand_At_Sensor_Radiance.xml"),
            "bins": len(cmap.load_bins()),
            "units": cmap.EXPECTED_UNITS,
        },
        "frame": {"x0": grid.X0, "x1": grid.X1, "y0": grid.Y0, "y1": grid.Y1,
                  "bounds": [round(v, 5) for v in grid.frame_bounds()],
                  "cells": grid.WIDTH * grid.HEIGHT},
        "mask": {
            "cells": int(m.sum()),
            "area_km2": round(mask_mod.masked_area_km2(m), 1),
            "ring_area_km2": round(mask_mod.geodesic_ring_area_km2(), 1),
            "published_area_km2": mask_mod.POLYGON_AREA_KM2,
            "reported_territory_km2": mask_mod.REPORTED_AREA_KM2,
            "boundary_id": mask_mod.BOUNDARY_ID,
            "licence": mask_mod.BOUNDARY_LICENCE,
        },
        "nights": {
            "window": "1 January to 15 February",
            "max_moon_illumination": dates_mod.MAX_ILLUM,
            "per_epoch_target": dates_mod.TARGET_NIGHTS,
            "statistic": "per-cell median over the nights of the epoch",
            "by_year": {str(y): [d.isoformat() for d in dates_mod.nights(y)]
                        for y in snpp_years},
        },
        "thresholds": THRESHOLDS,
        "reference_threshold": REFERENCE_THRESHOLD,
        "measured": {"snpp": measure("snpp", snpp_years, m, areas),
                     "noaa20": measure("noaa20", n20_years, m, areas)},
        "drift": drift(m, overlap),
        "agreement": agreement(m, overlap, areas),
        "background_drift": {"snpp": background_drift(m, "snpp", snpp_years),
                             "noaa20": background_drift(m, "noaa20", n20_years)},
        "access": {"series": reference.ACCESS_PCT,
                   "indicator": reference.WORLD_BANK_INDICATOR,
                   "retrieved": reference.WORLD_BANK_RETRIEVED,
                   "last_updated": reference.WORLD_BANK_LAST_UPDATED,
                   "url": reference.WORLD_BANK_URL},
        "kyba": reference.KYBA,
    }

    manifest, blob = build_marks(m, {"snpp": snpp_years, "noaa20": n20_years})
    out["marks"] = manifest

    with open(os.path.join(DATA, "lights.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    with open(os.path.join(DATA, "marks.bin"), "wb") as fh:
        fh.write(blob)
    print(f"marks  {manifest['count']:,} blocks of {grid.BLOCK}x{grid.BLOCK} "
          f"cells (~{manifest['block_km']:.2f} km)   {len(blob)/1e6:.2f} MB")
    return out


if __name__ == "__main__":
    o = main()
    d = o["drift"]
    print(f"\ndrift  {d['fixed_cells']:,} fixed cells, ratio "
          f"{d['ratio_first']:.3f} -> {d['ratio_last']:.3f}, "
          f"{d['ratio_drift_per_year_pct']:+.2f}%/yr")
    for t, a in o["agreement"]["by_threshold"].items():
        print(f"  T={t:>4}  SNPP {a['snpp_growth_pct']:+7.1f}%  "
              f"N20 {a['noaa20_growth_pct']:+7.1f}%   "
              f"r(levels) {a['level_r']:.3f}  r(changes) {a['change_r']:.3f}")
    b = o["background_drift"]
    print(f"\nbackground p20  SNPP {b['snpp']['min']}..{b['snpp']['max']}"
          f"   NOAA-20 {b['noaa20']['min']}..{b['noaa20']['max']}")

"""Build the page's payload and the sensitivity table.

Two outputs:

  data/hilsa.json   -- everything the page says in words and numbers
  data/marks.bin    -- one record per 180 m block of water in the frame

A mark is a 180 m block (6 x 6 cells of the 30 m grid) that holds any water.
Each carries the sanctuary it belongs to and the SMALLEST corridor radius at
which it joins that sanctuary, so the page can move the corridor width and
re-select on the GPU from a single uniform, without re-fetching anything.

The sensitivity grid is 4 water thresholds x 4 corridor radii. The threshold
barely matters here and the radius matters a lot; the page says so and shows
both, because the radius is the one free parameter in the construction and the
reader is entitled to move it.
"""
import json
import os
import struct

import numpy as np

import fetch
import grid
import measure as M
import sanctuaries as S

BLOCK = 10                              # 10 x 10 cells of 30 m = 300 m
THRESHOLDS = [-0.20, -0.10, 0.00, 0.10]
RADII = M.RADII_KM                      # [2, 4, 6, 10] km
DEFAULT_THR = -0.10
DEFAULT_RADIUS = 4.0
HERE = os.path.dirname(__file__)
DATA = os.path.join(HERE, "data")
YEAR = 2025                             # a common (non-leap) year


def _per_sanctuary(water, sanc, radii):
    """Reach masks for one sanctuary at every radius, from one search."""
    out = {}
    info = None
    for r in radii:
        sel, inf = M.reach_cells(water, sanc, r)
        out[r] = sel
        if r == max(radii):
            info = inf
        if inf.get("along_water_km"):
            # the route and so the length do not depend on the radius
            info = info or inf
    return out, info


CACHE = os.path.join(HERE, "cache", "reaches.npz")


def _search(m, verbose):
    """The whole 4-threshold x 4-radius search, cached.

    It is about twenty-five minutes of least-cost searching and it does not
    depend on the block size, so caching it means the mark payload can be
    rebuilt at a different resolution in seconds. The cache holds the packed
    reach masks for the DEFAULT threshold only -- the other thresholds exist
    to fill in the sensitivity table and their areas are all that survive.
    """
    nrow, ncol = m.shape
    if os.path.exists(CACHE):
        z = np.load(CACHE, allow_pickle=True)
        if verbose:
            print(f"  cache hit {os.path.basename(CACHE)}")
        per = {s["key"]: {r: np.unpackbits(z[f"{s['key']}_{r}"])[:nrow * ncol]
                          .reshape(nrow, ncol).astype(bool)
                          for r in RADII} for s in S.SANCTUARIES}
        return (list(json.loads(str(z["grid_rows"]))),
                per, json.loads(str(z["infos"])),
                M.water_mask(m, DEFAULT_THR))

    grid_rows, store, infos = [], {}, {}
    for thr in THRESHOLDS:
        water = M.water_mask(m, thr)
        per = {}
        for sanc in S.SANCTUARIES:
            masks, inf = _per_sanctuary(water, sanc, RADII)
            per[sanc["key"]] = masks
            if thr == DEFAULT_THR:
                infos[sanc["key"]] = inf
        for r in RADII:
            # draw order: published polygons before constructed reaches
            order = sorted(S.SANCTUARIES,
                           key=lambda s: 0 if s["geometry"] == "polygon" else 1)
            label = np.zeros((nrow, ncol), np.uint8)
            for sanc in order:
                i = S.SANCTUARIES.index(sanc) + 1
                sel = per[sanc["key"]][r]
                label[sel & (label == 0)] = i
            row = dict(threshold=thr, radius_km=r,
                       water_km2=float(water.sum()) * M.CELL_KM2,
                       protected_km2=float((label > 0).sum()) * M.CELL_KM2,
                       by_sanctuary={
                           s["key"]: float((label == j + 1).sum()) * M.CELL_KM2
                           for j, s in enumerate(S.SANCTUARIES)})
            grid_rows.append(row)
            if verbose:
                print(f"  thr {thr:+.2f} R {r:4.1f} km  water {row['water_km2']:7.0f}"
                      f"  protected {row['protected_km2']:7.1f} km2")
        if thr == DEFAULT_THR:
            keep_water = water
            for sanc in S.SANCTUARIES:
                for r in RADII:
                    store[f"{sanc['key']}_{r}"] = np.packbits(per[sanc["key"]][r].ravel())
            keep_per = per
    np.savez_compressed(CACHE, grid_rows=json.dumps(grid_rows),
                        infos=json.dumps(infos), **store)
    return grid_rows, keep_per, infos, keep_water


def run(verbose=True):
    d = fetch.load(verbose=verbose)
    m = fetch.mndwi(d)
    nrow, ncol = m.shape
    grid_rows, per, infos, water = _search(m, verbose)

    # ---- marks ---------------------------------------------------------
    # Every 180 m block holding any water at the default threshold, with the
    # sanctuary it joins and the smallest radius at which it joins.
    nb_r, nb_c = nrow // BLOCK, ncol // BLOCK
    w = water[:nb_r * BLOCK, :nb_c * BLOCK].reshape(nb_r, BLOCK, nb_c, BLOCK)
    wblock = w.any(axis=(1, 3))
    sid = np.zeros((nb_r, nb_c), np.uint8)
    rad = np.full((nb_r, nb_c), 255, np.uint8)
    order = sorted(range(len(S.SANCTUARIES)),
                   key=lambda i: 0 if S.SANCTUARIES[i]["geometry"] == "polygon" else 1)
    for ri in range(len(RADII) - 1, -1, -1):        # widest first, narrowest wins
        r = RADII[ri]
        for i0 in order:
            sel = per[S.SANCTUARIES[i0]["key"]][r]
            b = sel[:nb_r * BLOCK, :nb_c * BLOCK].reshape(nb_r, BLOCK, nb_c, BLOCK).any(axis=(1, 3))
            take = b & wblock
            sid[take] = i0 + 1
            rad[take] = ri

    rr, cc = np.nonzero(wblock)
    rec = struct.Struct("<HHBB")
    buf = bytearray()
    for y, x in zip(rr, cc):
        buf += rec.pack(int(x), int(y), int(sid[y, x]), int(rad[y, x]))
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "marks.bin"), "wb") as fh:
        fh.write(buf)

    # ---- the calendar --------------------------------------------------
    prof, ndays = M.closure_profile(YEAR)
    per_day = [sum(1 for p in prof if day in p) for day in range(1, ndays + 1)]
    all_open = sum(1 for v in per_day if v == 0)
    all_closed = sum(1 for v in per_day if v == len(S.SANCTUARIES))

    x0, y0, x1, y1, _, _ = grid.frame()
    out = dict(
        generated_by="tools/hilsa/analyse.py",
        frame=dict(crs=grid.CRS, res_m=grid.RES, ncol=ncol, nrow=nrow,
                   block=BLOCK, block_m=BLOCK * grid.RES,
                   nb_col=int(nb_c), nb_row=int(nb_r),
                   lonlat=grid.FRAME_LONLAT,
                   width_km=(x1 - x0) / 1000, height_km=(y1 - y0) / 1000),
        imagery=json.load(open(os.path.join(HERE, "cache", "fetch-log.json")))["scenes"],
        marks=int(wblock.sum()),
        thresholds=THRESHOLDS, radii_km=RADII,
        default_threshold=DEFAULT_THR, default_radius_km=DEFAULT_RADIUS,
        land_cost=M.LAND_COST,
        year=YEAR, ndays=ndays,
        sanctuaries=[dict(
            index=i + 1, key=s["key"], name=s["name"], river=s["river"],
            reach=s["reach"], published_length_km=s["length_km"],
            declared=s["declared"], district=s["district"],
            instrument=s["instrument"], method=s["geometry"],
            window_text=s["window_text"], windows=s["windows"],
            closed_days=S.closure_days(s, YEAR),
            closed_doy=prof[i],
            measured_length_km=infos[s["key"]].get("along_water_km"),
            cost_distance_km=infos[s["key"]].get("cost_distance_km"),
            land_fraction_on_route=infos[s["key"]].get("land_fraction_on_route"),
            snap_km=infos[s["key"]].get("snap_km"),
            area_km2=next(r["by_sanctuary"][s["key"]] for r in grid_rows
                          if r["threshold"] == DEFAULT_THR and r["radius_km"] == DEFAULT_RADIUS),
            points=[dict(name=n, lon=lon, lat=lat) for n, lon, lat in s["points"]],
        ) for i, s in enumerate(S.SANCTUARIES)],
        unmapped=S.UNMAPPED,
        brood_ban=S.BROOD_BAN,
        calendar=dict(per_day=per_day, all_open_days=all_open,
                      all_closed_days=all_closed),
        sensitivity=grid_rows,
    )
    with open(os.path.join(DATA, "hilsa.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    if verbose:
        print(f"\n  {out['marks']:,} marks, {len(buf):,} bytes")
        print(f"  every sanctuary open on {all_open} days; all closed on {all_closed}")
        for s in out["sanctuaries"]:
            ml = s["measured_length_km"]
            print(f"    {s['name']:20s} {s['area_km2']:6.1f} km2  "
                  f"{'measured %5.1f vs published %3d km' % (ml, s['published_length_km']) if ml else 'polygon, published 20 km'}"
                  f"  closed {s['closed_days']} d/yr")
    return out


if __name__ == "__main__":
    run()

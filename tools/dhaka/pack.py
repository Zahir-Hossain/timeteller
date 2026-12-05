"""Pack the page's marks: one per 90 m block, carrying all 33 seasons.

**Which blocks are drawn.** Exactly those that *any setting the page offers*
can classify as water: a block is kept if it reached the lowest offered
persistence (0.4 of measured seasons) in either the early or the late nine-season
window, at the loosest offered MNDWI threshold (-0.10). That rule is chosen so
the picture and the headline can never contradict each other -- no combination
of the three controls can call a block water and find it missing from the map.
It also removes the paddy haze: 27% of the frame survives it, against 57% for a
rule that keeps anything wet in two seasons at the loosest threshold.

What it does *not* cover: a block wet only in the middle of the record, in none
of the two end windows, is not drawn, so the animation of a mid-series season
shows less water than the 30 m measurement of that season finds. The figures
quoted on the page all come from the 30 m grid, so they are unaffected.

**Measurement is at 30 m. Drawing is at 90 m.** The page draws tens of
thousands of marks, not millions, so each mark is a 3x3 block of the
measurement grid -- 90 m on a side, 0.81 ha -- and a block is shown wet in a
season when a strict majority of the nine 30 m cells that measured it were
water. That is the whole aggregation rule, and it is equivalent to thresholding
the block's median, which is why it is stated as a majority rather than as an
average: averaging the index across a shoreline would invent a value no pixel
had. The numbers quoted anywhere on the page come from the 30 m grid, never
from the blocks.

Each mark carries one 4-bit value per season: the number of the eight offered
MNDWI thresholds that the block cleared. Since the thresholds are increasing,
"wet at threshold index t" is exactly "value > t", so one nibble answers the
question at every threshold the page offers and the reader's threshold control
needs no new data. The value 15 means the block had fewer than five valid
cells that season -- cloud, shadow or scene edge -- and so has no measurement
rather than a dry one.

Output: ``data/marks.bin`` plus its header in ``data/marks.json``.
"""
import json
import os

import numpy as np

import measure
from analyse import centre_utm, load_all, measured_years
from grid import grid

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
B = 3                       # block edge, in 30 m cells
MIN_VALID_CELLS = 5         # a strict majority of nine
UNMEASURED = 15
SEASON_SLOTS = 34           # 33 seasons rounded up to a whole number of bytes


def blocks(a, w3, h3, func):
    return func(a[: h3 * B, : w3 * B].reshape(h3, B, w3, B), axis=(1, 3))


def main():
    years, log = measured_years()
    n = len(years)
    transform, w, h = grid()
    w3, h3 = w // B, h // B
    mn, va = load_all(years)
    thr = [int(round(t * 10000)) for t in measure.THRESHOLDS]

    vals = np.empty((n, h3, w3), np.uint8)
    for i in range(n):
        v = va[i]
        nval = blocks(v.astype(np.uint8), w3, h3, np.sum)
        count = np.zeros((h3, w3), np.uint8)
        for cut in thr:
            above = blocks((v & (mn[i] > cut)).astype(np.uint8), w3, h3, np.sum)
            count += (above * 2 > nval).astype(np.uint8)
        count[nval < MIN_VALID_CELLS] = UNMEASURED
        vals[i] = count
        print(f"  {years[i]} blocks wet at loosest threshold: "
              f"{int(((count > 0) & (count != UNMEASURED)).sum())}", flush=True)

    # the lowest offered persistence, at the loosest offered threshold, in
    # either end window -- see the module docstring
    from analyse import PERSISTENCE, WINDOW
    p = min(PERSISTENCE)
    keep = np.zeros((h3, w3), bool)
    for ii in (list(range(WINDOW)), list(range(n - WINDOW, n))):
        sub = vals[ii]
        meas = sub != UNMEASURED
        seen = meas.sum(0)
        wet = ((sub > 0) & meas).sum(0)
        with np.errstate(invalid="ignore", divide="ignore"):
            f = np.where(seen > 0, wet / np.maximum(seen, 1), 0.0)
        keep |= (f >= p) & (seen > 0)
    ys, xs = np.nonzero(keep)
    m = len(ys)
    print(f"{m} marks of {h3*w3} blocks ({100*m/(h3*w3):.1f}% of the frame)")

    nib = np.zeros((m, SEASON_SLOTS // 2), np.uint8)
    col = vals[:, ys, xs]                                 # (n, m)
    for s in range(n):
        byte, half = divmod(s, 2)
        nib[:, byte] |= (col[s] & 0xF) << (4 * half)
    for s in range(n, SEASON_SLOTS):                      # pad as unmeasured
        byte, half = divmod(s, 2)
        nib[:, byte] |= UNMEASURED << (4 * half)

    pos = np.empty((m, 2), np.uint16)
    pos[:, 0] = xs
    pos[:, 1] = ys
    buf = np.concatenate([pos.view(np.uint8).reshape(m, 4), nib], axis=1)
    os.makedirs(DATA, exist_ok=True)
    buf.tofile(os.path.join(DATA, "marks.bin"))

    cx, cy = centre_utm()
    hdr = {"marks": m, "stride": int(buf.shape[1]), "season_slots": SEASON_SLOTS,
           "block_cells": B, "block_m": B * 30, "grid_blocks": [w3, h3],
           "unmeasured": UNMEASURED, "min_valid_cells": MIN_VALID_CELLS,
           "selection": "persistence >= 0.4 at MNDWI > -0.10 in the early or late nine-season window",
           "origin_utm": [transform.c, transform.f],
           "centre_utm": [round(cx, 1), round(cy, 1)],
           "years": years,
           "layout": "u16 col, u16 row, then 17 bytes of 4-bit per-season values"}
    json.dump(hdr, open(os.path.join(DATA, "marks.json"), "w"), indent=1)
    print("wrote data/marks.bin",
          round(os.path.getsize(os.path.join(DATA, "marks.bin")) / 1e6, 2), "MB")


if __name__ == "__main__":
    main()

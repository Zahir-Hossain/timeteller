"""The measurement: how much of Dhaka's water went, under every honest rule.

The first version of this file compared one dry season against another and
produced nonsense -- a loss of 64% in 1993, a gain of 66% in 2010, no trend at
all. The reason is in ``cache/fetch-log.json`` and on the page: the dry-season
water area inside 30 km of central Dhaka ranges from **112 km2 to 819 km2**
across 33 measured Februaries, because February is boro rice season and
hundreds of square kilometres of paddy are deliberately flooded. In the wettest
season 16% of the land the JRC never once saw as water reads as water. A
two-date comparison of this city measures the rainfall of two particular weeks.

So nothing here compares single seasons. A cell counts as water **in a period**
only if it was water in at least a chosen fraction of the period's measured
seasons, and the periods are nine seasons long. That fraction -- the
persistence rule -- is not a nuisance parameter to be tuned away. It is the
choice that decides the answer, and it is handed to the reader:

* at **50%** persistence Dhaka lost about half of its dry-season water;
* at **90%** persistence, inside 10 km of the centre, it roughly doubled it.

Both are computed from the same imagery with the same index, and both are
defensible. The city drained seasonal wetland and dug permanent lakes. Which
headline a study reports depends on where it drew the boundary, what index
threshold it used, and how often a place had to be wet to count -- which is
why published figures for Dhaka's wetland loss disagree by tens of points.

Output: ``data/dhaka-water.json``.
Run: python3 analyse.py
"""
import json
import os

import numpy as np
from rasterio.warp import transform_bounds

import jrc
import measure
from grid import FRAME_WGS84, PIXEL_M2, grid

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
DATA = os.path.join(HERE, "data")

RADII_KM = tuple(range(4, 31))
# Offered as "wet in at least N of the window's nine seasons", which is what
# the control says, because a fraction invites settings that are not distinct:
# with nine seasons, 0.9 and 1.0 are the same bin. Kept as fractions internally
# so a cell that cloud measured in only seven of the nine is judged on the
# seven it has rather than penalised for the two it does not.
PERSISTENCE = tuple(k / 9 for k in (4, 5, 6, 7, 8, 9))
PERSISTENCE_LABELS = tuple(f"{k} of 9" for k in (4, 5, 6, 7, 8, 9))
WINDOW = 9                      # measured seasons pooled per period
KM2 = PIXEL_M2 / 1e6


def measured_years():
    log = json.load(open(os.path.join(CACHE, "fetch-log.json")))
    return sorted(int(y) for y, r in log.items() if r.get("status") == "ok"), log


def load_all(years):
    _, w, h = grid()
    mn = np.empty((len(years), h, w), np.int16)
    va = np.empty((len(years), h, w), bool)
    for i, y in enumerate(years):
        z = np.load(os.path.join(CACHE, f"{y}.npz"))
        mn[i] = z["mndwi"]
        va[i] = np.unpackbits(z["valid"])[: h * w].reshape(h, w).astype(bool)
    return mn, va


def centre_utm():
    x, y = transform_bounds("EPSG:4326", "EPSG:32646",
                            *(measure.CENTRE_WGS84 + measure.CENTRE_WGS84),
                            densify_pts=2)[:2]
    return x, y


def ring_index(radii_km):
    transform, w, h = grid()
    cx, cy = centre_utm()
    xs = transform.c + transform.a * (np.arange(w) + 0.5)
    ys = transform.f + transform.e * (np.arange(h) + 0.5)
    d = np.hypot(xs[None, :] - cx, ys[:, None] - cy) / 1000.0
    idx = np.searchsorted(np.asarray(radii_km, float), d, side="left")
    return idx.astype(np.int16), d.astype(np.float32), (cx, cy)


def persistence(mn, va, idx, cut):
    """Fraction of measured seasons in which each cell was water, and a mask
    of cells that any season in the window actually measured."""
    v = va[idx]
    seen = v.sum(0).astype(np.int16)
    votes = (v & (mn[idx] > cut)).sum(0).astype(np.int16)
    meas = seen > 0
    with np.errstate(invalid="ignore", divide="ignore"):
        f = np.where(meas, votes / np.maximum(seen, 1), 0.0).astype(np.float32)
    return f, meas


def main():
    os.makedirs(DATA, exist_ok=True)
    years, log = measured_years()
    n = len(years)
    print(f"{n} measured seasons {years[0]}..{years[-1]}", flush=True)
    mn, va = load_all(years)
    rings, dist, centre = ring_index(RADII_KM)
    nring = len(RADII_KM)
    occ, channels, jmeta = jrc.load()

    early = list(range(WINDOW))
    late = list(range(n - WINDOW, n))
    # rolling windows for the trend line, one per start position
    starts = list(range(0, n - WINDOW + 1))

    def cum(mask):
        c = np.bincount(rings[mask], minlength=nring + 1)[:nring]
        return np.cumsum(c) * KM2

    swing, rolling, season_km2 = [], [], []
    for thr in measure.THRESHOLDS:
        cut = int(round(thr * 10000))
        fe, me = persistence(mn, va, early, cut)
        fl, ml = persistence(mn, va, late, cut)
        both = me & ml
        per_p = []
        for p in PERSISTENCE:
            w0, w1 = (fe >= p) & me, (fl >= p) & ml
            a = [cum(w0 & both), cum(w1 & both), cum(w0 & ~w1 & both),
                 cum(~w0 & w1 & both), cum(w0 & w1 & both)]
            per_p.append([[round(float(x), 3) for x in row] for row in a])
        swing.append(per_p)

        roll = []
        for s in starts:
            f, m = persistence(mn, va, list(range(s, s + WINDOW)), cut)
            roll.append([round(float(cum((f >= p) & m)[-1]), 2) for p in PERSISTENCE])
        rolling.append(roll)

        season_km2.append([round(float(cum(va[i] & (mn[i] > cut))[-1]), 2)
                           for i in range(n)])
        print(f"  threshold {thr:+.2f} done", flush=True)

    # how much of each season's water lies outside the JRC's 37-year envelope:
    # the direct measure of how much of a February is paddy rather than pond
    ever = occ >= jrc.EVER_PCT
    outside = []
    for i in range(n):
        w = va[i] & (mn[i] > 0) & (dist <= 30)
        outside.append(round(float((w & ~ever).sum() / max(w.sum(), 1)), 4))

    out = {
        "frame_wgs84": list(FRAME_WGS84), "epsg": 32646, "res_m": 30,
        "frame_km2": round(float(mn.shape[1] * mn.shape[2]) * KM2, 1),
        "centre_wgs84": list(measure.CENTRE_WGS84),
        "centre_utm": [round(c, 1) for c in centre],
        "years": years, "radii_km": list(RADII_KM),
        "thresholds": list(measure.THRESHOLDS),
        "default_threshold": measure.DEFAULT_THRESHOLD,
        "persistence": list(PERSISTENCE),
        "persistence_labels": list(PERSISTENCE_LABELS),
        "window_seasons": WINDOW,
        "early_window": [years[early[0]], years[early[-1]]],
        "late_window": [years[late[0]], years[late[-1]]],
        "rolling_labels": [[years[s], years[s + WINDOW - 1]] for s in starts],
        # swing[threshold][persistence][0..4][radius]
        #   0 was, 1 now, 2 lost, 3 gained, 4 kept   (km2, inside that radius)
        "swing": swing,
        # rolling[threshold][window][persistence] = km2 inside 30 km
        "rolling": rolling,
        "season_water_km2": season_km2,
        "season_outside_jrc_frac": outside,
        "jrc": jmeta,
        "scenes": {str(y): {"date": log[str(y)]["date"],
                            "platform": log[str(y)]["platform"],
                            "ids": log[str(y)]["ids"],
                            "cloudy_frac": log[str(y)]["cloudy_frac"],
                            "measured_frac": log[str(y)]["measured_frac"]}
                   for y in years},
        "skipped": {y: {"status": r["status"],
                        "dates_seen": r.get("dates_seen", []),
                        "tried_and_rejected": r.get("tried_and_rejected", [])}
                    for y, r in log.items() if r.get("status") != "ok"},
    }
    p = os.path.join(DATA, "dhaka-water.json")
    json.dump(out, open(p, "w"), separators=(",", ":"))
    print("wrote", p, round(os.path.getsize(p) / 1e6, 2), "MB")


if __name__ == "__main__":
    main()

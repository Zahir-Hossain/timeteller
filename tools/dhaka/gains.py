"""Date the arrival of the largest new permanent water bodies.

A block that was not persistent water in the 1990s window and is in the 2020s
window has arrived at some point in between. Running the same persistence
measure over every nine-season window and finding the first one in which more
than half of the body is already persistent water dates that arrival from the
imagery alone -- which is worth more here than a name, because this build has no
verified gazetteer and will not guess one.

Output: ``data/gains.json``.
"""
import json
import os

import numpy as np
from rasterio.warp import transform
from scipy import ndimage

from analyse import (PERSISTENCE, RADII_KM, WINDOW, load_all, measured_years,
                     persistence, ring_index)
from grid import PIXEL_M2, grid

HERE = os.path.dirname(os.path.abspath(__file__))
RULE_P = PERSISTENCE[4]        # 8 of 9 seasons: "near-permanent"
INSIDE_KM = 25.0
TOP = 4


def main():
    years, _ = measured_years()
    n = len(years)
    mn, va = load_all(years)
    tr, w, h = grid()
    _, dist, _ = ring_index(RADII_KM)

    fe, me = persistence(mn, va, list(range(WINDOW)), 0)
    fl, ml = persistence(mn, va, list(range(n - WINDOW, n)), 0)
    gain = (~((fe >= RULE_P) & me)) & ((fl >= RULE_P) & ml) & me & ml & (dist <= INSIDE_KM)
    lab, _ = ndimage.label(gain, ndimage.generate_binary_structure(2, 2))
    sz = np.bincount(lab.ravel())
    sz[0] = 0
    top = np.argsort(sz)[::-1][:TOP]
    cen = ndimage.center_of_mass(gain, lab, list(top))

    windows = [(s, s + WINDOW - 1) for s in range(0, n - WINDOW + 1)]
    shares = []
    for s, _e in windows:
        f, m = persistence(mn, va, list(range(s, s + WINDOW)), 0)
        shares.append((f >= RULE_P) & m)

    lon, lat = transform("EPSG:32646", "EPSG:4326",
                         [tr.c + tr.a * (c[1] + 0.5) for c in cen],
                         [tr.f + tr.e * (c[0] + 0.5) for c in cen])
    out = []
    for j, k in enumerate(top):
        if sz[k] == 0:
            continue
        m = lab == k
        series = [round(float((p & m).sum() / m.sum()), 3) for p in shares]
        first = next((i for i, v in enumerate(series) if v > 0.5), None)
        out.append({
            "ha": round(float(sz[k]) * PIXEL_M2 / 1e4),
            "lat": round(float(lat[j]), 4), "lon": round(float(lon[j]), 4),
            "km_from_centre": round(float(dist[int(cen[j][0]), int(cen[j][1])]), 1),
            "share_permanent": series,
            "windows": [[years[a], years[b]] for a, b in windows],
            "first_window_over_half":
                [years[windows[first][0]], years[windows[first][1]]] if first is not None else None,
        })
    json.dump({"rule_persistence": RULE_P, "rule_label": "8 of 9 seasons",
               "inside_km": INSIDE_KM, "bodies": out},
              open(os.path.join(HERE, "data", "gains.json"), "w"), indent=1)
    for b in out:
        print(f"{b['ha']:5.0f} ha  {b['lat']:.4f}N {b['lon']:.4f}E  "
              f"{b['km_from_centre']:.1f} km  first {b['first_window_over_half']}")


if __name__ == "__main__":
    main()

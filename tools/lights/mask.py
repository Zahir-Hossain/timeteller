"""Which cells are Bangladesh.

The frame is 316,790 km2 and Bangladesh is about 140,000 km2 of it, so without
a national mask every count in this chapter would be partly a count of
Kolkata, Tripura and northern Rakhine.  The mask is built once from the
geoBoundaries ADM0 outline and cached.

Source: geoBoundaries gbOpen BGD ADM0, boundary id BGD-ADM0-71232402, built
6 November 2026, released under **CC0 1.0** -- a public-domain dedication, so
redistributing the file in this repository is unambiguously allowed.  Its
derivation is a 2015 Wikimedia map, and the polygon's own area is
140,222 km2 against the 147,570 km2 Bangladesh reports as its territory.  The
page says that: this is a mask for counting cells, not an authority on where
the border runs, and nothing in the chapter depends on the border to better
than a cell.

A cell is inside the country if its CENTRE is inside the outline.  Testing
centres rather than any-overlap keeps the total close to the polygon's own
area; testing overlap would inflate the coast and every river island.

The point-in-polygon test is the standard even-odd ray crossing, run as a
vectorised scanline over each grid row, with island rings handled by parity so
a hole inside a polygon comes out as outside.  It is checked in
`test_lights.py` against the polygon's own geodesic area, computed
independently by the spherical-excess formula, and against four named places
whose coordinates are given as literals.
"""

from __future__ import annotations

import json
import os

import numpy as np

import grid

HERE = os.path.dirname(os.path.abspath(__file__))
GEOJSON = os.path.join(HERE, "bangladesh-adm0.geojson")
CACHE = os.path.join(HERE, "cache", "mask.npz")

BOUNDARY_ID = "BGD-ADM0-71232402"
BOUNDARY_LICENCE = "CC0 1.0"
POLYGON_AREA_KM2 = 140222.46      # geoBoundaries' own figure for this file
REPORTED_AREA_KM2 = 147570.0      # Bangladesh's reported territory, for contrast


def rings() -> list[np.ndarray]:
    """Every ring of the outline as an (n, 2) array of lon, lat."""
    with open(GEOJSON) as fh:
        gj = json.load(fh)
    feats = gj["features"]
    if len(feats) != 1:
        raise ValueError(f"expected one feature, found {len(feats)}")
    geom = feats[0]["geometry"]
    polys = ([geom["coordinates"]] if geom["type"] == "Polygon"
             else geom["coordinates"])
    out = []
    for poly in polys:
        for ring in poly:
            out.append(np.asarray(ring, dtype=np.float64))
    return out


def _ring_parity(rs: list[np.ndarray], lons: np.ndarray, lat: float) -> np.ndarray:
    """Even-odd crossing count for one latitude scanline, over all rings."""
    inside = np.zeros(lons.shape, dtype=bool)
    for r in rs:
        y0 = r[:-1, 1]
        y1 = r[1:, 1]
        x0 = r[:-1, 0]
        x1 = r[1:, 0]
        # Edges the scanline crosses: half-open in y so a vertex is counted once.
        hit = ((y0 <= lat) & (y1 > lat)) | ((y1 <= lat) & (y0 > lat))
        if not hit.any():
            continue
        t = (lat - y0[hit]) / (y1[hit] - y0[hit])
        xs = x0[hit] + t * (x1[hit] - x0[hit])
        # Count crossings strictly to the right of each test longitude.
        idx = np.searchsorted(np.sort(xs), lons, side="right")
        inside ^= ((len(xs) - idx) % 2 == 1)
    return inside


def build(force: bool = False) -> np.ndarray:
    if os.path.exists(CACHE) and not force:
        return np.load(CACHE)["mask"]
    rs = rings()
    lons = grid.DEG * (np.arange(grid.X0, grid.X1) + 0.5) - 180.0
    out = np.zeros((grid.HEIGHT, grid.WIDTH), dtype=bool)
    for j in range(grid.HEIGHT):
        lat = 90.0 - grid.DEG * (grid.Y0 + j + 0.5)
        out[j] = _ring_parity(rs, lons, lat)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    np.savez_compressed(CACHE, mask=out)
    return out


def masked_area_km2(mask: np.ndarray) -> float:
    return float((mask * grid.row_areas_km2()[:, None]).sum())


def geodesic_ring_area_km2() -> float:
    """Area of the outline by spherical excess, independent of the mask.

    Signed, so interior rings (holes) subtract.  Uses the authalic radius, so
    it is directly comparable with geoBoundaries' own figure.
    """
    R = 6371.0072  # authalic radius, km
    total = 0.0
    for r in rings():
        lam = np.radians(r[:, 0])
        phi = np.radians(r[:, 1])
        total += float(np.sum(
            (lam[1:] - lam[:-1]) * (2 + np.sin(phi[:-1]) + np.sin(phi[1:]))))
    return abs(total) * R * R / 2.0


if __name__ == "__main__":
    m = build(force=True)
    a = masked_area_km2(m)
    g = geodesic_ring_area_km2()
    print(f"mask        {int(m.sum()):,} of {m.size:,} cells "
          f"({m.mean()*100:.2f}% of the frame)")
    print(f"mask area   {a:,.0f} km2")
    print(f"ring area   {g:,.0f} km2  (spherical excess, independent)")
    print(f"published   {POLYGON_AREA_KM2:,.0f} km2  (geoBoundaries' own)")
    print(f"mask vs published  {100*(a/POLYGON_AREA_KM2-1):+.2f}%")
    print(f"ring vs published  {100*(g/POLYGON_AREA_KM2-1):+.2f}%")

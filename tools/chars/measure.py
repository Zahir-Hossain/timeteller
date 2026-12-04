"""Finding and measuring chars: land fully enclosed by the river.

A *char* is a sand or silt island in a braided river. In the Jamuna they are
built and destroyed by the river itself over a few seasons, and people farm and
live on them anyway. This module gives that a testable definition:

    a char is a connected patch of non-water that is entirely surrounded by the
    river, where "the river" is the largest connected body of water in the reach.

Everything that follows from that definition is deterministic. There is no
classifier and no hand-drawn polygon anywhere in it.
"""
import numpy as np
from scipy import ndimage

from grid import PIXEL_M2

# Water index. MNDWI = (green - SWIR1) / (green + SWIR1), Xu 2006. Chosen over
# NDWI because the Jamuna's suspended sediment load defeats NDWI against bright
# sand -- the same reason chapter one uses it.
WATER_T = 0.0

# Minimum char size, 10 ha. A 10 ha island is about 316 m across, which is ten
# Landsat pixels, so it is well clear of the mixed-pixel edge and of any
# plausible registration error between epochs. It is also about the smallest
# island that carries a settlement or a season's cropping. The count at 1 ha
# and at 50 ha is reported alongside it so the reader can see how much of the
# answer this one number decides.
MIN_HA = 10.0
ALT_HA = (1.0, 2.5, 5.0, 25.0, 50.0)

WATER_CONN = ndimage.generate_binary_structure(2, 2)  # 8-connectivity
LAND_CONN = ndimage.generate_binary_structure(2, 1)   # 4-connectivity


def mndwi(green, swir):
    den = green + swir
    with np.errstate(divide="ignore", invalid="ignore"):
        m = np.where(np.abs(den) > 1e-6, (green - swir) / den, np.nan)
    return m


def river_mask(green, swir, valid, threshold=WATER_T, corridor=None):
    """The largest connected water body in the reach.

    February in Bangladesh is full of ponds, fish farms and -- the one that
    matters -- several hundred square kilometres of deliberately flooded boro
    rice paddy. Taking the largest connected component removes the isolated
    ones without anything being picked by hand. It does not remove paddy that
    happens to touch the channel through a canal or a wet bund one pixel wide,
    and in four of the thirty-five dry seasons measured here it does not: the
    mask leaks out of the river and swallows the floodplain.

    ``corridor`` is the geographic answer to that. When given, water outside
    the corridor cannot join the river, so a one-pixel canal into a paddy
    block no longer propagates. See ``corridor.py`` for where the corridor
    comes from and what it cannot do.
    """
    m = mndwi(green, swir)
    water = (m > threshold) & valid & ~np.isnan(m)
    seedable = water if corridor is None else (water & corridor)
    lab, n = ndimage.label(seedable, structure=WATER_CONN)
    if n == 0:
        return np.zeros_like(water), water
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    return lab == sizes.argmax(), water


def leakage(river, water, corridor):
    """How far the detected channel escapes the river's historical corridor.

    ``outside_frac`` is the share of all detected water in the window that
    falls outside the corridor -- high in a wet February whether or not the
    channel itself leaked. ``river_outside_frac`` is the share of the channel
    that is outside, which should be near zero by construction and is reported
    so that the construction can be checked rather than assumed.
    ``touches_edge_frac`` is the share of the channel sitting on the corridor's
    outer boundary: if that is large the river has moved beyond where JRC saw
    it and the corridor is now clipping a real channel.
    """
    edge = corridor & ~ndimage.binary_erosion(
        corridor, structure=ndimage.generate_binary_structure(2, 1), iterations=2)
    w = max(int(water.sum()), 1)
    r = max(int(river.sum()), 1)
    return {"water_km2": round(float(water.sum()) * PIXEL_M2 / 1e6, 2),
            "water_in_corridor_km2": round(float((water & corridor).sum()) * PIXEL_M2 / 1e6, 2),
            "outside_frac": round(float((water & ~corridor).sum()) / w, 4),
            "river_outside_frac": round(float((river & ~corridor).sum()) / r, 4),
            "touches_edge_frac": round(float((river & edge).sum()) / r, 4)}


def chars(river, min_ha=MIN_HA):
    """Label the land parcels fully enclosed by the river.

    ``binary_fill_holes`` fills exactly those non-river regions that cannot
    reach the image border, which is the definition above. A parcel that
    touches the window edge can reach the border and is therefore never
    counted -- it is not known to be enclosed, which is a different thing from
    being known not to be.
    """
    filled = ndimage.binary_fill_holes(river)
    holes = filled & ~river
    lab, n = ndimage.label(holes, structure=LAND_CONN)
    if n == 0:
        return np.zeros_like(lab), []
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    keep = np.where(sizes * PIXEL_M2 / 1e4 >= min_ha)[0]
    out = np.zeros_like(lab)
    recs = []
    for new, old in enumerate(keep, start=1):
        sel = lab == old
        out[sel] = new
        ys, xs = np.nonzero(sel)
        recs.append({"id": int(new),
                     "px": int(sel.sum()),
                     "ha": round(float(sel.sum() * PIXEL_M2 / 1e4), 2),
                     "cy": float(ys.mean()), "cx": float(xs.mean()),
                     "y0": int(ys.min()), "y1": int(ys.max()),
                     "x0": int(xs.min()), "x1": int(xs.max())})
    return out, recs


def size_spectrum(river):
    """How many chars at each candidate minimum size, and their total area."""
    out = {}
    for ha in sorted(set(ALT_HA) | {MIN_HA}):
        lab, recs = chars(river, min_ha=ha)
        out[f"{ha:g}"] = {"n": len(recs),
                          "ha": round(sum(r["ha"] for r in recs), 1)}
    return out


def edge_touching(river):
    """Candidate chars the window edge cut, as a diagnostic.

    The river enters the window at the north edge and leaves at the south. A
    land parcel reaching one of those edges cannot be judged: its far shore
    may be just outside the frame. The test is exact rather than heuristic --
    close the frame by making the top and bottom rows water, fill holes again,
    and any parcel that becomes enclosed only because of that closure is a
    parcel the frame cut. The floodplain is not caught by this, because it also
    reaches the east and west edges and stays open.

    If this count is a large fraction of the char count, the frame and not the
    river is setting the answer.
    """
    base = ndimage.binary_fill_holes(river)
    closed = river.copy()
    closed[0, :] = True
    closed[-1, :] = True
    filled = ndimage.binary_fill_holes(closed)
    extra = filled & ~closed & ~(base & ~river)
    lab, n = ndimage.label(extra, structure=LAND_CONN)
    if n == 0:
        return {"n": 0, "ha": 0.0}
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    big = sizes[1:] * PIXEL_M2 / 1e4
    sel = big >= MIN_HA
    return {"n": int(sel.sum()), "ha": round(float(big[sel].sum()), 1)}


def survival(lab_a, recs_a, lab_b, frac=0.5):
    """Which chars of epoch A are still enclosed land in epoch B.

    A char survives if at least ``frac`` of its footprint is inside some char
    of epoch B. This is deliberately a test on the *ground*, not on identity:
    an island that halves in size and shifts 200 m is still the same ground
    being farmed, whereas a new island 3 km downstream is not that island come
    back.
    """
    b = lab_b > 0
    rows = []
    for r in recs_a:
        sel = lab_a == r["id"]
        overlap = float((sel & b).sum()) / float(sel.sum())
        rows.append({"id": r["id"], "ha": r["ha"],
                     "overlap": round(overlap, 4),
                     "survived": bool(overlap >= frac)})
    n = len(rows)
    s = sum(1 for x in rows if x["survived"])
    area = sum(x["ha"] for x in rows)
    area_s = sum(x["ha"] for x in rows if x["survived"])
    return {"n": n, "survived": s,
            "rate": round(s / n, 4) if n else None,
            "ha": round(area, 1), "ha_survived": round(area_s, 1),
            "area_rate": round(area_s / area, 4) if area else None,
            "chars": rows}

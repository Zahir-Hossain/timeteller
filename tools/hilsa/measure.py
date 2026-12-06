"""Turn the published reach limits into cells on the river, and count the days.

THE PROBLEM. A hilsa sanctuary is published as a river reach between two named
places -- "a 100 km stretch of the lower Meghna from Shatnol, Chandpur, to
Char Alexander, Laxmipur" -- plus a coordinate for each limit. It is not
published as a polygon. So the sanctuary's shape has to be CONSTRUCTED, and
the construction is a decision this file has to make and the page has to
disclose.

WHAT IS NOT DONE. A straight line between the two coordinates is not the
sanctuary: the Meghna between those points is nowhere near straight, and the
reach is 100 km of river against 90 km of straight line. A buffer around that
line is not the sanctuary either: it would take in land and miss the channel
wherever the river bends away.

WHAT IS DONE, in one sentence: the reach is the water you can get to from the
route between the two published limits without leaving the water.

    P              = the least-cost route from A to B
    reach(t, R)    = { c : water(c) and d_water(c, P) <= R }

where d is a least-cost distance with cost 1 per cell step inside water and
LAND_COST per cell step outside it. Two consequences, and they are the whole
reason for this form:

- Because the distance is measured THROUGH WATER, the full width of the
  channel is in -- three kilometres across the Meghna is three kilometres --
  while a fish pond two hundred metres away across a field is not, because
  reaching it means paying LAND_COST for every one of those metres. The water
  body's own connectivity does the discriminating, not a shape.
- Because land is expensive rather than forbidden, a single missing pixel in a
  narrow channel does not sever the reach. The Andharmanik is three or four
  cells wide at 30 m, and a hard land barrier would have made its two limits
  unreachable and the sanctuary empty. The route may cross a gap and pay for
  it, and this file REPORTS what fraction of each route ran over land, so a
  reach that had to leave the water says so.

WHAT WAS TRIED AND REJECTED, because the rejection is the interesting part.
The first construction was an ellipse in the water metric: every water cell
with d(A,c) + d(c,B) <= (1+tol) * d(A,B). It follows the right channels -- the
map of it was correct in outline -- but an ellipse's half-width grows as
sqrt(slack * length), so at tol=0.05 the Meghna's was 20 km and the
Andharmanik's 6 km. The Andharmanik is a river a few hundred metres wide, and
the ellipse returned 162 km2 of it: the river plus every tidal flat and
aquaculture pond in a 41 x 13 km lobe around it. The shape was not wrong about
where the river is. It was wrong about what a river is.

THE INDEPENDENT CHECK. The construction is never told the published length.
So the along-water distance it measures between the two limits can be compared
against the length the law states: 100 km, 90 km, 100 km, 40 km. Agreement is
evidence that the right channel was followed; disagreement would mean it was
not. That comparison is the validation in validate(), not a tuning target.

THE PADMA IS DIFFERENT. Its source publishes FOUR corner points, not two
limits, so it is not a reach between two places -- it is a quadrilateral. It
is constructed as the convex hull of those four points intersected with water.
Mixing the two methods would be wrong; the page names which method each
sanctuary used.
"""
import json
import os

import numpy as np
from scipy import ndimage
from skimage.graph import MCP_Geometric

import fetch
import grid
import sanctuaries as S

THRESHOLDS = [-0.20, -0.15, -0.10, -0.05, 0.00, 0.05, 0.10, 0.15]
DEFAULT_THRESHOLD = -0.10
# How far from the route a cell may be, measured through water, and still be
# part of the reach. A disclosed knob: the page hands it to the reader.
RADII_KM = [2.0, 4.0, 6.0, 10.0]
DEFAULT_RADIUS_KM = 6.0
# A land step costs 60 water steps, so 200 m of field is 12 km of water: a
# pond beside the river is excluded, the far bank of the Meghna is not.
LAND_COST = 60.0
SNAP_MAX_KM = 3.0           # how far a published limit may be from any water
END_CUT = True              # see reach_cells; mostly implied by the corridor
CELL_KM = grid.RES / 1000.0
CELL_KM2 = CELL_KM * CELL_KM


def water_mask(m, thr):
    """Water at a threshold. NaN (invalid) is not water."""
    return np.nan_to_num(m, nan=-9.0) > thr


def _crop(points, nrow, ncol, margin_km=12.0):
    """A generous box around a sanctuary's limits, so the least-cost search is
    not run over all 23 million cells of the frame for a 40 km river."""
    rc = [grid.lonlat_to_cell(lon, lat) for _, lon, lat in points]
    rs = [r for r, _ in rc]; cs = [c for _, c in rc]
    span = max(max(rs) - min(rs), max(cs) - min(cs)) * CELL_KM
    mg = int(max(margin_km, 0.25 * span) / CELL_KM)
    r0 = max(0, min(rs) - mg); r1 = min(nrow, max(rs) + mg + 1)
    c0 = max(0, min(cs) - mg); c1 = min(ncol, max(cs) + mg + 1)
    return r0, c0, r1, c1


def _snap(water, r, c):
    """Nearest water cell to a published limit, and how far away it was.

    The limits are places on the bank -- a ferry ghat, a mosque, a point -- so
    none of them is expected to land on a water cell. The snap distance is
    reported for every one of them.
    """
    if water[r, c]:
        return (r, c), 0.0
    # distance transform of the complement gives, for each cell, the distance
    # to the nearest water cell, and the index of it
    idx = ndimage.distance_transform_edt(~water, return_distances=False,
                                         return_indices=True)
    rr, cc = int(idx[0][r, c]), int(idx[1][r, c])
    d = float(np.hypot(rr - r, cc - c) * CELL_KM)
    return (rr, cc), d


def _dist_from(cost, seed):
    mcp = MCP_Geometric(cost, fully_connected=True)
    d, _ = mcp.find_costs([seed])
    return d


def reach_cells(water, sanc, radius_km):
    """Cells of one sanctuary, by the method its source's form implies."""
    nrow, ncol = water.shape
    r0, c0, r1, c1 = _crop(sanc["points"], nrow, ncol)
    sub = water[r0:r1, c0:c1]
    info = dict(key=sanc["key"], method=sanc["geometry"], crop=[r0, c0, r1, c1])

    if sanc["geometry"] == "polygon":
        from matplotlib.path import Path
        from scipy.spatial import ConvexHull
        pts = [grid.lonlat_to_cell(lon, lat) for _, lon, lat in sanc["points"]]
        pts = np.array([(c - c0, r - r0) for r, c in pts], float)
        h = ConvexHull(pts)
        poly = Path(pts[h.vertices])
        yy, xx = np.mgrid[0:sub.shape[0], 0:sub.shape[1]]
        inside = poly.contains_points(
            np.column_stack([xx.ravel(), yy.ravel()])).reshape(sub.shape)
        sel = inside & sub
        info.update(hull_cells=int(inside.sum()), land_fraction_on_route=None,
                    along_water_km=None, snap_km=[0.0] * len(sanc["points"]))
    else:
        a, b = sanc["points"][0], sanc["points"][1]
        ra, ca = grid.lonlat_to_cell(a[1], a[2])
        rb, cb = grid.lonlat_to_cell(b[1], b[2])
        sa, da = _snap(sub, ra - r0, ca - c0)
        sb, db = _snap(sub, rb - r0, cb - c0)
        cost = np.where(sub, 1.0, LAND_COST)
        # the single least-cost route between the two published limits
        mcp = MCP_Geometric(cost, fully_connected=True)
        dA, _ = mcp.find_costs([sa])
        dAB = float(dA[sb])
        route = np.array(mcp.traceback(sb))          # (n, 2) cells, A -> B
        land_on_route = int((~sub[route[:, 0], route[:, 1]]).sum())

        # The length of the reach is the length of that polyline, NOT the
        # cumulative least-cost value. find_costs integrates the COST array
        # along the path, so every land cell the route crosses adds LAND_COST
        # to a number that is then read as a distance: the Meghna's route
        # crosses about a kilometre of land and its cost came out at 163 km
        # against a true path length of 100 km. The two agree exactly for the
        # Andharmanik, whose route never leaves the water, which is what
        # exposed it. The cost field is the right thing to search with and the
        # wrong thing to measure with.
        length_km = float(np.hypot(*(np.diff(route, axis=0).T)).sum()) * CELL_KM

        # everything within radius_km OF THAT ROUTE, measured through water
        mcp2 = MCP_Geometric(cost, fully_connected=True)
        dP, _ = mcp2.find_costs([tuple(p) for p in route])
        sel = sub & (dP <= radius_km / CELL_KM)

        # Cut the reach off at each published limit. Without a cut the
        # corridor runs on past the limit into whatever water is there -- at
        # the Andharmanik, whose downstream limit IS the Bay of Bengal, that
        # was 180 km2 of sea.
        #
        # The cut is a distance test, not a direction. For a cell inside the
        # reach d(A,c) + d(c,B) is about d(A,B); for a cell a distance t
        # BEYOND either limit it is about d(A,B) + 2t. So requiring
        #
        #     d(A,c) + d(c,B) <= d(A,B) + 2R
        #
        # stops the reach R past each limit, which is the same R that bounds
        # it sideways. On its own this is the fat ellipse rejected above --
        # its half-width is sqrt(R*L), 20 km for the Meghna -- but intersected
        # with the corridor it does nothing except cut the ends, and it needs
        # no free parameter of its own.
        #
        # It is MOSTLY REDUNDANT, and that is worth saying plainly rather than
        # letting it look load-bearing. A cell a distance t beyond a limit has
        # its nearest route point AT that limit, so its dP is also about t and
        # the corridor test already excludes it. What this adds is the
        # guarantee itself -- the bound survives a change to the corridor
        # metric -- and the assertion below, which is the part that earns its
        # place: it is what would catch a cut pointing the wrong way, which is
        # exactly the defect that was here before.
        #
        # WHAT THIS REPLACED, because the replacement was not cosmetic. The
        # first cut was a half-plane square across the channel, with its
        # direction taken from the route's first and last kilometre. A heading
        # estimated from 1 km of a 100 km route is noise, and at two of the
        # four water thresholds it pointed the wrong way and guillotined the
        # Meghna from 455 km2 to 23. It was caught because protected area was
        # not monotone in the threshold: a looser threshold found MORE water
        # and LESS sanctuary, which is not a direction the world moves in.
        if END_CUT:
            dB, _ = MCP_Geometric(cost, fully_connected=True).find_costs([sb])
            sel &= (dA + dB) <= dAB + 2.0 * radius_km / CELL_KM
            # The route itself must survive its own cut. If it does not, the
            # construction is wrong and silence would hide it.
            assert sel[route[:, 0], route[:, 1]][sub[route[:, 0], route[:, 1]]].all(), \
                f"{sanc['key']}: the cut removed part of its own route"

        info.update(along_water_km=length_km,
                    cost_distance_km=float(dA[sb]) * CELL_KM,
                    route_cells=int(len(route)),
                    land_fraction_on_route=land_on_route / len(route),
                    snap_km=[da, db],
                    snap_exceeded=[da > SNAP_MAX_KM, db > SNAP_MAX_KM])

    out = np.zeros_like(water)
    out[r0:r1, c0:c1] = sel
    info.update(cells=int(sel.sum()), area_km2=float(sel.sum()) * CELL_KM2)
    if info.get("along_water_km"):
        info["mean_width_km"] = info["area_km2"] / info["along_water_km"]
    return out, info


def measure(d=None, thr=DEFAULT_THRESHOLD, radius_km=DEFAULT_RADIUS_KM, verbose=True):
    d = d or fetch.load(verbose=verbose)
    m = fetch.mndwi(d)
    water = water_mask(m, thr)
    nrow, ncol = water.shape
    # 0 = water in frame but in no sanctuary; 1..N = that sanctuary
    label = np.zeros((nrow, ncol), np.uint8)
    infos = [None] * len(S.SANCTUARIES)
    # A sanctuary published AS a polygon is drawn before one whose shape had to
    # be constructed, so where the two forms overlap the published shape wins.
    order = sorted(range(len(S.SANCTUARIES)),
                   key=lambda i: 0 if S.SANCTUARIES[i]["geometry"] == "polygon" else 1)
    for i0 in order:
        i, sanc = i0 + 1, S.SANCTUARIES[i0]
        sel, info = reach_cells(water, sanc, radius_km)
        # whoever is drawn first wins an overlap; report how much was contested
        contested = int((sel & (label > 0)).sum())
        info["contested_cells"] = contested
        label[sel & (label == 0)] = i
        info["assigned_cells"] = int((label == i).sum())
        infos[i0] = info
        if verbose:
            aw = info.get("along_water_km")
            print(f"  {sanc['key']:12s} {info['method']:7s} "
                  f"cells {info['cells']:8,} = {info['area_km2']:7.1f} km2  "
                  + (f"along water {aw:6.1f} km vs published {sanc['length_km']:3d} km, "
                     f"mean width {info['mean_width_km']:4.1f} km  "
                     if aw else "hull method                                 ")
                  + f"contested {contested}")
    return dict(water=water, label=label, infos=infos, thr=thr,
                radius_km=radius_km, valid=d["valid"])


def closure_profile(year=2025):
    """For each sanctuary index, the days of the year it is closed."""
    n = 366 if (year % 4 == 0 and (year % 100 or year % 400 == 0)) else 365
    prof = []
    for sanc in S.SANCTUARIES:
        days = [d for d in range(1, n + 1)
                if any(S.day_in_window(d, a, b, year) for a, b in sanc["windows"])]
        prof.append(days)
    return prof, n


if __name__ == "__main__":
    r = measure()
    print(f"\nwater at MNDWI > {r['thr']}: {r['water'].sum():,} cells = "
          f"{r['water'].sum()*CELL_KM2:,.0f} km2")
    print(f"in a sanctuary: {(r['label']>0).sum():,} cells = "
          f"{(r['label']>0).sum()*CELL_KM2:,.0f} km2 "
          f"({(r['label']>0).sum()/max(r['water'].sum(),1)*100:.1f}% of the frame's water)")

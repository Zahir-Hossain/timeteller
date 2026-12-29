"""The river on TimeTeller's front page: 35 dry seasons of the Jamuna, as flow.

What is MEASURED here is the channel: each year's river mask is chapter four's
own, read from the committed cache by chapter four's own functions, at its
published threshold. Which cells are water, and which land the water encloses,
are that chapter's numbers and nothing else.

What is MODELLED is the direction the strokes point. Nobody measured it, and
the page says so. Water is taken to enter where the river crosses the north
edge of the window and leave where it crosses the south edge -- the Jamuna runs
south -- and between the two the direction is the gradient of a potential that
satisfies Laplace's equation inside that year's channels with no flow through
the banks. That is the direction water would take through a channel of uniform
depth with this plan shape. It is not a velocity: depth is not known, so SPEED
is not claimed at all and the page draws every stroke at the same pace.

A stretch of water with no route to both edges -- a cut-off arm -- has no
gradient, so it is drawn as water with no strokes, which is the honest answer.

One byte per 120 m cell per year:
    0          land outside the river
    1          land the river encloses that year (a char, chapter four's sense)
    2          water with no through-flow
    3 .. 255   through-flowing water, 253 directions round the circle

    python3 tools/home/build_flow.py
"""
import json
import os
import sys
import zlib

import numpy as np
from scipy import ndimage, sparse
from scipy.sparse.linalg import spsolve

HERE = os.path.dirname(os.path.abspath(__file__))
CHARS = os.path.join(HERE, "..", "chars")
sys.path.insert(0, CHARS)
import analyse                                                     # noqa: E402
import corridor as corridor_mod                                    # noqa: E402
import measure                                                     # noqa: E402

DATA = os.path.join(HERE, "data")
SOLVE = 2           # solve at 60 m, so a one-pixel channel still connects
OUT = 4             # publish at 120 m
NDIR = 253


def block(a, k, how):
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    b = a[:h, :w].reshape(h // k, k, w // k, k)
    return b.any((1, 3)) if how == "any" else b.mean((1, 3))


def through_flow(river):
    """(vx, vy, mask): direction in (east, south) cells, where water runs through.

    Nodes are river cells of the component(s) touching both the first and the
    last row. Head 1 on the first row, 0 on the last, no flux through banks.
    """
    lab, _ = ndimage.label(river, np.ones((3, 3), int))
    keep = np.intersect1d(np.unique(lab[0][lab[0] > 0]), np.unique(lab[-1][lab[-1] > 0]))
    m = np.isin(lab, keep) & river
    vx = np.zeros(river.shape); vy = np.zeros(river.shape)
    if not m.any():
        return vx, vy, m
    idx = -np.ones(m.shape, int); idx[m] = np.arange(m.sum())
    n = int(m.sum())
    rows, cols, vals = [], [], []
    diag = np.zeros(n)
    # 8-neighbour conductances: diagonals matter, because the river mask itself
    # is 8-connected and a purely 4-neighbour solve would dam it.
    for dy, dx, c in ((0, 1, 1.0), (1, 0, 1.0), (1, 1, 0.5), (1, -1, 0.5)):
        a = idx[:m.shape[0] - dy, max(0, -dx):m.shape[1] - max(0, dx)]
        b = idx[dy:, max(0, dx):m.shape[1] + min(0, dx)]
        ok = (a >= 0) & (b >= 0)
        i, j = a[ok], b[ok]
        rows += [i, j]; cols += [j, i]; vals += [np.full(i.size, -c)] * 2
        np.add.at(diag, i, c); np.add.at(diag, j, c)
    top, bot = idx[0][m[0]], idx[-1][m[-1]]
    fixed = np.zeros(n, bool); fixed[top] = True; fixed[bot] = True
    L = sparse.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), (n, n)) \
        + sparse.diags(diag)
    head = np.zeros(n); head[top] = 1.0
    free = ~fixed
    head[free] = spsolve(L[free][:, free].tocsc(), -(L[free][:, fixed] @ head[fixed]))
    H = np.full(m.shape, np.nan); H[m] = head
    for dy, dx, c in ((0, 1, 1), (0, -1, 1), (1, 0, 1), (-1, 0, 1),
                      (1, 1, .5), (1, -1, .5), (-1, 1, .5), (-1, -1, .5)):
        nb = np.full(m.shape, np.nan)
        ys = slice(max(0, -dy), m.shape[0] - max(0, dy)); yd = slice(max(0, dy), m.shape[0] + min(0, dy))
        xs = slice(max(0, -dx), m.shape[1] - max(0, dx)); xd = slice(max(0, dx), m.shape[1] + min(0, dx))
        nb[ys, xs] = H[yd, xd]
        q = np.nan_to_num((H - nb) * c)
        s = np.hypot(dy, dx)
        vx += q * dx / s; vy += q * dy / s
    return vx, vy, m


def encode(river, islands, vx, vy, through):
    k = OUT // SOLVE
    wat = block(river, OUT, "mean") >= 0.5
    # a channel narrower than half a cell is still a channel
    wat |= block(ndimage.binary_opening(river, np.ones((2, 2))), OUT, "mean") >= 0.35
    isl = block(islands, OUT, "mean") >= 0.5
    # sum the flux, not the unit vector: the bigger channel in a cell wins
    def add(a):
        h, w = a.shape[0] // k * k, a.shape[1] // k * k
        return a[:h, :w].reshape(h // k, k, w // k, k).sum((1, 3))
    fx, fy = add(vx), add(vy)
    # smooth directions slightly along the water so strokes do not jitter
    w = add(through.astype(float))
    sx, sy = (ndimage.gaussian_filter(f / np.maximum(np.hypot(fx, fy), 1e-30) * (w > 0), 1.0) for f in (fx, fy))
    out = np.zeros(wat.shape, np.uint8)
    out[isl & ~wat] = 1
    out[wat] = 2
    run = wat & (w > 0) & (np.hypot(sx, sy) > 1e-6)
    ang = np.arctan2(sy, sx) % (2 * np.pi)
    out[run] = 3 + np.minimum((ang[run] / (2 * np.pi) * NDIR).astype(int), NDIR - 1)
    return out


def main():
    d = json.load(open(os.path.join(CHARS, "data", "chars.json")))
    cor = corridor_mod.load()
    layers, meta, texture, count = [], [], None, None
    for e in d["epochs"]:
        y = e["year"]
        m, valid = analyse.load(y)[:2]
        river = analyse.river_from_mndwi(m, valid, d["water_threshold"])
        if isinstance(river, tuple):
            river = river[0]
        lab, recs = measure.chars(river)[:2]
        got = river.sum() * 900 / 1e6
        # The front page must be showing chapter four's river, not a cousin.
        assert abs(got - e["river_km2"]) < 0.01, (y, got, e["river_km2"])
        vx, vy, thr = through_flow(block(river, SOLVE, "any"))
        L = encode(river, lab > 0, vx, vy, thr)
        layers.append(L)
        meta.append({"year": y, "date": e["date"], "river_km2": round(e["river_km2"], 1),
                     "n_chars": e["n_chars"], "flowing": round(float((L > 2).sum() / max((L > 1).sum(), 1)), 3)})
        print(y, L.shape, f"river {got:.1f} km2, {100 * meta[-1]['flowing']:.0f}% of drawn water runs through", flush=True)
        a = np.where(valid & ~river, m / 10000.0 if np.abs(m).max() > 10 else m, np.nan)
        texture = np.nansum([np.zeros_like(a) if texture is None else texture, a], 0)
        count = (0 if count is None else count) + np.isfinite(a)
    tex = texture / np.maximum(count, 1)
    np.save(os.path.join(DATA, "texture.npy"), tex.astype(np.float32))
    cube = np.stack(layers)
    raw = cube.tobytes()
    open(os.path.join(DATA, "flow.z"), "wb").write(zlib.compress(raw, 9))
    json.dump({"w": cube.shape[2], "h": cube.shape[1], "cell_m": 30 * OUT, "ndir": NDIR, "epochs": meta},
              open(os.path.join(DATA, "flow.json"), "w"), indent=1)
    print(cube.shape, "raw", len(raw), "deflated", os.path.getsize(os.path.join(DATA, "flow.z")))


if __name__ == "__main__":
    main()

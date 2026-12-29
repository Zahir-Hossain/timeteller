#!/usr/bin/env python3
"""Crop each captured chapter frame to its subject and encode it for the index.

Pairs with tools/posters/capture.cjs. Capture writes full-size PNGs of each
chapter's canvas with the page's own overlays hidden; this crops each one to
the ink, pads it, squares it to 16:10 and writes assets/posters/<chapter>.webp.

The crop box is measured rather than guessed: the page colour is taken from the
frame's border, "ink" is every pixel clearly unlike it, and the box is the
0.5th to 99.5th percentile of those pixels so a few stray antialiased pixels
cannot set it.

Run: python3 tools/posters/crop.py [indir] [outdir]
"""
import os, sys
import numpy as np
from PIL import Image

IN  = sys.argv[1] if len(sys.argv) > 1 else '/tmp/posters'
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'assets', 'posters')
AR, W, H = 16 / 10, 800, 500

os.makedirs(OUT, exist_ok=True)
names = sorted(f[:-4] for f in os.listdir(IN) if f.endswith('.png'))
if not names:
    sys.exit(f"no PNGs in {IN}; run tools/posters/capture.cjs first")

for n in names:
    im = Image.open(os.path.join(IN, n + '.png')).convert('RGB')
    a = np.asarray(im).astype(np.int16)
    Hh, Ww, _ = a.shape
    border = np.concatenate([a[:6].reshape(-1, 3), a[-6:].reshape(-1, 3),
                             a[:, :6].reshape(-1, 3), a[:, -6:].reshape(-1, 3)])
    page = np.median(border, axis=0)
    ys, xs = np.where(np.abs(a - page).sum(axis=2) > 60)
    if len(xs) < 500:
        x0, y0, x1, y1 = 0, 0, Ww, Hh
    else:
        x0, x1 = int(np.percentile(xs, 0.5)), int(np.percentile(xs, 99.5))
        y0, y1 = int(np.percentile(ys, 0.5)), int(np.percentile(ys, 99.5))
    pad = int(0.06 * max(x1 - x0, y1 - y0))
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    cw, ch = x1 - x0, y1 - y0
    if cw / ch < AR: cw = ch * AR
    else:            ch = cw / AR
    cw, ch = min(cw, Ww), min(ch, Hh)
    if cw / ch < AR: cw = ch * AR
    else:            ch = cw / AR
    x0 = int(max(0, min(Ww - cw, cx - cw / 2)))
    y0 = int(max(0, min(Hh - ch, cy - ch / 2)))
    crop = im.crop((x0, y0, int(x0 + cw), int(y0 + ch))).resize((W, H), Image.LANCZOS)
    dst = os.path.join(OUT, n + '.webp')
    crop.save(dst, 'WEBP', quality=82, method=6)
    print(f"  {n:13s} ink {int(cw)}x{int(ch)} -> {W}x{H}  {os.path.getsize(dst)//1024} kB")

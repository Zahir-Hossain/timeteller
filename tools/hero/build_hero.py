#!/usr/bin/env python3
"""Build the index hero's data from the committed night-lights measurement.

The hero draws the same record chapter seven draws: VIIRS Day/Night Band
radiance over Bangladesh, one frame per January from 2012 to 2026. Nothing is
invented here and nothing is re-measured -- this reads tools/lights/data and
re-packs it into a form an index page can load in one request.

Why PNG rather than the raw .bin: marks.bin is 1.93 MB of per-mark year planes.
The same numbers laid back onto their own grid and PNG-compressed are a fraction
of that, because most of the frame is dark and PNG is very good at dark. The
decode is free in a browser.

Output:
  assets/hero/lights.png   354 x (455*15) greyscale, one 455-row band per year
  assets/hero/mask.png     354 x 455 greyscale, 255 where a mark exists
  assets/hero/lights.json  the grid, the years, and what the numbers mean

Run: python3 tools/hero/build_hero.py
"""
import json, os, struct, sys
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC  = os.path.join(ROOT, 'tools', 'lights', 'data')
OUT  = os.path.join(ROOT, 'assets', 'hero')

meta = json.load(open(os.path.join(SRC, 'lights.json')))
m    = meta['marks']
N    = m['count']
ROWS, COLS = m['block_rows'], m['block_cols']
YEARS = m['satellites']['snpp']
NY = len(YEARS)

raw = open(os.path.join(SRC, 'marks.bin'), 'rb').read()
expect = N * (2 + 2 + NY + len(m['satellites']['noaa20']))
if len(raw) != expect:
    sys.exit(f"marks.bin is {len(raw)} bytes, layout {m['layout']} implies {expect}")

off = 0
# Measured, not assumed: ii runs 0..353 and jj runs 0..454, so ii is the
# COLUMN and jj is the ROW. The guard below caught this the first time round.
ii = struct.unpack_from(f'<{N}H', raw, off); off += 2 * N   # column
jj = struct.unpack_from(f'<{N}H', raw, off); off += 2 * N   # row
planes = []
for _ in range(NY):
    planes.append(raw[off:off + N]); off += N

# Every mark must land inside the declared grid, or the hero would silently
# draw a country with holes in it.
if max(ii) >= COLS or max(jj) >= ROWS:
    sys.exit(f"index out of grid: ii max {max(ii)} of {COLS} cols, jj max {max(jj)} of {ROWS} rows")

os.makedirs(OUT, exist_ok=True)

stack = Image.new('L', (COLS, ROWS * NY), 0)
for y in range(NY):
    band = Image.new('L', (COLS, ROWS), 0)
    px = band.load()
    p = planes[y]
    for k in range(N):
        px[ii[k], jj[k]] = p[k]
    stack.paste(band, (0, y * ROWS))
stack.save(os.path.join(OUT, 'lights.png'), optimize=True)

mask = Image.new('L', (COLS, ROWS), 0)
mp = mask.load()
for k in range(N):
    mp[ii[k], jj[k]] = 255
mask.save(os.path.join(OUT, 'mask.png'), optimize=True)

json.dump({
    'source': 'tools/lights/data/marks.bin, repacked by tools/hero/build_hero.py',
    'product': meta['product']['snpp'],
    'service': meta['product']['service'],
    'units': meta['product']['units'],
    'marks': N, 'rows': ROWS, 'cols': COLS,
    'years': YEARS,
    'block_km': m['block_km'],
    'lon_range': m['lon_range'], 'lat_range': m['lat_range'],
    'window': 'nights of 1 January to 15 February, moon-screened; see chapters/lights/',
    'means': 'grey is the published VIIRS colour-map index, not a radiance in nW/(cm^2 sr)',
}, open(os.path.join(OUT, 'lights.json'), 'w'), indent=1)

for f in ('lights.png', 'mask.png', 'lights.json'):
    print(f"  {f:12s} {os.path.getsize(os.path.join(OUT, f)) // 1024:5d} kB")
print(f"  {N} marks, {ROWS}x{COLS} grid, {NY} years {YEARS[0]}-{YEARS[-1]}")

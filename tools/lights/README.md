# tools/lights — the night-lights pipeline

Chapter seven. Fifteen Januaries of the VIIRS Day/Night Band over Bangladesh,
read on two satellites, against the country's own record of who had
electricity.

## Run it

```bash
pip install numpy pillow
python3 fetch.py             # Suomi NPP, 2012-2026   (~2 min, 177 nights)
python3 fetch.py noaa20      # NOAA-20,   2019-2026   (~1 min,  95 nights)
python3 mask.py              # the national mask
python3 analyse.py           # data/lights.json and data/marks.bin
python3 build_page.py        # chapters/lights/index.html
```

Checks:

```bash
python3 test_lights.py             # 62 with the cache, 54 without
python3 test_lights.py --control   # 7 negative controls
node verify_page.cjs               # 43 page checks at 390, 700 and 1440 px
node verify_page.cjs --control=box-camera     # and five page controls
```

`cache/` is not in the repository — 23 MB of float arrays, rebuildable from a
public service in about five minutes. Without it the unit suite runs
everything that does not need imagery and prints, by name, the checks that did
not run.

## The files

| File | What |
|---|---|
| `cmap.py` | Inverts the colour map GIBS publishes: 180 radiance intervals, grey increasing with radiance. A pixel is known to an **interval**, not a point. |
| `grid.py` | The GIBS level-7 geographic grid and the Bangladesh frame. One grid for every epoch, so nothing is ever reprojected or resampled. |
| `dates.py` | Which nights, and why those: a fixed 1 Jan – 15 Feb window, nights under 30% lunar illumination, per-cell median. |
| `mask.py` | geoBoundaries ADM0, CC0. Cell centres, not any-overlap. |
| `fetch.py` | Reads tiles, inverts grey to radiance, takes the median. A tile that will not fetch is a **failure**, never a dark tile. |
| `analyse.py` | The measurement, and the two-satellite instrument check. |
| `reference.py` | The World Bank access series and the Kyba et al. quotations, with provenance. |
| `build_page.py` | Assembles the page. Every number in the prose is read from `data/lights.json`. |

## What the chapter claims, and what the checks enforce

The claim is an ordering, and `test_lights.py` section G asserts it directly:
by 2021 Bangladesh's electricity access had made **99%** of its total rise and
the lit area only **17%** of its. Most of the light arrived after the country
was already connected.

The second claim is that one satellite cannot settle the size of that rise.
On a fixed set of 3,635 cells bright on both satellites in 2019, Suomi NPP
reads **8.3%** brighter than NOAA-20 by 2026, having matched it to 0.1% in
2019. That is a lower bound: the brighter sensor has more cells in the open
top bin, which are recorded at the bin's lower edge.

## Traps, recorded

- **Reading the canvas after the frame returns gives undefined contents.** It
  does not error — it returns a full frame of nothing, which measures as 100%
  coverage and *passes* a "does the object fill the frame" check on a page that
  is mostly empty. `verify_page.cjs` reads pixels inside the wrapped draw call.
- **Fitting the camera to a bounding box leaves a blob small.** Bangladesh
  filled 54% of the width at 1440 px because an empty corner of the box set the
  distance. Fitting the convex hull of the blocks took it to 85%.
- **The arrival path hides the height path.** A block appearing in the year it
  is first lit already changes the picture, so every behavioural check passed a
  control that froze the radiance upload outright. The ink count catches it:
  +0.28% to +0.79% across the record with heights, −0.08% to −0.13% without.
- **The background is the floor, and it moves.** Suomi NPP's dark-land 20th
  percentile wanders between 0.05 and 0.35 nW/(cm²·sr). At a 0.5 nW threshold
  Bangladesh appears to lose a third of its lit area in a single year. There is
  no threshold below 2 nW on the page for that reason.
- **A loose tolerance is a check that is not checking.** D1 allowed 1% when the
  data agrees to 0.01%, and a control that dilated the mask by one cell moved
  it 0.83% and slipped straight through.

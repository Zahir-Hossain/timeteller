# The Sundarbans pipeline

Measures how often each 30 m cell of the eastern Sundarbans is water, for eight
five-year epochs from 1988 to 2026, and builds the chapter page at
`chapters/sundarbans/index.html`.

The quantity is **water occurrence**, not a shoreline. On a tidal coast a single
image gives the edge at one unknown tide stage, and in the Sundarbans the
intertidal flats are kilometres wide: two cloud-free Landsat 5 images of this
window seven weeks apart in 1995 disagree about **763 km²**, which is 16.7 times
the whole 38-year net change. So an epoch is seven scenes spread over five
years, and what is measured is the share of those observations in which a cell
was water.

## Running it

```bash
pip install rasterio scipy --break-system-packages

python3 tools/sundarbans/run.py --unfiltered   # pass 1: every clear scene
python3 tools/sundarbans/reference.py          # reference land and water masks
python3 tools/sundarbans/quality.py            # judge all 163 candidate scenes
python3 tools/sundarbans/run.py --force        # pass 2: the clean scenes only
python3 tools/sundarbans/analyse.py            # measure, write data/
python3 tools/sundarbans/build_page.py         # assemble the page
```

`cache/reference.npz` and `cache/quality.json` are committed, so passes 2 and 3
reproduce without pass 1. Nothing needs a key: Planetary Computer signs asset
hrefs with a short-lived token fetched at run time.

Pass 1 exists so that the reference masks are never derived from a cache the
quality guard has already pruned. That circle is bounded and documented in
`reference.py`: a pixel joins the reference only if six of the eight epochs
agree about it, and no epoch holds more than one or two bad scenes.

## Checking it

```bash
python3 tools/sundarbans/test_sundarbans.py              # 22 checks
python3 tools/sundarbans/test_sundarbans.py --controls   # break it nine ways
node    tools/sundarbans/verify_page.cjs                 # 32 checks on the page
node    tools/sundarbans/verify_page.cjs --control       # break the page five ways
node    tools/contrast-chapters.cjs sundarbans           # WCAG AA, three widths
```

The control runs are the point. They break the measurement, or the page, in a
specific way and report **which checks the break does not fail** — because a
check that passes against a broken pipeline is not evidence that the pipeline
works. Two checks were found worthless that way and rewritten:

* `T13` took the observation floor from `analyse.OBS_FLOOR`, so lowering the
  floor to 1 did not fail it. It now writes the floor as a literal.
* `P14` ("the same state twice is the same picture") failed on a correct page,
  because `prefers-reduced-motion` was emulated *after* load and the page reads
  it once at start. The camera went on rocking, so every pair of screenshots
  differed — which also made `P12` pass for the wrong reason.

## The files

| file | what it does |
|---|---|
| `grid.py` | the fixed 30 m grid, snapped to Landsat's own global grid |
| `fetch.py` | scene selection, the SLC-off ordering, and windowed reads |
| `reference.py` | reference land and water, used only to judge scenes |
| `quality.py` | the scene quality register and the 5% limit |
| `run.py` | accumulate water and observation counts per epoch |
| `analyse.py` | measure every setting at 30 m and write `data/` |
| `build_page.py` | assemble the page; asserts the claims its prose makes |
| `page/` | the template, the WebGL 2 shaders and the renderer |
| `test_sundarbans.py` | synthetic checks and their negative controls |
| `verify_page.cjs` | rendered-page checks and their negative controls |

## Things that cost time to learn

* **Cloud metadata does not catch haze.** Ten of 163 cloud-free scenes report
  between 14.5% and 80.5% of *known permanent land* as water — one of them with
  0.0% cloud in its own metadata. A tide moves the coast; it does not turn the
  inside of a polder into water. The guard is that statement, and the measured
  distribution is cleanly split, with nothing at all between 4.7% and 14.5%, so
  the 5% limit sits in an empty gap rather than being tuned to any scene.
* **An occurrence from n observations can only take n+1 values, and n is not
  the same everywhere.** A tau near either end stops being a proportion and
  becomes a test of unanimity, which is easier to reach with five looks than
  with seven. The first pass of this pipeline offered tau up to 0.9 and
  reported **+1,102 km² of land gained** on a coast that is losing land. The
  ladder now runs 0.25 to 0.75, every rung strictly between two achievable
  occurrences at every count from five to seven.
* **Landsat 7's SLC gaps are fixed in scene geometry**, so six SLC-off scenes
  of one path/row have very nearly the same gaps and an epoch built only from
  them leaves a quarter of the window unobserved. Selection takes every
  gap-free scene an epoch has before it takes any SLC-off one. The gaps are
  still why only 27.3% of the window has the full complement of looks in all
  eight epochs, which the page states.
* **No single WRS-2 path/row holds the whole Bangladesh Sundarbans.** 137/045
  covers reliably from about 89.36°E east; 138/045 stops near 89.58°E. A
  two-path mosaic would stitch two tide stages into one coastline, so the
  subject is the eastern Sundarbans and the page says so.
* **A shape measure can be sound and still answer a different question.**
  Bounding-box fill separates a rectangle from a sliver — the synthetic control
  in `test_sundarbans.py` shows it does — but on this data an 8-connected
  component runs for kilometres along a channel, so the measure reports
  sprawl, not shape. It is reported with its result rather than dropped.
* **`-I` on the Python interpreter drops the script's own directory from the
  path**, so these modules cannot import each other under it.

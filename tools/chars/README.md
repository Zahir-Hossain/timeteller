# The chars pipeline

Measures the islands the Jamuna builds and destroys, from Landsat, for every dry
season it can. Produces `data/chars.json`, `data/cells.json` and the chapter page
at `chapters/chars/index.html`.

## Running it

```bash
pip install rasterio --break-system-packages      # numpy and scipy too
python3 tools/chars/run.py                        # fetch one scene per year, cache it
python3 tools/chars/analyse.py                    # measure every cached season
python3 tools/chars/build_page.py                 # build the chapter page
```

`run.py` caches the water index per year, so `analyse.py` can be re-run with a
different threshold or definition without re-downloading 38 years of imagery.
Nothing needs a key: Planetary Computer signs asset hrefs with a short-lived
token fetched at run time.

## Checking it

```bash
python3 tools/chars/test_chars.py                 # 26 checks on synthetic rasters
python3 tools/chars/test_chars.py --controls      # break it six ways on purpose
node    tools/chars/verify_page.cjs               # 28 checks on the rendered page
node    tools/chars/verify_page.cjs --control     # break the page six ways on purpose
```

The `--controls` runs are the point. They break the measurement, or the page, in
a specific way and then report **which checks the break does not fail** — because
a check that passes against a broken pipeline is not evidence that the pipeline
works. Three checks were found to be worthless that way and rewritten:

* a test written to catch an ignored validity mask passed either way, because
  Collection 2 fill maps to an MNDWI of exactly zero and so is not water at the
  default threshold by a hair. It now tests at a negative threshold, where it is.
* a page check that three seasons render three different figures passed with the
  season pinned, because the screenshot included the changing year label drawn
  over the canvas. The overlays are now hidden for that comparison.
* the same check also passed because the camera rocks, so any two shots differ.
  It now runs under `prefers-reduced-motion`, which holds the camera still.

A page check cannot honestly measure the page from inside it, so the instance
counts in `P12` come from `WebGL2RenderingContext.prototype.drawElementsInstanced`
wrapped from outside before any page script runs.

## The files

| file | what it does |
|---|---|
| `grid.py` | the fixed 30 m measurement grid, snapped to Landsat's own global grid |
| `fetch.py` | scene selection and windowed reads; the Landsat 7 SLC-off exclusion |
| `corridor.py` | the JRC-derived river corridor that keeps flooded paddy out |
| `measure.py` | MNDWI, the river, the enclosed-land definition, survival |
| `run.py` | fetch and cache one dry season per year |
| `analyse.py` | measure every cached season and write `data/` |
| `build_page.py` | assemble the chapter page from `data/` |
| `page/` | the page template, the WebGL 2 shaders and the renderer |
| `test_chars.py` | synthetic-raster checks and their negative controls |
| `verify_page.cjs` | rendered-page checks and their negative controls |

## Things that cost time to learn

* **Landsat Collection 2 puts every scene on one global 30 m grid per UTM zone,**
  with pixel edges at eastings and northings congruent to 15 mod 30. Snap the
  measurement grid to that phase and every epoch is a plain windowed copy —
  registered by construction, with no resampling anywhere. Snapping to plain
  multiples of 30 instead misses by half a pixel and forces a reprojection.
* **February in Bangladesh is boro rice season.** Flooded paddy is water by any
  index, and when a canal one pixel wide joins it to the channel, "the largest
  connected body of water" stops meaning the river. It put 1,176 km² of February
  channel in a 2,585 km² window. See `corridor.py`.
* **`binary_fill_holes` is the whole definition.** It fills exactly the non-river
  regions that cannot reach the image border, which is "fully enclosed by the
  river" without any further logic.
* **Water wants 8-connectivity and land wants 4.** A diagonal thread of water
  should keep the river one body; two parcels of land touching at a corner are
  two islands.
* **`-I` on the Python interpreter drops the script's own directory from the
  path**, so these modules cannot import each other under it.

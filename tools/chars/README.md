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
python3 tools/chars/test_chars.py                 # 37 checks: synthetic rasters + the committed corridor
python3 tools/chars/test_chars.py --controls      # break it twelve ways on purpose
node    tools/chars/verify_page.cjs               # 47 checks on the rendered page
node    tools/chars/verify_page.cjs --control     # break the page seven ways on purpose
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
| `corridor.py` | the JRC-derived river corridor that keeps flooded paddy out; `load()` refuses to fetch |
| `measure.py` | MNDWI, the river, the enclosed-land definition, survival |
| `run.py` | fetch and cache one dry season per year |
| `analyse.py` | measure every cached season and write `data/` |
| `build_page.py` | assemble the chapter page from `data/` |
| `page/` | the page template, the WebGL 2 shaders and the renderer |
| `test_chars.py` | synthetic-raster checks, the committed corridor, and their negative controls |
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

## Recomputing it, and why the proxy is in the CI step

The imagery cache is committed — 165 MB of per-season MNDWI and validity masks,
plus the 42 kB river corridor — so `analyse.py` reproduces every published
figure from files in the repository, with no network at all. CI runs it and
diffs `data/`, so an analysis change that moves a number shows up as a diff
rather than as a silent disagreement between the page and the pipeline.

That step's claim is "from the committed cache, with no network", and the claim
needed two things rather than one.

**`corridor.load()` used to fetch when the cache was absent.** It rebuilt the
corridor from the JRC Global Surface Water occurrence layer over the network,
silently, so "recomputed offline" was conditional on a file nobody asserted was
there: delete `cache/corridor.npz` and the offline recompute would quietly go
online, get a corridor built from whatever JRC publishes today, and pass. The
default now raises and names the command that rebuilds it; `__main__` opts in
with `build_if_missing=True`, so the capability is intact and only the silence
is gone. Measured, with the cache moved aside and HTTP blocked: the new code
exits 1 with `FileNotFoundError … Rebuild it deliberately with: python3
tools/chars/corridor.py`, and the previous body, reconstructed and run the same
way, exits with `URLError: Connection refused` — it was trying to fetch.

**A Python-level stub cannot make that claim for a GDAL read.** The suite
replaces `urllib.request.urlopen`, which is the route `corridor.py` takes to the
STAC API — but GDAL reads a COG through libcurl in C, which never touches
Python's `urllib` or `socket`. So the CI step points libcurl (`GDAL_HTTP_PROXY`)
and urllib (`http_proxy`) at a dead port. Controlled in both directions, because
a refusal from an unreachable host would prove nothing:

| | with the dead proxy | with no proxy |
|---|---|---|
| `urlopen` to Planetary Computer | `URLError: Connection refused` | `HTTP 200` |
| `rasterio.open('/vsicurl/…')` | `CURL error: Failed to connect … via 127.0.0.1` | `HTTP response code: 404` |

The page is **not** rebuilt in CI here, deliberately. A built page is not
byte-identical across zlib versions (see `studio/roadmap.md`, 17 December), so
there is nothing to diff, and `verify_page.cjs` running against the committed
bytes tests the page that is actually published.

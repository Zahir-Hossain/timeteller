# Chapter ten — the monsoon, on radar

The half of the year an optical satellite cannot see in Bengal, measured with
Sentinel-1 backscatter over **exactly the window and pixels of chapter nine**.

## Why it exists

Of 1,179 Landsat scenes over the eastern Sylhet haor basin between 1988 and
2026, **fifteen** in June–September carry 10% cloud or less, and two of eight
five-year epochs hold none at all. Chapter nine could therefore only measure the
drawdown. Radar does not care about cloud: **315 accepted Sentinel-1 passes** of
one relative orbit cover every calendar month between 23 and 28 times.

## What it measures

Per 30 m pixel, per calendar month of the **water year (April–March)**: how many
accepted passes observed it, and how many of those returned backscatter below
each of three decibel rungs (−20, −18, −16 dB). Area is the sum of each pixel's
own occurrence, never a count of thresholded pixels.

## The modules

| file | what it does |
|---|---|
| `grid.py` | imports chapter nine's grid and asserts it has not moved |
| `fetch.py` | orbit selection and windowed, power-averaged reads of `sentinel-1-rtc` |
| `accumulate.py` | the pass over every acquisition → `cache/pooled.npz`, `cache/series.json` |
| `compare.py` | coincident optical/radar pairs, by area and pixel by pixel; and the comparison between the two Sentinel-1 geometries |
| `summarise.py` | counts → `data/radar.json` + `data/cells.u8`. No imagery. |
| `palette.py` | contrast and colour-vision audit of the mark colours |
| `chart.py` | the four figures: the annual cycle, the cross-instrument scatter, the two-geometry cycle and the cross-orbit scatter |
| `build_page.py` | `chapters/radar/index.html`, asserting the claims its prose makes |
| `test_radar.py` | 78 unit checks; `--controls` runs 32 negative controls |
| `verify_page.cjs` | 49 rendered-page checks; `--control` runs 9 |

## Reproducing

```
pip install numpy rasterio
python3 tools/radar/fetch.py main          # scene list   (needs the network)
python3 tools/radar/fetch.py check         # the second geometry's scene list
python3 tools/radar/accumulate.py 6        # ~17 min at six workers (network)
python3 tools/radar/accumulate.py 6 0 check  # ~16 min  (network)
python3 tools/radar/compare.py areas
python3 tools/radar/compare.py pixels 5
python3 tools/radar/compare.py geometry    # no network: two pooled cubes
python3 tools/radar/summarise.py           # no network
python3 tools/radar/build_page.py          # no network
```

The cache is committed, so everything from `summarise.py` down runs with no
network at all — which is what CI does, recomputing `data/` and diffing it.

## Three things that cost time

1. **`CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"`** — inherited from the Landsat
   pipelines — makes GDAL refuse RTC's `.tiff` assets with *"does not exist in
   the file system"*, a message that reads as a missing asset and is an
   extension filter. `curl` read the same blob fine. Both spellings are allowed
   in `fetch.py`.
2. **`sentinel-1-grd` is not geocoded**: `CRS: None`, identity transform, radar
   geometry. `sentinel-1-rtc` is terrain-corrected, EPSG:32646 at 10 m. The STAC
   search does not tell you which you have.
3. **This window straddles a Sentinel-1 slice boundary.** On 1 November 2014 two
   scenes of one datatake observe 24.8% and 75.2% of it. Slices of one datatake
   are combined; two passes never are.

## The second geometry

Relative orbit 41 ascending carries every published figure. Relative orbit 77
descending is read separately, pooled into `cache/pooled_check.npz` and
`cache/series_check.json`, and **never mixed in**: backscatter depends on the
incidence angle, so two orbits are two instruments.

`compare.py geometry` then asks whether the annual cycle is a property of the
basin or of one look direction. Measured on 280 accepted descending passes
against 315 ascending ones, at −18 dB:

| | |
|---|---|
| twelve-month curves | r = +0.993, ρ = +0.993 |
| driest month | March from both |
| swing | 10.45× ascending, 11.68× descending |
| level, per month | descending 0.98× to 1.25× ascending |
| 233 pairs of passes two days apart | descending 1.067× ascending, r = +0.82 |
| median backscatter of the whole window | 0.2 dB apart |
| duration map, pixel by pixel | r = +0.863; 96.5% within one month |

Against the **0.22×** this radar record and chapter nine's optical index differ
by on near-coincident dates. The factor of four is therefore not an artefact of
one look direction — which is what a second geometry can rule out, and all it
can rule out: both orbits are C-band VV and share the flooded-vegetation bias.

**The two orbits never come within one day of each other over this window.**
The minimum gap across twelve years is two days, fixed by where the satellite
is; `GEOM_PAIR_DAYS` is 2 for that reason and `T11.8` asserts it, so nobody
reads a zero at one day as a bug.

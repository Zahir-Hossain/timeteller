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
| `pol.py` | the second polarization: VV **and** VH over the 286 dual-pol passes → `cache/pooled_pol.npz` (187 MB, **not committed**) |
| `vegetation.py` | the VV/VH classes against each pixel's own March → `cache/polarization.json`, `cache/pol_classes.npz` (1.3 MB, committed); `--verify` recomputes the published areas from the masks |
| `compare.py` | coincident optical/radar pairs, by area and pixel by pixel; and the comparison between the two Sentinel-1 geometries |
| `summarise.py` | counts → `data/radar.json` + `data/cells.u8`. No imagery. |
| `palette.py` | contrast and colour-vision audit of the mark colours |
| `chart.py` | the figures: the annual cycle, the cross-instrument scatter, the two-geometry cycle, the cross-orbit scatter, the cumulative distribution, the cohort slope chart, the spectral rays and the distance profile |
| `build_page.py` | `chapters/radar/index.html`, asserting the claims its prose makes |
| `turbidity.py` | what KIND of brightening it is: green, red and NIR on four fixed populations across nine seasons → `cache/turbidity.json`; `--verify` recomputes it from the committed per-pair record |
| `depth.py` | whether either elimination survives being asked at each distance from the mapped water edge, plus the dry-ground boundary control → `cache/depth.json`; `verify` recomputes it from the committed per-pair record |
| `monitoring.py` | the national water-quality record for this basin, transcribed from the Department of Environment's reports, with every "inside the window" and "how far outside" claim **computed** from `grid.WINDOW_WGS84` → `data/monitoring.json`; `--check` recomputes it with no network |
| `test_radar.py` | **252** unit checks; `--controls` runs **83** negative controls |
| `verify_page.cjs` | **103** rendered-page checks at four cases; `--control` runs **52** |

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
python3 tools/radar/pol.py 6               # ~31 min at six workers (network)
python3 tools/radar/vegetation.py          # no network, needs pooled_pol.npz
python3 tools/radar/compare.py polarization 3   # ~28 min (network)
python3 tools/radar/summarise.py           # no network
python3 tools/radar/build_page.py          # no network
```

The cache is committed, so everything from `summarise.py` down runs with no
network at all — which is what CI does, recomputing `data/` and diffing it.

**With one exception, and it is stated on the page too.** `cache/pooled_pol.npz`
is about 187 MB of per-pixel decibels and does not compress, so it is **not**
committed and `vegetation.py` cannot be rerun on a runner. What is committed is
`cache/pol_classes.npz` (1.3 MB), the class masks it produced; CI runs
`vegetation.py --verify`, which recomputes every published area from those masks
and diffs. The step from backscatter to mask is covered by unit fixtures (T12)
instead. That would catch a number drifting from the map and would not catch the
map being built wrongly.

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


## The second polarization

Sentinel-1 carries VH as well as VV, and the VV/VH ratio is the standard
discriminator for flooded vegetation — the limitation this chapter states on its
own page. `pol.py` read it; `vegetation.py` classifies it. **The answer is a
negative result and the page reports it as one.**

A double bounce off water and a standing stem is co-polarized and **raises**
VV/VH; a growing canopy scatters through its volume, depolarizes, and **lowers**
it. Each cell is compared with its own March. At the default 2 dB:

| | |
|---|---|
| co-polarized peak | **May, 160 km²** — two months before the flood |
| monsoon mean | 23 km², when dark water peaks at 176 km² |
| February | 70 km², more than any monsoon month |
| threshold sensitivity | **635 / 160 / 39 km²** at 1 / 2 / 3 dB |
| depolarized control, peak | December, 14 km² — a different month |

And the test that matters, over the 32 tight optical/radar pairs:

| | share carrying the signature |
|---|---|
| pixels the instruments **disagree** about | **3.42%** |
| ground both call **dry** | **6.42%** |
| higher on the disagreement in | **2 of 32** pairs |

**The signature is about half as common on the disagreement as on dry ground**,
in all nine rung × index combinations. It does not explain the 351 km²-per-date
gap. The caveat is **bounded, not closed**.

**Two limits the page states.** Every tight pair falls between October and March,
because cloud is why there is no optical monsoon — so the discriminator is tested
in the season with the least flooded vegetation to find. And **March reads zero by
construction**, being the baseline compared with itself.

**52 of 340 scenes carry VV alone** — every one before 2017-02-18 — so this
section rests on a ten-year subset. Restricted to it the VV cycle still correlates
with the full record at **r = +0.999** with the same driest month, which is
asserted rather than assumed.

---

## `optical.py` — the other half of the gap

The section above tested the radar-side explanation and it failed. This tests the
symmetric one: **is the optical index calling water on ground that is not open
water?** It needed a measurement neither decision rule consumes, and there was one
unread in every scene chapter nine had already downloaded.

**MNDWI uses green and SWIR1. The radar rung uses VV. Neither looks at
near-infrared** — and liquid water absorbs strongly past 0.7 µm, so open water is
the darkest thing in a NIR scene while damp soil and canopy are not.

**The independence is of a BAND, not an INSTRUMENT**, and the page says so: NIR
comes off the same platform, through the same correction, on the same pixels as
the index under test.

Three populations on each of 31 near-coincident dates — the pixels the instruments
**disagree** about, the pixels they **both** call water (the positive control), and
the ground they both call dry (the negative control). At −18 dB, MNDWI > 0, ceiling
0.10:

| | disagreement | both say water | both say dry |
|---|---|---|---|
| median area per date | **346.6 km²** | 76.2 km² | 4,023.3 km² |
| dark enough in NIR to be open water | **37.5%** | **93.1%** | 0.15% |
| and with NDVI's water sign too | 11.6% | 72.0% | 0.001% |
| median MNDWI | **+0.240** | **+0.637** | −0.457 |

**Lower in 31 of 31 pairs and in all nine rung × index combinations.** Of the
346.6 km² per date, about **130 km² is dark enough in an unused band to be open
water and about 217 km² is not**.

**A second test needs none of that.** The disputed pixels crowd against the index's
own cut-off (+0.240) where corroborated ones sit well clear of it (+0.637).

**Shadow is ruled out by measurement**: the disagreement's median green reflectance
is 0.079, *higher* than the agreed water's 0.070.

**One pair could not be read, and it is named on the page.** The red band stored
for `LC08_L2SP_136043_20221108_02_T1` is a USGS HTML page served with
`Content-Type: image/tiff`; GDAL reports it as a 403. The scene's green, SWIR1 and
quality bands are intact, so chapter nine's use of it stands.

Run:

    python3 tools/radar/optical.py --workers 6   # 3.5 min, reads 31 scene pairs
    python3 tools/radar/optical.py --summarise
    python3 tools/radar/optical.py --verify      # no network; what CI runs

---

## Why that corroborated share fades, and what it costs the figure above

`mixing.py`. The optical-side record left a gradient and did not explain it: the
agreed water corroborates at **97.5%** across the first third of the drawdown and
**86.2%** across the last, so the test's own reference degrades as the basin
empties. Three explanations, each with a prediction that can fail.

**Mixed pixels — real, and 17.8% of it.** A 30 m cell straddling a water edge
mixes ground at 0.25 near-infrared with water at 0.02. The geometry changes
exactly as predicted: the part of the agreed water lying three or more cells
inside the mapped edge falls from **76.2%** of it to **55.5%**, ρ = −0.793. But
the corroborated share *within* that deep interior falls almost as steeply —
98.7% to 90.8%, ρ = −0.705 against the pooled −0.708 — and holding composition
fixed leaves **82.2% of the fall** (98.0% of the disagreement's own fall).

**Illumination — dead, on arithmetic.** Solar elevation at overpass is U-shaped
across the drawdown while the fade is monotone, so ρ(elevation, season day) =
−0.027 and ρ(elevation, share) = +0.040. The lowest-sun scene in the set
(2023-11-26, Landsat 7, 07:51 local, 18.7°) carries 97.3%.

**The platform — real, not the cause.** 2022-02-17 carries both a Landsat 9 and
a Landsat 7 scene: **87.8% against 58.3%** pooled, 92.2% against 68.3% in the
deep interior. With Landsat 7 excluded entirely the remaining 23 dates keep the
whole gradient, 99.1% to 92.2% at ρ = −0.644.

**The fixed cohort settles what is left.** Within one season, pixels that are
agreed water *and* deep interior at **both** looks (median 18.6 km²) rise by a
median **+0.040** in near-infrared, 7 of 9 seasons. Ground both instruments call
dry at both looks (median 3,459 km²) **falls by 0.046**, rising in only 2 of 9.
**Opposite signs**, which no scene-wide cause can produce. In green both rise
(+0.024, +0.015): the scene-wide component is in the visible, where a drying
floodplain belongs. 7 of 7 seasons whose later look is after December rise; 0 of
2 whose later look is still in December.

**And this revises the section above it.** The pooled 37.5% is a median over a
season in which the reference degrades. On the ten dates falling earliest in the
season, where the agreed water still corroborates at 97.5%, the disagreement
corroborates at **56.6%**, and the 107 km² of it deep inside the mapped water
body at **78.4%**. The direction is unchanged; the gap is more water-like than
the pooled figure says.

**Limits.** Depth is depth within the *mapped* water body, so this separates
land-water mixing at the boundary and does not separate open water the radar
missed from the middle of a large over-called region. Nothing here says *why*
the residual water is brighter. No field data.

Run:

    python3 tools/radar/mixing.py --workers 6         # 3.4 min, 31 scene pairs
    python3 tools/radar/mixing.py --cohorts --workers 4   # 4.3 min, 9 seasons
    python3 tools/radar/mixing.py --summarise
    python3 tools/radar/mixing.py --summarise-cohorts
    python3 tools/radar/mixing.py --verify           # no network; what CI runs

## `depth.py` — where the optical record stops

`turbidity.py` eliminated aquatic growth and shallowing over a reflecting bed,
and both verdicts were computed on the cohort **pooled**. A cohort pixel is
anywhere from 90 m inside the mapped water edge to the middle of a beel
kilometres across, so a pooled ordering could be the average of two spectra.
This module asks the same question at four distances.

**Distance to the edge is not a depth.** It is a 4-connected erosion count in
30 m pixels, and this basin's beds are not cones. It is a **one-sided**
instrument: it cannot say a near-edge pixel is shallow, and it can say a pixel
450 m inside a shrinking water body is not the centimetres deep that bed
reflectance in near-infrared needs. That is the half the hypothesis needs.

The strata were derived from the measured distribution rather than chosen —
`near` 3–4 (90–120 m, 34.2% of the cohort), `mid` 5–8, `far` 9–14, `deep` 15+
(450 m and more, 17.9%). `mixing.depth_map` gained an optional `cap`,
defaulting to `max(DEPTHS)` so no existing caller moves; at that default 79% of
the cohort falls in one bucket.

**Both eliminations survive.** The water brightens at every distance — +0.0322
at 90–120 m to +0.0266 at 450 m and beyond, the band where no bed can
contribute, carrying 83% of the shallowest band's rise. Shallowing's ordering
fails in all four strata, and the NIR-to-green ratio is closest to parity in the
*deepest* band, not the shallowest. There is no gradient to read: ρ = −0.122
over 35 season-by-stratum cells.

**The control is the part that matters.** Any distance-dependence has a rival
explanation with nothing to do with water — the edge moves between the two looks
and a 30 m pixel's response is not confined to its own 30 m. Dry ground
stratified *outward* from the same edge, on the same class boundaries, shows a
near-edge anomaly of **+0.0140** against the water side's whole near-to-deep
difference of **+0.0056**: 2.5× larger, on ground where no water-column
mechanism can act.

**Limits.** Distance is horizontal, not depth. The deepest band is 8 seasons,
not 9. Green, red and NIR come off the same platform through the same
correction as the index that selected these pixels. The dry control bounds the
boundary, not everything — it cannot rule out a mechanism acting on open water
alone, which is exactly what the surviving explanation is. **This bounds a
shallowing contribution; it does not separate it from sediment.** That needs
bathymetry or a water-quality record of these beels on these dates, and neither
is in this archive.

Run:

    python3 tools/radar/depth.py run --workers 4   # ~4 min, 9 seasons x 2 looks
    python3 tools/radar/depth.py summarise
    python3 tools/radar/depth.py verify           # no network; what CI runs

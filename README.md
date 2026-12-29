# TimeTeller

**An Earth-change explorer that shows you which satellite dates actually carry data — and lets you measure the rest yourself.**

A satellite time series looks like an even row of dates. It is not. Over Dhaka between 1 January and
20 April 2024, **19 days out of 111 carried usable Sentinel-2 pixels.** The other 92 returned a
transparent tile of 334 bytes. Tools that draw an evenly spaced timeline hide that, and a viewer
reasonably concludes an empty frame means empty ground.

TimeTeller does the opposite. Every date carries an explicit state — **carries data**, **empty**,
**fetch failed**, or **not yet checked** — and the page measures tiles itself, in your browser, to
decide which.

First subject: **Bangladesh**, starting with Dhaka.

> **Status: working draft.** Private, unreleased. See *Limitations* and `docs/verification.md`.

## Quick start

No build step, no server.

```
open index.html            # the chapter index
open explorer/index.html   # the explorer itself
```

The site is published from this repository by `.github/workflows/pages.yml`:
`index.html` is the chapter index, `explorer/` is the explorer, and
`chapters/<name>/` are the ten chapter pages. The explorer lived at the
repository root until the index was added on 29 December 2026; the behaviour,
label and contrast suites were repointed at `explorer/index.html` in the same
change, and the contrast audit now covers both root pages.

One self-contained HTML file, ~52 kB, no external scripts or stylesheets. Its only runtime
dependency is NASA GIBS, which your browser contacts directly.

## What you can do

- **Compare two dates** with a draggable split (keyboard-operable: arrows, Home, End).
- **Switch subject** between Dhaka, the Padma confluence, the Sundarbans, the Sylhet haors and the
  Cox's Bazar coast, and pan one tile at a time in eight directions.
- **Read the timeline.** 70 catalogued entries, every one fetched and weighed over Dhaka on
  4 December 2026: **42 carry data, 28 are measured empty, none is a guess.** February 2024 is shown
  day by day, because four green days among twenty-five hatched ones is what the record looks like.
- **Scan another month.** One fetch per day for the tile containing the subject, any month
  2013–2026. Verified against the independent sandbox scan: both found the same four February dates.
- **Read the verification ledger** — every claim, its evidence, and which machine produced it.

## How it decides a tile is empty

GIBS returns `200 OK` with a valid image where nothing was observed. **Status code and image
validity are useless as evidence.** The rule is response size, calibrated against measurement:

| | bytes |
|---|---|
| Empty PNG tile (HLS) — every one observed | **334** |
| Empty JPEG tile (WELD) — every one observed | **1,665** |
| Smallest real tile observed | **4,813** |
| Typical real HLS tile | 55,000–154,000 |

**Threshold: 2,048 bytes.** Note the asymmetry: PNG empties sit 6× below it, JPEG empties only 383
bytes below, because a uniformly black JPEG compresses less well than a transparent PNG. Any new
JPEG layer should be re-measured rather than assumed.

Three outcomes stay distinct: **carries data**, **empty**, **fetch failed**. A failure is never
recorded as an empty tile, and a scan where every fetch fails reports that nothing was learned.

## Limitations — read these

- **Byte size does not distinguish cloud from clear ground.** A thoroughly clouded scene is a large file.
- **Panes may hold different sensors.** Landsat and Sentinel-2 differ in colour balance, atmospheric
  correction and spectral response.
- **A WELD pane is a three-year composite; an HLS pane is one day.**
- **Bangladesh floods seasonally.** February is dry season; July is not.
- **The green dates are confirmed for Dhaka only.** Switch subject and the timeline correctly forgets
  them. The other four subjects have never been scanned.
- **Nothing here is our own measurement of change.** It shows imagery and cites others' figures.

## Testing

```
npm install && npx playwright install chromium
npm test              # 22 checks, including live fetches against NASA GIBS
npm run test:offline  # LIVE=0 skips the network-dependent group
npm run contrast      # WCAG AA audit at 1440px and 390px
```

**Actual results, 4 December 2026, headless Chromium:**

- **22 of 22 checks pass**, exit 0. Nine of them fetch real tiles from NASA.
- **The in-page scanner was validated against an independent instrument.** A Python scan from the
  build sandbox and the page's own scanner both found exactly `2024-02-05, 02-10, 02-15, 02-25` for
  February 2024 — same four dates, different code paths.
- **Contrast: 222 text nodes measured at both widths, 0 below AA.** Colours resolved by painting to
  a canvas, not by parsing strings. One node excluded with a stated reason.

`docs/verification.md` lists what is verified and what is not.

## Credits

Imagery from NASA's Global Imagery Browse Services (GIBS), part of EOSDIS, operated by
NASA/GSFC/ESDIS. Landsat is public domain. Harmonized Landsat Sentinel-2 (HLS) via GIBS. Tiles are
fetched directly by the viewer's browser; nothing is proxied or stored. **Layer identifiers and valid
dates were read from the GIBS WMTS capabilities document, not guessed** — two guessed WELD dates
turned out not to exist in the layer at all.

Tile coordinates computed from the Web Mercator formula and cross-checked against an independent
EPSG:3857 metre-space implementation.

Visual approach takes inspiration from [mapped.earth](https://mapped.earth/) by Aaron J. Becker. No
designs or assets reproduced.

## Authorship

Built with AI assistance, stated openly. Engineering direction, scientific judgement and all final
decisions are the author's. Copyright (c) 2026 A. S. M. Jahir Hossain. MIT licensed.

## Roadmap

1. Scan the other four subjects; the catalogue is Dhaka-only.
2. Measure the monsoon collapse in usable dates rather than predicting it.
3. Surface the two static layers (built-up extent, impervious surface) as overlays.
4. The measurement angle: let the viewer move the boundary, threshold and dates, and watch the
   headline water-loss figure move with them.

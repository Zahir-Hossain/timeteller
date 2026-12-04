# What is verified, and what is not

Last updated 4 December 2026.

## Verified — actually run, result seen

Headless Chromium, Linux container, 4 December 2026. Exit status read from a redirected file.

| What | Result |
|---|---|
| `node tools/verify.cjs` | **22 of 22 passed**, exit 0 |
| `node tools/contrast.cjs` | **222 text nodes at 1440px and 390px, 0 below AA** |
| Direct tile scan, 111 days × 2 layers, from the build sandbox | 222 fetches, **0 failures** |
| Page scanner vs sandbox scanner, February 2024 | **identical: 2024-02-05, 02-10, 02-15, 02-25** |

### Live checks (nine of the twenty-two actually contact NASA)

- Both opening panes fetch 12 real tiles each and report **12 of 12 carrying data**; all 24 decode
  as real images (`naturalWidth > 0`).
- No uncaught errors against the real service.
- An in-page scan of February 2024 reproduces the independent sandbox scan exactly.

### Instrument checks (fixtures of known size)

- Threshold is 2,048; **2,048 bytes classifies empty, 2,049 carries data**.
- **An HTTP 404 and an unreachable host both classify as *fetch failed*, never as empty.**
- Mixed fixtures: six 100 kB tiles display as decoded images, six 400 B tiles are marked void, and
  the readout reports 6 of 12 with the correct median.

### Catalogue honesty (offline)

- All **70** catalogue entries render; **42 data, 28 empty, 0 unverified** at Dhaka.
- WELD 1983 shows as measured-empty; WELD 1988 shows as carrying data.
- **Switching subject to Sylhet turns all 70 entries back to unverified** — Dhaka's evidence does not
  transfer. This is the single most important honesty property in the product and it is tested.
- Sylhet loads its own computed tile block; unreachable tiles are reported as *displayed, not
  measured* and never as "0 of 12 carry data".

## Not verified

- **Only Dhaka has been scanned.** The other four subjects have no measurements at all.
- **Only a dry-season window plus one monsoon date.** The predicted monsoon collapse in usable dates
  is unmeasured.
- **Byte size does not separate cloud from clear ground**, and nothing here tests that it does.
- **The static layers' classification accuracy and vintage** have not been examined.
- **Chromium only.** No Firefox or WebKit run.
- **No test of the page over `file://` with a live network**, which is how it is intended to be used.
  All live tests ran over `http://127.0.0.1`.
- **The appearance of the real imagery has not been reviewed by eye** at this revision.

## Known instrument limitations

- The contrast audit resolves a background by walking up for the first opaque ancestor. It cannot
  see `::before`/`::after`, so a glyph on an opaque pseudo-element circle is excluded by name rather
  than silently passed.
- On 29 November the canvas audit and a direct sRGB computation disagreed by ~8% on one node, both
  reporting failure. The audit now prints the resolved background so such a gap is diagnosable.
- GIBS advertises `layer-time-actual` in `access-control-expose-headers`, which would let the page
  detect a substituted date. **Those headers are not actually sent.** Checked and discarded.

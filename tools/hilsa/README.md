# tools/hilsa — chapter six, a map of a rule

Bangladesh's hilsa sanctuaries, drawn onto the real lower Meghna delta, and the
calendar that closes them.

## What this is not

It is **not a map of hilsa**. No open telemetry exists for the species in
Bangladesh, and a drawn migration track would be a picture that looks like
evidence and is not. The subject is the instrument: where the state has drawn
its lines, how much river they enclose, and when they are in force.

## Stages

| File | What it does |
|---|---|
| `sanctuaries.py` | The law as data. Every field is copied from a cited source; where a source is silent the field is `None` and the page says so. |
| `grid.py` | The 30 m measurement frame, snapped to the Landsat Collection 2 phase (15 mod 30) so no pixel is ever resampled. |
| `fetch.py` | Two Landsat 9 scenes, WRS-2 path 137 rows 044 and 045, 1 March 2024. Cached in `cache/frame.npz`. |
| `measure.py` | Turns two published coordinates into cells on the river. |
| `analyse.py` | The 4 × 4 sensitivity grid and the mark payload. The search is cached in `cache/reaches.npz`. |
| `build_page.py` | Assembles `chapters/hilsa/index.html`. |
| `test_hilsa.py` | 16 checks, 13 negative controls. No network, no imagery cache. |
| `verify_page.cjs` | Page checks at three widths, with controls. |

Run the whole thing with `python3 run.py` from this directory.

## The construction, in one sentence

The reach is the water you can get to from the route between the two published
limits **without leaving the water**.

A least-cost route is found from one limit to the other, water costing 1 a step
and land 60. Every water cell within the chosen corridor width *of that route,
measured through water*, is in the sanctuary. The reach stops at each limit by the
same distance test rather than by a direction, so it can overhang a limit by at most
one corridor width.

Measuring through water is what does the work: three kilometres across the
Meghna is three kilometres, while a pond two hundred metres away across a field
is twelve kilometres away and is not in the sanctuary.

## The independent check

The construction is never told the published length. So the route's own length
can be compared against the length the law states:

| Sanctuary | Measured | Published |
|---|---|---|
| Lower Meghna | 100.2 km | 100 km |
| Shahbazpur Channel | 101.5 km | 90 km |
| Tetulia | 97.9 km | 100 km |
| Andharmanik | 39.3 km | 40 km |

Three of four within 3%. This is evidence that the route followed the right
channel; it is not a target anything was tuned to.

## Two things that were wrong, and how they were caught

**The ellipse.** The first construction took every water cell whose distance to
one limit plus its distance to the other was within 5% of the direct route. It
followed the right channels, but an ellipse's half-width grows as
`sqrt(slack × length)`, so the Andharmanik's was 6 km wide and the reach came
out at 162 km² — the river plus every tidal flat in a 41 × 13 km lobe. It was
not wrong about where the river is. It was wrong about what a river is.

**The length statistic.** `MCP_Geometric.find_costs` integrates the *cost*
array along the path, so every land cell a route crosses adds `LAND_COST` to a
number then read as a distance. The Meghna came out at 163 km against a true
path length of 100. It was caught because the Andharmanik's two numbers agreed
exactly — its route never leaves the water — and the others did not.
`c_length_is_the_polyline` is the regression guard, and
`cost integral reported as the length` is the control that proves it works.

## Caution

`cache/` holds about 100 MB of Landsat windows and is **not** committed. It is
rebuildable from a public archive by running `fetch.py`. CI therefore runs only
the stages that do not need it: the unit checks against synthetic rasters, the
invariants of the committed `data/`, and the built page.

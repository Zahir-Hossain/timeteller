# The Sylhet haor pipeline

Measures how often each 30 m cell of the eastern Sylhet haor basin is water, in
each of **six months of the drawdown season**, pooled over forty seasons from
1988 to 2026, and builds the chapter page at `chapters/haors/index.html`.

A *haor* is a bowl in the floodplain of north-east Bangladesh. Each monsoon the
bowls join into a shallow inland sea; each dry season they drain, and the floor
is sown with boro rice. **The time axis of this chapter is the season, not the
decade** — which is what makes it different from the other water chapters in this
repository.

## What is measured

**Water occurrence per month of the season.** For each 30 m pixel and each of the
six months from October to March, the share of that pixel's cloud-free looks,
pooled over every season of the record, in which MNDWI put it above the cut-off.

It is **not** a depth, **not** a flood map of any one year, and **not** a
shoreline. Nobody measured a depth.

## Why not the monsoon

The flood itself is unobservable with this instrument, and that is a measurement
rather than a choice. Of the scenes this path and row holds between 1988 and
2026, only **15** fall in June to September with 10% cloud or less, and one
five-year epoch has none at all. `monsoon.py` caches that census so the claim is
data rather than memory. What the record does hold, in abundance, is the drawdown
that follows: 325 usable scenes spread almost evenly across October to March, in
every one of the forty seasons.

## Running it

```bash
pip install rasterio --break-system-packages

python3 tools/haors/candidates.py --build   # the catalogue: 40 STAC searches
python3 tools/haors/monsoon.py --build      # the monsoon census, for one claim
python3 tools/haors/reference.py            # reference land and water masks
python3 tools/haors/analyse.py              # the one pass: quality + curve + map
python3 tools/haors/summarise.py            # derive data/ from the cache
python3 tools/haors/trend.py                # the trend question: data/trend.json
python3 tools/haors/trend_chart.py          # and its figure, two widths
python3 tools/haors/changepoint.py          # the step question: data/changepoint.json
python3 tools/haors/timing.py               # the sampling clock: data/timing.json
python3 tools/haors/stage_chart.py          # and its figure, two widths
python3 tools/haors/build_page.py           # assemble the page
```

`trend.py`, `trend_chart.py`, `changepoint.py`, `timing.py`, `stage_chart.py`
and `changed.py` are the odd group here: they read `cache/series.json` or the
committed records in `data/` and nothing else, import only the standard library,
and so run on a machine with neither GDAL nor numpy. CI recomputes them all and
diffs the result.

`changed.py` is the page section those records feed, and it computes rather than
recomputes: every number comes out of `data/trend.json`,
`data/changepoint.json` or `data/timing.json`, and every *shape* of claim --
which stages survive their own sampling clock, whether a sign flips or merely
collapses towards zero, how many of six signs flip -- is derived from the
records rather than written into the sentence. A claim a negative control can
break is a finding; one it cannot reach is a sentence.

`trend.percentile` is the one place this chapter turns a list of draws into a
percentile. It was a closure inside `trend.draw` until 29 December, when
`stage_chart.py` needed the same convention for the adjusted draws; the move is
checked rather than claimed, in that `data/trend.json` recomputes
byte-identically.

`trend.py` asks whether this record supports a forty-season **trend**, and
answers that three separate sampling choices -- which scene within a season,
which month of the drawdown, and which seasons have a usable scene at all --
each move the slope by more than the slope.

`changepoint.py` asks the companion question, because the study this chapter
answers asks it too: where does the record **break**? Pettitt's test, through
the same three choices, plus two controls the slope work did not need -- the
same draws' *day-of-season* run through the same test, and each Landsat platform
dropped from the record in turn with the cost of each drop reported in seasons.
Its answers differ in shape from the slope's: the break is **located** far more
firmly than it is **established**, and it is almost always a step down. It also
carries the one constructive finding of the pair: coarsening the stage
definition from six 30-day windows to three 60-day ones takes the set of seasons
observed in every stage from **11 spanning 20 years to 28 spanning 38**, so the
third choice largely stops biting.

`timing.py` pays for the **sampling clock** those coarse-stage slopes are read
through, which is the control `changepoint.py` runs on its six fine stages and
never ran on its three coarse ones. Within one stage of one season the basin is
draining, so the area a scene reports depends on which day of the window the
satellite looked; multiply that exchange rate (ha/day, measured *within*
seasons) by the drift in when the drawn scenes fell (day/yr, from the same
draws) and you have the slope the clock alone accounts for. **The two halves of
the coarse finding then point opposite ways: the early fall survives it and the
late rise does not.** Its positive control is a synthetic record in which
nothing happens but the clock, where the instrument must report an observed
slope equal to its own manufactured one and nothing left after paying it.

`cache/candidates.json`, `cache/monsoon.json`, `cache/reference.npz`,
`cache/quality.json`, `cache/series.json` and `cache/pooled.npz` are committed, so
`summarise.py` and `build_page.py` reproduce every number without touching the
network — which is what the CI job does, diffing the result against the committed
`data/`. Nothing needs a key: Planetary Computer signs asset hrefs with a
short-lived token fetched at run time.

## Checking it

```bash
python3 tools/haors/test_haors.py                    # 274 offline unit checks
python3 tools/haors/test_haors.py --controls         # break it 70 ways, see what catches
python3 tools/haors/test_haors.py --controls --shard=1/2   # half of them, for CI
node tools/haors/verify_page.cjs                    # 58 checks on the rendered page, four cases
node tools/haors/verify_page.cjs --control          # break the page 11 ways, see what catches
node tools/haors/verify_page.cjs --control --only=1g  # just the ones you are verifying
```

The controls are **sharded in CI across two parallel jobs**, because the unit
suite is re-run once per control and 70 of them at about 28 s a run does not fit
one job's budget. The partition is computed from the control registry itself
rather than written out by name, so adding a control cannot leave it unrun, and
the union of the shards is asserted (`T188`–`T190`). A shard selecting nothing
exits 2. **A sharded run's "proves nothing about them" list is about that
shard's controls only**, and says so in its own output.

The unit suite is **offline by construction**: `run_all` replaces `urlopen` with
something that raises, so "these checks do not need the network" is a check and
not an intention. One of the controls restores real href signing to prove that
guard works.

That guard is the right instrument for a STAC search and **no instrument at all
for a raster read**, since GDAL fetches through libcurl in C and never touches
`urllib`. The trend, change-point and sampling-clock modules need neither:
between them they import `collections`, `json`, `math`, `os` and `statistics`
and each other, checked by walking their ASTs, so there is nothing in any of
them that could reach the network, and their CI steps deliberately carry no
proxy block -- a network guard over a module that cannot reach the network is a
check that cannot fail.

Four of the trend checks compare this chapter's hand-rolled Mann-Kendall, Sen
and Spearman against SciPy's, which is why the CI job installs it. Pettitt's
statistic gets the same treatment one rung harder: it is computed from a rank
identity, checked against the definition's own double loop on the committed
series and on 200 random series with ties forced, and checked against SciPy's
Mann-Whitney U **at every one of the 39 splits** rather than only at the
maximum -- a check at the argmax alone would pass an implementation that got
the other splits wrong and happened to peak in the same place.

## Two faults this pipeline had, kept on record

**The guard read the flood as a defect.** The haze guard refuses a scene that
classifies known permanent land as water. Built from the November and February
windows alone, "permanent land" meant *ground that is dry by November*, and the
guard then refused the record's three earliest October scenes for calling 13.5%,
7.8% and 6.3% of reference land water — a figure that fell smoothly with the day
of the season, 2.1% by 10 November and 0.2% by 18 March. That is a basin
draining, which is the subject. The reference now requires dryness in October
too, so it means *ground that is dry even before the basin empties*, and two of
those three scenes are accepted.

**Two checks read their answers out of the constants they were testing.** The
cloud-limit boundary check and the area-rounding tolerance were both written in
terms of the constant under test, so a control that moved the cloud limit to
100% and one that coarsened area rounding to hundreds of km² were **caught by
nothing**. Both boundaries are now literals, with a separate check that the
constant is what the prose says it is.

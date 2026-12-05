# Dhaka water — chapter five

Thirty-three cloud-free dry seasons of Landsat over greater Dhaka, 1990–2026,
measured at 30 m with MNDWI, and the three choices that decide the answer.

## The point

Published figures for how much of Dhaka's water or wetland has been lost
disagree by tens of percentage points. This chapter does not resolve that; it
shows why it happens. Across the 8 × 6 × 27 settings the page offers — index
threshold, how often a place must be wet, and where Dhaka is said to end — the
same imagery and the same index report anywhere from **−94% to +132%**. At
MNDWI > 0, within 30 km:

| persistence rule | change, 1990–1998 → 2018–2026 |
|---|---|
| wet in 4 of 9 seasons | **−38%** |
| wet in 5 of 9 | −31% |
| wet in 6 of 9 | −10% |
| wet in 7 of 9 | +9% |
| wet in 8 of 9 | **+17%** |

Dhaka drained seasonal wetland and dug permanent lakes. A study that counts
seasonal water finds a city that lost half of it; a study that counts only
near-permanent water finds a city that gained. Both are correct.

## Why nothing here compares two dates

Water area in a single February inside 30 km of the centre ranges from
**112 km² to 690 km²** across the record — a factor of 6.2 — because February is
boro rice season and flooded paddy is water to any index. In the wettest
February, 15.9% of ground the JRC never once saw as water reads as water.
Between 25% and 57% of any single season's water lies outside the JRC's 37-year
envelope. Every figure the page quotes pools nine seasons.

## The files

```
grid.py        the frame and the 30 m measurement grid, snapped to Landsat's own phase
scenes.py      scene selection: path 137, rows 43 AND 44, same date, no SLC-off
fetch.py       windowed reads, the two-row mosaic, MNDWI
run.py         one dry season per year -> cache/<year>.npz        (needs network)
jrc.py         JRC Global Surface Water: permanent channel, independent reference
measure.py     thresholds, persistence, the epoch rule
analyse.py     the whole surface of answers -> data/dhaka-water.json
gains.py       dates the arrival of the largest new water bodies -> data/gains.json
pack.py        90 m marks for the page -> data/marks.bin + marks.json
validate.py    five checks with four negative controls -> data/validation.json
build_page.py  chapters/dhaka-water/index.html
test_dhaka.py  11 unit checks on synthetic rasters, 11 controls   (no network)
verify_page.cjs 8 checks on the built page at three widths, 4 controls
```

Rebuild from nothing:

```
pip install rasterio scipy numpy pillow --break-system-packages
python3 run.py && python3 analyse.py && python3 gains.py && python3 pack.py
python3 validate.py && python3 build_page.py
python3 test_dhaka.py && node verify_page.cjs
```

`cache/` is not in the repository: it is ~100 MB of Landsat windows, rebuildable
from a public archive by `run.py` in about eight minutes. `data/` is committed,
so everything downstream of the fetch runs without network — which is what CI
runs.

## Two things that cost real time

**`qa_pixel` marks absent pixels with 1, not 0.** The frame straddles two WRS-2
rows, so every season is a two-row mosaic. The first mosaic took each row's
footprint from "reflectance is non-zero", which called row 44's empty margin
real; it overwrote row 43's good QA across the 10% of the frame only row 43
covers, every one of those cells read as fill, and every season in the record
was rejected for 90% coverage. One footprint per row, taken from the reflectance
bands *and* the QA fill bit, is the fix. `test_dhaka.py` holds the regression
test and the old rule as its control.

**Two checks were measuring the wrong quantity, not finding real faults.** The
cross-check against Landsat's own CFMask water flag reported an intersection
over union of 0.23 and looked like a disaster; CFMask is deliberately
conservative and calls about a quarter as much water here, and two masks in a
1:4 size ratio cannot have an IoU above 0.25 even when the small one is a
perfect subset. Recall is the question worth asking, and it is 98.7%. Likewise
the sensor-step check failed on Landsat 7 and Landsat 9 medians computed from
two seasons each. This is the third time in this repository that a reference or
a statistic, not the measurement, was what was wrong.

## Disclosed, not corrected

On stable dry land the index is steady across every satellite generation
(−0.320 before 2014, −0.340 after). Over the permanent river channels it falls
from +0.610 to +0.460. Dhaka's rivers really have grown more turbid, and
turbidity lowers MNDWI exactly as a sensor offset would; this data cannot
separate them. Either way it makes late water harder to detect, so it inflates
the loss figures and cannot be what produces the gains.

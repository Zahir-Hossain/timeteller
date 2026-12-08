# The "when" pipeline for chapter one

Chapter one compares two Februaries of the Jamuna at Sirajganj, 38 years apart,
and used to say in its own words that *nothing here says when it moved*. This
answers that, and in the course of answering it found that one of the page's
four headline figures was not measurable.

## Running it

```bash
pip install numpy scipy rasterio --break-system-packages
python3 tools/jamuna/analyse.py        # 35 seasons -> data/when.json   (~3 s, no network)
python3 tools/jamuna/build_page.py     # patch chapters/jamuna/index.html
python3 tools/jamuna/fetch_s2.py       # refresh data/s2-2026.npz       (network)
```

**`analyse.py` needs no network and no earlier stage.** The imagery it reads is
`tools/chars/cache`, which is already in the repository: one cloud-free
dry-season water index a year, 1988–2026, for Landsat WRS-2 scene 138/043.
Chapter one's reach is a sub-window of that scene, so the series is a plain
windowed copy of data already committed here — same grid, same pixels, no
fetching and no resampling. That is unusual in this repository and it is why
`test_jamuna.py` section E can recompute two seasons from the imagery and
compare them with the committed result, which the other chapters cannot do.

`fetch_s2.py` is the one stage that needs the network. It reads the two
Sentinel-2 scenes chapter one names and caches three channel masks (29 kB), so
everything downstream of it runs offline.

## Checking it

```bash
python3 tools/jamuna/test_jamuna.py             # 32 checks
python3 tools/jamuna/test_jamuna.py --controls  # break it six ways, one process each
node    tools/jamuna/verify_page.cjs            # 41 page checks at three widths
node    tools/jamuna/verify_page.cjs --controls # break the page five ways
```

Each control reports **which checks it does not fail**, because a check that
passes against a broken pipeline is not evidence of anything.

## What it found

**When it moved: almost immediately, and then never like that again.** 39% of
the February 1988 channel was gone within a year and it was half gone by 1990.
83% of everything it would lose in 38 years had been lost by 1994. After that
the figure wobbles between 20% and 37% and drifts slowly down. The river has
not been drifting away from 1988 — it rearranges 45% of itself every single
year (one-year overlap 36–58%, median 45%) and therefore stopped resembling
1988 within two years and could not get any less like it. The famous "11% in
the same place" is a plateau, not a journey: 1992 would have given 19%, and
thirty-four further years took it only to 12%.

**And one of the page's headline figures cannot be measured.** Two satellites
photographed this reach a day apart in February 2026. They agree on **89% of
the channel area** and disagree by **4.3 km** about where its east edge is.
Changing only the rule for putting the 10 m image onto a 30 m grid moves the
same image's bank 2.2 km. So the 38-year east-bank displacement is
−1,950 m or +2,400 m depending on choices that have nothing to do with the
river — a span three times the displacement itself, with the sign undetermined.

A 30 m pixel straddling a channel thread ten metres wide reads as water; the
three 10 m pixels under it resolve one wet and two dry, and a majority rule
throws the thread away. On a braided river almost the whole bank is threads
like that.

**What survives.** The channel *area* and the *overlap* are steady across every
sensor and rule: 11.1–11.9% overlap with 1988 on four independent masks, which
confirms chapter one's own headline figure rather than disputing it. The page
now reports the saturation finding where the bank figure used to be, keeps the
bank figure in the new section with the other three answers, and says why.

## Two things worth knowing before changing this

- **`earth-search.aws.element84.com` returns 403 at its root** and was recorded
  as unreachable on three separate days on that basis. `/v1/search` answers
  normally and the COGs fetch fine. Probe the path you mean to read.
- **A bank position is a fragile statistic and an area is not.** An earlier
  draft of this work concluded from a 5:1 area asymmetry that the river had
  moved east. The ratio's denominator depends on the 2026 bank, so across the
  three Sentinel-2 masks it reads 5.08, 0.34 and 1.29. The numerator — channel
  area east of the *1988* bank, which is fixed — is steady at 19–22%. Anchor an
  area statistic on something that cannot move.

"""Which nights to read, and why those.

VNP46A2 -- the gap-filled, BRDF-corrected Day/Night Band product GIBS serves
as `VIIRS_SNPP_GapFilled_BRDF_Corrected_DayNightBand_Radiance` -- is a DAILY
product, not an annual composite.  A single night is a poor measurement of a
year: it carries that night's aerosol, that night's residual moonlight and
that night's gap-fill.  So each epoch here is a MEDIAN OVER MANY NIGHTS in a
window that is the same every year.

Three choices, all of them stated on the page:

1. **A fixed seasonal window, 1 January to 15 February.**  Comparing nights
   from different seasons would compare different atmospheres and different
   surfaces.  January is after the monsoon and before the pre-monsoon storms.

2. **Nights near new moon.**  The product models and removes lunar irradiance,
   but residual lunar contamination near full moon is a documented weakness of
   DNB compositing, so nights with more than `MAX_ILLUM` of the disc lit are
   not used.  This is insurance, not a correction.

3. **The per-pixel median, not the mean.**  A median of an odd number of
   nights is one of the observed nights' values, so it cannot be dragged by a
   single cloud-edge or gap-fill artefact the way a mean can.

The moon model is the standard mean-phase approximation: illuminated fraction
from the age since a reference new moon, with the synodic month held constant.
It is good to about half a day in phase, which is far better than the
`MAX_ILLUM` decision needs.  `test_lights.py` checks it against four dated
astronomical events rather than against itself.
"""

from __future__ import annotations

import datetime as _dt

# Reference new moon: 2000 January 6, 18:14 UTC.
_REF = _dt.datetime(2000, 1, 6, 18, 14, tzinfo=_dt.timezone.utc)
SYNODIC_DAYS = 29.530588853

# The product's own first day, from the WMTS capabilities Time dimension.
LAYER_FIRST_DAY = _dt.date(2012, 1, 19)

WINDOW_START = (1, 1)      # 1 January
WINDOW_END = (2, 15)       # 15 February inclusive
MAX_ILLUM = 0.30           # reject nights with more than 30% of the disc lit
TARGET_NIGHTS = 12         # at most this many per epoch
YEARS = list(range(2012, 2027))


def moon_age_days(date: _dt.date) -> float:
    """Days since the most recent new moon, for local midnight-ish UTC."""
    t = _dt.datetime(date.year, date.month, date.day, 18, 0,
                     tzinfo=_dt.timezone.utc)
    return ((t - _REF).total_seconds() / 86400.0) % SYNODIC_DAYS


def moon_illumination(date: _dt.date) -> float:
    """Fraction of the lunar disc lit, 0 at new moon and 1 at full."""
    import math
    phase = 2.0 * math.pi * moon_age_days(date) / SYNODIC_DAYS
    return (1.0 - math.cos(phase)) / 2.0


def window(year: int) -> list[_dt.date]:
    """Every date in the fixed seasonal window for `year`."""
    start = _dt.date(year, *WINDOW_START)
    end = _dt.date(year, *WINDOW_END)
    if start < LAYER_FIRST_DAY:
        start = LAYER_FIRST_DAY
    out = []
    d = start
    while d <= end:
        out.append(d)
        d += _dt.timedelta(days=1)
    return out


def nights(year: int, max_illum: float = MAX_ILLUM,
           target: int = TARGET_NIGHTS) -> list[_dt.date]:
    """The dates to read for `year`, darkest moon first then spread in time.

    Candidates are every date in the window with lunar illumination below
    `max_illum`.  If there are more than `target`, the darkest are kept -- so
    the selection is a deterministic function of the year alone and does not
    depend on what GIBS happens to serve.
    """
    cands = [d for d in window(year) if moon_illumination(d) < max_illum]
    cands.sort(key=moon_illumination)
    kept = cands[:target]
    kept.sort()
    return kept


if __name__ == "__main__":
    total = 0
    for y in YEARS:
        ns = nights(y)
        total += len(ns)
        ill = [moon_illumination(d) for d in ns]
        print(f"{y}  {len(ns):2d} nights  illum {min(ill):.3f}..{max(ill):.3f}"
              f"  {ns[0].isoformat()} .. {ns[-1].isoformat()}")
    print(f"total {total} nights x 9 tiles = {total * 9} tile reads")

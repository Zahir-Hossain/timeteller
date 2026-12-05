"""Turning 36 dry seasons of MNDWI into the numbers the page argues about.

The question the chapter asks is "how much of Dhaka's water is gone", and the
honest answer is that it depends on three choices the analyst makes. This module
makes all three explicit and computable:

* **the threshold** -- the MNDWI value above which a cell counts as water;
* **the boundary** -- how far out from the centre of Dhaka "Dhaka" reaches;
* **the baseline and the comparison year** -- which two periods are compared.

Nothing here picks a preferred answer. It computes the whole surface so the page
can let a reader move along it.

Two design decisions that are scientific rather than cosmetic:

**A season is not an epoch.** A single February tells you about one February.
Dhaka's dry-season water varies year to year with rainfall, with the date inside
the window, and with how much boro paddy happens to be flooded on the day. So a
cell is called water *in a period* only if it was water in at least half of the
period's measured seasons. The period is three consecutive measured seasons,
centred on the named year where possible. A one-year flash of floodwater is
therefore not a lake, and a lake missed by one hazy season is still a lake.

**Cloud is absent, not dry.** Where a season has no measurement for a cell, that
season does not vote for that cell in either direction; the denominator shrinks
instead. A cell with no measurement at all in a period is excluded from that
period's accounting entirely rather than counted as land.
"""
import numpy as np

# The MNDWI thresholds the page offers. Xu (2006) proposes zero; the literature
# on turbid South Asian water uses anything from -0.1 to +0.3, and the spread of
# answers across that interval is a large part of this chapter's point.
THRESHOLDS = (-0.10, -0.05, 0.00, 0.05, 0.10, 0.15, 0.20, 0.30)
DEFAULT_THRESHOLD = 0.00

# Dhaka's gazetteer centre point. Used only to draw concentric boundaries; it is
# not an administrative centre and no official boundary is a circle.
CENTRE_WGS84 = (90.4125, 23.8103)

PERIOD_SEASONS = 3          # seasons pooled per epoch
PERIOD_MAJORITY = 0.5       # water in > half of a period's measured seasons


def water(mndwi_i16, valid, threshold):
    """Boolean water mask at one threshold. ``mndwi_i16`` is MNDWI x 10,000."""
    return valid & (mndwi_i16 > int(round(threshold * 10000)))


def period_window(years, year, n=PERIOD_SEASONS):
    """The n measured seasons closest to ``year``, as a sorted list.

    Centred where the archive allows it and one-sided at the ends of the record,
    which is why the first and last epochs of the series are labelled with the
    span they actually pool rather than a single year.
    """
    ys = sorted(years, key=lambda y: (abs(y - year), y))[:n]
    return sorted(ys)


def period_mask(stack, year_index, years, year):
    """Water-in-this-period, and had-any-measurement, for one epoch.

    ``stack`` maps year -> (water, valid) boolean arrays at a fixed threshold.
    """
    win = period_window(years, year)
    votes = np.zeros(next(iter(stack.values()))[0].shape, np.int16)
    seen = np.zeros_like(votes)
    for y in win:
        w, v = stack[y]
        votes += (w & v).astype(np.int16)
        seen += v.astype(np.int16)
    measured = seen > 0
    with np.errstate(invalid="ignore", divide="ignore"):
        frac = np.where(measured, votes / np.maximum(seen, 1), 0.0)
    return (frac > PERIOD_MAJORITY) & measured, measured, win


def transitions(w0, m0, w1, m1):
    """Four-way classification between two epochs, over cells measured in both."""
    both = m0 & m1
    return {"lost": (w0 & ~w1) & both,
            "gained": (~w0 & w1) & both,
            "kept": (w0 & w1) & both,
            "never": (~w0 & ~w1) & both,
            "comparable": both}


def rings(width, height, transform, centre_xy, radii_km):
    """Distance-from-centre in km for every cell, and ring index per cell."""
    cx, cy = centre_xy
    xs = transform.c + transform.a * (np.arange(width) + 0.5)
    ys = transform.f + transform.e * (np.arange(height) + 0.5)
    d = np.hypot(xs[None, :] - cx, ys[:, None] - cy) / 1000.0
    return d.astype(np.float32)

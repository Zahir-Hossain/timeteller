"""Invert NASA GIBS's published colour map for the VIIRS Day/Night Band.

GIBS serves the gap-filled BRDF-corrected Day/Night Band as an 8-bit greyscale
PNG, not as values.  It also publishes, as part of the WMTS capabilities
document, the exact colour map used to make that PNG:

    https://gibs.earthdata.nasa.gov/colormaps/v1.3/
        VIIRS_DayNightBand_At_Sensor_Radiance.xml

That map is a list of 180 non-overlapping radiance intervals in
nW/(cm^2 sr), each assigned one grey level, and the grey levels increase
monotonically with radiance.  So the mapping grey -> interval is exact and
invertible: a pixel of grey level g is known to lie in a published interval.

It is NOT known to a point.  Everything downstream treats a pixel as an
interval and uses the interval midpoint only where a single number is
required, and the top interval is open above 38.2 so the brightest pixels
are censored, not measured.  Both facts are carried in the returned object
rather than left to a comment.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
COLORMAP_XML = os.path.join(HERE, "colormap.xml")

# The radiance colour map's title and declared units, asserted so that a
# silently different colour map cannot be used without the tests noticing.
EXPECTED_TITLE = "Radiance"
EXPECTED_UNITS = "nW/(cm² sr)"

# The grey level GIBS assigns to the lowest radiance interval, [0, 0.1).
# Nothing in a served tile is darker than this.
FLOOR_GREY = 7

# The upper edge of the highest closed interval.  Above this the colour map
# has a single open bin, so radiance is censored rather than measured.
SATURATION = 38.2


@dataclass(frozen=True)
class Bin:
    grey: int
    lo: float
    hi: float
    censored: bool

    @property
    def mid(self) -> float:
        """Interval midpoint.  Meaningless for the censored top bin."""
        if self.censored:
            raise ValueError("the top bin is open above; it has no midpoint")
        return 0.5 * (self.lo + self.hi)


_RANGE = re.compile(r"^([\[(])\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*([\])])$")


def _parse_range(text: str) -> tuple[float, float]:
    m = _RANGE.match(text.strip())
    if not m:
        raise ValueError(f"cannot parse interval {text!r}")
    return float(m.group(2)), float(m.group(3))


def load_bins(path: str = COLORMAP_XML) -> list[Bin]:
    """Return the radiance bins, ascending, one per distinct grey level."""
    root = ET.parse(path).getroot()

    chosen = None
    for cm in root.findall("ColorMap"):
        if cm.get("title") == EXPECTED_TITLE:
            chosen = cm
            break
    if chosen is None:
        raise ValueError(f"no ColorMap titled {EXPECTED_TITLE!r} in {path}")
    units = chosen.get("units")
    if units != EXPECTED_UNITS:
        raise ValueError(f"colour map units are {units!r}, expected {EXPECTED_UNITS!r}")

    bins: list[Bin] = []
    for e in chosen.find("Entries").findall("ColorMapEntry"):
        if e.get("nodata") == "true":
            continue
        rgb = [int(v) for v in e.get("rgb").split(",")]
        if not (rgb[0] == rgb[1] == rgb[2]):
            raise ValueError(f"colour map entry {rgb} is not grey")
        lo, hi = _parse_range(e.get("value"))
        bins.append(Bin(grey=rgb[0], lo=lo, hi=hi, censored=hi > 1000.0))

    bins.sort(key=lambda b: b.grey)

    greys = [b.grey for b in bins]
    if len(set(greys)) != len(greys):
        raise ValueError("two radiance intervals share a grey level")
    los = [b.lo for b in bins]
    if los != sorted(los):
        raise ValueError("grey level is not monotone in radiance")
    if bins[0].grey != FLOOR_GREY:
        raise ValueError(f"lowest grey is {bins[0].grey}, expected {FLOOR_GREY}")
    if sum(b.censored for b in bins) != 1:
        raise ValueError("expected exactly one open-above bin")
    if not bins[-1].censored:
        raise ValueError("the open-above bin is not the brightest one")
    if abs(bins[-1].lo - SATURATION) > 1e-6:
        raise ValueError(f"saturation is {bins[-1].lo}, expected {SATURATION}")
    return bins


def lookup_tables(bins: list[Bin] | None = None):
    """Build 256-entry lookup tables indexed by a tile's grey level.

    Returns ``(lo, hi, mid, valid)``:

    * ``lo[g]``, ``hi[g]`` -- the published interval for grey ``g``.
    * ``mid[g]``           -- its midpoint; for the censored top bin this is
                              set to its lower edge, which is the smallest
                              value consistent with the data, so any sum or
                              mean built from it is a LOWER BOUND.
    * ``valid[g]``         -- whether grey ``g`` appears in the colour map at
                              all.  Greys outside it must never be read as a
                              radiance; a tile containing one is a defect.
    """
    import numpy as np

    if bins is None:
        bins = load_bins()
    lo = np.full(256, np.nan, dtype=np.float32)
    hi = np.full(256, np.nan, dtype=np.float32)
    mid = np.full(256, np.nan, dtype=np.float32)
    valid = np.zeros(256, dtype=bool)
    for b in bins:
        lo[b.grey] = b.lo
        hi[b.grey] = b.hi
        mid[b.grey] = b.lo if b.censored else b.mid
        valid[b.grey] = True
    return lo, hi, mid, valid


if __name__ == "__main__":
    bs = load_bins()
    print(f"{len(bs)} radiance bins, grey {bs[0].grey}..{bs[-1].grey}")
    print(f"  floor      grey {bs[0].grey:3d} -> [{bs[0].lo}, {bs[0].hi})")
    print(f"  last closed grey {bs[-2].grey:3d} -> [{bs[-2].lo}, {bs[-2].hi})")
    print(f"  censored   grey {bs[-1].grey:3d} -> [{bs[-1].lo}, inf)")
    widths = [b.hi - b.lo for b in bs if not b.censored]
    print(f"  bin width  {min(widths):.3f} .. {max(widths):.3f} nW/(cm^2 sr)")

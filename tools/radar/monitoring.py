"""What Bangladesh's national water-quality monitoring holds for this basin.

**This module is a transcription, not a measurement.** Every number in
``REPORTS`` below was read out of a published government PDF; nothing here was
computed from imagery and nothing here validates anything in this chapter. It
exists for one reason: the chapter claims that sediment is *the survivor of two
eliminations and not a measurement of sediment*, and a claim like that is worth
only as much as the search that stands behind it. This module is that search,
written down so the next run does not repeat it and so the page's sentence about
it can be **computed rather than remembered**.

The source is the Department of Environment's annual *Surface and Ground Water
Quality Report*, the national monitoring programme, published at ``doe.gov.bd``.
Three years were read in full: 2021, 2022 and 2023.

The finding is a negative one and it has four independent legs, each of which
alone would be enough to keep this record out of the chapter's argument:

1. **Wrong water body.** The programme monitors *rivers*. This chapter's cohort
   is standing water in *beels* -- the ponds a haor drains to. A river station's
   suspended load is set by discharge from upstream; a beel's is not.
2. **Wrong place.** The programme's only suspended-solids stations in this basin
   are on the Surma, **outside** this chapter's window. The two stations that do
   fall inside the window are on the Kushiyara at Fenchuganj, and they measure
   everything *except* suspended solids. ``ss_inside_window()`` returns empty,
   and that emptiness is asserted rather than asserted-about.
3. **Wrong months.** Sampling is twice a year, in March and in June or July.
   The chapter's pairs run **October to March**, so there is no October
   counterpart anywhere in the series and no within-season change can be formed
   from it at all. ``has_october()`` is False.
4. **Wrong resolution of claim.** Two to four point samples in a river channel
   cannot validate a per-pixel reflectance median over a basin, in either
   direction, even where the dates and the water body happen to line up.

Leg 2 is the one worth knowing about, because it is so nearly the opposite. The
state does measure suspended solids in this river system, in a month this
chapter measures; it just does not do it at either of the two places inside this
window where it already has a technician standing on a bridge.

**Station coordinates are not the report's own.** The reports name their
stations in words -- "Fenchuganj Bridge Point", "Kin Bridge Point" -- and locate
them only on a figure, with no coordinate table. The positions below were
geocoded from OpenStreetMap and are recorded with the name that was geocoded, so
the substitution is visible rather than hidden. ``margin_km`` reports how far
each station sits from the window boundary, which is what makes the uncertainty
legible: Fenchuganj clears the boundary by more than a Landsat scene's worth of
geolocation error several times over, while Kin Bridge sits only a few
kilometres outside it, so that one is reported with its margin and not as a
comfortable fact.
"""
from grid import WINDOW_WGS84

# Mean Earth radius conversions are not wanted here: the window is small and the
# question is "which side of this line", so degrees scaled by a fixed km-per-
# degree is both sufficient and easier to check by hand. 1 degree of latitude is
# 111.32 km; a degree of longitude at 24.5 N is 111.32 * cos(24.5) = 101.3 km.
KM_PER_DEG_LAT = 111.32
KM_PER_DEG_LON = 101.3

CALENDAR = ("January", "February", "March", "April", "May",
            "June", "July", "August", "September", "October",
            "November", "December")

SS = "SS"  # the report's own abbreviation for Suspended Solids, in mg/L

#: One entry per monitoring station the reports place in this river system.
#: ``params`` is the parameter set as the report's annex tables actually publish
#: it for that station, in the report's own abbreviations.
STATIONS = (
    dict(river="Kushiyara", name="Fenchuganj Bridge Point",
         geocoded_as="Fenchuganj, Sylhet, Bangladesh",
         lat=24.697664, lon=91.943377,
         params=("pH", "DO", "BOD", "COD", "TDS", "EC")),
    dict(river="Kushiyara", name="Fenchuganj Fertilizer Industry Point",
         geocoded_as="Fenchuganj, Sylhet, Bangladesh",
         lat=24.697664, lon=91.943377,
         params=("pH", "DO", "BOD", "COD", "TDS", "EC")),
    dict(river="Surma", name="Kin Bridge Point",
         geocoded_as="Keane Bridge, Sylhet, Bangladesh",
         lat=24.887420, lon=91.868094,
         params=("pH", "DO", "BOD", SS, "TDS", "EC")),
    dict(river="Surma", name="Chhatak",
         geocoded_as="Chhatak, Sunamganj, Bangladesh",
         lat=25.033745, lon=91.661829,
         params=("pH", "DO", "BOD", SS, "TDS", "EC")),
)

#: Stations the reports name but whose position was not separately geocoded.
#: They are on the same Surma reach through Sylhet city as Kin Bridge Point and
#: are listed so the station count on the page matches the report's own.
UNGEOCODED = ("Mendibag Point", "Sheaik Ghat")

#: Calendar months in which samples were taken, per river, as the report states
#: in words. The 2023 edition names them for both rivers -- "Data was collected
#: in the months of March and June" for the Surma, "only in the months of March
#: and July" for the Kushiyara -- and its annex tables carry values in exactly
#: those two columns and nowhere else. The 2021 and 2022 editions describe the
#: same twice-a-year cadence without naming the months for every river, so only
#: what a report actually names is recorded.
MONTHS_SAMPLED = {2023: {"Surma": ("March", "June"),
                         "Kushiyara": ("March", "July")}}

#: Months in which this chapter's own looks fall, from ``turbidity.per_season``.
#: Transcribed here so the overlap with the monitoring record is a literal this
#: module can be checked against, rather than a sentence somebody remembers.
#: Nine seasons: early looks in October (3), November (5) and January (1); late
#: looks in December (2), January (2), February (3) and March (2).
CHAPTER_EARLY_MONTHS = ("October", "November", "January")
CHAPTER_LATE_MONTHS = ("December", "January", "February", "March")
CHAPTER_LATE_MARCH_SEASONS = 2
CHAPTER_SEASONS = 9

#: The reasons this record cannot reach the chapter's claim, each sufficient on
#: its own. The page states the COUNT from this tuple rather than spelling a
#: number, so a reason added or dropped here cannot leave the prose saying
#: "three" over a list of four -- which is exactly what the first draft did.
#: The fourth leg in this module's docstring, that a handful of point samples
#: cannot validate a per-pixel median, is deliberately NOT here: it is an
#: argument about what any such record could do, not a property of this one.
REASONS = ("place", "season", "subject")

#: Suspended-solids ranges for the Surma, as the reports' own narrative states
#: them, in mg/L. The 2021 and 2022 figures are quoted by the following year's
#: narrative as well as their own; see ``NOTES``.
SURMA_SS_MG_L = {2021: (24, 68), 2022: (38, 66), 2023: (52, 72)}

#: The 2023 annex table for the Surma, station by station, in mg/L, as printed.
SURMA_SS_2023_BY_STATION = {
    "Mendibag Point": {"March": 64, "July": 64},
    "Kin Bridge Point": {"March": 66, "July": 67},
    "Sheaik Ghat": {"March": 69, "July": 72},
    "Chhatak": {"March": 58, "July": 52},
}

CITATION = ("Department of Environment, Government of the People's Republic of "
            "Bangladesh, Surface and Ground Water Quality Report 2023 "
            "(published 20 June 2024); and the 2022 and 2021 editions of the "
            "same series.")

NOTES = (
    "The 2021 and 2022 editions list no suspended-solids table for the Surma in "
    "their annex contents, yet both narratives quote a suspended-solids range "
    "for it, and the 2023 narrative quotes the 2022 range again. The three "
    "narrative ranges are recorded here and the annex figures only for 2023, "
    "where the table exists. A figure a report states in prose but does not "
    "tabulate is weaker than one it tabulates, and the difference is kept.",
    "The reports disagree with themselves in places unrelated to this basin -- "
    "the Surma's 'average depth 86 m, maximum 170 m' is not credible for this "
    "river and is reproduced verbatim in consecutive editions. Nothing in this "
    "module depends on it; it is recorded as a reason to treat the series as a "
    "monitoring record rather than as a reference measurement.",
)


def inside_window(st):
    """Is this station inside the chapter's measurement window?"""
    w, s, e, n = WINDOW_WGS84
    return w <= st["lon"] <= e and s <= st["lat"] <= n


def margin_km(st):
    """Km from the window boundary: positive inside, negative outside.

    For a station outside, this is the distance to the nearest edge; for one
    inside, the distance to the nearest edge from within. It is the number that
    makes the geocoding substitution legible, so the page quotes it rather than
    claiming a station is simply "outside".
    """
    w, s, e, n = WINDOW_WGS84
    dx = min(st["lon"] - w, e - st["lon"]) * KM_PER_DEG_LON
    dy = min(st["lat"] - s, n - st["lat"]) * KM_PER_DEG_LAT
    if inside_window(st):
        return min(dx, dy)
    # Outside: the shortfall on whichever axis is out of range.
    out = []
    if not (w <= st["lon"] <= e):
        out.append(abs(dx))
    if not (s <= st["lat"] <= n):
        out.append(abs(dy))
    return -min(out)


def measures_ss(st):
    return SS in st["params"]


def ss_stations():
    return tuple(st for st in STATIONS if measures_ss(st))


def ss_inside_window():
    """Stations that measure suspended solids AND sit inside the window.

    This is the function whose emptiness is the finding.
    """
    return tuple(st for st in ss_stations() if inside_window(st))


def inside_stations():
    return tuple(st for st in STATIONS if inside_window(st))


def nearest_ss_outside():
    """The suspended-solids station closest to the window, and its margin."""
    out = [st for st in ss_stations() if not inside_window(st)]
    if not out:
        return None
    return min(out, key=lambda st: -margin_km(st))


def months_sampled(year=2023):
    """Every month the record samples that year, across all rivers."""
    per = MONTHS_SAMPLED.get(year, {})
    seen = {mo for months in per.values() for mo in months}
    return tuple(m for m in CALENDAR if m in seen)


def has_october(year=2023):
    """Does the record sample October, this chapter's commonest early look?

    False is the finding. Without an early look there is no pair, and without a
    pair there is no change to compare against the chapter's own.
    """
    return "October" in months_sampled(year)


def months_shared_with_chapter(year=2023):
    """Months the record samples that are also months this chapter looks in."""
    both = set(CHAPTER_EARLY_MONTHS) | set(CHAPTER_LATE_MONTHS)
    return tuple(m for m in months_sampled(year) if m in both)


def summary(year=2023):
    """The record, reduced to the facts the page states. All derived."""
    near = nearest_ss_outside()
    ins = inside_stations()
    return {
        "citation": CITATION,
        "years_read": sorted(SURMA_SS_MG_L),
        "stations": len(STATIONS) + len(UNGEOCODED),
        "inside_window": len(ins),
        "inside_window_names": [st["name"] for st in ins],
        "inside_window_params": sorted({p for st in ins for p in st["params"]}),
        "ss_inside_window": len(ss_inside_window()),
        "nearest_ss_name": near and near["name"],
        "nearest_ss_river": near and near["river"],
        "nearest_ss_km_outside": near and round(-margin_km(near), 1),
        "months": list(months_sampled(year)),
        "months_by_river": {k: list(v)
                            for k, v in MONTHS_SAMPLED.get(year, {}).items()},
        "shared_months": list(months_shared_with_chapter(year)),
        "late_march_seasons": CHAPTER_LATE_MARCH_SEASONS,
        "seasons": CHAPTER_SEASONS,
        "has_october": has_october(year),
        "reasons": list(REASONS),
        "surma_ss_lo": SURMA_SS_MG_L[year][0],
        "surma_ss_hi": SURMA_SS_MG_L[year][1],
    }


def main(argv):
    """Write ``data/monitoring.json``, or diff it against what is committed.

    This module reads nothing and fetches nothing, so the record it writes is a
    pure function of its own constants. That is what lets continuous
    integration recompute the file with no network and diff it, the same
    guarantee ``depth.json`` and ``turbidity.json`` carry: a figure on the page
    cannot drift from the transcription behind it without the build going red.
    """
    import json
    import os
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "data", "monitoring.json")
    fresh = json.dumps(summary(), indent=1, sort_keys=True) + "\n"
    if "--check" in argv:
        if not os.path.exists(out):
            print(f"monitoring.json is missing: {out}")
            return 1
        have = open(out).read()
        if have != fresh:
            print("monitoring.json differs from a fresh computation")
            import difflib
            for line in list(difflib.unified_diff(
                    have.splitlines(), fresh.splitlines(),
                    "committed", "fresh", lineterm=""))[:40]:
                print(line)
            return 1
        print("monitoring.json recomputes from the module: no differences")
        return 0
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w").write(fresh)
    print(f"wrote {out} ({len(fresh)} bytes)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))

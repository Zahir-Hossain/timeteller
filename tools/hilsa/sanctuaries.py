"""Bangladesh's hilsa sanctuaries, as published -- the law, not a measurement.

Every number in this file is copied from a cited source. Nothing here is
derived from imagery, and nothing here is inferred. Where a source is silent
the field is None and the page says so rather than guessing.

SOURCES

[IIED] Md Monirul Islam, Essam Yassin Mohammed, Liaquat Ali (2016).
  "Economic incentives for sustainable hilsa fishing in Bangladesh: An
  analysis of the legal and institutional framework." Marine Policy 68: 8-22.
  doi:10.1016/j.marpol.2016.02.005. Open access, CC BY-NC-ND 4.0.
  Table 3, "Hilsa sanctuary areas and ban periods", is the only source found
  in this work that publishes COORDINATES for the reach limits. The endpoint
  coordinates below are its, transcribed from degrees and decimal minutes.

[FMARS] Essam Yassin Mohammed, A. B. M. Mahfuzul Haque, Md. Nahiduzzaman
  (2024). "Impact evaluation of hilsa fishery restoration in Bangladesh:
  money well spent?" Frontiers in Marine Science 11: 1437783.
  doi:10.3389/fmars.2024.1437783. Table 1 is the source for the sixth
  sanctuary's legal instrument and for the brood ban's extension.

[DT] Dhaka Tribune, 25 June 2018, "Bangladesh gets its 6th Hilsa sanctuary".
  Source for the sixth sanctuary's reach as two place names and its length.

WHAT IS NOT HERE, AND WHY

- Gazette numbers and dates for the first five sanctuaries. [IIED] names the
  instrument -- the Protection and Conservation of Fish Rules (1985), as
  amended in 2005 and again in 2011 -- but prints no S.R.O. number.
- Day-level start and end dates for the sanctuary closures. [IIED] Table 3
  gives month ranges only ("March-April", "November-January"). The windows
  below are therefore whole months, which is what the source supports.
- Coordinates for the sixth sanctuary. No source read in this work publishes
  any, so it is listed and deliberately NOT drawn.
- The closed season for the sixth sanctuary. [DT] states the rule as it stood
  BEFORE that sanctuary existed ("the first ban of the year is in March-April,
  in all sanctuaries except for the one in Andharmanik River"), so applying it
  to a sanctuary declared three months later would be an inference, not a
  citation. It is left None.
"""

# Degrees and decimal minutes, exactly as [IIED] Table 3 prints them.
def dm(d, m):
    """Degrees and decimal minutes to decimal degrees."""
    return d + m / 60.0


# Each sanctuary's geometry is given in the form its source gives it.
#   "reach"  -- two named limits, so the sanctuary is the channel between them
#   "polygon"-- four named corner points, so the sanctuary is their hull
SANCTUARIES = [
    dict(
        key="meghna", name="Lower Meghna", river="Meghna",
        reach="Shatnol, Chandpur to Char Alexander, Laxmipur",
        length_km=100, declared=2005, district="Chandpur, Laxmipur",
        instrument="Protection and Conservation of Fish Rules (1985), 2005 amendment",
        geometry="reach",
        points=[("Shatnol Point", dm(90, 37.12), dm(23, 28.19)),
                ("Char Alexander Point", dm(90, 49.30), dm(22, 40.92))],
        windows=[("03-01", "04-30")], window_text="March-April",
        source="IIED Table 3",
    ),
    dict(
        key="shahbazpur", name="Shahbazpur Channel", river="Shahbazpur Channel",
        reach="Char Ilisha to Char Pial, Bhola",
        length_km=90, declared=2005, district="Bhola",
        instrument="Protection and Conservation of Fish Rules (1985), 2005 amendment",
        geometry="reach",
        points=[("Char Ilisha Mosque Point", dm(90, 38.85), dm(22, 47.30)),
                ("Char Pial Point", dm(90, 44.81), dm(22, 5.10))],
        windows=[("03-01", "04-30")], window_text="March-April",
        source="IIED Table 3",
    ),
    dict(
        key="tetulia", name="Tetulia", river="Tetulia",
        reach="Bheduria, Bhola to Char Rustam, Patuakhali",
        length_km=100, declared=2005, district="Bhola, Patuakhali",
        instrument="Protection and Conservation of Fish Rules (1985), 2005 amendment",
        geometry="reach",
        points=[("Bheduria Ferryghat Mosque Point", dm(90, 33.89), dm(22, 42.31)),
                ("Mandolbazar (Char Rustam)", dm(90, 31.40), dm(21, 56.32))],
        windows=[("03-01", "04-30")], window_text="March-April",
        source="IIED Table 3",
    ),
    dict(
        key="andharmanik", name="Andharmanik", river="Andharmanik",
        reach="Whole river in Kalapara Upazila, Patuakhali",
        length_km=40, declared=2005, district="Patuakhali",
        instrument="Protection and Conservation of Fish Rules (1985), 2005 amendment",
        geometry="reach",
        points=[("Golbunia Point", dm(90, 19.20), dm(21, 57.68)),
                ("Confluence with the Bay of Bengal", dm(90, 3.91), dm(21, 49.43))],
        # The one sanctuary closed in a different season from all the others.
        windows=[("11-01", "01-31")], window_text="November-January",
        source="IIED Table 3",
    ),
    dict(
        key="padma", name="Lower Padma", river="Padma",
        reach="Naria and Bhedarganj, Shariatpur to Matlab, Chandpur",
        length_km=20, declared=2011, district="Shariatpur, Chandpur",
        instrument="Protection and Conservation of Fish Rules (1985), 2011 amendment",
        geometry="polygon",
        points=[("Kachikata Point", dm(90, 32.6), dm(23, 19.8)),
                ("Bhonikara Point", dm(90, 28.8), dm(23, 18.4)),
                ("Beparipara Point", dm(90, 37.7), dm(23, 15.9)),
                ("Tarabunia Point", dm(90, 35.1), dm(23, 13.5))],
        windows=[("03-01", "04-30")], window_text="March-April",
        source="IIED Table 3",
    ),
]

# Declared, and deliberately not drawn: no source read here publishes a
# coordinate for either limit, and no source states its closed season.
UNMAPPED = [
    dict(
        key="hizla", name="Meghna at Hizla-Mehendiganj", river="Meghna",
        reach="Hizla to Mehendiganj, Barisal",
        length_km=83, declared=2018, district="Barisal",
        instrument="S.R.O. No. 268-Law/2018 of 10 September 2018, under the "
                   "Protection and Conservation of Fish Act (1950)",
        geometry=None, points=[], windows=None, window_text=None,
        source="FMARS Table 1; DT",
        why_not_drawn="No source read in this work publishes a coordinate for "
                      "either limit, and none states which months it closes.",
    ),
]

# A different instrument, over a different and much larger area: the annual
# closure over the brood hilsa spawning grounds. It is listed in TIME only.
# [FMARS] Table 1: "Brood hilsa ban extended from 11 to 22 days / September 13,
# 2016". [IIED] Sections 4.1.1 and 4.1.3 describe the earlier 11-day rule as
# "5 days before, 5 days after and the day of the full moon itself" of the
# full moon first appearing in the Bengali month of Aswin.
#
# Its area is NOT drawn on the page. [IIED] Table 4 names four spawning-ground
# points and [FMARS] gives none, so no polygon for it could be sourced.
BROOD_BAN = dict(
    name="Brood hilsa closure",
    days=22,
    extended_from=11, extended_on="2016-09-13",
    dating_rule="Set each year around the Aswin full moon; the dates are "
                "announced annually and are not fixed to a calendar date.",
    area_note="A separate instrument over the spawning grounds, a much larger "
              "area than the sanctuaries. No source read here publishes its "
              "boundary, so it is shown on the calendar and not on the map.",
    # The one year whose dates this work sourced, from the start date reported
    # across several Bangladeshi outlets on 7 October 2026.
    example_year=2026, example_start="2026-10-08", example_end="2026-10-29",
    source="FMARS Table 1; IIED 4.1.1, 4.1.3; 2026 dates from press reports",
)


def day_in_window(doy, start, end, year=2025):
    """Is day-of-year `doy` inside a month-day window, which may wrap the year?"""
    import datetime as dt
    s = dt.date(year, int(start[:2]), int(start[3:])).timetuple().tm_yday
    e = dt.date(year, int(end[:2]), int(end[3:])).timetuple().tm_yday
    return (s <= doy <= e) if s <= e else (doy >= s or doy <= e)


def closure_days(sanc, year=2025):
    """How many days of `year` this sanctuary is closed, counted day by day."""
    import datetime as dt
    n = 366 if (year % 4 == 0 and (year % 100 or year % 400 == 0)) else 365
    return sum(1 for d in range(1, n + 1)
               if any(day_in_window(d, s, e, year) for s, e in sanc["windows"]))

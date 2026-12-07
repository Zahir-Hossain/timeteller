"""The external series this chapter is tested against, with its provenance.

Nothing here is measured from imagery.  It is the independent yardstick: if
night lights were a measurement of electrification, this is the curve they
would have to reproduce.  The point of the chapter is that they do not.

Access to electricity, % of population, Bangladesh.  World Bank indicator
`EG.ELC.ACCS.ZS`, read from `api.worldbank.org/v2` on 8 December 2026;
the API reported `lastupdated: 2026-11-11`.  The series is compiled from
household surveys and is revised, which is why it is not monotone -- it falls
from 65.5 in 2012 to 61.5 in 2013 and from 88.0 in 2017 to 86.9 in 2018.
That wobble is in the reference, not in anything measured here, and it is
worth showing: the yardstick has error bars too.
"""

WORLD_BANK_INDICATOR = "EG.ELC.ACCS.ZS"
WORLD_BANK_RETRIEVED = "2026-12-08"
WORLD_BANK_LAST_UPDATED = "2026-11-11"
WORLD_BANK_URL = ("https://api.worldbank.org/v2/country/BGD/indicator/"
                  "EG.ELC.ACCS.ZS?format=json")

ACCESS_PCT = {
    2010: 55.3, 2011: 59.6, 2012: 65.5, 2013: 61.5, 2014: 62.4,
    2015: 74.0, 2016: 75.9, 2017: 88.0, 2018: 86.9, 2019: 92.2,
    2020: 96.2, 2021: 99.0, 2022: 99.4, 2023: 99.5, 2024: 99.5,
}

# Kyba et al. 2017, the standard reference for what the Day/Night Band can and
# cannot see.  Quoted phrases are verbatim from the paper and are the only
# claims this chapter makes about the sensor's spectral response.
KYBA = {
    "authors": "Kyba CCM, Kuester T, Sánchez de Miguel A, Baugh K, "
               "Jechow A, Hölker F, Bennie J, Elvidge CD, Gaston KJ, "
               "Guanter L",
    "title": "Artificially lit surface of Earth at night increasing in "
             "radiance and extent",
    "journal": "Science Advances",
    "volume": "3", "issue": "11", "article": "e1701528", "year": 2017,
    "doi": "10.1126/sciadv.1701528",
    "band": "500 to 900 nm",
    # Verbatim, Materials and Methods.
    "blind": "effectively blind",
    "blind_range": "below 500 nm",
    "led_effect": "results in a decrease in the radiance observed by DNB",
    "led_magnitude": "decreases in radiance of ~30% could be due to a "
                     "complete lighting transition from high-pressure sodium "
                     "to LED lamps",
    "lower_bound": "actually lower bounds on the increase of lighting in the "
                   "human visual range",
}

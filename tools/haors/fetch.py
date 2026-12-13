"""Scene selection and windowed reads from Landsat Collection 2 Level-2.

Source: Microsoft Planetary Computer, collection ``landsat-c2-l2``, carrying USGS
Landsat Collection 2 Level-2 surface reflectance. Asset hrefs are signed with a
short-lived SAS token from ``/api/sas/v1/token/{collection}``. No key.

Three choices here are scientific rather than conveniences:

* **One path/row for the whole series.** Every scene is WRS-2 path 136, row 043.
  See ``grid.py``.

* **The season, not the year, is the unit.** A *drawdown season* runs from
  1 October to 31 March and is labelled by the year of its October, so the
  filling and the emptying of one flood belong to one season rather than being
  split across two calendar years. Every scene carries ``doy``, its day within
  that season, because in a basin that is draining, **when in the season the
  satellite passed is part of the measurement**: between 1 November and 20 March
  the water area of this window falls by roughly a factor of five, so two scenes
  three weeks apart are not two looks at the same state.

* **Landsat 7 SLC-off scenes are kept, but taken last.** Nothing here depends on
  connectivity, so a scan-gap is simply an unobserved pixel, carried in the
  validity mask and divided out of the occurrence. But the gaps are fixed in
  scene geometry, so an accumulation built mostly from SLC-off scenes leaves the
  same stripes thinly observed everywhere. Selection therefore prefers gap-free
  scenes, and every pixel carries how many valid observations it actually got.

The monsoon itself is **not** in this record, and that is a measured limit rather
than a choice: of 1,190 scenes of this path/row between 1988 and 2026, only
**15** fall in June-September with 10% cloud or less, and one five-year epoch has
none at all. An optical satellite cannot see a Bengal monsoon. What it can see is
the drawdown that follows it.
"""
import datetime as dt
import json
import time
import urllib.parse
import urllib.request

import numpy as np
import rasterio
from rasterio.windows import from_bounds

from grid import EPSG, PIXEL_KM2, window_utm

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2"

# Landsat Collection 2 Level-2 surface reflectance scaling (USGS DN -> reflectance)
SR_SCALE, SR_OFFSET = 0.0000275, -0.2

WRS_PATH, WRS_ROW = "136", "043"
MAX_CLOUD = 10.0

SEASON_START = (10, 1)          # 1 October
SEASON_DAYS = 182               # through 31 March

# The six stages of the drawdown the map object is measured at, as
# day-of-season ranges. Each one is a calendar month of the season, and each is
# measured in its own right: the page never interpolates the picture between two
# stages, because an interpolation across an unobserved month would invent a
# measurement. The boundaries are the months rather than anything tuned -- the
# catalogue's coverage is close to even across the season (39 to 72 scenes per
# stage), so no stage has to be stretched to be populated.
STAGES = (("october",  (0, 30)),
          ("november", (31, 60)),
          ("december", (61, 91)),
          ("january",  (92, 122)),
          ("february", (123, 150)),
          ("march",    (151, 181)))
STAGE_LABEL = {"october": "October", "november": "November",
               "december": "December", "january": "January",
               "february": "February", "march": "March"}

# The two stages the ledger compares: the basin at its fullest in the record and
# at its emptiest.
FULL_STAGE, EMPTY_STAGE = "november", "march"
FULL = dict(STAGES)[FULL_STAGE]
EMPTY = dict(STAGES)[EMPTY_STAGE]

# The start of the drawdown, used ONLY by ``reference.py`` to define ground that
# is dry even before the basin has emptied. It is not one of the two states the
# map compares.
ONSET = (0, 30)                 # 1 .. 31 October

# The three MNDWI cut-offs everything is accumulated at, so the reader can move
# the water definition without the imagery being read again.
MNDWI_THRESHOLDS = (-0.10, 0.00, 0.10)

SEASONS = tuple(range(1987, 2027))
# Five-year epochs over the seasons, used only for grouping the curve.
EPOCHS = tuple((a, min(a + 4, 2026)) for a in range(1987, 2027, 5))

# The SAS token Planetary Computer hands out is short-lived, and a full pass over
# this series takes about half an hour -- long enough to outlive one. Caching it
# for the life of the process is what killed the first full run at scene 141 of
# 325: every read after the expiry failed with "TIFFReadEncodedTile() failed",
# which looks like a corrupt file and is not one. The token carries its own
# expiry in its `se=` field, so it is parsed and the token renewed ahead of it.
_token = None
_token_expires = 0.0
TOKEN_MARGIN_S = 300        # renew this long before the stated expiry


def _expiry_of(token):
    """The `se=` expiry in a SAS token, as a POSIX timestamp, or 0 if absent."""
    for part in token.split("&"):
        if part.startswith("se="):
            raw = urllib.parse.unquote(part[3:])
            try:
                return dt.datetime.fromisoformat(
                    raw.replace("Z", "+00:00")).timestamp()
            except ValueError:
                return 0.0
    return 0.0


def sas_token(force=False):
    global _token, _token_expires
    if force or _token is None or time.time() > _token_expires - TOKEN_MARGIN_S:
        _token = json.load(urllib.request.urlopen(SAS, timeout=60))["token"]
        _token_expires = _expiry_of(_token) or (time.time() + 1800)
    return _token


def sign(href, force=False):
    return f"{href}?{sas_token(force=force)}"


def season_of(datestr):
    """The drawdown season a date belongs to, labelled by its October's year."""
    y, m = int(datestr[:4]), int(datestr[5:7])
    return y if m >= SEASON_START[0] else y - 1


def day_of_season(datestr):
    """Days since 1 October of this date's drawdown season. 1 Oct is 0."""
    d = dt.date(int(datestr[:4]), int(datestr[5:7]), int(datestr[8:10]))
    return (d - dt.date(season_of(datestr), *SEASON_START)).days


def in_window(doy, window):
    return window[0] <= doy <= window[1]


def is_slc_off(c):
    """Landsat 7 after the scan line corrector failed on 31 May 2003."""
    return c["platform"] == "landsat-7" and c["date"] > "2003-05-31"


def unusable_because(c):
    """Why a candidate is excluded before it is ever read, or None."""
    if c["cloud"] is None:
        return "no cloud cover in the scene metadata"
    if c["cloud"] > MAX_CLOUD:
        return f"cloud cover {c['cloud']:.1f}% over the {MAX_CLOUD:.0f}% limit"
    if not 0 <= c["doy"] < SEASON_DAYS:
        return "outside the 1 October to 31 March drawdown season"
    return None


def _post(body, timeout=90):
    req = urllib.request.Request(
        STAC, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Accept": "application/geo+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def search_season(season, retries=3):
    """Every scene of this path/row in one drawdown season, usable or not."""
    lo = f"{season}-10-01"
    hi = f"{season + 1}-03-31"
    out, body = [], {"collections": ["landsat-c2-l2"], "limit": 200,
                     "datetime": f"{lo}/{hi}",
                     "intersects": {"type": "Point",
                                    "coordinates": [91.90, 24.55]}}
    last = None
    for attempt in range(retries):
        try:
            fc = _post(body)
            break
        except Exception as e:                                  # noqa: BLE001
            last = e
    else:
        raise RuntimeError(f"STAC search failed for season {season}: {last}")
    for f in fc.get("features", []):
        p = f["properties"]
        if (p.get("landsat:wrs_path"), p.get("landsat:wrs_row")) != (WRS_PATH, WRS_ROW):
            continue
        date = p.get("datetime", "")[:10]
        out.append({"id": f["id"], "date": date, "platform": p.get("platform"),
                    "cloud": p.get("eo:cloud_cover"),
                    "season": season_of(date), "doy": day_of_season(date),
                    "item": f})
    return sorted(out, key=lambda c: c["date"])


def ordered(cands):
    """Gap-free scenes first, then SLC-off, each group in date order."""
    return sorted(cands, key=lambda c: (is_slc_off(c), c["date"]))


def read_scene(item):
    """(mndwi, valid) for one STAC item over the measurement window.

    ``valid`` is False wherever the pixel is absent, flagged cloud, flagged cloud
    shadow, or where the MNDWI denominator is too near zero to divide by.
    """
    bnd = window_utm()
    a = item["assets"]

    def band(name, force=False):
        with rasterio.open(sign(a[name]["href"], force=force)) as ds:
            w = from_bounds(*bnd, transform=ds.transform)
            w = w.round_offsets().round_lengths()
            return ds.read(1, window=w)

    def read3(force=False):
        return (band("green", force), band("swir16", force),
                band("qa_pixel", force))

    try:
        g_raw, s_raw, qa_raw = read3()
    except Exception:                                           # noqa: BLE001
        # One retry with a freshly minted token. An expired token presents as a
        # tile-read failure, which is indistinguishable from a corrupt asset
        # until you try again with a good one; if the retry fails too, the
        # exception is allowed out rather than being recorded as a measurement.
        g_raw, s_raw, qa_raw = read3(force=True)

    green = g_raw.astype(np.float32) * SR_SCALE + SR_OFFSET
    swir = s_raw.astype(np.float32) * SR_SCALE + SR_OFFSET
    qa = qa_raw.astype(np.uint16)

    # qa_pixel: bit 0 fill (an ABSENT pixel is marked 1, not 0), bit 1 dilated
    # cloud, bit 3 cloud, bit 4 cloud shadow.
    bad = ((qa & 1) != 0) | ((qa & (1 << 1)) != 0) \
        | ((qa & (1 << 3)) != 0) | ((qa & (1 << 4)) != 0)

    den = green + swir
    valid = (~bad) & (np.abs(den) > 1e-6)
    mndwi = np.zeros(green.shape, dtype=np.float32)
    np.divide(green - swir, den, out=mndwi, where=valid)
    return mndwi, valid


# Areas are stored to 0.01 km2, which is about one hectare and an order of
# magnitude finer than anything the page reports.
AREA_DP = 2


def areas_km2(mndwi, valid):
    """Water area at each threshold, and the observed area, in km2.

    Rounded to ``AREA_DP`` decimal places; see the constant.
    """
    n = int(valid.sum())
    out = {"observed_km2": round(n * PIXEL_KM2, AREA_DP),
           "valid_pct": round(float(valid.mean()) * 100, 2)}
    for t in MNDWI_THRESHOLDS:
        wet = int((valid & (mndwi > t)).sum())
        out[f"water_km2@{t:+.2f}"] = round(wet * PIXEL_KM2, AREA_DP)
        out[f"water_pct@{t:+.2f}"] = round(wet / max(n, 1) * 100, 3)
    return out

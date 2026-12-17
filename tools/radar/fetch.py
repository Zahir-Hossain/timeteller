"""Scene selection and windowed reads from Sentinel-1 RTC.

Source: Microsoft Planetary Computer, collection ``sentinel-1-rtc``, carrying
Sentinel-1 IW GRD **radiometrically terrain-corrected** gamma-nought. Hrefs are
signed with the short-lived SAS token handled by ``tools/pcsas.py``. No key was
needed on 16 December 2026; that is an observation about one night and not a
guarantee, so a read failure should be probed rather than assumed to be a bug.

Three choices here are scientific rather than conveniences.

* **`sentinel-1-rtc`, not `sentinel-1-grd`.** The GRD collection is *not
  geocoded*: it carries ``CRS: None``, an identity transform and a nominal
  resolution of 1.0, because it is in radar geometry. Using it would mean doing
  terrain correction here. RTC is already corrected, in EPSG:32646 at 10 m --
  the same UTM zone chapter nine's window sits in -- so every acquisition is a
  plain windowed, averaged copy onto the measurement grid.

* **One relative orbit for the whole series.** Radar backscatter depends on the
  incidence angle, which depends on where in the swath the ground sits, so two
  orbits are two instruments. Relative orbit **41, ascending** carries 340
  acquisitions over this window between November 2014 and December 2026 and
  covers all twelve calendar months 25 to 32 times each. Orbit 77, descending,
  carries another 325 and is held back deliberately as an **independent second
  geometry** for the instrument check in ``compare.py`` rather than mixed in.

* **The calendar month is the unit, pooled over twelve years.** Chapter nine
  could only measure the drained half of the year, because of 1,179 Landsat
  scenes over this basin only 15 in June-September carry 10% cloud or less.
  Radar does not care about cloud, so the axis here is the **whole annual
  cycle**: water occurrence per pixel for each of the twelve months. That is the
  one thing this instrument can do and the optical record cannot.

The threshold is the weak point and is treated as one. Open water is dark to
radar because a smooth surface reflects the pulse away from the sensor, and the
VV cut-off for open water sits somewhere in the **-20 to -14 dB** range in the
literature. Nothing here calibrates it from first principles. Three rungs are
carried through the whole pipeline -- -20, -18 and -16 dB -- and ``compare.py``
then asks which of them best reproduces the optical water map on dates where
both instruments saw this ground within a few days of each other. That is a
calibration against a different instrument, not a validation of either.
"""
import json
import os
import pathlib
import sys

import numpy as np

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
# RTC assets are named ``iw-vv.rtc.tiff``. The Landsat pipelines in this
# repository set this variable to ".tif" alone, which makes GDAL refuse a .tiff
# href with "does not exist in the file system" -- a message that reads as a
# missing asset and is an extension filter. Both spellings are allowed here.
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif,.tiff")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")

import rasterio  # noqa: E402
from rasterio.enums import Resampling  # noqa: E402
from rasterio.windows import from_bounds  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pcsas  # noqa: E402

from grid import grid, window_utm  # noqa: E402

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
COLLECTION = "sentinel-1-rtc"

ORBIT = 41
ORBIT_STATE = "ascending"
CHECK_ORBIT = 77
CHECK_ORBIT_STATE = "descending"

# Decibel rungs carried end to end. Written as literals, in order, lowest first.
THRESHOLDS_DB = (-20.0, -18.0, -16.0)
PRIMARY_DB = -18.0

# A scene is accepted only if the whole measurement window is inside its
# footprint. Sentinel-1 slices the swath along-track, so a window near a slice
# boundary is partly nodata, and a partly-observed scene pooled with whole ones
# would thin one stripe of the accumulation for reasons that have nothing to do
# with water.
MIN_VALID = 0.999

NODATA = -32768.0
DIR = pathlib.Path(__file__).resolve().parent
CACHE = DIR / "cache"
DATA = DIR / "data"


def _post(body):
    import urllib.request
    req = urllib.request.Request(
        STAC, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as f:
        return json.load(f)


def search(orbit=ORBIT, state=ORBIT_STATE, start="2014-01-01", end="2026-12-16"):
    """Every RTC acquisition of one relative orbit intersecting the window.

    Paged to exhaustion. This collection's responses carry ``numberReturned``
    and **no** ``numberMatched``: a census that read the absent field as a count
    reported zero Sentinel-1 scenes over Bangladesh in every year, which is
    impossible while the constellation flies. A count has to be a count.
    """
    from grid import WINDOW_WGS84
    l, b, r, t = WINDOW_WGS84
    poly = {"type": "Polygon",
            "coordinates": [[[l, b], [r, b], [r, t], [l, t], [l, b]]]}
    out, token, pages = [], None, 0
    while True:
        body = {"collections": [COLLECTION], "intersects": poly, "limit": 500,
                "datetime": f"{start}T00:00:00Z/{end}T00:00:00Z"}
        if token:
            body["token"] = token
        d = _post(body)
        pages += 1
        out += d["features"]
        nxt = [x for x in d.get("links", []) if x.get("rel") == "next"]
        if not nxt:
            break
        token = nxt[0].get("body", {}).get("token")
        if token is None or pages > 60:
            break
    keep = []
    for f in out:
        p = f["properties"]
        # Platform strings change case mid-record -- SENTINEL-1A early, 1a/1c/1d
        # from 2025 -- so anything grouping by platform must fold case or it
        # will report two constellations.
        if p.get("sat:relative_orbit") != orbit:
            continue
        if (p.get("sat:orbit_state") or "").lower() != state.lower():
            continue
        keep.append({
            "id": f["id"],
            "datetime": p["datetime"],
            "date": p["datetime"][:10],
            "platform": (p.get("platform") or "").upper(),
            "polarizations": p.get("sar:polarizations"),
            "mode": p.get("sar:instrument_mode"),
            "relative_orbit": p.get("sat:relative_orbit"),
            "orbit_state": p.get("sat:orbit_state"),
            "vv": f["assets"]["vv"]["href"],
            # Cross-polarized VH, present only on dual-polarization
            # acquisitions. Over this window every pass before 2017-02-18 is
            # single-pol VV (``1SSV`` in the product id) and carries no VH
            # asset at all, so this is ``None`` for 52 of the 340 scenes. Taken
            # from the item's own asset dictionary rather than derived from the
            # VV href by string substitution.
            "vh": (f["assets"].get("vh") or {}).get("href"),
        })
    keep.sort(key=lambda s: s["datetime"])
    return keep


def read_vv(href):
    """Window of VV gamma-nought on the measurement grid, plus its valid mask.

    Returned in **linear power**, not dB. The 3x3 average onto a 30 m pixel is
    done by GDAL over the linear band; converting to dB first would average
    logarithms. Callers convert once, at the end.
    """
    l, b, r, t = window_utm()
    tr, W, H = grid()

    def once(force=False):
        signed = pcsas.sign(href, COLLECTION, force=force)
        with rasterio.open(signed) as ds:
            if ds.crs is None or ds.crs.to_epsg() != 32646:
                raise ValueError(f"unexpected CRS {ds.crs} -- radar geometry?")
            win = from_bounds(l, b, r, t, ds.transform)
            a = ds.read(1, window=win, out_shape=(H, W),
                        resampling=Resampling.average,
                        boundless=True, fill_value=ds.nodata)
            nod = ds.nodata if ds.nodata is not None else NODATA
        return a, nod

    a, nod = pcsas.with_retry(once)
    valid = np.isfinite(a) & (a != nod) & (a > 0)
    return a, valid


def to_db(a, valid):
    db = np.full(a.shape, np.nan, dtype=np.float32)
    db[valid] = 10.0 * np.log10(a[valid])
    return db


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "main"
    if which == "check":
        s = search(CHECK_ORBIT, CHECK_ORBIT_STATE)
    else:
        s = search()
    DATA.mkdir(exist_ok=True)
    name = "scenes.json" if which == "main" else "scenes_check.json"
    (DATA / name).write_text(json.dumps(s, indent=1))
    print(f"{len(s)} scenes  {s[0]['date']} .. {s[-1]['date']}  -> data/{name}")
    import collections
    mo = collections.Counter(x["date"][5:7] for x in s)
    print("  per month " + " ".join(f"{m}:{c}" for m, c in sorted(mo.items())))

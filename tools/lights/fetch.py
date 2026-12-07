"""Read the nights, turn grey levels into radiance, keep the per-pixel median.

One epoch = one year's median over the nights `dates.nights(year)` chooses.
Everything is read on the native level-7 GIBS grid and cropped to the frame in
`grid.py`, so no epoch is ever reprojected or resampled.

Failure handling, which matters more here than anywhere else in the pipeline:

* A tile that will not fetch is a **failure**, never a dark tile.  If any of
  the nine tiles of a night fails, that whole night is dropped and recorded in
  the log as dropped, with the reason.  A missing tile read as zero radiance
  would make the country look darker in exactly the years the service was
  flaky.
* A grey level that does not appear in the published colour map is a
  **defect**, not a value.  Those pixels are excluded from that night and
  counted.  Over the whole record the count should be zero; the log says so
  rather than leaving it assumed.
* A pixel's radiance is the midpoint of its published interval, except in the
  top bin, which is open above 38.2 nW/(cm^2 sr).  There the lower edge is
  used, so anything derived from it is a LOWER BOUND, and `censored_frac`
  records how much of each epoch is in that bin.
"""

from __future__ import annotations

import concurrent.futures as _cf
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

import numpy as np

import cmap
import dates as dates_mod
import grid

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
RETRIES = 3
TIMEOUT = 60
WORKERS = 9


def _get(url: str) -> bytes:
    last = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "timeteller/lights (research)"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                if r.status != 200:
                    raise urllib.error.HTTPError(url, r.status, "not 200", r.headers, None)
                return r.read()
        except Exception as exc:                      # noqa: BLE001
            last = exc
            if attempt < RETRIES - 1:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def _grey_mosaic(date: str, sat: str = "snpp") -> np.ndarray:
    """The frame's grey levels for one night, as uint8, or raise."""
    from PIL import Image

    cols, rows = grid.tiles_needed()
    cols, rows = list(cols), list(rows)
    out = np.zeros((len(rows) * grid.TILE, len(cols) * grid.TILE), dtype=np.uint8)

    jobs = [(ri, ci, r, c) for ri, r in enumerate(rows) for ci, c in enumerate(cols)]

    def one(job):
        ri, ci, r, c = job
        raw = _get(grid.tile_url(date, r, c, sat=sat))
        im = Image.open(io.BytesIO(raw))
        a = np.array(im.convert("RGB"))
        if a.shape[:2] != (grid.TILE, grid.TILE):
            raise RuntimeError(f"tile {r}/{c} is {a.shape[:2]}, expected "
                               f"{(grid.TILE, grid.TILE)}")
        if not (np.array_equal(a[..., 0], a[..., 1])
                and np.array_equal(a[..., 1], a[..., 2])):
            raise RuntimeError(f"tile {r}/{c} is not greyscale")
        return ri, ci, a[..., 0]

    with _cf.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for ri, ci, g in ex.map(one, jobs):
            out[ri * grid.TILE:(ri + 1) * grid.TILE,
                ci * grid.TILE:(ci + 1) * grid.TILE] = g

    # Crop the tile mosaic to the frame.
    ox = cols[0] * grid.TILE
    oy = rows[0] * grid.TILE
    return out[grid.Y0 - oy:grid.Y1 - oy, grid.X0 - ox:grid.X1 - ox]


def fetch_year(year: int, force: bool = False, sat: str = "snpp") -> dict:
    """Build (or load) one epoch.  Returns its log entry."""
    os.makedirs(CACHE, exist_ok=True)
    tag = "" if sat == "snpp" else f"-{sat}"
    path = os.path.join(CACHE, f"{year}{tag}.npz")
    logp = os.path.join(CACHE, f"{year}{tag}.json")
    if os.path.exists(path) and os.path.exists(logp) and not force:
        with open(logp) as fh:
            return json.load(fh)

    lo_t, hi_t, mid_t, valid_t = cmap.lookup_tables()
    wanted = dates_mod.nights(year)

    stack, used, dropped = [], [], []
    bad_grey = 0
    censored_counts = []
    t0 = time.time()
    for d in wanted:
        iso = d.isoformat()
        try:
            g = _grey_mosaic(iso, sat=sat)
        except Exception as exc:                      # noqa: BLE001
            dropped.append({"date": iso, "reason": str(exc)[:200]})
            print(f"  {year} {iso}  DROPPED  {str(exc)[:110]}", flush=True)
            continue
        ok = valid_t[g]
        n_bad = int((~ok).sum())
        bad_grey += n_bad
        rad = mid_t[g].astype(np.float32)
        rad[~ok] = np.nan
        cens = float((g == 255).mean())
        censored_counts.append(cens)
        stack.append(rad)
        used.append(iso)
        print(f"  {year} {iso}  ok  censored {cens*100:5.2f}%"
              f"  bad-grey {n_bad}", flush=True)

    if not stack:
        raise RuntimeError(f"{year}: every night was dropped; refusing to "
                           f"record an epoch with no observations")

    arr = np.stack(stack, axis=0)
    with np.errstate(all="ignore"):
        median = np.nanmedian(arr, axis=0).astype(np.float32)
        count = np.sum(~np.isnan(arr), axis=0).astype(np.uint8)
    del arr

    np.savez_compressed(path, median=median, count=count)
    entry = {
        "year": year,
        "nights_wanted": [d.isoformat() for d in wanted],
        "nights_used": used,
        "nights_dropped": dropped,
        "bad_grey_pixels": bad_grey,
        "censored_frac_per_night": [round(c, 6) for c in censored_counts],
        "median_censored_frac": round(float((median >= cmap.SATURATION).mean()), 6),
        "seconds": round(time.time() - t0, 1),
        "satellite": sat,
        "layer": grid.LAYERS[sat],
        "frame": {"x0": grid.X0, "x1": grid.X1, "y0": grid.Y0, "y1": grid.Y1},
    }
    with open(logp, "w") as fh:
        json.dump(entry, fh, indent=1)
    print(f"{year}: {len(used)}/{len(wanted)} nights, "
          f"{entry['seconds']}s, median censored "
          f"{entry['median_censored_frac']*100:.3f}%", flush=True)
    return entry


def load_year(year: int, sat: str = "snpp"):
    tag = "" if sat == "snpp" else f"-{sat}"
    z = np.load(os.path.join(CACHE, f"{year}{tag}.npz"))
    return z["median"], z["count"]


if __name__ == "__main__":
    argv = sys.argv[1:]
    sat = "snpp"
    if argv and argv[0] in grid.LAYERS:
        sat = argv.pop(0)
    years = [int(a) for a in argv] if argv else dates_mod.YEARS
    if sat == "noaa20":
        years = [y for y in years if y >= grid.NOAA20_FIRST_YEAR]
    log = {}
    for y in years:
        log[y] = fetch_year(y, sat=sat)
    tag = "" if sat == "snpp" else f"-{sat}"
    with open(os.path.join(CACHE, f"fetch-log{tag}.json"), "w") as fh:
        json.dump(log, fh, indent=1)
    tot_used = sum(len(v["nights_used"]) for v in log.values())
    tot_drop = sum(len(v["nights_dropped"]) for v in log.values())
    tot_bad = sum(v["bad_grey_pixels"] for v in log.values())
    print(f"\n{len(log)} epochs, {tot_used} nights used, {tot_drop} dropped, "
          f"{tot_bad} pixels with a grey level not in the colour map")

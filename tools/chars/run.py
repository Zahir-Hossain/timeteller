"""Fetch one dry season scene per year and cache its water index.

Run: python3 run.py            # all years
     python3 run.py 1988 1995  # a subset

Caches ``cache/<year>.npz`` holding MNDWI as int16 scaled by 10,000 and the
validity mask bit-packed. Measurement reads the cache, so a threshold or
definition can be changed and re-measured without re-downloading 38 years of
imagery.
"""
import json
import os
import sys
import time

import numpy as np

import fetch
import measure
from grid import grid

CACHE = os.path.join(os.path.dirname(__file__), "cache")
YEARS = list(range(1988, 2027))


def cache_path(y):
    return os.path.join(CACHE, f"{y}.npz")


def build(year):
    c, cands = fetch.pick(year)
    if c is None:
        return {"year": year, "status": "no usable scene",
                "candidates": [{"id": i, "cloud": cc, "why": w} for i, cc, w in cands]}
    t0 = time.time()
    s = fetch.read_scene(c["item"])
    m = measure.mndwi(s["green"], s["swir"])
    bad = ~np.isfinite(m)
    m = np.where(bad, 0.0, m)
    valid = s["valid"] & ~bad
    np.savez_compressed(cache_path(year),
                        mndwi=np.clip(np.rint(m * 10000), -32768, 32767).astype(np.int16),
                        valid=np.packbits(valid),
                        cloudy=np.packbits(s["cloudy"]))
    return {"year": year, "status": "ok", "scene": c["id"], "date": str(c["date"]),
            "platform": c["platform"], "cloud": c["cloud"],
            "valid_frac": round(float(valid.mean()), 5),
            "cloudy_frac": round(float(s["cloudy"].mean()), 5),
            "seconds": round(time.time() - t0, 1),
            "candidates": [{"id": i, "cloud": cc, "why": w} for i, cc, w in cands]}


def main():
    os.makedirs(CACHE, exist_ok=True)
    years = [int(a) for a in sys.argv[1:]] or YEARS
    log_path = os.path.join(CACHE, "fetch-log.json")
    log = json.load(open(log_path)) if os.path.exists(log_path) else {}
    for y in years:
        if str(y) in log and log[str(y)].get("status") == "ok" and os.path.exists(cache_path(y)):
            print(f"{y} cached", flush=True)
            continue
        try:
            r = build(y)
        except Exception as e:
            r = {"year": y, "status": f"error: {type(e).__name__}: {e}"}
        log[str(y)] = r
        json.dump(log, open(log_path, "w"), indent=1, sort_keys=True)
        print(f"{y} {r['status']} {r.get('scene','')} {r.get('platform','')} "
              f"cc={r.get('cloud','')} {r.get('seconds','')}s", flush=True)


if __name__ == "__main__":
    main()

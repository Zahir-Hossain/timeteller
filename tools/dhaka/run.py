"""Fetch one dry season per year, 1990-2026, and cache its MNDWI.

    python3 run.py              # every year
    python3 run.py 1990 1991    # a subset

Caches ``cache/<year>.npz``: MNDWI as int16 scaled by 10,000, validity
bit-packed. Measurement reads the cache, so a threshold or a definition can be
changed and re-measured without re-downloading 36 years of imagery.

Within a year the candidate same-date row pairs are tried best-first, and the
first one that passes the in-frame validity and cloud tests wins. A year where
no pair passes is recorded with every rejection reason and left out of the
series rather than measured badly.
"""
import json
import os
import sys
import time

import numpy as np

import fetch
import scenes

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
YEARS = list(range(1990, 2027))
LOG = os.path.join(CACHE, "fetch-log.json")


def cache_path(y):
    return os.path.join(CACHE, f"{y}.npz")


def build(year):
    ok, log = scenes.pairs(year)
    tried = []
    for cand in ok:
        try:
            t0 = time.time()
            m, valid, qa_water, diag = fetch.season(cand)
        except ValueError as e:                       # in-frame rejection
            tried.append({"date": str(cand["date"]), "rejected": str(e)})
            continue
        np.savez_compressed(
            cache_path(year),
            mndwi=np.clip(np.rint(m * 10000), -32768, 32767).astype(np.int16),
            valid=np.packbits(valid),
            qa_water=np.packbits(qa_water))
        return {"year": year, "status": "ok", "date": str(cand["date"]),
                "platform": cand["platform"],
                "ids": [r["id"] for r in cand["rows"]],
                "scene_cloud": [round(r["cloud"], 1) for r in cand["rows"]],
                "seconds": round(time.time() - t0, 1),
                "tried_and_rejected": tried, "dates_seen": log, **diag}
    return {"year": year, "status": "no usable season",
            "tried_and_rejected": tried, "dates_seen": log}


def main():
    os.makedirs(CACHE, exist_ok=True)
    years = [int(a) for a in sys.argv[1:]] or YEARS
    log = json.load(open(LOG)) if os.path.exists(LOG) else {}
    for y in years:
        if log.get(str(y), {}).get("status") == "ok" and os.path.exists(cache_path(y)):
            print(f"{y} cached", flush=True)
            continue
        try:
            r = build(y)
        except Exception as e:
            r = {"year": y, "status": f"error: {type(e).__name__}: {e}"}
        log[str(y)] = r
        json.dump(log, open(LOG, "w"), indent=1, sort_keys=True)
        print(f"{y} {r['status']} {r.get('date','')} {r.get('platform','')} "
              f"meas={r.get('measured_frac','')} {r.get('seconds','')}s", flush=True)


if __name__ == "__main__":
    main()

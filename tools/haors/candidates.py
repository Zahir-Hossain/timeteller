"""The candidate list: every scene of WRS-2 136/043 in a drawdown season.

Cached because it is forty STAC searches, and because every later stage has to
agree about exactly which scenes the series contains. ``cache/candidates.json``
records the usable and the unusable alike, each unusable one with the reason,
so the series can be audited without the search being repeated.
"""
import json
import os
import sys

import fetch

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "cache", "candidates.json")


def build():
    out = []
    for s in fetch.SEASONS:
        found = fetch.search_season(s)
        for c in found:
            rec = {k: c[k] for k in ("id", "date", "platform", "cloud",
                                     "season", "doy")}
            rec["slc_off"] = bool(fetch.is_slc_off(c))
            rec["excluded"] = fetch.unusable_because(c)
            out.append(rec)
        print(f"  season {s}: {len(found)} scenes", flush=True)
    out.sort(key=lambda c: c["date"])
    json.dump(out, open(PATH, "w"), indent=1)
    return out


def load():
    if not os.path.exists(PATH):
        raise RuntimeError(f"{PATH} missing; run candidates.py first")
    return json.load(open(PATH))


def usable(cands=None):
    return [c for c in (cands or load()) if c["excluded"] is None]


def item_for(cid):
    """Re-fetch one STAC item by id. The items themselves are not cached."""
    body = {"collections": ["landsat-c2-l2"], "ids": [cid], "limit": 2}
    fc = fetch._post(body)
    for f in fc.get("features", []):
        if f["id"] == cid:
            return f
    raise RuntimeError(f"STAC does not hold item {cid}")


if __name__ == "__main__":
    cs = build() if "--build" in sys.argv else load()
    ok = usable(cs)
    print(f"{len(cs)} scenes in 40 drawdown seasons, {len(ok)} usable")
    nf = len([c for c in ok if fetch.in_window(c["doy"], fetch.FULL)])
    ne = len([c for c in ok if fetch.in_window(c["doy"], fetch.EMPTY)])
    print(f"  in the FULL window  (day {fetch.FULL[0]}-{fetch.FULL[1]}): {nf}")
    print(f"  in the EMPTY window (day {fetch.EMPTY[0]}-{fetch.EMPTY[1]}): {ne}")
    print(f"  SLC-off: {len([c for c in ok if c['slc_off']])}")

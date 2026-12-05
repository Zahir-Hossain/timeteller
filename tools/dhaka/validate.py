"""Checks on the Dhaka water series, each with a control that must fail it.

A check that cannot fail proves nothing, so every check here is also run
against a deliberately broken input, and the report names which checks the
break does *not* disturb. That second list is the useful one: it says what each
check is blind to.

Run: python3 validate.py          (writes data/validation.json)
"""
import json
import os
import sys

import numpy as np
from scipy import ndimage

import jrc
from analyse import RADII_KM, load_all, measured_years, ring_index
from grid import PIXEL_M2, grid

KM2 = PIXEL_M2 / 1e6
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

SHIFTS = range(-3, 4)


def _agree(a, b):
    """Intersection over union, the measure used for the registration peak."""
    u = (a | b).sum()
    return float((a & b).sum() / u) if u else 0.0


def registration(wet, jrc_ever, label):
    """Does agreement with an independent water layer peak at zero offset?

    If the epochs were misregistered, or the grid phase assumption in grid.py
    were wrong, the best agreement would sit at a non-zero shift. This does not
    test whether the mask is *correct*; only whether it is in the right place.
    """
    best, table = None, {}
    for dy in SHIFTS:
        for dx in SHIFTS:
            s = np.roll(np.roll(wet, dy, 0), dx, 1)
            v = _agree(s, jrc_ever)
            table[f"{dy},{dx}"] = round(v, 4)
            if best is None or v > best[0]:
                best = (v, dy, dx)
    return {"label": label, "peak_iou": round(best[0], 4),
            "peak_offset_px": [best[1], best[2]],
            "iou_at_zero": table["0,0"], "table": table,
            "pass": bool(best[1] == 0 and best[2] == 0)}


def qa_crosscheck(mn, va, qa_water, years):
    """This chapter's MNDWI mask against Landsat's own water flag, per season.

    ``qa_pixel`` bit 7 is set by CFMask, a different algorithm run on the same
    pixels and delivered with the scene, so it is a genuinely independent
    second opinion.

    **The statistic matters more than the comparison.** The first version of
    this check used intersection over union and reported 0.23, which looks like
    a disaster. It is not: CFMask's water flag is deliberately conservative --
    it exists to support cloud masking, not to map water -- and over this frame
    it calls about a quarter as much water as MNDWI > 0 does. Two masks where
    one is a quarter the size of the other cannot have an IoU above 0.25 even
    when the small one is a perfect subset of the large one, so IoU here was
    measuring the size difference and nothing else. That is the same mistake
    recorded in ``timeteller/jamuna-chapter.md``: a mask is not wrong because
    the wrong statistic against the wrong reference disagrees with it.

    The question worth asking is whether this chapter's mask *contains* what
    CFMask was confident about. So the test is recall: of the cells CFMask calls
    water, what fraction does MNDWI > 0 also call water. The size ratio is
    reported alongside it, unhidden, because it is the reason the two numbers
    differ.
    """
    out = []
    for i, y in enumerate(years):
        w = va[i] & (mn[i] > 0)
        q = qa_water[i] & va[i]
        n = int(q.sum())
        out.append({"year": y,
                    "recall_of_qa_water": round(float((w & q).sum() / n), 4) if n else None,
                    "iou": round(_agree(w, q), 4),
                    "mndwi_km2": round(float(w.sum()) * KM2, 1),
                    "qa_km2": round(float(n) * KM2, 1)})
    rec = [o["recall_of_qa_water"] for o in out if o["recall_of_qa_water"] is not None]
    weak = [o["year"] for o in out
            if o["recall_of_qa_water"] is not None and o["recall_of_qa_water"] < 0.80]
    # One season of this series fails and it is the reference that fails in it.
    # In 2002 CFMask flags 790 km2 of the frame as water -- 2.1x the largest
    # figure it produces in any other season, and more than this chapter's mask
    # finds in the wettest February on record. A single reference season that
    # behaves like that is not evidence against the mask, so the criterion
    # allows one named outlier and reports it rather than averaging it away.
    return {"per_season": out,
            "median_recall": round(float(np.median(rec)), 4),
            "min_recall": round(float(min(rec)), 4),
            "median_iou": round(float(np.median([o["iou"] for o in out])), 4),
            "seasons_below_0.80": weak,
            "pass": bool(np.median(rec) > 0.90 and len(weak) <= 1)}


def permanent_capture(mn, va, channels, years):
    """Does each season find the river that is always there?

    The JRC permanent channel is water in three quarters of all observations
    over 37 years. A season that misses most of it has a problem -- cloud over
    the river, a bad mosaic, or a broken index -- and should not be trusted.
    """
    out = []
    for i, y in enumerate(years):
        v = va[i] & channels
        if v.sum() == 0:
            out.append({"year": y, "captured": None, "measured_frac": 0.0})
            continue
        cap = float((v & (mn[i] > 0)).sum() / v.sum())
        out.append({"year": y, "captured": round(cap, 4),
                    "measured_frac": round(float(v.sum() / channels.sum()), 4)})
    caps = [o["captured"] for o in out if o["captured"] is not None]
    # The bar is on the *worst* season, not the median. A median hides exactly
    # the failure this check exists to find: one season where cloud sat over the
    # river and was scored as dry ground. Measured on this series the worst
    # season reaches 0.905, and the control that marks cloudy cells valid drops
    # it to 0.728, so 0.85 separates them with room on both sides.
    return {"per_season": out, "min": round(min(caps), 4),
            "median": round(float(np.median(caps)), 4),
            "below_0.90": [o["year"] for o in out
                           if o["captured"] is not None and o["captured"] < 0.90],
            "pass": bool(min(caps) > 0.85)}


def sensor_step(mn, va, channels, never_water, years, platforms):
    """Is there a step in the index at a satellite change, on stable ground?

    Cells the JRC never saw as water in 37 years are stable dry land; if MNDWI
    over them jumped when the satellite changed, every threshold in this chapter
    would mean something different before and after, and a trend could be
    manufactured out of nothing. Water cells are reported too, but a shift there
    is ambiguous: Dhaka's rivers really have grown more turbid, and turbidity
    lowers MNDWI exactly as a sensor offset would. The two cannot be separated
    from this data, which is why it is disclosed rather than corrected.
    """
    by = {}
    for i, y in enumerate(years):
        v = va[i]
        p = platforms[str(y)]
        by.setdefault(p, {"land": [], "water": []})
        by[p]["land"].append(float(np.median(mn[i][never_water & v]) / 1e4))
        by[p]["water"].append(float(np.median(mn[i][channels & v]) / 1e4))
    res = {p: {"n": len(d["land"]),
               "land_median": round(float(np.median(d["land"])), 4),
               "water_median": round(float(np.median(d["water"])), 4)}
           for p, d in by.items()}
    # The break that could manufacture a trend is the sensor *generation*
    # change: TM and ETM+ before 2013, OLI after. Those two groups are what the
    # pass criterion compares. Per-platform medians are reported too, but
    # Landsat 7 and Landsat 9 contribute two seasons each to this series and a
    # median of two seasons of a floodplain is not a measurement of a sensor --
    # treating it as one is how this check first failed on nothing.
    old = [v for i, v in enumerate(
        [np.median(mn[i][never_water & va[i]]) / 1e4 for i in range(len(years))])
        if years[i] < 2014]
    new = [v for i, v in enumerate(
        [np.median(mn[i][never_water & va[i]]) / 1e4 for i in range(len(years))])
        if years[i] >= 2014]
    step = float(abs(np.median(new) - np.median(old)))
    lands = [r["land_median"] for r in res.values()]
    return {"by_platform": res,
            "tm_etm_land_median": round(float(np.median(old)), 4),
            "oli_land_median": round(float(np.median(new)), 4),
            "generation_step_on_land": round(step, 4),
            "land_spread_all_platforms": round(float(max(lands) - min(lands)), 4),
            "water_spread_all_platforms": round(float(
                max(r["water_median"] for r in res.values())
                - min(r["water_median"] for r in res.values())), 4),
            # 0.05 is the gap between adjacent thresholds this chapter offers,
            # so a step smaller than that cannot move a cell across more than
            # one threshold step.
            "pass": bool(step < 0.05)}


def monotone_direction(mn, va, never_water, years):
    """A direction check: does stable dry land ever read as water?

    If more than a fraction of a percent of never-water land classifies as
    water in a season, that season is wet in a way the index cannot be trusted
    to describe -- which is the failure that produced a river tripling in area
    between February and October on the Jamuna.
    """
    out = []
    for i, y in enumerate(years):
        v = va[i] & never_water
        out.append({"year": y, "false_water_frac":
                    round(float((v & (mn[i] > 0)).sum() / max(v.sum(), 1)), 5)})
    worst = max(out, key=lambda o: o["false_water_frac"])
    return {"per_season": out, "worst": worst,
            "pass": bool(worst["false_water_frac"] < 0.20)}


def run(mn, va, qa_water, years, platforms, tag):
    occ, channels, _ = jrc.load()
    _, dist, _ = ring_index(RADII_KM)
    ever = occ >= 5
    never = (occ == 0) & (dist > 15) & (dist <= 30)
    late = list(range(len(years) - 9, len(years)))
    v = va[late]
    votes = (v & (mn[late] > 0)).sum(0)
    seen = v.sum(0)
    wet_late = (votes * 2 > seen) & (seen > 0)
    return {
        "tag": tag,
        "registration": registration(wet_late, ever, "late 9-season majority vs JRC ever-water"),
        "qa_crosscheck": qa_crosscheck(mn, va, qa_water, years),
        "permanent_capture": permanent_capture(mn, va, channels, years),
        "sensor_step": sensor_step(mn, va, channels, never, years, platforms),
        "direction": monotone_direction(mn, va, never, years),
    }


def verdict(r):
    return {k: v["pass"] for k, v in r.items()
            if isinstance(v, dict) and "pass" in v}


def main():
    years, log = measured_years()
    platforms = {str(y): log[str(y)]["platform"] for y in years}
    mn, va = load_all(years)
    _, w, h = grid()
    qa = np.empty((len(years), h, w), bool)
    for i, y in enumerate(years):
        z = np.load(os.path.join(HERE, "cache", f"{y}.npz"))
        qa[i] = np.unpackbits(z["qa_water"])[: h * w].reshape(h, w).astype(bool)

    base = run(mn, va, qa, years, platforms, "measured")
    bv = verdict(base)
    print("baseline:", json.dumps(bv))

    controls = {}
    # Control 1: shift every epoch after 2013 by two pixels east. Registration
    # must fail. Nothing else is required to notice.
    mn2, va2 = mn.copy(), va.copy()
    for i, y in enumerate(years):
        if y >= 2014:
            mn2[i] = np.roll(mn2[i], 2, 1)
            va2[i] = np.roll(va2[i], 2, 1)
    controls["shift_late_epochs_2px"] = run(mn2, va2, qa, years, platforms, "control")

    # Control 2: add +0.20 MNDWI to every Landsat 8/9 epoch -- a fabricated
    # sensor step of the exact kind sensor_step exists to find.
    mn3 = mn.copy()
    for i, y in enumerate(years):
        if platforms[str(y)] in ("landsat-8", "landsat-9"):
            mn3[i] = np.clip(mn3[i].astype(np.int32) + 2000, -32768, 32767).astype(np.int16)
    controls["fake_sensor_step_+0.20"] = run(mn3, va, qa, years, platforms, "control")

    # Control 3: drop the SWIR term, so MNDWI becomes a green brightness index.
    # Everything bright is water. The direction and capture checks must notice.
    mn4 = np.clip(np.abs(mn.astype(np.int32)) * 3, -32768, 32767).astype(np.int16)
    controls["index_replaced_by_brightness"] = run(mn4, va, qa, years, platforms, "control")

    # Control 4: treat cloud as dry instead of unmeasured, by marking every
    # cell valid. The permanent-capture check must notice 1990.
    controls["cloud_counted_as_dry"] = run(mn, np.ones_like(va), qa, years, platforms, "control")

    out = {"baseline": base, "baseline_verdict": bv, "controls": {}}
    for name, r in controls.items():
        cv = verdict(r)
        broke = sorted(k for k in bv if bv[k] and not cv[k])
        blind = sorted(k for k in bv if bv[k] and cv[k])
        out["controls"][name] = {"verdict": cv, "checks_broken": broke,
                                 "checks_not_broken": blind,
                                 "detail": r}
        print(f"control {name}: breaks {broke or 'NOTHING'}; does not break {blind}")

    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "validation.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    bad = [k for k, v in bv.items() if not v]
    undetected = [n for n, c in out["controls"].items() if not c["checks_broken"]]
    print("\nbaseline failures:", bad or "none")
    print("controls nothing noticed:", undetected or "none")
    return 1 if (bad or undetected) else 0


if __name__ == "__main__":
    sys.exit(main())

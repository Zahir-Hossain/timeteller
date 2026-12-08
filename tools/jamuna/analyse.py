"""Turns 35 measured dry seasons into the answer to "when did it move?".

Writes ``data/when.json``. Run after nothing: the chars imagery cache is in the
repository, so this needs no network and no earlier stage.

WHAT IS COMPUTED, AND WHY EACH ONE IS HERE

  the series        median west and east bank position, and the median belt
                    width, once a dry season. This is the chapter.
  era rates         a straight line through the east bank within each of three
                    stretches the series picks out by eye. Reported with its
                    correlation so a flat stretch is visibly flat rather than
                    quietly fitted.
  platform rates    the same fit within Landsat 5 alone and within Landsat 8/9
                    alone. A rising series measured across a sensor change can
                    be a sensor change, and this is the check that it is not:
                    if the two agree, the trend is not a calibration step.
  threshold sweep   every headline direction recomputed at five water
                    thresholds. A direction that changes sign with the
                    threshold is not a finding.
  overlap           the share of the two channels' combined area that is river
                    on both dates, which is chapter one's own headline figure,
                    and the same quantity for every year against 1988.
  area asymmetry    channel area beyond the other epoch's bank, both ways.
                    This is the statistic that decides whether an apparent bank
                    movement is a real shift of occupied ground or one thread of
                    a braid moving the edge marker.
  churn             the overlap between each pair of consecutive seasons. An
                    area statistic, so no bank enters it.
  survival          the share of the 1988 channel still channel in each later
                    season. This is what actually answers "when", because it
                    needs no bank at all.
  cross-sensor      the same three statistics computed on chapter one's own
                    Sentinel-2 image of 17 February 2026, three ways, against
                    the Landsat image of the next day.

WHAT THIS ANALYSIS FOUND, SO THAT THE CODE AND THE PAGE CANNOT DRIFT APART

The bank statistic does not survive a change of sensor. Landsat 8 on 18
February 2026 and Sentinel-2 on 17 February 2026 agree on 89% of the channel
area and disagree by 4.3 km about where its east edge is -- three times the
1.4 km displacement chapter one reports over 38 years. Changing only the rule
for putting the 10 m image onto a 30 m grid moves the same image's east bank
2.2 km. So the 38-year east-bank displacement is not a measurement; its sign is
set by processing choices.

The area statistics do survive. Overlap with 1988 is 11.1-12.0% on all three
Sentinel-2 masks and on Landsat, which confirms chapter one's headline figure
independently. And the survival curve answers "when": the 1988 channel was
half abandoned within two years and 83% of its total 38-year abandonment had
happened by 1994.
"""
import json
import os
import numpy as np

import measure as M
import fetch_s2

OUT = os.path.join(M.DATA, "when.json")

# The three stretches the series separates into. Chosen by looking at the
# series, stated here so the reader can see they were chosen and refit them
# differently if they disagree -- not discovered by a search over breakpoints,
# which on 35 points would find a story in noise.
ERAS = (("1988-1994", 1988, 1994),
        ("1994-2011", 1994, 2011),
        ("2014-2026", 2014, 2026))

PLATFORMS = (("landsat-5", ("landsat-5",)),
             ("landsat-8/9", ("landsat-8", "landsat-9")))


def fit(years, values):
    """Slope in metres a year, and Pearson r, of a line through the points."""
    x = np.asarray(years, float)
    y = np.asarray(values, float)
    if x.size < 3:
        return None
    slope = float(np.polyfit(x, y, 1)[0])
    r = float(np.corrcoef(x, y)[0, 1])
    # 6 decimals, not 1: the same helper fits bank positions in metres a year
    # (tens) and overlap fractions a year (thousandths), and rounding to 1 dp
    # silently reported a real churn trend as exactly zero.
    return {"m_per_year": round(slope, 6), "r": round(r, 3),
            "n": int(x.size), "from": int(x[0]), "to": int(x[-1]),
            "first_m": round(float(y[0]), 1), "last_m": round(float(y[-1]), 1)}


def main():
    chars = json.load(open(os.path.join(M._CHARS, "data", "chars.json")))
    epochs = {e["year"]: e for e in chars["epochs"]}
    years = chars["years_measured"]
    win = M.window()
    corr, cmeta = M.corridor(win)

    seasons, masks = [], {}
    for y in years:
        s, riv = M.season(y, win, corr)
        e = epochs[y]
        s.update(date=e["date"], scene=e["scene"], platform=e["platform"],
                 cloud_pct=e["cloud_pct"])
        seasons.append(s)
        masks[y] = riv

    y0, y1 = years[0], years[-1]
    E = {s["year"]: s["med_east_m"] for s in seasons}
    W = {s["year"]: s["med_west_m"] for s in seasons}

    # When. The share of the whole 1988->2026 east-bank displacement that had
    # been achieved by each year, against the share of the record elapsed. If
    # the river migrated steadily the two run together.
    total = E[y1] - E[y0]
    progress = [{"year": s["year"],
                 "share_of_move": round((E[s["year"]] - E[y0]) / total, 4) if total else None,
                 "share_of_record": round((s["year"] - y0) / (y1 - y0), 4)}
                for s in seasons]

    eras = {}
    for name, a, b in ERAS:
        ys = [y for y in years if a <= y <= b]
        eras[name] = {"east": fit(ys, [E[y] for y in ys]),
                      "west": fit(ys, [W[y] for y in ys])}

    plat = {}
    for name, keys in PLATFORMS:
        ys = [s["year"] for s in seasons if s["platform"] in keys]
        plat[name] = {"east": fit(ys, [E[y] for y in ys]),
                      "west": fit(ys, [W[y] for y in ys]),
                      "years": ys}

    # Overlap: chapter one's own headline statistic, and its decay against 1988.
    r0, r1 = masks[y0], masks[y1]
    both = int((r0 & r1).sum())
    union = int((r0 | r1).sum())
    overlap = {"both_km2": round(both * M.PIXEL_KM2, 2),
               "union_km2": round(union * M.PIXEL_KM2, 2),
               "share_of_union": round(both / union, 4) if union else None}
    decay = [{"year": y,
              "still_river_share": round(float((masks[y] & r0).sum()) / max(int(r0.sum()), 1), 4)}
             for y in years]

    # Area asymmetry, both ways. The test of whether the bank really moved.
    asym = {
        "east_of_1988_bank_in_2026_km2": round(M.area_beyond(r1, E[y0]), 2),
        "east_of_2026_bank_in_1988_km2": round(M.area_beyond(r0, E[y1]), 2),
        "r1_km2": round(float(r1.sum()) * M.PIXEL_KM2, 2),
        "r0_km2": round(float(r0.sum()) * M.PIXEL_KM2, 2),
    }
    asym["ratio"] = (round(asym["east_of_1988_bank_in_2026_km2"]
                           / asym["east_of_2026_bank_in_1988_km2"], 2)
                     if asym["east_of_2026_bank_in_1988_km2"] else None)

    # Churn: consecutive-season overlap, one-year steps only. A two- or
    # three-year gap over a missing scene is not comparable with a one-year
    # step and is excluded rather than averaged in.
    steps = []
    for a, b in zip(years, years[1:]):
        inter = int((masks[a] & masks[b]).sum())
        uni = int((masks[a] | masks[b]).sum())
        steps.append({"from": a, "to": b, "gap": b - a,
                      "iou": round(inter / uni, 4) if uni else None})
    one = [s for s in steps if s["gap"] == 1]
    churn = {"steps": steps, "n_one_year": len(one),
             "median_iou": round(float(np.median([s["iou"] for s in one])), 4),
             "min_iou": min(s["iou"] for s in one),
             "max_iou": max(s["iou"] for s in one),
             "trend": fit([s["to"] for s in one], [s["iou"] for s in one])}

    # Survival: the share of the 1988 channel still channel later. This is the
    # answer to "when", and no bank enters it.
    surv = {y: float((masks[y] & r0).sum()) / max(int(r0.sum()), 1) for y in years}
    lost_total = surv[y0] - surv[y1]
    sat = {"total_lost": round(lost_total, 4),
           "half_gone_by": next((y for y in years if surv[y] <= 0.5), None),
           "by_year": [{"year": y, "surviving": round(surv[y], 4),
                        "share_of_total_loss": round((surv[y0] - surv[y]) / lost_total, 4)
                        if lost_total else None} for y in years]}
    # After saturation the answer stops depending on which year you pick.
    post = [y for y in years if y >= 1992]
    iou88 = [round(float((masks[y] & r0).sum()) / float((masks[y] | r0).sum()), 4)
             for y in post]
    sat["after_1992"] = {"from": post[0], "to": post[-1],
                         "iou_min": min(iou88), "iou_max": max(iou88),
                         "iou_median": round(float(np.median(iou88)), 4),
                         "trend": fit(post, iou88)}

    # Cross-sensor. Chapter one's own Sentinel-2 image, three ways, against the
    # Landsat image of the following day. This is where the bank statistic dies.
    s2, s2meta = fetch_s2.load()
    cross = None
    if s2 is not None:
        rL = masks[y1]
        eL = E[y1]
        rows = []
        for name in ("avg30", "any9", "maj9"):
            mk = s2[name]
            bk = M.banks(mk)
            e = float(np.median([b[2] for b in bk]))
            w = float(np.median([b[1] for b in bk]))
            wid = float(np.median([b[2] - b[1] for b in bk]))
            rows.append({
                "rule": name, "rule_text": s2meta["rules"][name],
                "river_km2": round(float(mk.sum()) * M.PIXEL_KM2, 2),
                "med_east_m": round(e, 1), "med_west_m": round(w, 1),
                "med_width_m": round(wid, 1),
                "d_east_vs_1988_m": round(e - E[y0], 1),
                "d_width_vs_1988_m": round(wid - [s for s in seasons if s["year"] == y0][0]["med_width_m"], 1),
                "iou_vs_1988": round(float((mk & r0).sum()) / float((mk | r0).sum()), 4),
                "iou_vs_landsat_same_week": round(float((mk & rL).sum()) / float((mk | rL).sum()), 4),
                "east_bank_gap_vs_landsat_m": round(abs(e - eL), 1),
                "area_east_of_1988_bank_km2": round(M.area_beyond(mk, E[y0]), 2),
            })
        d = [r["d_east_vs_1988_m"] for r in rows] + [total]
        cross = {"s2": s2meta, "rows": rows,
                 "landsat_2026": {"med_east_m": eL, "river_km2": asym["r1_km2"],
                                  "d_east_vs_1988_m": round(total, 1)},
                 "d_east_span_m": round(max(d) - min(d), 1),
                 "d_east_min_m": round(min(d), 1), "d_east_max_m": round(max(d), 1),
                 "signs_disagree": (min(d) < 0 < max(d)),
                 "iou_min": min(r["iou_vs_1988"] for r in rows + [{"iou_vs_1988": overlap["share_of_union"]}]),
                 "iou_max": max(r["iou_vs_1988"] for r in rows + [{"iou_vs_1988": overlap["share_of_union"]}])}

    # Threshold sweep. Every direction this chapter asserts, recomputed.
    sweep = []
    for t in M.THRESHOLDS:
        a, _ = M.season(y0, win, corr, t)
        b, _ = M.season(y1, win, corr, t)
        sweep.append({
            "threshold": t,
            "d_east_m": round(b["med_east_m"] - a["med_east_m"], 1),
            "d_west_m": round(b["med_west_m"] - a["med_west_m"], 1),
            "d_width_m": round(b["med_width_m"] - a["med_width_m"], 1),
            "d_centroid_m": round(b["centroid_m"] - a["centroid_m"], 1),
            "river_km2_from": a["river_km2"], "river_km2_to": b["river_km2"],
        })

    out = {
        "reach_wgs84": list(M.REACH_WGS84),
        "window_px": list(win),
        "grid": {"epsg": M.chars_grid.EPSG, "res_m": M.RES,
                 "phase_m": M.chars_grid.PHASE,
                 "width_km": round((win[1] - win[0]) * M.RES / 1000, 2),
                 "height_km": round((win[3] - win[2]) * M.RES / 1000, 2)},
        "source": {"cache": "tools/chars/cache", "scene_wrs2": chars["reach"]["wrs2"],
                   "corridor": cmeta},
        "water_threshold": M.WATER_T,
        "transect_m": M.TRANSECT_M,
        "years_measured": years,
        "years_missing": chars["years_missing"],
        "seasons": seasons,
        "total_east_move_m": round(total, 1),
        "total_west_move_m": round(W[y1] - W[y0], 1),
        "total_width_change_m": round(
            [s for s in seasons if s["year"] == y1][0]["med_width_m"]
            - [s for s in seasons if s["year"] == y0][0]["med_width_m"], 1),
        "progress": progress,
        "eras": eras,
        "platforms": plat,
        "overlap_1988_2026": overlap,
        "overlap_decay": decay,
        "asymmetry": asym,
        "churn": churn,
        "saturation": sat,
        "cross_sensor": cross,
        "threshold_sweep": sweep,
    }
    os.makedirs(M.DATA, exist_ok=True)
    json.dump(out, open(OUT, "w"), indent=1)
    print(f"wrote {OUT}")
    print(f"  {len(years)} seasons, east bank {E[y0]/1000:.2f} -> {E[y1]/1000:.2f} km "
          f"({total:+.0f} m)")
    for name, v in eras.items():
        print(f"  {name}: east {v['east']['m_per_year']:+.0f} m/yr (r={v['east']['r']:+.2f})")
    for name, v in plat.items():
        print(f"  {name}: east {v['east']['m_per_year']:+.0f} m/yr (r={v['east']['r']:+.2f}) "
              f"n={v['east']['n']}")
    print(f"  overlap 1988&2026 = {overlap['share_of_union']*100:.1f}% of union")
    print(f"  asymmetry ratio = {asym['ratio']}  "
          f"({asym['east_of_1988_bank_in_2026_km2']} vs {asym['east_of_2026_bank_in_1988_km2']} km2)")
    print("  threshold sweep d_east_m: "
          + ", ".join(f"{s['threshold']:+.2f}:{s['d_east_m']:+.0f}" for s in sweep))
    print(f"  churn: one-year IoU median {churn['median_iou']*100:.1f}% "
          f"({churn['min_iou']*100:.1f}-{churn['max_iou']*100:.1f}%), "
          f"trend {churn['trend']['m_per_year']*100:+.2f} pp/yr r={churn['trend']['r']:+.2f}")
    print(f"  survival: 1988 channel half gone by {sat['half_gone_by']}, "
          f"{sat['by_year'][[s['year'] for s in sat['by_year']].index(1994)]['share_of_total_loss']*100:.0f}% "
          f"of the total loss done by 1994")
    if cross:
        print(f"  CROSS-SENSOR: east-bank displacement spans {cross['d_east_min_m']:+.0f} to "
              f"{cross['d_east_max_m']:+.0f} m ({cross['d_east_span_m']:.0f} m span), "
              f"signs disagree: {cross['signs_disagree']}")
        for r in cross["rows"]:
            print(f"    S2 {r['rule']:6s}: east {r['d_east_vs_1988_m']:+6.0f} m, "
                  f"IoU vs 1988 {r['iou_vs_1988']*100:4.1f}%, "
                  f"vs Landsat same week {r['iou_vs_landsat_same_week']*100:4.1f}% "
                  f"(bank gap {r['east_bank_gap_vs_landsat_m']:.0f} m)")
    return out


if __name__ == "__main__":
    main()

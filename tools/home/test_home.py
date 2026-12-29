"""Checks on the front page's data and its claims. No network.

    python3 tools/home/test_home.py
"""
import html
import json
import os
import re
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
FAILED = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{'  -- ' + str(detail) if detail != '' else ''}")
    if not ok:
        FAILED.append(name)


def text(slug):
    s = open(os.path.join(ROOT, "chapters", slug, "index.html")).read()
    s = re.sub(r"<(script|style).*?</\1>", "", s, flags=re.S)
    return re.sub(r"[\s\u00a0\u202f\u2009]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))


# Each number a card quotes, and the words its own chapter says it in.
SAYS = {
    "jamuna": ["The river did not get bigger", "half by 1990"],
    "dhaka": ["2017", "2023"],
    "chars": ["638 km² of this reach was an island at some point", "an island in all 35 seasons"],
    "dhaka-water": ["−94% and +132%"],
    "hilsa": ["For 212 days of it , every sanctuary on this map is open", "six declared sanctuaries"],
    "lights": ["Between 2012 and 2021 Bangladesh connected a third of its people", "The light arrived afterwards"],
    "sundarbans": ["lost 46 km² net", "traded 204 km²"],
    "haors": ["467 km² of it is water in November and dry ground by March"],
    "radar": ["every month is seen"],
    "guests": [],
}


def main():
    m = json.load(open(os.path.join(HERE, "data", "flow.json")))
    cube = np.frombuffer(zlib.decompress(open(os.path.join(HERE, "data", "flow.z"), "rb").read()), np.uint8)
    cube = cube.reshape(-1, m["h"], m["w"])
    chars = {e["year"]: e for e in json.load(open(os.path.join(HERE, "..", "chars", "data", "chars.json")))["epochs"]}
    check("H1 one map for every season chapter four measured", len(cube) == len(chars) == len(m["epochs"]) == 35, len(cube))
    check("H2 river area and island count are chapter four's",
          all(abs(e["river_km2"] - chars[e["year"]]["river_km2"]) < .06 and e["n_chars"] == chars[e["year"]]["n_chars"] for e in m["epochs"]))
    cell = (m["cell_m"] / 1000) ** 2
    ratio = [float((L > 1).sum() * cell / e["river_km2"]) for L, e in zip(cube, m["epochs"])]
    check("H3 the river drawn is the size of the river measured, within a fifth", .8 < min(ratio) and max(ratio) < 1.25,
          f"{min(ratio):.2f} to {max(ratio):.2f}")
    south = [float((np.sin((L[L > 2] - 2.5) / m["ndir"] * 2 * np.pi) > 0).mean()) for L in cube]
    check("H4 strokes run downstream: the Jamuna flows south", min(south) > .85, f"worst season {100 * min(south):.0f}% southward")
    # The model must not send water ashore: one step on from a flowing cell is water.
    ok = []
    for L in cube:
        y, x = np.nonzero(L > 2)
        a = (L[y, x].astype(float) - 2.5) / m["ndir"] * 2 * np.pi
        ny, nx = np.rint(y + np.sin(a)).astype(int), np.rint(x + np.cos(a)).astype(int)
        k = (ny >= 0) & (ny < m["h"]) & (nx >= 0) & (nx < m["w"])
        ok.append(float((L[ny[k], nx[k]] > 1).mean()))
    check("H5 and stay in the channel", min(ok) > .85, f"worst season {100 * min(ok):.0f}% of steps land on water")
    cards = json.load(open(os.path.join(HERE, "data", "chapters.json")))
    check("H6 ten chapters, each with a page and a picture", len(cards) == 10 and all(
        os.path.exists(os.path.join(ROOT, "chapters", c["slug"], "index.html"))
        and os.path.exists(os.path.join(ROOT, "home", "stills", c["slug"] + ".webp")) for c in cards))
    for c in cards:
        t = text(c["slug"])
        miss = [q for q in SAYS[c["slug"]] if q not in t]
        check(f"H7/{c['slug']} its card says what the chapter says", not miss, miss or "")
        loose = [n for n in re.findall(r"\d+", c["blurb"]) if n not in t]
        check(f"H8/{c['slug']} and quotes no number the chapter does not hold", not loose, loose or "")
    print(f"\n{len(FAILED)} failed")
    raise SystemExit(bool(FAILED))


if __name__ == "__main__":
    main()

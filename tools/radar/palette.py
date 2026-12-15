"""Validating this chapter's mark colours, rather than choosing them.

Every colour-vision check in this portfolio so far has been run by hand and
recorded in prose. Twice that has gone wrong in a way a committed check would
have caught at once: eight epoch hues came out 0.99 CIELAB units apart under
protanopia, and a legend swatch came in at 2.14:1 against the page. This module
makes the check a function, so ``test_radar.py`` can assert it and a future
colour change cannot quietly fail it.

Two instruments, both standard and both named here because the numbers mean
nothing without knowing what produced them:

* **Contrast** is the WCAG 2.1 ratio, ``(L1 + 0.05) / (L2 + 0.05)`` on relative
  luminance, against the page. Large graphical marks need **3:1**.
* **Separation** is Euclidean distance in **CIELAB** (D65, 2 degree observer)
  after simulating dichromacy. The simulations are the usual linear-RGB
  matrices: Vienot, Brettel and Mollon (1999) for protanopia and deuteranopia,
  and Brettel, Vienot and Mollon (1997) as approximated for tritanopia. They are
  an approximation of a dichromat's percept, not a measurement of one.

CIELAB distance is not perceptual uniformity at these magnitudes and is used
here the way the rest of this portfolio uses it: as a floor that catches two
colours being *the same*, not as a claim about how different they look.
"""
import numpy as np

PAGE = "#f4f1ea"
# The ground the marks are actually drawn on inside the figure: the unlit basin
# floor. A mark's contrast against the PAGE only matters where it forms the
# object's silhouette; inside the object, every mark sits against this. Both are
# checked, because both occur.
GROUND = "#1b1f21"

# The marks, as the fragment shader writes them. Kept here as hex and asserted
# against the shader source by the test suite, so the two cannot drift.
MARKS = {
    "slate (dark before the rains)": "#40708e",
    "amber (dark only late)": "#b1762a",
    "never dark (the basin's shape)": "#1b1f21",
    "too few looks": "#8e8b81",
}

# THE RAMP HAS TWO STOPS, NOT THREE, AND THAT IS A MEASUREMENT.
#
# Chapters two and seven end their time ramp on a pale gold (#cda347). Audited
# here for the first time, that colour measures **2.09:1 against this page** and
# the brighter #debc68 measures **1.62:1** -- a legend swatch a reader with low
# vision cannot find. A search over 2,448 candidate hues that clear 3:1 against
# both the page and the dark ground found none that is also more than **8.5
# CIELAB units** from the amber under all three simulations: on a pale page a
# ramp cannot be both light enough to separate from its own midpoint and dark
# enough to be seen. The portfolio's own rule covers this -- if a palette will
# not validate, it is usually carrying more stops than its argument needs -- so
# the ramp runs slate to amber and the month is carried a second and third time
# by the animation and by the readout, never by hue alone.
# Pairs the reader has to be able to tell apart, and the floor each must clear.
# The ramp is continuous, so its interior is not a pair; what must separate are
# its two ends, and the two out-of-ramp classes from the ramp and each other.
REQUIRED_PAIRS = [
    ("slate (dark before the rains)", "amber (dark only late)", 30.0),
    ("never dark (the basin's shape)", "slate (dark before the rains)", 12.0),
    ("too few looks", "slate (dark before the rains)", 18.0),
    ("too few looks", "amber (dark only late)", 18.0),
    ("too few looks", "never dark (the basin's shape)", 30.0),
]
MIN_CONTRAST = 3.0
# "Never dark" is exempt from the 3:1 rule and the exemption is stated rather
# than hidden: it is not a category the reader reads off the legend by colour,
# it is the unlit ground whose only job is to draw the shape of the window, and
# it is identified in the legend by a swatch with a 1 px rule around it.
CONTRAST_EXEMPT = ("never dark (the basin's shape)",)

_P = np.array([[0.11238, 0.88762, 0.0],
               [0.11238, 0.88762, 0.0],
               [0.00401, -0.00401, 1.0]])
_D = np.array([[0.29275, 0.70725, 0.0],
               [0.29275, 0.70725, 0.0],
               [-0.02234, 0.02234, 1.0]])
_T = np.array([[1.0, 0.14461, -0.14461],
               [0.0, 0.85659, 0.14341],
               [0.0, 0.85659, 0.14341]])
SIMS = {"normal": None, "protanopia": _P, "deuteranopia": _D, "tritanopia": _T}

_M = np.array([[0.4124, 0.3576, 0.1805],
               [0.2126, 0.7152, 0.0722],
               [0.0193, 0.1192, 0.9505]])
_WP = np.array([0.95047, 1.0, 1.08883])


def hex_rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])


def to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def luminance(h):
    return float(np.dot(to_linear(hex_rgb(h)), [0.2126, 0.7152, 0.0722]))


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def simulate(h, matrix):
    lin = to_linear(hex_rgb(h))
    if matrix is not None:
        lin = np.clip(matrix @ lin, 0.0, 1.0)
    return lin


def lab(lin):
    xyz = (_M @ lin) / _WP
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return np.array([116.0 * f[1] - 16.0,
                     500.0 * (f[0] - f[1]),
                     200.0 * (f[1] - f[2])])


def separation(a, b, sim):
    return float(np.linalg.norm(lab(simulate(a, SIMS[sim]))
                                - lab(simulate(b, SIMS[sim]))))


def audit():
    """(ok, rows) -- every check, with its measured value, passed or not."""
    rows = []
    for name, h in MARKS.items():
        exempt = name in CONTRAST_EXEMPT
        for bg_name, bg in (("page", PAGE), ("ground", GROUND)):
            c = contrast(h, bg)
            rows.append({"check": f"contrast vs {bg_name}", "a": name,
                         "b": bg_name, "value": round(c, 2),
                         "floor": MIN_CONTRAST,
                         "ok": exempt or c >= MIN_CONTRAST, "exempt": exempt})
    for a, b, floor in REQUIRED_PAIRS:
        for sim in SIMS:
            d = separation(MARKS[a], MARKS[b], sim)
            rows.append({"check": f"separation ({sim})", "a": a, "b": b,
                         "value": round(d, 2), "floor": floor,
                         "ok": d >= floor, "exempt": False})
    return all(r["ok"] for r in rows), rows


if __name__ == "__main__":
    ok, rows = audit()
    worst = {}
    for r in rows:
        if not r["check"].startswith("separation"):
            continue
        k = (r["a"], r["b"])
        if k not in worst or r["value"] < worst[k][0]:
            worst[k] = (r["value"], r["check"], r["floor"])
    for r in rows:
        if r["check"].startswith("contrast"):
            flag = "EXEMPT" if r["exempt"] else ("ok" if r["ok"] else "FAIL")
            print(f"  {r['value']:>6.2f}:1  {flag:>6}  vs {r['b']:<6}  {r['a']}")
    print()
    for (a, b), (v, sim, floor) in sorted(worst.items(), key=lambda x: x[1][0]):
        print(f"  {v:>6.2f} dE  floor {floor:>4.0f}  worst under {sim.split('(')[1][:-1]:>12}"
              f"  {a} / {b}")
    print(f"\n{'ALL CHECKS PASS' if ok else 'FAILED'}: "
          f"{sum(1 for r in rows if r['ok'])} of {len(rows)}")
    raise SystemExit(0 if ok else 1)

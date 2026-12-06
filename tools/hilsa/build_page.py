"""Assemble chapters/hilsa/index.html from the template, the code and the data."""
import base64
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "page")
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "..", "..", "chapters", "hilsa", "index.html")

E = {"&": "&amp;", "<": "&lt;", ">": "&gt;"}
esc = lambda s: "".join(E.get(c, c) for c in str(s))
COLOURS = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)"]


def build():
    d = json.load(open(os.path.join(DATA, "hilsa.json")))
    binb = open(os.path.join(DATA, "marks.bin"), "rb").read()
    tpl = open(os.path.join(PAGE, "template.html")).read()

    rows = []
    for s in d["sanctuaries"]:
        ml = s["measured_length_km"]
        rows.append(
            f'<tr class="sancrow"><td><i style="background:{COLOURS[s["index"]-1]}"></i>'
            f'{esc(s["name"])}<br><span style="color:var(--ink-faint)">{esc(s["reach"])}</span></td>'
            f'<td>{s["declared"]}</td>'
            f'<td>{s["published_length_km"]} km</td>'
            f'<td class="v">{("%.1f km" % ml) if ml else "&mdash;"}</td>'
            f'<td class="v">{s["area_km2"]:.0f} km&sup2;</td>'
            f'<td class="v">{("%.1f km" % (s["area_km2"]/ml)) if ml else "&mdash;"}</td>'
            f'<td>{esc(s["window_text"])}</td>'
            f'<td class="v">{s["closed_days"]}</td></tr>')
    for u in d["unmapped"]:
        rows.append(
            f'<tr class="sancrow unmapped"><td>{esc(u["name"])}<br>'
            f'<span>{esc(u["reach"])}</span></td><td>{u["declared"]}</td>'
            f'<td>{u["length_km"]} km</td><td>not drawn</td><td>&mdash;</td><td>&mdash;</td>'
            f'<td>not stated</td><td>&mdash;</td></tr>')

    radii = d["radii_km"]
    radhead = "".join(f"<th>{r:.0f} km corridor</th>" for r in radii)
    sens = []
    vals = []
    for t in d["thresholds"]:
        cells = []
        for r in radii:
            v = next(x["protected_km2"] for x in d["sensitivity"]
                     if x["threshold"] == t and x["radius_km"] == r)
            vals.append(v)
            cells.append(f'<td class="v">{v:,.0f}</td>')
        sens.append(f"<tr><td>MNDWI &gt; {t:+.2f}</td>" + "".join(cells) + "</tr>")

    img = "; ".join(
        f'{s["id"]} ({s["platform"]}, path {s["path"]} row {s["row"]}, '
        f'{s["datetime"][:10]}, cloud {s["cloud_cover"]}%)' for s in d["imagery"])

    at = lambda t, r: next(x["protected_km2"] for x in d["sensitivity"]
                           if x["threshold"] == t and x["radius_km"] == r)
    acrossT = [at(t, d["default_radius_km"]) for t in d["thresholds"]]
    acrossR = [at(d["default_threshold"], r) for r in radii]
    thrspread = max(acrossT) / max(min(acrossT), 1e-9)
    radspread = max(acrossR) / max(min(acrossR), 1e-9)

    shahb = next(s["measured_length_km"] for s in d["sanctuaries"]
                 if s["key"] == "shahbazpur")
    pond = 0.2 * d["land_cost"]

    out = (tpl
           .replace("__CSS__", "")   # already inlined by the writer
           .replace("__ALLOPEN__", str(d["calendar"]["all_open_days"]))
           .replace("__SANCROWS__", "\n".join(rows))
           .replace("__RADHEAD__", radhead)
           .replace("__SENSROWS__", "\n".join(sens))
           .replace("__SENSLO__", f"{min(vals):,.0f}")
           .replace("__SENSHI__", f"{max(vals):,.0f}")
           .replace("__THRSPREAD__", f"{thrspread:.1f}")
           .replace("__RADSPREAD__", f"{radspread:.1f}")
           .replace("__SHAHB__", f"{shahb:.1f}")
           .replace("__DEFRAD__", f"{d['default_radius_km']:.0f}")
           .replace("__DEFTHR__", f"{d['default_threshold']:+.2f}")
           .replace("__LANDCOST__", f"{d['land_cost']:.0f}")
           .replace("__PONDCOST__", f"{pond:.0f}")
           .replace("__IMAGERY__", esc(img) + ".")
           .replace("__NCHECK__", f"{d['marks']:,} marks &middot; "
                                  f"{d['frame']['width_km']:.0f} &times; "
                                  f"{d['frame']['height_km']:.0f} km frame at "
                                  f"{d['frame']['block_m']:.0f} m")
           .replace("__SHADER__", open(os.path.join(PAGE, "shader.js")).read())
           .replace("__APP__", open(os.path.join(PAGE, "app.js")).read())
           .replace("__DATA__", json.dumps(d, separators=(",", ":")))
           .replace("__BIN__", base64.b64encode(binb).decode()))

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as fh:
        fh.write(out)
    print(f"wrote {os.path.relpath(OUT, os.path.join(HERE, '..', '..'))}  "
          f"{len(out)/1e6:.2f} MB  {d['marks']:,} marks")
    left = [m for m in ("__SANCROWS__", "__SENSROWS__", "__DATA__", "__BIN__",
                        "__ALLOPEN__", "__SHAHB__", "__IMAGERY__",
                        "__THRSPREAD__", "__RADSPREAD__", "__SENSLO__",
                        "__SENSHI__", "__DEFRAD__", "__DEFTHR__") if m in out]
    assert not left, f"unfilled placeholders: {left}"
    return out


if __name__ == "__main__":
    build()

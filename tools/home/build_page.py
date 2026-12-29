"""Assemble TimeTeller's front page. The chapter blurbs live in chapters.json,
each one a claim its own chapter makes; ``test_home.py`` holds them to that.

    python3 tools/home/build_page.py
"""
import base64
import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "home", "index.html")
rd = lambda *p, m="r": open(os.path.join(HERE, *p), m).read()        # noqa: E731
b64 = lambda b: base64.b64encode(b).decode()                         # noqa: E731


def main():
    meta, chapters = json.loads(rd("data", "flow.json")), json.loads(rd("data", "chapters.json"))
    a, z = meta["epochs"][0], meta["epochs"][-1]
    cards = "".join(
        f'<li><a href="chapters/{c["slug"]}/"><span class="pic"><img src="stills/{c["slug"]}.webp" alt="" '
        f'loading="lazy" width="960" height="600"></span><h3>{html.escape(c["title"])}</h3>'
        f'<p>{html.escape(c["blurb"])}</p></a></li>' for c in chapters)
    page = rd("page", "template.html")
    for k, v in {
        "__DESC__": "Ten interactive chapters on how Bangladesh has changed, each one measured from public satellite images.",
        "__ALT__": f"A dark slab of ground with the Jamuna running across it as thousands of moving strokes of light. "
                   f"Its channels shift every dry season from {a['year']} to {z['year']}.",
        "__CARDS__": cards, "__META__": json.dumps(meta, separators=(",", ":")),
        "__FLOWZ__": b64(rd("data", "flow.z", m="rb")),
        "__LAND__": "data:image/webp;base64," + b64(rd("data", "land.webp", m="rb")),
        "__APP__": rd("page", "app.js"),
    }.items():
        assert k in page, k
        page = page.replace(k, v)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(page)
    print(f"wrote {os.path.normpath(OUT)}  {len(page) / 1e6:.2f} MB")


if __name__ == "__main__":
    main()

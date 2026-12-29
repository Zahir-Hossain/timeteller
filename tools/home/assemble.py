"""Lay the public site out in one folder: the front page, the ten chapters, the
stills. This is what GitHub Pages serves; nothing else in the repository (the
hundreds of megabytes of measurement cache above all) goes with it.

    python3 tools/home/assemble.py _site
"""
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
# A way back. The chapters were written to stand alone, so none has one.
HOME = ('<a href="../../" style="position:absolute;z-index:9;top:14px;right:16px;font:500 11px/1 ui-monospace,'
        'Menlo,monospace;letter-spacing:.06em;color:inherit;text-decoration:none;padding:8px 0;'
        'border-bottom:1px solid currentColor">All chapters</a>')


def main(out):
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, "stills"))
    shutil.copy(os.path.join(ROOT, "home", "index.html"), out)
    for c in json.load(open(os.path.join(HERE, "data", "chapters.json"))):
        slug = c["slug"]
        os.makedirs(os.path.join(out, "chapters", slug))
        page = open(os.path.join(ROOT, "chapters", slug, "index.html")).read()
        page, n = re.subn(r"(<body[^>]*>)", lambda m: m.group(1) + HOME, page, count=1)
        assert n == 1, f"{slug}: no <body> to put the way back in"
        open(os.path.join(out, "chapters", slug, "index.html"), "w").write(page)
        shutil.copy(os.path.join(ROOT, "home", "stills", f"{slug}.webp"), os.path.join(out, "stills"))
    open(os.path.join(out, ".nojekyll"), "w").close()
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(out) for f in fs)
    print(f"{out}: {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "_site"))

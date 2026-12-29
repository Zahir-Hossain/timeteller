# The index's card posters

`index.html` shows one card per chapter, and each card's picture is a real frame
captured from that chapter's own page. Nothing is composed or illustrated: what
is on the card is what the page draws.

**That makes the posters a derived artefact. When a chapter's look changes, they
are stale and the index quietly shows the old one.** Regenerate them:

```
npx playwright install chromium          # once
node   tools/posters/capture.cjs         # all chapters, or name some
python3 tools/posters/crop.py            # -> assets/posters/*.webp
node   tools/site.cjs                    # S7 asserts every poster decodes
```

`capture.cjs` hides the page's own floating card, legend and readout before it
screenshots, per `timeteller/visual-language.md` rule 9: *"The overlays are part
of the ink. Hide them, or read the GL buffer, which never contains them."* Without
that the posters carry chapter prose across the card and read as a mistake.

The hero's data is a different artefact with its own generator,
`tools/hero/build_hero.py`, which repacks `tools/lights/data/marks.bin`. It only
needs rerunning if that measurement changes.

**Why these are committed at all:** the 4 December portfolio section was lost
because it and its image generators lived only in a sandbox. `studio/portfolio-section.md`
records the rule that came out of it: anything built must land in a repository
before the run ends, generators included.

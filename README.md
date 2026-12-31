# Miscellaneous

Small working models of brains and bodies, on one wall where every screen plays its own project.

Plain files: no build step, no library, no key, no server. Open `index.html` through any static host.

| Project | What runs in the page | Checked against |
| --- | --- | --- |
| The storm | A sheet of brain cells solved live, with a brake to slide | The exact speed of a straight wave; turns fitted to Huang and others, 2004 |
| Squeeze through | Red blood cells folding through a narrowing vessel, skin and water solved live | The exact narrowest tube, 3.01: sticks at 2.86, passes at 3.16. A filled-up cell needs 4.75 and sticks at 4.2 |
| Fold a brain | Results of an elastic growth model, played back | Tallinen and others, PNAS, 2014 |
| Teach it to remember | A memory of 1,600 cells, every wire real | The exact chance of a wrong cell, the 0.138 limit, and shuffled wires as a control |
| Wake the worm | All 302 nerve cells of a real worm, and the crawl, solved live | Killing AVD or PVC spoils the answer as in living worms, killing AVA wrongly does not; only 3 of 40 shuffled wirings work. Crawl: exact for gentle bends, 0.25 mm/s against 0.26 measured |
| Can a potato swim? | Flat water and one soft swimmer of any shape, solved live | Carried whirls, exact: 0.8%. A published swimmer: 0.46 to 0.50 against 0.54. Flapping in syrup gets nowhere |
| Walk on any world | Steps, bounces and jumps worked out for any gravity | A hop on a spring, exact to five figures; running steps within 4% of people's; the fastest walk is the square root of gravity times leg |
| Catch a fly | An orb web solved live, thread by thread | The exact answer for a struck thread |
| See with electricity | An electric fish's field and what lands on its skin | Nelson and MacIver, 1999; metal is one voltage all over |
| The falling cat | Turning with zero total spin | The exact answer for two joined cylinders |
| A whole brain thinking | A recording of 71,721 real neurons | It is a recording (ZAPBench, CC BY 4.0) |
| Ride the spike | A nerve pulse solved live | Hodgkin and Huxley, 1952 |
| The glass runner | A measured run with calculated muscle forces | Balance at every joint |

Every page ends with what was solved, what was checked, what was simplified and where the data came from.

## Add a project

1. Put its folder here, with an `index.html` that starts moving by itself.
2. Film its tile: `node source/capture.cjs <folder> <seconds>` (needs Playwright and ffmpeg, and a server on port 8210). It films the page's own opening. Never film anything the page does not do.
3. Add one line to `projects.js`.

## Run the checks

```
node source/web_test.cjs drag
node source/fish_test.cjs
node source/storm_test.cjs
node source/memory_test.cjs
node source/swim_test.cjs
node source/cell_test.cjs
node source/worm_test.cjs
node source/walk_test.cjs
```

For a page: `node source/page_test.cjs <folder>` checks four widths and reduced motion, `node source/flash_test.cjs <folder> <seconds>` looks for flashing. Both need the server on port 8210.

`source/fold.c` is the brain solver: `gcc -Ofast -march=native -fopenmp fold.c -o fold -lm`, then `ico.py`, then `fold`, then `export.py`.

## Licence

Code: MIT. The worm's cells and wires are from OpenWorm's c302, MIT. The zebrafish recording is from ZAPBench, CC BY 4.0. The runner uses motion data from the University of Bath, CC BY 4.0, and the MyoSuite body model, Apache 2.0.

Built with AI assistance.

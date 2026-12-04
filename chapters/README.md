# TimeTeller chapters

Each chapter is one self-contained HTML file. No build step, no dependencies, no
network access at run time: every measurement and every image is already inside
the file. Open `index.html` in a browser.

| Chapter | Subject | Source imagery | Published |
|---|---|---|---|
| `jamuna/` | The Jamuna at Sirajganj, 1988–2026 | Landsat 5 TM + Sentinel-2 L2A | [artifact](https://claude.ai/artifact/UWYQtMLwW2UWXkvBqVrcJF) |
| `dhaka/` | Dhaka's built-up growth, 2017–2023 | Impact Observatory annual land cover | [artifact](https://claude.ai/artifact/DPB5gRdqjv3gweUnws2qbL) |
| `guests/` | Six migratory bird species in Bangladesh | GBIF occurrence records | [artifact](https://claude.ai/artifact/JAaYXpa2C3Ub9T23fow21h) |

Scientific method, scene identifiers, threshold sensitivity and known limits for
each chapter are recorded in the project documentation, not duplicated here. Each
page states on its own face what its colours and heights mean.

## Provenance of these files

These three files were recovered from the published artifacts, which were the only
surviving copies after the build sandbox that produced them was reclaimed. They are
therefore the *published* form, which includes a short document skeleton that the
artifact service injects ahead of each page's own `<head>`. Every page overrides it,
so it is inert, but it is not code anybody here wrote and it is left in place rather
than hand-edited, so that the file in the repository is byte-for-byte the page that
was reviewed.

The Python pipelines that produced the Jamuna and Dhaka measurements did not survive
the same sandbox and are **not** in this repository. `tools/chars/` holds a later,
independently written MNDWI pipeline covering the same ground for chapter four.

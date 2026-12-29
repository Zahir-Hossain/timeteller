/**
 * Checks on the rendered radar chapter, with real data in it.
 *
 * Usage: node tools/radar/verify_page.cjs
 *        node tools/radar/verify_page.cjs --control
 *
 * The page cannot honestly measure itself, so the instance count comes from
 * `WebGL2RenderingContext.prototype.drawElementsInstanced`, wrapped from
 * outside before any page script runs, and the object's extent comes from a
 * screenshot of the canvas with the overlays hidden -- `readPixels` after the
 * frame has returned reports a full frame of nothing and measures as 100%
 * coverage on a page that is empty.
 *
 * `--control` breaks the page in seven specific ways, in a child process each,
 * and reports which checks the break does NOT fail. The file is restored and
 * the restore is verified by SHA-256 before anything is reported.
 */
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const { emitChecks } = require('../chartfit.cjs');
const alive = require('../alive.cjs');
const ROOT = path.resolve(__dirname, '..', '..');
const PAGE = path.join(ROOT, 'chapters', 'radar', 'index.html');
const JSONF = path.join(__dirname, 'data', 'radar.json');
const SHADE_FLOOR = Number(process.env.SHADE_FLOOR || 120);
const SHOT_MS = 90000, WAIT_MS = Number(process.env.WAIT_TIMEOUT_MS || 120000);

const FAILS = [], PASSES = [];
// The page writes U+2212 for a minus, never U+002D. A check that types its
// expected literal from the keyboard compares the wrong character -- the
// lesson this chapter has now learned in a hyphen, a thin space and a
// non-breaking space. This mirrors chart.sgn exactly.
const sgn = (v, dp) => (v < 0 ? '\u2212' : '+') + Math.abs(v).toFixed(dp);
function check(name, cond, detail) {
  (cond ? PASSES : FAILS).push(name);
  console.log(`  ${cond ? 'PASS' : 'FAIL'}  ${name}${detail ? '  -- ' + detail : ''}`);
  return !!cond;
}

const WRAP = () => {
  window.__draws = [];
  const p = WebGL2RenderingContext.prototype;
  const orig = p.drawElementsInstanced;
  p.drawElementsInstanced = function (mode, count, type, off, prim) {
    window.__draws.push(prim);
    return orig.call(this, mode, count, type, off, prim);
  };
};

async function stats(page) {
  // decode a screenshot of the canvas, overlays hidden, inside the page
  const box = await page.evaluate(() => {
    const r = document.getElementById('stage').getBoundingClientRect();
    return { x: r.x, y: r.y, width: r.width, height: Math.min(r.height, innerHeight - r.y) };
  });
  const png = await page.screenshot({ clip: box, timeout: SHOT_MS });
  return page.evaluate(async (b64) => {
    const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const x = c.getContext('2d'); x.drawImage(img, 0, 0);
    const px = x.getImageData(0, 0, c.width, c.height).data;
    let minx = 1e9, maxx = -1, miny = 1e9, maxy = -1, n = 0, h = 0, sy = 0;
    let na = 0, sya = 0;
    const seen = new Set();
    for (let y = 0; y < c.height; y++) for (let X = 0; X < c.width; X++) {
      const i = (y * c.width + X) * 4, r = px[i], g = px[i + 1], b = px[i + 2];
      h = (h * 31 + r + 7 * g + 13 * b) % 2147483647;
      if (Math.abs(r - 244) < 8 && Math.abs(g - 241) < 8 && Math.abs(b - 234) < 8) continue;
      n++; sy += y; seen.add((r >> 3) * 1024 + (g >> 3) * 32 + (b >> 3));
      // The cells that ever go dark: anything coloured on the onset ramp,
      // which runs slate-blue to pale green. Ground that is never dark is drawn in
      // a near-black with almost no chroma, and it is five sixths of this
      // window, so a whole-frame centroid cannot tell a flooded basin from an
      // empty one. These are the only marks whose height is supposed to move.
      if (Math.max(r, g, b) > 60 && Math.max(r, g, b) - Math.min(r, g, b) > 28) {
        na++; sya += y;
      }
      if (X < minx) minx = X; if (X > maxx) maxx = X;
      if (y < miny) miny = y; if (y > maxy) maxy = y;
    }
    // cy is the ink's vertical centre of mass, as a share of the canvas height.
    // The TOP of the ink is useless for judging whether the drawn surface has
    // fallen: the camera is fitted to fixed corners, and from a shallow angle
    // the plate's far edge reaches the top of the frame whatever the columns
    // are doing, so `miny` was 0 in both October and March. The centroid moves
    // with the columns.
    return { w: c.width, h: c.height, minx, maxx, miny, maxy,
             cy: n ? sy / n / c.height : 0,
             cyRamp: na ? sya / na / c.height : 0, nRamp: na,
             ink: 100 * n / (c.width * c.height), shades: seen.size, hash: h };
  }, png.toString('base64'));
}

(async () => {
  if (process.argv.includes('--control')) return controls();
  const D = JSON.parse(fs.readFileSync(JSONF, 'utf8'));
  const br = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const errs = [];
  // The fourth case is 390 px with the web fonts blocked. That is not a
  // hypothetical: the CI runner does not reach Google Fonts, the fallback
  // metrics make this page's header 25 px taller, and the figure went from 98%
  // above the fold to 91.6% -- which failed there and passed here. A reader on
  // a slow or filtered connection gets the same layout. Only the layout checks
  // run for it; the pixel statistics would be measuring the same object twice.
  for (const [w, h, tag, noFonts] of [[1440, 1000, '1440', false],
                                      [834, 1112, '834', false],
                                      [390, 844, '390', false],
                                      [390, 844, '390-nofonts', true]]) {
    const page = await br.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    page.on('pageerror', (e) => errs.push(`${tag}: ${e.message}`));
    // On the fonts-blocked pass the aborted stylesheet request logs a console
    // error of our own making, so console errors are not collected there --
    // uncaught JavaScript errors still are, and the other three widths check
    // console errors with every resource reachable, including this one.
    if (!noFonts) {
      page.on('console', (m) => { if (m.type() === 'error') errs.push(`${tag}: ${m.text()}`); });
    }
    if (noFonts) await page.route(/fonts\.(googleapis|gstatic)\.com/, (r) => r.abort());
    await page.addInitScript(WRAP);
    await page.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });

    // The wait is recorded as settled or broken. A swallowed wait makes a page
    // that never built itself indistinguishable from one that did.
    let settled = true;
    try {
      await page.waitForFunction(() => window.__radarReady
        && window.__radarReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
    } catch (e) { settled = false; }
    if (!check(`P1/${tag} the figure finished building (wait settled)`, settled)) {
      const msg = await page.evaluate(() => ({ shown: !document.getElementById('nogl').hidden,
        text: document.getElementById('nogl').textContent.slice(0, 140) }));
      console.log(`        nogl: ${JSON.stringify(msg)}`);
      await page.close(); continue;
    }
    const ready = await page.evaluate(() => window.__radarReady);
    const draws = await page.evaluate(() => window.__draws.slice(-1)[0]);
    const want = D.display.cols * D.display.rows;
    check(`P2/${tag} every cell of the render grid is drawn, counted from outside`,
      draws === want && ready.instances === want, `${draws} drawn, ${want} expected`);

    const geo = await page.evaluate(() => {
      const r = (s) => document.querySelector(s).getBoundingClientRect();
      const ov = (a, b) => !(a.right <= b.left || b.right <= a.left
                          || a.bottom <= b.top || b.bottom <= a.top);
      const f = r('.frame'), c = r('.card'), l = r('.legend'), o = r('.readout');
      return { overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        overlaps: [ov(c, o), ov(c, l), ov(o, l)],
        inside: [c, l, o].map((x) => x.left >= f.left - 1 && x.right <= f.right + 1
                                  && x.top >= f.top - 1 && x.bottom <= f.bottom + 1),
        visible: Math.max(0, Math.min(f.bottom, innerHeight) - Math.max(f.top, 0)) / f.height };
    });
    check(`P3/${tag} no horizontal overflow`, geo.overflow === 0, `${geo.overflow}px`);
    check(`P4/${tag} card, readout and legend do not overlap each other`,
      geo.overlaps.every((x) => !x), JSON.stringify(geo.overlaps));
    check(`P5/${tag} card, readout and legend are inside the frame`,
      geo.inside.every(Boolean), JSON.stringify(geo.inside));
    check(`P6/${tag} the figure is not mostly below the fold`,
      geo.visible >= 0.97, `${(100 * geo.visible).toFixed(0)}% visible`);

    if (noFonts) { await page.close(); continue; }
    await page.addStyleTag({ content: '.card,.legend,.readout{visibility:hidden!important}' });
    await page.waitForTimeout(500);
    const s = await stats(page);
    // The shade floor is derived from what THIS page can produce, not copied
    // from another chapter: a floor of 400 taken from the chars page failed the
    // Sundarbans page while it was drawing perfectly, and a floor of 24 taken
    // from the Sundarbans page would be far too loose here. This page's colour
    // is a CONTINUOUS swing ramp over three box faces, so it produces many more
    // distinct 5-bit colours than a five-class page. Measured on the real build
    // at the three widths: see SHADE_FLOOR below.
    check(`P7/${tag} the figure is drawn, not blank or flat`,
      s.ink > 10 && s.shades >= SHADE_FLOOR, `${s.ink.toFixed(1)}% ink, ${s.shades} shades`);
    const fw = (s.maxx - s.minx + 1) / s.w, fh = (s.maxy - s.miny + 1) / s.h;
    const clipped = s.minx <= 0 && s.maxx >= s.w - 1 && s.miny <= 0 && s.maxy >= s.h - 1;
    // 0.60, not 0.65: this is the same near-square window chapter nine uses,
    // and a square object in a 2:1 frame has a ceiling around two thirds of the
    // width however it is turned. The threshold is what THIS page achieves,
    // measured, not what a long thin subject achieved.
    check(`P8/${tag} the object fills the frame and is not clipped away`,
      fw > 0.60 && fh > 0.55 && !clipped,
      `${(100 * fw).toFixed(0)}% w, ${(100 * fh).toFixed(0)}% h`);
    await page.close();
  }
  check('P9 no console or page errors at any width', errs.length === 0, errs.join(' | '));

  // The readout must agree with the measured table, at several settings.
  const page = await br.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  await page.addInitScript(WRAP);
  await page.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
  await page.waitForFunction(() => window.__radarReady
    && window.__radarReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
  const dbs = D.settings.map((r) => r.db);
  const monthNums = D.months.map((m) => m.m);
  const nbsp = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  let agree = 0; const disagree = [];
  const probes = [[1, 0], [1, 3], [0, 11], [2, 6], [1, 8]];
  for (const [li, si] of probes) {
    await page.locator(`[data-layer="${li}"]`).click();
    await page.locator('#scrub').fill(String(si));
    await page.waitForTimeout(350);
    const txt = await page.locator('#ledger').innerText();
    const row = D.settings.find((r) => r.db === dbs[li]);
    // U+00A0 before the unit, copied from the page's own output rather than
    // typed: a readout check once failed with "682 km² water != 682 km² water"
    // because one side used U+2009 THIN SPACE and the other U+00A0.
    const wantTxt = `${nbsp(row.month_areas[String(monthNums[si])].dark_km2)} km² dark`;
    if (txt === wantTxt) agree++; else disagree.push(`${txt} != ${wantTxt}`);
    const lab = await page.locator('#epoch').innerText();
    if (lab !== D.months[si].label) disagree.push(`label ${lab} != ${D.months[si].label}`);
  }
  check(`P10 the readout matches the 30 m measurement table at ${probes.length} settings`,
    agree === probes.length && disagree.length === 0, disagree.join(' | '));

  await page.close();

  // The knobs must change the picture, and the same state twice must not.
  // The camera rock has to be off for that, and the page reads
  // prefers-reduced-motion ONCE at start -- emulating it afterwards changes
  // nothing and every pair of screenshots differs, which makes "the same state
  // twice is the same picture" fail and "moving the cut-off changes it" pass for the
  // wrong reason. So the preference is set when the page is created.
  const page2 = await br.newPage({ viewport: { width: 1440, height: 1000 },
    deviceScaleFactor: 1, reducedMotion: 'reduce' });
  await page2.addInitScript(WRAP);
  await page2.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
  await page2.waitForFunction(() => window.__radarReady
    && window.__radarReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
  await page2.addStyleTag({ content: '.card,.legend,.readout{visibility:hidden!important}' });
  const shot = async (li, si, mo) => {
    await page2.locator(`[data-layer="${li}"]`).click();
    await page2.locator(`button[data-mode="${mo}"]`).click();
    await page2.locator('#scrub').fill(String(si));
    await page2.waitForTimeout(650);
    return await stats(page2);
  };
  // index 3 is July, the peak; index 11 is March, the trough.
  const a1 = await shot(1, 3, 0), b1 = await shot(1, 11, 0);
  const c1 = await shot(0, 11, 0), d1 = await shot(0, 11, 1);
  const a2 = await shot(1, 3, 0);
  check('P11 moving the month changes the picture', a1.hash !== b1.hash,
    `${a1.hash} vs ${b1.hash}`);
  check('P12 moving the decibel cut-off changes the picture', b1.hash !== c1.hash,
    `${b1.hash} vs ${c1.hash}`);
  check('P13 switching what colour shows changes the picture', c1.hash !== d1.hash,
    `${c1.hash} vs ${d1.hash}`);
  check('P14 the same state twice is the same picture', a1.hash === a2.hash,
    `${a1.hash} vs ${a2.hash}`);
  // The animation must show the basin DRAINING: height is water occurrence, so
  // the drawn surface has to sit lower in March than in October. The camera is
  // fitted to fixed corners and not to the marks, so the frame does not rescale
  // between the two and the ink's centre of mass is comparable. Colour does not
  // change with the month in this mode, so nothing but the heights can move it.
  // The centroid of ALL the ink is too blunt for this: about six sevenths of
  // the window is dry ground whose columns never move, so between October and
  // March the whole-frame centroid shifted by 0.2 of a percentage point and the
  // check could not tell a draining basin from a frozen one. The ghost-lake
  // cells are the ones whose height is supposed to collapse, and they are
  // exactly the warm-coloured ones, so their centroid is the thing to measure.
  check('P15 the flooded cells stand higher in July than in March',
    b1.cyRamp > a1.cyRamp + 0.015 && a1.nRamp > 1000 && b1.nRamp > 1000,
    `ramp-ink centroid: July ${(100 * a1.cyRamp).toFixed(1)}% down the frame `
    + `(${a1.nRamp} px), March ${(100 * b1.cyRamp).toFixed(1)}% (${b1.nRamp} px)`);

  // The classes that carry the argument must actually appear, and must not
  // appear in the epoch everything is measured against -- where, by
  // definition, nothing has been lost or gained yet.
  const classPix = async (si, mo) => {
    await page2.locator('[data-layer="1"]').click();
    await page2.locator(`button[data-mode="${mo}"]`).click();
    await page2.locator('#scrub').fill(String(si));
    await page2.waitForTimeout(650);
    const box = await page2.evaluate(() => {
      const r = document.getElementById('stage').getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: Math.min(r.height, innerHeight - r.y) };
    });
    const png = await page2.screenshot({ clip: box, timeout: SHOT_MS });
    return page2.evaluate(async (b64) => {
      const img = new Image(); img.src = 'data:image/png;base64,' + b64; await img.decode();
      const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
      const x = c.getContext('2d'); x.drawImage(img, 0, 0);
      const px = x.getImageData(0, 0, c.width, c.height).data;
      // Hue-only test. The onset ramp's late end is red-dominant; the "how
      // dark now" ramp is blue-green and desaturated, so no amount of shading
      // it can produce a bright green-dominant pixel. That is what makes the second
      // check below a test of the encoding rather than of the brightness.
      let pale = 0, blue = 0;
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i], g = px[i + 1], b = px[i + 2];
        if (g > r + 24 && g > b + 9 && g > 120) pale++;
        if (b > r + 36 && b > g + 18 && b > 70) blue++;
      }
      return { pale, blue };
    }, png.toString('base64'));
  };
  const onset = await classPix(1, 0), dark = await classPix(1, 1);
  check('P16 late-arriving water is actually drawn in the onset colouring',
    onset.pale > 200, JSON.stringify(onset));
  check('P17 the onset ramp is absent from the "how dark now" colouring',
    dark.pale === 0, JSON.stringify(dark));

  // ---- the second geometry, and the chart-variant swap -------------------
  // Chapter nine ships BOTH chart variants stacked at every width, because its
  // template carries no media query to swap them: at 390 px the chart drawn at
  // 820 px is squeezed to a third of its design width. Nothing in that
  // chapter's suite noticed, because no check ever asked how many charts were
  // visible. This page carries the rule and this check asserts it.
  const G = D.geometry;
  for (const [w, h, tag] of [[1440, 1000, '1440'], [834, 1100, '834'],
                             [390, 844, '390']]) {
    const pg = await br.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    await pg.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
    await pg.waitForTimeout(400);
    const vis = await pg.$$eval('figure.chartwrap', (fs_) => fs_.map((f) => {
      const svgs = [...f.querySelectorAll('svg.chart')];
      const shown = svgs.filter((n) => getComputedStyle(n).display !== 'none');
      return { total: svgs.length, shown: shown.length,
               cls: shown.map((n) => n.getAttribute('class')),
               width: shown.length ? Math.round(shown[0].getBoundingClientRect().width) : 0 };
    }));
    check(`P18/${tag} every figure shows exactly one chart variant`,
      vis.length >= 4 && vis.every((v) => v.total === 2 && v.shown === 1),
      JSON.stringify(vis.map((v) => `${v.shown}/${v.total}`)));
    check(`P19/${tag} the variant shown is the one drawn for this width`,
      vis.every((v) => v.cls[0] === (w < 700 ? 'chart narrow' : 'chart wide')),
      JSON.stringify(vis.map((v) => v.cls[0])));
    // Chart text fit. This block used to hold its own implementation --
    // `svg.chart` plus a getBBox()-against-viewBox comparison. Running it on
    // the other nine chapters showed it would not travel: `svg.chart` is a
    // class only this template and the haor one carry, getBBox() is
    // pre-transform so a rotated label is compared against the wrong box, and
    // eight of ten chapters set `overflow:visible` on their charts, where text
    // outside the viewBox is painted rather than cut and is not a defect.
    //
    // It now lives in tools/chartfit.cjs and every chapter uses it. The
    // defect that produced it is unchanged: this page's charts DO clip
    // (Chrome's default for a root <svg> is `hidden`), so the narrow cycle
    // chart's "-18 dB" legend entry was cut in half for two days.
    // 10 since the depth-profile figure landed: nine here plus its own.
    // P32 is a per-chapter constant and raising it is part of adding a
    // chart -- it fired on all three widths the first time the tenth was
    // built, which is the tripwire working rather than a nuisance.
    await emitChecks(pg, tag, check, { svgs: 10, allowOutside: [] });
    await pg.close();
  }

  if (G) {
    const pg = await br.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
    await pg.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
    await pg.waitForTimeout(400);
    const txt = await pg.evaluate(() => document.body.innerText);
    const gp = G.pairs, sa = G.curves.shape_agreement.w18;
    // Literals assembled from the committed data, not from the page: a check
    // that reads its answer out of the thing it is testing cannot fail. The
    // non-breaking space before a unit and the U+2212 minus are written from
    // the page's own helpers, not from the keyboard.
    const want = [
      `${G.curves.check.passes} accepted passes`,
      `${gp.n_pairs} pairs`,
      `${gp.w18.median_ratio_check_over_main.toFixed(3)} times`,
      // U+202F NARROW NO-BREAK SPACE, which is what build_page.py's NB is and
      // what the page actually emits around an operator. Written from the
      // output, not from the keyboard: the first version of this line used
      // U+00A0 and failed with "r = +0.993 != r = +0.993".
      `r\u202f=\u202f${sa.pearson_r >= 0 ? '+' : '\u2212'}${Math.abs(sa.pearson_r).toFixed(3)}`,
    ];
    const missing = want.filter((x) => !txt.includes(x));
    check('P20 the second-geometry section states the measured figures',
      missing.length === 0, JSON.stringify(missing));
    // Both orbits named, so a reader can tell which record is which.
    check('P21 both orbits are named on the page',
      txt.includes(`orbit ${G.curves.main.orbit}`)
      && txt.includes(`orbit ${G.curves.check.orbit}`), '');
    // Two inks in THE GEOMETRY CHART, named by its own aria id rather than by
    // position. The first version of this check counted distinct strokes over
    // every chart on the page and was NOTICED BY NOTHING when both geometries
    // were drawn in one colour: the cycle chart above already carries a slate
    // and a neutral, so "the page uses two inks" stayed true while the figure
    // that needs two had one. A check that can be satisfied by the wrong
    // mechanism tests neither.
    // Per VARIANT, not over the figure as a whole. The control that recolours
    // one series uses a plain string replace, which changes the first match
    // only -- the wide chart -- and a selector spanning both variants went on
    // finding two inks in the untouched narrow one and reported NOTICED BY
    // NOTHING. A per-variant check is also the right check on its own: the
    // wide and narrow SVGs are drawn by separate calls and either can lose a
    // colour without the other noticing.
    const inks = await pg.$$eval('svg[aria-labelledby^="tgm-"]', (ns) =>
      ns.map((n) => ({ v: n.getAttribute('class'),
        inks: [...new Set([...n.querySelectorAll('path[stroke]')]
          .map((q) => q.getAttribute('stroke')))] })));
    check('P22 each variant of the geometry chart draws two different inks',
      inks.length === 2 && inks.every((x) => x.inks.length >= 2),
      JSON.stringify(inks));
    // The claim the section is for. If the page ever says the two geometries
    // agree less well than the two instruments, the section is wrong.
    const optR = D.area_agreement.tight['w18@+0.00'].median_ratio_radar_over_optical;
    check('P23 the page\u2019s own numbers still support its conclusion',
      Math.abs(gp.w18.median_ratio_check_over_main - 1)
        < Math.abs(optR - 1) / 4,
      `${gp.w18.median_ratio_check_over_main} vs ${optR}`);
    await pg.close();
  }

  const PZ = D.polarization;
  if (PZ) {
    const pg = await br.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
    await pg.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
    await pg.waitForTimeout(400);
    const txt = await pg.evaluate(() => document.body.innerText);
    const pk = PZ.settings[PZ.primary_gain_db.toFixed(1)];
    const ag = PZ.agreement;
    const sub = PZ.subset_cost.w18;
    // Literals assembled from the committed data. U+00A0 before a unit and
    // U+202F around an operator, which is what build_page.py emits -- written
    // from the output and not from the keyboard, because a thin space is
    // invisible and a check that fails with "682 km² != 682 km²" costs an hour.
    const want = [
      `${PZ.passes_accepted} dual-polarization passes`,
      // The page writes this with Python's ``:+.3f``, whose sign is ASCII.
      // P20 above builds the same literal with U+2212 and passes only because
      // its value happens to be positive; copying that would be copying a
      // latent bug. Format it the way the page actually formats it.
      `r\u202f=\u202f${sub.pearson_r >= 0 ? '+' : '-'}${Math.abs(sub.pearson_r).toFixed(3)}`,
    ];
    if (ag) {
      want.push(`${ag.headline.pairs_with_miss_share_above_dry_share} of ${ag.headline.pairs_compared}`);
    }
    const missing = want.filter((x) => !txt.includes(x));
    check('P24 the polarization section states the measured figures',
      missing.length === 0, JSON.stringify(missing));

    // The section's physical argument, in the reader's words rather than in a
    // variable name. If the direction convention is ever inverted the prose
    // must invert with it, and this is what notices that the page still claims
    // a double bounce RAISES the ratio.
    check('P25 the page states which way each mechanism moves the ratio',
      /double bounce[\s\S]{0,400}rises/i.test(txt)
      && /volume scattering[\s\S]{0,400}falls/i.test(txt), '');

    // Per VARIANT, for the reason recorded against P22: a selector spanning
    // both variants goes on finding two inks in the one a control did not
    // touch, and each variant is drawn by a separate call.
    const pinks = await pg.$$eval('svg[aria-labelledby^="tpc-"]', (ns) =>
      ns.map((n) => ({ v: n.getAttribute('class'),
        inks: [...new Set([...n.querySelectorAll('path[stroke]')]
          .map((q) => q.getAttribute('stroke')))] })));
    check('P26 each variant of the polarization cycle chart draws two inks',
      pinks.length === 2 && pinks.every((x) => x.inks.length >= 2),
      JSON.stringify(pinks));

    // The claim the section is for, with direction and magnitude. A one-sided
    // check accepts the reverse of the claim.
    if (ag) {
      const h = ag.headline;
      // This check was first written to assert that the signature IS commoner
      // on the disagreement -- the result the section was built expecting --
      // and the measurement came out the other way. A check written to a hoped
      // -for answer is not a check, so it asserts the invariant that actually
      // matters: whichever way the data went, the PROSE says that way. The two
      // branches of the page's sentence are mutually exclusive by construction,
      // so exactly one must be present.
      const up = h.median_copol_share_of_miss > h.median_copol_share_of_agreed_dry;
      const saysUp = /is concentrated on the pixels the two instruments argue about/.test(txt);
      const saysDown = /no commoner/.test(txt) && /negative result/.test(txt);
      check('P27 the page states the direction the measurement actually went',
        (up ? (saysUp && !saysDown) : (saysDown && !saysUp))
        && Math.abs(h.median_share_difference) > 0.005,
        `data ${up ? 'up' : 'down'} (${h.median_copol_share_of_miss} vs `
        + `${h.median_copol_share_of_agreed_dry}); page saysUp=${saysUp} saysDown=${saysDown}`);
      // And the magnitude is printed with the page's own minus sign, not the
      // ASCII hyphen Python's ``:+.2f`` emits. The same defect this project has
      // now recorded three times, in three different characters.
      check('P27b the share difference is printed with the typographic sign',
        new RegExp(`a difference of ${up ? '\\+' : '\\u2212'}`).test(txt),
        '');
      // The limitation is the half of this section that cannot be dropped: the
      // validation has no monsoon pair in it, so the headline area is carried
      // by an inference and the page has to say so where the number is.
      check('P28 the page says the validation cannot reach the monsoon',
        /inference from what it does in/i.test(txt)
        && ag.months.every((m) => m < 6 || m > 9),
        JSON.stringify(ag.months));
      // And it must not present the two classes as addable.
      check('P29 the page says the two classes are never added together',
        /never overlap|not added together|neither instrument measured/i.test(txt), '');
    }
    await pg.close();
  }

  // ----------------------------------------------- the optical-side section
  const OP = D.optical;
  if (OP) {
    const pg = await br.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
    await pg.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
    await pg.waitForTimeout(400);
    const txt = await pg.evaluate(() => document.body.innerText);
    const st = OP.settings[OP.primary.key];
    const c = OP.primary.nir_ceiling.toFixed(2);
    const dd = st.D['median_nir_le_' + c], bb = st.B['median_nir_le_' + c];

    // Every figure the section prints, assembled from the committed data with
    // the page's own spacing characters. U+00A0 before a unit, U+202F as the
    // thousands separator -- written from the output, which is the only way
    // these literals have ever been right.
    const want = [
      `${OP.n_pairs} near-coincident dates`,
      `${dd.toFixed(1)}% of the pixels they disagree about`,
      `${bb.toFixed(1)}% of the pixels both instruments call water`,
      `${st.D['median_waterlike_' + c].toFixed(1)}%`,
      `${OP.n_pairs} of the ${OP.n_pairs_attempted} tight single-slice pairs`,
      `${st[`pairs_D_below_B_nir_le_${c}`]} of ${st[`pairs_compared_nir_le_${c}`]}`,
    ];
    const missing = want.filter((x) => !txt.includes(x));
    check('P33 the optical section states the measured figures',
      missing.length === 0, JSON.stringify(missing));

    // Written exactly the way P27 was rewritten on 18 December, and for the
    // same reason: this section's result could have come out either way, and
    // the invariant worth holding is not the direction but that the PROSE
    // states whichever direction the data went. The two branches are mutually
    // exclusive by construction, so exactly one must be on the page.
    const lower = dd < bb;
    const saysLower = /The disagreement's share is lower than the agreed water's/.test(txt);
    const saysNot = /The disagreement's share is no lower than the agreed water's/.test(txt);
    check('P34 the page states the direction the measurement actually went',
      (lower ? (saysLower && !saysNot) : (saysNot && !saysLower))
      && Math.abs(dd - bb) > 1.0,
      `data ${lower ? 'lower' : 'not lower'} (${dd} vs ${bb}); `
      + `page saysLower=${saysLower} saysNot=${saysNot}`);

    // The independence this section claims is of a BAND and not an
    // INSTRUMENT, and that limit is the difference between a defensible
    // section and an overclaimed one. If the sentence goes, the claim grows.
    check('P35 the page states that the independent axis is a band and not an '
      + 'instrument',
      /independence claimed here is of a band, not an instrument/i.test(txt)
      && /same Landsat platform/i.test(txt), '');

    // A pair that could not be read is never a result. The page has to say so
    // where the count is, or 31 reads as the number that was attempted.
    check('P36 the page accounts for the pair it could not measure',
      OP.failed.length === 0
      || (txt.includes('The missing pair is')
          && /not a GeoTIFF/i.test(txt)),
      JSON.stringify(OP.failed.map((f) => f.optical_date)));

    // Per VARIANT, for the reason recorded against P22 and P26: a selector
    // spanning both variants goes on finding three inks in the one a control
    // did not touch.
    const oinks = await pg.$$eval('svg[aria-labelledby^="tod-"]', (ns) =>
      ns.map((n) => ({ v: n.getAttribute('class'),
        inks: [...new Set([...n.querySelectorAll('path[stroke]')]
          .map((q) => q.getAttribute('stroke')))] })));
    check('P37 each variant of the distribution chart draws three inks',
      oinks.length === 2 && oinks.every((x) => x.inks.length === 3),
      JSON.stringify(oinks));

    // The ceiling is a rung of a stated ladder. A reader who cannot see that
    // has no way to judge how much the answer depends on it, and this section
    // moves by a factor of two across the ladder.
    check('P38 the page says the ceiling is a stated rung and not a fitted '
      + 'value',
      /middle rung of a stated ladder and fitted to nothing/i.test(txt), '');

    // ---- why the corroboration fades ------------------------------------
    const MX = D.mixing;
    if (MX && MX.cohorts) {
      const th0 = MX.thirds[0], th2 = MX.thirds[MX.thirds.length - 1];
      const dec = MX.decomposition.B;
      const cs = MX.cohorts.summary, by = MX.cohorts.by_late_month;
      const w = cs.water_interior, dry = cs.dry;
      const l89 = MX.strata.landsat_8_9;
      const pc = (v, dp) => `${v.toFixed(dp)}%`.replace('.0%', '%');
      const mwant = [
        pc(th0.B_interior_frac, 1), pc(th2.B_interior_frac, 1),
        pc(th0.B_share_interior, 1), pc(th2.B_share_interior, 1),
        pc(dec.share_of_fall_surviving_fixed_composition_pct, 1),
        pc(dec.share_of_fall_from_composition_pct, 1),
        pc(l89.B_share_interior_early, 1), pc(l89.B_share_interior_late, 1),
        `${by.after_december.n_rising} of ${by.after_december.n}`,
        `${w.n_rising} of ${w.n} seasons`,
        pc(th0.D_share_all, 1), pc(th0.D_share_interior, 1),
      ];
      const mmiss = mwant.filter((x) => !txt.includes(x));
      check('P39 the fading section states the measured figures',
        mmiss.length === 0, JSON.stringify(mmiss));

      // The same shape as P27 and P34, for the third time and for the same
      // reason: the cohort test could have come out either way, and what the
      // page may never do is state the way it did not go. The two branches
      // are mutually exclusive by construction.
      const opposite = (w.median_dnir > 0) !== (dry.median_dnir > 0);
      const saysOpp = /The two move in opposite directions\./.test(txt);
      const saysSame = /The two move the same way/.test(txt);
      check('P40 the page states the direction the cohort test went',
        opposite ? (saysOpp && !saysSame) : (saysSame && !saysOpp),
        `water ${w.median_dnir}, dry ${dry.median_dnir}; `
        + `saysOpposite=${saysOpp} saysSame=${saysSame}`);

      // The section's headline is a NEGATIVE result about the explanation the
      // record itself nominated. If the page stopped saying mixing is not the
      // answer, it would read as a confirmation of it.
      check('P41 the page says mixing is measured and is not the answer',
        /And it is not the answer\./.test(txt)
        && /of the fall survives/.test(txt), '');

      // The revision to the section above it. This is the uncomfortable half
      // of tonight's finding and the one a later edit would be most tempted
      // to drop, so it is asserted by name.
      check('P42 the page says this revises the pooled figure above it',
        /revises the figure above/i.test(txt)
        && /more water-like than the pooled figure says/i.test(txt), '');

      // Three limits, each one a sentence that bounds a claim rather than
      // decorating it.
      //
      // "no field data was consulted" appears THREE times on this page -- the
      // polarization section and the optical section each say it of their own
      // finding -- so asserting that phrase alone was a check guaranteed by
      // two other sections. Its control deleted this paragraph's copy and was
      // NOTICED BY NOTHING, because a plain String.replace changes the first
      // match and the regex went on finding the third. The literal here is
      // the clause only this paragraph has.
      check('P43 the page bounds what depth means and what is untested',
        /Depth is depth within the/i.test(txt)
        && /no field data was consulted\s*,\s*here or anywhere else in this chapter/i
            .test(txt)
        && (/none of them was tested/i.test(txt)
            || /The section below tests all three/i.test(txt)), '');

      // Per VARIANT, for the reason recorded against P22, P26 and P37.
      const cinks = await pg.$$eval('svg[aria-labelledby^="tco-"]', (ns) =>
        ns.map((n) => ({ v: n.getAttribute('class'),
          inks: [...new Set([...n.querySelectorAll('line[stroke]')]
            .map((q) => q.getAttribute('stroke'))
            .filter((q) => q !== '#ddd8cc'))] })));
      check('P44 each variant of the cohort chart draws two series inks',
        cinks.length === 2 && cinks.every((x) => x.inks.length === 2),
        JSON.stringify(cinks));

      // The figure must carry one line per season per series, or the reader
      // is looking at a summary dressed as a record. 9 seasons x 2 series,
      // plus the two heavy medians, in each variant.
      // VISIBLE lines, not elements. A line present in the DOM at zero opacity
      // is not drawn, and a count of elements would pass a figure that had
      // been reduced to its two medians -- a summary dressed as a record. The
      // control for exactly that is in getControls() and is caught here only
      // because the opacity is read.
      const clines = await pg.$$eval('svg[aria-labelledby^="tco-"]', (ns) =>
        ns.map((n) => [...n.querySelectorAll('line[stroke]')]
          .filter((q) => q.getAttribute('stroke') !== '#ddd8cc'
                      && !q.getAttribute('stroke-dasharray')
                         ?.startsWith('2 2')
                      && Number(getComputedStyle(q).strokeOpacity) > 0.01)
          .length));
      check('P45 the cohort chart draws every season, not just the medians',
        clines.length === 2
        && clines.every((n) => n >= MX.cohorts.n_seasons + 1),
        JSON.stringify(clines) + ` for ${MX.cohorts.n_seasons} seasons`);
    }

    // ---- what KIND of brightening -------------------------------------
    const TB = D.turbidity;
    if (TB) {
      const V = TB.verdict;

      // The section's two verdicts are ELIMINATIONS, and each is written as
      // two mutually exclusive sentences with exactly one on the page. The
      // check asserts the page states whichever way the data went -- the
      // 18 December lesson, which cost a red build on correct code when a
      // check was written to the answer its author expected instead.
      const growthOut = /vegetation vector is [\d.]+× steeper/i.test(txt);
      const growthIn = /two slopes are not distinguishable/i.test(txt);
      check('P46 the page states the growth verdict the data gave',
        (growthOut || growthIn) && !(growthOut && growthIn)
        && growthOut === V.growth_eliminated,
        `page says eliminated=${growthOut}, data says ${V.growth_eliminated}`);

      const shallowOut = /exactly the reverse/i.test(txt);
      const shallowIn = /the order shallowing predicts/i.test(txt);
      check('P47 the page states the shallowing verdict the data gave',
        (shallowOut || shallowIn) && !(shallowOut && shallowIn)
        && shallowOut === V.shallowing_eliminated,
        `page says eliminated=${shallowOut}, data says ${V.shallowing_eliminated}`);

      // The two slopes are the whole argument, so both must be printed, and
      // printed as the data holds them. Literals built from the record rather
      // than typed, after the U+2009/U+00A0 lesson.
      check('P48 the page prints both slopes and their multiple',
        txt.includes(V.to_veg_d_nir_over_d_red.toFixed(2))
        && txt.includes(V.d_nir_over_d_red.toFixed(2))
        && txt.includes(String(V.growth_vector_multiple)),
        `${V.to_veg_d_nir_over_d_red} ${V.d_nir_over_d_red} `
        + `${V.growth_vector_multiple}`);

      // The retracted discriminator. This page says in its own voice that the
      // obvious test is wrong and why; if that paragraph went, a reader would
      // be left thinking the sign of red carried the finding.
      check('P49 the page says the sign of red separates nothing, and why',
        /sign of red separates nothing here/i.test(txt)
        && /water is darker in red than a leaf is/i.test(txt), '');

      // The NDVI trap: the page must give the LEVEL, not only the change,
      // because the change alone reads as greening.
      //
      // Written first as "the level is printed", and the control that rewords
      // the level's MEANING -- water's sign becomes vegetation's range, with
      // the number untouched -- was NOTICED BY NOTHING. Printing a number is
      // not stating what it means. The page carries two mutually exclusive
      // clauses and exactly one must be present, agreeing with the data: the
      // P46/P47 shape, which this check should have had from the start.
      const waterSign = /water’s own sign/.test(txt);
      const vegSign = /vegetation’s own sign/.test(txt);
      check('P50 the page reads the NDVI level and says which sign it carries',
        /NDVI rise is a consequence, not a leaf/i.test(txt)
        && txt.includes(sgn(TB.cohort.late_ndvi, 3))
        && (waterSign || vegSign) && !(waterSign && vegSign)
        && waterSign === V.late_ndvi_still_negative,
        `water=${waterSign} veg=${vegSign} data=${V.late_ndvi_still_negative}`);

      // The size of the claim. "Sediment" is the survivor of two
      // eliminations and the page has to say so in the same breath.
      check('P51 the page bounds the sediment claim and names its limits',
        /survivor of two eliminations, not a measurement of sediment/i.test(txt)
        && /mixture is still available/i.test(txt)
        && /third description and not a third instrument/i.test(txt), '');

      // The vegetated reference duplicating the dry control is a measurement
      // about this floodplain and is disclosed rather than quietly dropped.
      check('P52 the page discloses that its vegetation reference duplicates '
            + 'the dry control',
        /vegetation reference and the dry control turned out\s+to be the same population/i
          .test(txt.replace(/\s+/g, ' '))
        || /same population/i.test(txt), '');

      // Per VARIANT, for the reason recorded against P22, P26, P37 and P44.
      //
      // Written first as a COUNT with a floor of three, and the control that
      // recolours the vegetation ray was NOTICED BY NOTHING: this figure
      // draws its two zero rules as <line> elements in the axis colour, so
      // after losing a ray ink the variant still offered three. A count whose
      // floor can be met by furniture is not a check on the series. The three
      // ray inks are named instead, and each must be present in each variant.
      const RAYS = ['#143c40', '#b94650', '#8e8b81'];
      const sinks = await pg.$$eval('svg[aria-labelledby^="tsp-"]', (ns) =>
        ns.map((n) => ({ v: n.getAttribute('class'),
          inks: [...new Set([...n.querySelectorAll('line[stroke]')]
            .map((q) => q.getAttribute('stroke'))
            .filter((q) => q !== '#ddd8cc'))] })));
      check('P53 each variant of the spectral chart draws its three ray inks',
        sinks.length === 2
        && sinks.every((x) => RAYS.every((r) => x.inks.includes(r))),
        JSON.stringify(sinks) + ` need ${JSON.stringify(RAYS)}`);

      // VISIBLE points, not elements -- P45's lesson. The figure's claim is
      // that nine seasons agree about a slope, and a figure reduced to its
      // rays would be a summary dressed as a record.
      const spts = await pg.$$eval('svg[aria-labelledby^="tsp-"]', (ns) =>
        ns.map((n) => [...n.querySelectorAll('circle')]
          .filter((q) => Number(getComputedStyle(q).fillOpacity) > 0.01
                      || (q.getAttribute('fill') === 'none'
                          && Number(getComputedStyle(q).strokeOpacity) > 0.01))
          .length));
      check('P54 the spectral chart draws every season, not just the rays',
        spts.length === 2 && spts.every((n) => n >= TB.seasons * 2),
        JSON.stringify(spts) + ` for ${TB.seasons} seasons x 2 populations`);
    }

    // ---- where the optical record stops --------------------------------
    const DP = D.depth;
    if (DP) {
      const names = DP.strata.map((x) => x.name);
      const coh = DP.cohort, dry = DP.dry;
      const allUp = names.every((n) => coh[n].median_d_nir > 0);
      const orderFails = names.every((n) => coh[n].shallowing_order === false);
      const flat = Math.abs(DP.nir_rank_rho) < 0.3;

      // Three verdicts, each written into the generator as TWO mutually
      // exclusive sentences with exactly one permitted on the page, and each
      // asserted against the way the data actually went. A check written to
      // the answer its author expects fails against correct code; a check
      // that only asserts a number is PRINTED is satisfied by rewording what
      // the number means. Both lessons are already paid for on this page.
      const upYes = /The water brightens at every distance\./i.test(txt);
      const upNo = /The brightening is not present at every distance\./i
        .test(txt);
      check('P55 the page states the every-distance verdict the data gave',
        (upYes || upNo) && !(upYes && upNo) && upYes === allUp,
        `page says allUp=${upYes}, data says ${allUp}`);

      const ordYes = /shallowing.s ordering fails in every one of them/i
        .test(txt);
      const ordNo = /Shallowing.s ordering holds in at least one of them/i
        .test(txt);
      check('P56 the page states the per-stratum ordering verdict',
        (ordYes || ordNo) && !(ordYes && ordNo) && ordYes === orderFails,
        `page says fails=${ordYes}, data says ${orderFails}`);

      const flatYes = /Nor is there a gradient to read\./i.test(txt);
      const flatNo = /There is a gradient with distance\./i.test(txt);
      check('P57 the page states the gradient verdict the data gave',
        (flatYes || flatNo) && !(flatYes && flatNo) && flatYes === flat,
        `page says flat=${flatYes}, data says ${flat} (rho ${DP.nir_rank_rho})`);

      // The three numbers the section's argument rests on, each built from the
      // committed record rather than typed -- the U+2212 and U+00A0 lesson.
      const sg = (v, dp) => sgn(v, dp === undefined ? 4 : dp);
      const want55 = [sg(coh.deep.median_d_nir), sg(coh.near.median_d_nir),
                      sg(DP.nir_rank_rho, 3), String(DP.nir_rank_n)];
      const miss55 = want55.filter((x) => !txt.includes(x));
      check('P58 the page prints the deep band, the shallow band and the rho',
        miss55.length === 0, JSON.stringify(miss55));

      // The control's whole job is to be LARGER than the thing it bounds, and
      // the page has to print both sides of that comparison or the reader
      // cannot check it.
      const want56 = [sg(DP.gradient.cohort.nir), sg(DP.gradient.dry.nir)];
      const miss56 = want56.filter((x) => !txt.includes(x));
      check('P59 the page prints both sides of the boundary comparison',
        miss56.length === 0 && DP.gradient.dry.nir > DP.gradient.cohort.nir,
        JSON.stringify(miss56));

      // The two limits that stop this section over-claiming: distance is not
      // depth, and this does not separate the surviving mechanisms. Each
      // literal is a clause only this paragraph has -- a phrase shared across
      // a long page is a check on the page's vocabulary, not on the paragraph.
      const want57 = ['Distance to the edge is not a depth',
                      'does <strong>not</strong> do is divide suspended',
                      'a bound is not a separation',
                      'the dry control bounds the boundary, not everything'];
      const html = await pg.content();
      const miss57 = want57.filter((x) => !html.includes(x));
      check('P60 the section states its limits and what it cannot separate',
        miss57.length === 0, JSON.stringify(miss57));

      // Both inks, named rather than counted: this figure also draws a zero
      // rule and six gridlines, so a floor of "two or more distinct strokes"
      // would be met by furniture -- which is exactly how P53 came to be a
      // check that could not fail.
      const pinks = await pg.$$eval('svg[aria-labelledby^="tdp-"]', (ns) =>
        ns.map((n) => ({ v: n.getAttribute('class'),
          inks: [...new Set([...n.querySelectorAll('path[stroke]')]
            .map((q) => q.getAttribute('stroke')))] })));
      const need = ['#143c40', '#8e8b81'];
      check('P61 each variant of the profile chart draws both series inks',
        pinks.length === 2
        && pinks.every((x) => need.every((k) => x.inks.includes(k))),
        JSON.stringify(pinks) + ' need ' + JSON.stringify(need));

      // VISIBLE paths, not elements: a figure reduced to its two medians is a
      // summary dressed as a record, and a count of elements passes it. One
      // path per season per population, plus the two medians.
      const ppaths = await pg.$$eval('svg[aria-labelledby^="tdp-"]', (ns) =>
        ns.map((n) => [...n.querySelectorAll('path[stroke]')]
          .filter((q) => Number(getComputedStyle(q).strokeOpacity) > 0.01)
          .length));
      check('P62 the profile chart draws every season, not just the medians',
        ppaths.length === 2
        && ppaths.every((n) => n >= DP.seasons * 2),
        JSON.stringify(ppaths) + ` for ${DP.seasons} seasons x 2 populations`);

      // The figure's x labels must be DERIVED from the record, and must use
      // a range dash rather than a minus sign. The first version ran the
      // record's "90-120 m" through the chapter's MINUS constant, so the
      // figure said 90 U+2212 120 m while the prose beside it said
      // 90 U+2013 120 m. Caught by reading the rendered figure and by nothing
      // else, which is why it is a check now.
      const plabs = await pg.$$eval('svg[aria-labelledby^="tdp-"] text',
        (ns) => ns.map((n) => n.textContent));
      const wantLabs = DP.strata.map(
        (x) => x.metres.replace(' and more', '+').replace('-', '\u2013'));
      const missLabs = wantLabs.filter((x) => !plabs.includes(x));
      const strayMinus = plabs.filter(
        (t) => /\d\u2212\d/.test(t));
      check('P64 the profile chart labels its strata as the record holds them',
        missLabs.length === 0 && strayMinus.length === 0,
        JSON.stringify({ missing: missLabs, minusAsRange: strayMinus }));

      // The dry control must be on the page as a control, moving the other
      // way: 21 December's opposite-signs finding, at every distance.
      check('P63 the data behind the figure has the control moving the other way',
        names.every((n) => dry[n].median_d_nir < 0 && coh[n].median_d_nir > 0),
        JSON.stringify(names.map((n) => [coh[n].median_d_nir,
                                         dry[n].median_d_nir])));
    }

    // ---- the national water-quality record, and the prose about it --------
    // A paragraph of pure prose: no figure, no chart, nothing any clipping or
    // ink check can see. 23 December's lesson was that the page suite reads a
    // sentence only where a check names the clause it wants, and this is a
    // paragraph whose whole value is in the precision of its wording, so every
    // figure in it is asserted against the record it was computed from.
    {
      const MON = JSON.parse(fs.readFileSync(
        path.join(__dirname, 'data', 'monitoring.json'), 'utf8'));
      const body = await pg.$eval('body', (n) => n.innerText);
      const words = ['zero', 'one', 'two', 'three', 'four', 'five', 'six'];

      // The three reasons, each named by the clause only this paragraph has.
      // Not a shared phrase: P43 was once satisfied by a sentence two other
      // sections of this page also carry.
      const clauses = {
        place: 'suspended solids is not among them',
        season: 'holds no early look to pair with',
        subject: 'record of flowing rivers',
      };
      const missing = Object.entries(clauses)
        .filter(([, t]) => !body.includes(t)).map(([k]) => k);
      check('P65 the record paragraph states all three reasons it cannot reach',
        missing.length === 0 && MON.reasons.length === 3,
        JSON.stringify({ missing, reasons: MON.reasons }));

      // The count is spelled from reasons.length, so a reason added without a
      // clause, or a clause added without the count, is a red build. The first
      // draft said "three reasons" over a list of four.
      check('P66 and the count it prints matches the number of reasons',
        body.includes(`for ${words[MON.reasons.length]} reasons each sufficient`),
        `expected the word ${words[MON.reasons.length]}`);

      // Every figure in the paragraph, against the record it came from.
      const figs = [
        `${MON.surma_ss_lo}\u2013${MON.surma_ss_hi}\u00a0mg/L`,
        `${MON.nearest_ss_km_outside}\u00a0km outside the window`,
        `its ${MON.inside_window} stations inside this window`,
        `publish ${MON.inside_window_params.length} parameters`,
        `late look in ${MON.late_march_seasons} of ${MON.seasons} seasons`,
        `on the ${MON.nearest_ss_river} in ${MON.years_read.slice(-1)[0]}`,
      ];
      const badFigs = figs.filter((t) => !body.includes(t));
      check('P67 every figure in it agrees with the committed record',
        badFigs.length === 0, JSON.stringify(badFigs));

      // The record samples no October, which is the whole of the season leg.
      // If that ever changes the prose must change with it.
      check('P68 the page says never October, and the record agrees',
        body.includes('never October') && MON.has_october === false
        && MON.ss_inside_window === 0,
        JSON.stringify({ hasOct: MON.has_october,
                         ssInside: MON.ss_inside_window }));

      // A tripwire on the claim this paragraph replaced. The page used to say
      // no such record was known to exist; one does, and a future edit must
      // not quietly restore the weaker sentence.
      check('P69 the superseded "none is known to exist" claim is gone',
        !body.includes('none is known to exist'), '');

      // And the citation, which is what makes the figures checkable by a
      // reader rather than only by this suite.
      check('P70 the footer cites the report the figures come from',
        body.includes('Surface and Ground Water Quality Report 2023'), '');
    }

    await pg.close();
  }

  // ---- alive on arrival -------------------------------------------------
  // Added 29 December with the fix it tests. This page shipped frozen: it
  // drew one frame and waited for a click, and every check in this file
  // passed, because they all set the state themselves. The instrument reads
  // the scrubber rather than the canvas, because the idle camera sway makes
  // the PICTURE change on a frozen page too.
  await alive.emitChecks(br, 'file://' + PAGE, check, {
    ready: () => window.__radarReady && window.__radarReady.frames > 3,
  });

  await br.close();

  console.log(`\n${PASSES.length} passed, ${FAILS.length} failed`);
  process.exit(FAILS.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

// ------------------------------------------------------------- the controls

function getControls() { return [
  // A chart box shrunk under its own labels. This page's charts clip -- that
  // is how the narrow cycle chart's "-18 dB" legend entry came to be cut in
  // half for two days -- so this is caught by P30 and P31 both.
  { name: 'a chart box shrunk under its own labels',
    file: PAGE, find: 'viewBox="0 0 820 340"', repl: 'viewBox="0 0 700 340"' },
  // ---- the second polarization ----
  { name: 'the polarization cycle chart loses a colour in ONE variant',
    // Anchored on the wide variant's aria id so the narrow one is untouched --
    // the exact shape of mistake that made an earlier version of P22 report
    // NOTICED BY NOTHING.
    file: PAGE,
    find: /(aria-labelledby="tpc-w[\s\S]*?)stroke="#143c40"/,
    repl: '$1stroke="#40708e"' },
  { name: 'the prose inverts which way a double bounce moves the ratio',
    // The section's whole physical argument, stated in the reader's words. If
    // the classifier's sign convention were ever inverted the prose would have
    // to invert with it, and nothing numerical on the page would notice.
    file: PAGE, find: 'ratio VV/VH <strong>rises</strong>',
    repl: 'ratio VV/VH <strong>falls</strong>' },
  { name: 'the limitation paragraph loses the sentence that carries it',
    file: PAGE, find: 'inference from what it does in',
    repl: 'measurement of what it does in' },

  // ---- the optical-side section ----
  { name: 'the distribution chart loses a colour in ONE variant',
    // Anchored on the wide variant's aria id, so the narrow one is untouched.
    // The first stroke inside this SVG is a gridline, not a series, so the
    // pattern names the series ink explicitly.
    file: PAGE,
    find: /(aria-labelledby="tod-w[\s\S]*?)stroke="#143c40"/,
    repl: '$1stroke="#40708e"' },
  { name: 'the prose inverts the direction of the optical finding',
    // The sentence that carries the whole section. The data could have come
    // out either way; what may never happen is the page stating the way it
    // did not go.
    file: PAGE,
    find: "The disagreement's share is <strong>lower</strong>",
    repl: "The disagreement's share is <strong>no lower</strong>" },
  { name: 'the band-not-instrument caveat is deleted',
    // Without it the section claims an independent INSTRUMENT, which it does
    // not have: near-infrared comes off the same platform as the index it is
    // testing.
    file: PAGE, find: 'independence claimed here is of a <strong>band, not an',
    repl: 'independence claimed here is of a <strong>second, not an' },
  { name: 'the pair that failed to read is dropped silently',
    file: PAGE, find: 'The missing pair is', repl: 'A pair not shown is' },
  { name: 'the ceiling stops being presented as a rung of a ladder',
    file: PAGE, find: 'middle rung of a stated ladder and fitted to nothing',
    repl: 'the value this section uses' },

  { name: 'payload truncated (the figure must say so, not draw a lie)',
    // The key is written by json.dumps, which separates with ": " -- the
    // first version of this control searched for '"payload":"' with no space,
    // matched nothing, and was reported as a DEAD CONTROL by the harness. A
    // control that fires into empty space says as little as a check that
    // cannot fail.
    file: PAGE, find: '"payload": "', repl: '"payload": "eJzT0' },
  { name: 'the month uniform pinned (the scrubber stops changing the picture)',
    file: PAGE, find: 'gl.uniform1f(U.uMonth, Math.max(0, Math.min(NS - 1, monthF)));',
    repl: 'gl.uniform1f(U.uMonth, 3.0);' },
  { name: 'the onset threshold driven to zero (every cell dark from April)',
    file: PAGE, find: 'gl.uniform1f(U.uOnset, DATA.onset);',
    repl: 'gl.uniform1f(U.uOnset, 0.0);' },
  { name: 'height stops tracking the water (the basin stops draining)',
    file: PAGE, find: 'float wet = clamp(occ, 0.0, 1.0);',
    repl: 'float wet = 0.6;' },
  { name: 'cut-off uniform pinned (the decibel knob stops changing the picture)',
    file: PAGE, find: 'gl.uniform1f(U.uLayer, layer);',
    repl: 'gl.uniform1f(U.uLayer, 1);' },
  { name: 'readout reads the wrong month (numbers stop matching the table)',
    file: PAGE, find: "ledger.textContent = km2(s.dark_km2[i])",
    repl: "ledger.textContent = km2(s.dark_km2[Math.max(0, i - 1)])" },
  { name: 'half the cells left undrawn (the outside count notices)',
    file: PAGE, find: 'gl.UNSIGNED_SHORT, 0, N);',
    repl: 'gl.UNSIGNED_SHORT, 0, (N >> 1));' },
  // Chapter nine's live defect, applied here on purpose: without the media
  // query both chart variants render stacked at every width.
  { name: 'the chart media query removed (both variants stack, as in chapter nine)',
    file: PAGE, find: '.chart.narrow{display:none}',
    repl: '.chart.narrow{display:block}' },
  { name: 'the second geometry drawn in one ink (two series, one colour)',
    file: PAGE, find: 'stroke="#143c40" stroke-width="2.1"',
    repl: 'stroke="#40708e" stroke-width="2.1"' },
  // ---- why the corroboration fades ----
  { name: 'the fading section inverts the cohort result',
    // The section's whole finding is a SIGN. The data could have come out
    // either way; what may never be on the page is the way it did not go.
    file: PAGE, find: 'The two move in opposite directions.</strong> Nothing',
    repl: 'The two move the same way</strong>, which Nothing' },
  { name: 'the fading section drops the sentence saying mixing is not the answer',
    file: PAGE, find: 'And it is not the answer.</strong>',
    repl: 'And that is the answer.</strong>' },
  { name: 'the revision of the pooled figure is removed',
    file: PAGE, find: 'more water-like than the pooled figure says',
    repl: 'broadly in line with the pooled figure' },
  { name: 'the limits paragraph loses the no-field-data sentence',
    // The phrase appears three times on this page and a plain String.replace
    // changes only the first, which is in the polarization section. The
    // literal is this paragraph's own.
    file: PAGE,
    find: 'no field data was consulted</strong>, here or anywhere else in this chapter',
    repl: 'the ground was visited in person</strong>, as it was everywhere else' },
  { name: 'the cohort chart loses a colour in ONE variant',
    // Anchored on the wide variant so the narrow one is untouched, for the
    // reason recorded against P22, P26 and P37.
    //
    // ``repl`` is a FUNCTION, which String.replace takes and this harness
    // passes straight through. The first version was the usual
    // capture-and-prefix regex, which recolours the FIRST grey line inside the
    // variant and leaves the other nine -- so the variant still drew two inks
    // and the control was NOTICED BY NOTHING. A per-variant control has to
    // match the whole variant and transform it.
    file: PAGE,
    find: /<svg [^>]*aria-labelledby="tco-w[^>]*>[\s\S]*?<\/svg>/,
    repl: (m) => m.split('#8e8b81').join('#143c40') },
  { name: 'the cohort chart draws only its two medians',
    // A summary dressed as a record. Every thin season line goes; the two
    // heavy medians stay, so the figure still looks like a slope chart.
    file: PAGE, find: / stroke-opacity="0\.55"/g, repl: ' stroke-opacity="0"' },
  { name: 'the deep-interior share is replaced by the pooled one on the page',
    file: PAGE, find: '98.7% to 90.8%', repl: '97.5% to 86.2%' },
  // ---- what kind of brightening it is ----
  { name: 'the growth verdict is stated the way the data did NOT go',
    // Both sentences are written into the generator and exactly one may be on
    // the page. This puts the other one there, without removing the first --
    // the shape P46 is built to catch, because a page asserting both has
    // stated nothing.
    file: PAGE, find: /vegetation vector is [\d.]+× steeper/,
    repl: 'two slopes are not distinguishable' },
  { name: 'the shallowing verdict is stated the way the data did NOT go',
    file: PAGE, find: 'exactly the reverse',
    repl: 'the order shallowing predicts' },
  { name: 'the retracted discriminator is quietly dropped',
    // Without this paragraph a reader is left believing the sign of red
    // carried the finding -- which is what the first version of this module
    // believed, and it was wrong.
    file: PAGE, find: 'sign of red separates nothing here',
    repl: 'sign of red is what settles it' },
  { name: 'the NDVI level is replaced by its change',
    // The change alone reads as greening. The level is what says the water is
    // still water.
    // The literal is copied from the built page, not typed: the generator
    // writes the apostrophe as `&#8217;`, and a typed `’` matches nothing.
    file: PAGE, find: 'still negative — water&#8217;s own sign',
    repl: 'now firmly in vegetation&#8217;s range' },
  { name: 'the sediment claim is upgraded from survivor to measurement',
    file: PAGE,
    find: 'survivor of two eliminations, not a measurement of sediment',
    repl: 'direct measurement of suspended sediment' },
  { name: 'the section drops the sentence bounding it to one instrument',
    file: PAGE, find: 'third description and not a third instrument',
    repl: 'fully independent third instrument' },
  { name: 'the spectral chart loses a ray ink in ONE variant',
    // Per variant, and ``repl`` is a function so the mutation is as wide as
    // the thing it claims to break -- the 21 December lesson.
    file: PAGE,
    find: /<svg [^>]*aria-labelledby="tsp-w[^>]*>[\s\S]*?<\/svg>/,
    repl: (m) => m.split('#b94650').join('#143c40') },
  // ---- where the optical record stops ----
  // Three verdicts, each written into the generator as two mutually exclusive
  // sentences. Each control puts the sentence the data did NOT support on the
  // page and leaves every number beside it correct, which is the shape P46/P47
  // were built for and the shape P50 failed to have.
  { name: 'the every-distance verdict stated the way the data did NOT go',
    file: PAGE, find: 'The water brightens at every distance.',
    repl: 'The brightening is not present at every distance.' },
  { name: 'the per-stratum ordering verdict inverted',
    file: PAGE, find: 'ordering fails in every one of them',
    repl: 'ordering holds in at least one of them' },
  { name: 'the gradient verdict stated the way the data did NOT go',
    file: PAGE, find: 'Nor is there a gradient to read.',
    repl: 'There is a gradient with distance.' },
  { name: 'the distance-is-not-a-depth limit removed',
    // Without it the section reads as a bathymetric measurement, which is the
    // one thing this instrument cannot be.
    file: PAGE, find: 'Distance to the edge is not a depth',
    repl: 'Distance to the edge is a depth' },
  { name: 'the bound is upgraded to a separation',
    file: PAGE, find: 'a bound is not a separation',
    repl: 'a bound is a separation' },
  { name: 'the section claims it separates the surviving mechanisms',
    file: PAGE, find: 'does <strong>not</strong> do is divide suspended',
    repl: 'does do is divide suspended' },
  { name: 'the boundary control number dropped from the prose',
    // The control's size is half of the comparison the reader is asked to
    // make; printing only the water side states nothing.
    file: PAGE, find: 'near-edge anomaly of +0.0140',
    repl: 'near-edge anomaly of its own' },
  { name: 'the deepest band figure dropped from the prose',
    file: PAGE, find: '+0.0266 at 450', repl: 'a rise at 450' },
  { name: 'the profile chart loses a colour in ONE variant',
    // Per variant and a FUNCTION replacer, so the mutation is as wide as the
    // thing it claims to break: the wide variant holds 49 occurrences of the
    // control's ink and a capture-and-prefix regex would recolour one of them.
    file: PAGE,
    find: /<svg [^>]*aria-labelledby="tdp-w[\s\S]*?<\/svg>/,
    repl: (m) => m.split('#8e8b81').join('#143c40') },
  { name: 'the range dash in the profile chart becomes a minus sign',
    // The defect as it actually shipped, before being caught by reading the
    // figure. Global, because the label appears in both chart variants and in
    // the prose, and a mutation must be as wide as the thing it breaks.
    file: PAGE, find: /\u2013/g, repl: '\u2212' },
  { name: 'the profile chart draws only its two medians',
    // A summary dressed as a record. The season paths go to zero opacity --
    // present in the DOM, drawn nowhere -- so a count of elements passes it
    // and only a check that reads the computed opacity does not.
    file: PAGE,
    find: /<svg [^>]*aria-labelledby="tdp-[\s\S]*?<\/svg>/g,
    repl: (m) => m.split('stroke-opacity="0.55"')
                  .join('stroke-opacity="0"') },

  // ---- the national water-quality record ----
  // Eight controls on a paragraph with no figure in it. Nothing here can be
  // caught by a clipping, fit or ink check: the 23 December lesson was that a
  // glyph swap inside a label was invisible to ninety-five checks and visible
  // to the one written for it, and a paragraph of prose is that case entire.
  { name: 'the place reason loses its clause',
    file: PAGE, find: 'suspended solids is not among them',
    repl: 'the parameter set is what it is' },
  { name: 'the season reason loses its clause',
    file: PAGE, find: 'holds no early look to pair with',
    repl: 'holds a look to pair with' },
  { name: 'the subject reason loses its clause',
    file: PAGE, find: 'record of flowing rivers',
    repl: 'record of this basin' },
  { name: 'the reason count disagrees with the reasons listed',
    // The defect the first draft of this paragraph actually had: it said
    // three and listed four. The count is spelled from reasons.length now.
    file: PAGE, find: 'for three reasons each sufficient',
    repl: 'for four reasons each sufficient' },
  { name: 'the distance to the nearest station is overstated',
    file: PAGE, find: '4.2\u00a0km outside the window',
    repl: '9.9\u00a0km outside the window' },
  { name: 'the record is said to sample October after all',
    file: PAGE, find: 'never October', repl: 'including October' },
  { name: 'the superseded none-is-known claim is restored',
    // The sentence this paragraph was written to replace. A future edit must
    // not quietly put it back, which is what P69 is a tripwire for.
    file: PAGE, find: 'nothing here counts a particle.',
    repl: 'nothing here counts a particle, and none is known to exist.' },
  { name: 'the citation is dropped from the footer',
    file: PAGE, find: 'Surface and Ground Water Quality Report 2023',
    repl: 'a government monitoring report' },

  { name: 'the spectral chart draws only its rays',
    // A summary dressed as a record, exactly as for the cohort chart. The
    // season points go; the three rays stay, so it still looks like a figure.
    file: PAGE,
    find: /<svg [^>]*aria-labelledby="tsp-[\s\S]*?<\/svg>/g,
    repl: (m) => m.split('fill-opacity="0.85"').join('fill-opacity="0"')
                  .split('stroke-width="1.4"').join('stroke-width="1.4" stroke-opacity="0"') },
]; }

function controls() {
  const { execFileSync } = require('child_process');
  const run = () => {
    try { return { code: 0, out: execFileSync(process.execPath, [__filename],
      { cwd: ROOT, encoding: 'utf8', timeout: 900000 }) }; }
    catch (e) { return { code: e.status ?? 1, out: (e.stdout || '') + (e.stderr || '') }; }
  };
  const sha = (f) => crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');
  const base = run();
  const basePass = [...base.out.matchAll(/^  PASS  (\S+)/gm)].map((m) => m[1]);
  console.log(`baseline: exit ${base.code}, ${basePass.length} checks passed`);
  if (base.code !== 0) { console.log(base.out); process.exit(2); }
  let missed = 0;
  // An optional name filter, so a control can be re-checked without paying
  // for all of them: `node verify_page.cjs --control one ink`. COMMA-separated
  // substrings select several off ONE baseline, which is what a new section's
  // own controls need -- they rarely share a word, and re-running the whole
  // list costs about ten minutes a control on this page.
  const only = process.argv.slice(process.argv.indexOf('--control') + 1)
    .filter((a) => !a.startsWith('--')).join(' ').trim();
  const terms = only ? only.split(',').map((t) => t.trim()).filter(Boolean) : [];
  const chosen = getControls().filter(
    (c) => !terms.length || terms.some((t) => c.name.includes(t)));
  if (only) {
    console.log(`filter ${JSON.stringify(terms)}: ${chosen.length} control(s)`);
    // A filter that selects nothing is a run that proves nothing while
    // exiting 0, so it is an error rather than an empty report.
    if (!chosen.length) { console.log('filter selected NO control'); process.exit(2); }
  }
  for (const c of chosen) {
    const before = sha(c.file), orig = fs.readFileSync(c.file, 'utf8');
    // ``find`` may be a RegExp. Every page on this project draws each chart
    // twice and swaps by media query, so a control that must land on ONE
    // variant cannot be expressed as a short literal -- the two variants'
    // markup is identical apart from an aria id hundreds of characters
    // earlier. ``includes`` coerces a RegExp to its source string and would
    // report a live control as dead, so the presence test forks on the type.
    const present = (c.find instanceof RegExp)
      ? c.find.test(orig) : orig.includes(c.find);
    if (!present) {
      console.log(`${c.name}: MUTATION DID NOT APPLY -- dead control`); missed++; continue;
    }
    fs.writeFileSync(c.file, orig.replace(c.find, c.repl));
    const r = run();
    fs.writeFileSync(c.file, orig);
    if (sha(c.file) !== before) { console.log('RESTORE FAILED'); process.exit(2); }
    const failed = [...r.out.matchAll(/^  FAIL  (\S+)/gm)].map((m) => m[1]);
    if (r.code === 0) { console.log(`${c.name}: NOTICED BY NOTHING`); missed++; }
    else if (!failed.length) {
      // A non-zero exit with no FAIL line is a CRASH, not a catch, and until
      // 24 December this branch printed it as "caught by: NOTHING" -- the same
      // words a genuine blind spot gets. One control was reported that way and
      // cost an hour: a second WebGL suite had been left running alongside the
      // harness and killed the child, and a clean rerun showed the check
      // catching the break exactly. The harness cannot tell the two apart, so
      // it must not pretend to; a crash is counted as not-caught so that it
      // cannot pass quietly, and says what to do about it.
      console.log(`\n${c.name}`);
      console.log('  CRASHED: exited ' + r.code + ' with no FAIL line. This is '
        + 'NOT a catch and NOT a blind spot -- the child did not finish. '
        + 'Re-run this control alone, with nothing else using the GPU.');
      console.log(`  last output: ${r.out.trim().split('\n').slice(-3).join(' | ')}`);
      missed++;
    } else {
      console.log(`\n${c.name}`);
      console.log(`  caught by: ${failed.join(', ') || 'NOTHING'}`);
      console.log(`  blind to : ${basePass.filter((p) => !failed.includes(p)).join(', ')}`);
    }
  }
  console.log(missed ? `\n${missed} control(s) not caught` : '\nevery control caught');
  process.exit(missed ? 1 : 0);
}

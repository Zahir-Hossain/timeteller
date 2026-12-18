/**
 * Checks on the rendered haor chapter, with real data in it.
 *
 * Usage: node tools/haors/verify_page.cjs
 *        node tools/haors/verify_page.cjs --control
 *
 * The page cannot honestly measure itself, so the instance count comes from
 * `WebGL2RenderingContext.prototype.drawElementsInstanced`, wrapped from
 * outside before any page script runs, and the object's extent comes from a
 * screenshot of the canvas with the overlays hidden -- `readPixels` after the
 * frame has returned reports a full frame of nothing and measures as 100%
 * coverage on a page that is empty.
 *
 * `--control` breaks the page in five specific ways, in a child process each,
 * and reports which checks the break does NOT fail. The file is restored and
 * the restore is verified by SHA-256 before anything is reported.
 */
const { chromium } = require('playwright');
const { emitChecks } = require('../chartfit.cjs');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const ROOT = path.resolve(__dirname, '..', '..');
const PAGE = path.join(ROOT, 'chapters', 'haors', 'index.html');
const JSONF = path.join(__dirname, 'data', 'haors.json');
const SHADE_FLOOR = Number(process.env.SHADE_FLOOR || 120);
const SHOT_MS = 90000, WAIT_MS = Number(process.env.WAIT_TIMEOUT_MS || 120000);

const FAILS = [], PASSES = [];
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
      // The warm end of the swing ramp: these are the ghost-lake cells, the
      // only ones whose height is supposed to collapse across the season.
      if (r > g + 24 && g > b + 16 && r > 70) { na++; sya += y; }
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
             cyAmber: na ? sya / na / c.height : 0, nAmber: na,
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
      await page.waitForFunction(() => window.__haorsReady
        && window.__haorsReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
    } catch (e) { settled = false; }
    if (!check(`P1/${tag} the figure finished building (wait settled)`, settled)) {
      const msg = await page.evaluate(() => ({ shown: !document.getElementById('nogl').hidden,
        text: document.getElementById('nogl').textContent.slice(0, 140) }));
      console.log(`        nogl: ${JSON.stringify(msg)}`);
      await page.close(); continue;
    }
    const ready = await page.evaluate(() => window.__haorsReady);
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

    // Chart text fit, at all four cases including fonts-blocked, which is the
    // case the runner actually renders in and the one where fallback metrics
    // make text wider than it was designed to be.
    //
    // svgs: 2, and that 2 is itself founder item 1g -- this page renders BOTH
    // chart variants at every width because tools/haors/page/template.html
    // carries no media query to swap them. When 1g is answered and the fix
    // lands, this literal becomes 1 and P32 is what forces someone to notice.
    await emitChecks(page, tag, check, { svgs: 2, allowOutside: [] });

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
    check(`P8/${tag} the object fills the frame and is not clipped away`,
      fw > 0.65 && fh > 0.55 && !clipped,
      `${(100 * fw).toFixed(0)}% w, ${(100 * fh).toFixed(0)}% h`);
    await page.close();
  }
  check('P9 no console or page errors at any width', errs.length === 0, errs.join(' | '));

  // The readout must agree with the measured table, at several settings.
  const page = await br.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  await page.addInitScript(WRAP);
  await page.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
  await page.waitForFunction(() => window.__haorsReady
    && window.__haorsReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
  const mnds = D.settings.map((r) => r.mndwi);
  const stageNames = D.stages.map((s) => s.name);
  const nbsp = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  let agree = 0; const disagree = [];
  const probes = [[1, 0], [1, 5], [0, 3], [2, 1], [1, 2]];
  for (const [li, si] of probes) {
    await page.locator(`[data-layer="${li}"]`).click();
    await page.locator('#scrub').fill(String(si));
    await page.waitForTimeout(350);
    const txt = await page.locator('#ledger').innerText();
    const row = D.settings.find((r) => r.mndwi === mnds[li]);
    const wantTxt = `${nbsp(row.stage_areas[stageNames[si]].water_km2)} km² water`;
    if (txt === wantTxt) agree++; else disagree.push(`${txt} != ${wantTxt}`);
    const lab = await page.locator('#epoch').innerText();
    if (lab !== D.stages[si].label) disagree.push(`label ${lab} != ${D.stages[si].label}`);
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
  await page2.waitForFunction(() => window.__haorsReady
    && window.__haorsReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
  await page2.addStyleTag({ content: '.card,.legend,.readout{visibility:hidden!important}' });
  const shot = async (li, si, mo) => {
    await page2.locator(`[data-layer="${li}"]`).click();
    await page2.locator(`button[data-mode="${mo}"]`).click();
    await page2.locator('#scrub').fill(String(si));
    await page2.waitForTimeout(650);
    return await stats(page2);
  };
  const a1 = await shot(1, 0, 0), b1 = await shot(1, 5, 0);
  const c1 = await shot(0, 5, 0), d1 = await shot(0, 5, 1);
  const a2 = await shot(1, 0, 0);
  check('P11 moving the month changes the picture', a1.hash !== b1.hash,
    `${a1.hash} vs ${b1.hash}`);
  check('P12 moving the index cut-off changes the picture', b1.hash !== c1.hash,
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
  check('P15 the ghost-lake cells sit lower in March than in October',
    b1.cyAmber > a1.cyAmber + 0.02 && a1.nAmber > 1000 && b1.nAmber > 1000,
    `warm-ink centroid: October ${(100 * a1.cyAmber).toFixed(1)}% down the frame `
    + `(${a1.nAmber} px), March ${(100 * b1.cyAmber).toFixed(1)}% (${b1.nAmber} px)`);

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
      // Hue-only test. The swing ramp's warm end is red-dominant; the "how wet
      // now" ramp is blue-green and desaturated slate, so no amount of shading
      // it can produce a red-dominant pixel. That is what makes the second
      // check below a test of the encoding rather than of the brightness.
      let amber = 0, blue = 0;
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i], g = px[i + 1], b = px[i + 2];
        if (r > g + 24 && g > b + 16 && r > 70) amber++;
        if (b > r + 36 && b > g + 18 && b > 70) blue++;
      }
      return { amber, blue };
    }, png.toString('base64'));
  };
  const swing = await classPix(1, 0), wet = await classPix(1, 1);
  check('P16 the ghost lake is actually drawn in the swing colouring',
    swing.amber > 200, JSON.stringify(swing));
  check('P17 the swing ramp is absent from the "how wet now" colouring',
    wet.amber === 0, JSON.stringify(wet));
  await br.close();

  console.log(`\n${PASSES.length} passed, ${FAILS.length} failed`);
  process.exit(FAILS.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

// ------------------------------------------------------------- the controls

function getControls() { return [
  // The wide cycle chart's box is shrunk by 120 units with its contents left
  // where they are, so its right-hand text now falls outside. This page's
  // charts DO clip, so it is caught by P30 and P31 both -- at the widths that
  // render the wide variant. At 390 the narrow variant is shown and untouched,
  // which is the per-variant point P22 made on the radar page.
  { name: 'a chart box shrunk under its own labels',
    file: PAGE, find: 'viewBox="0 0 820 380"', repl: 'viewBox="0 0 700 380"' },
  { name: 'payload truncated (the figure must say so, not draw a lie)',
    file: PAGE, find: '"payload":"', repl: '"payload":"eJzT0' },
  { name: 'the month uniform pinned (the scrubber stops changing the picture)',
    file: PAGE, find: 'gl.uniform1f(U.uStage, Math.max(0, Math.min(NS - 1, stageF)));',
    repl: 'gl.uniform1f(U.uStage, 0.0);' },
  { name: 'the swing measured between the wrong pair of months',
    file: PAGE, find: 'gl.uniform2f(U.uKeys, DATA.key_stages[0], DATA.key_stages[1]);',
    repl: 'gl.uniform2f(U.uKeys, 0.0, 0.0);' },
  { name: 'height stops tracking the water (the basin stops draining)',
    file: PAGE, find: 'float wet = clamp(occ, 0.0, 1.0);',
    repl: 'float wet = 0.6;' },
  { name: 'cut-off uniform pinned (the index knob stops changing the picture)',
    file: PAGE, find: 'gl.uniform1f(U.uLayer, layer);',
    repl: 'gl.uniform1f(U.uLayer, 1);' },
  { name: 'readout reads the wrong month (numbers stop matching the table)',
    file: PAGE, find: "ledger.textContent = km2(s.water_km2[i])",
    repl: "ledger.textContent = km2(s.water_km2[Math.max(0, i - 1)])" },
  { name: 'half the cells left undrawn (the outside count notices)',
    file: PAGE, find: 'gl.UNSIGNED_SHORT, 0, N);',
    repl: 'gl.UNSIGNED_SHORT, 0, (N >> 1));' },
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
  for (const c of getControls()) {
    const before = sha(c.file), orig = fs.readFileSync(c.file, 'utf8');
    if (!orig.includes(c.find)) {
      console.log(`${c.name}: MUTATION DID NOT APPLY -- dead control`); missed++; continue;
    }
    fs.writeFileSync(c.file, orig.replace(c.find, c.repl));
    const r = run();
    fs.writeFileSync(c.file, orig);
    if (sha(c.file) !== before) { console.log('RESTORE FAILED'); process.exit(2); }
    const failed = [...r.out.matchAll(/^  FAIL  (\S+)/gm)].map((m) => m[1]);
    if (r.code === 0) { console.log(`${c.name}: NOTICED BY NOTHING`); missed++; }
    else {
      console.log(`\n${c.name}`);
      console.log(`  caught by: ${failed.join(', ') || 'NOTHING'}`);
      console.log(`  blind to : ${basePass.filter((p) => !failed.includes(p)).join(', ')}`);
    }
  }
  console.log(missed ? `\n${missed} control(s) not caught` : '\nevery control caught');
  process.exit(missed ? 1 : 0);
}

/**
 * Checks on the rendered Sundarbans chapter, with real data in it.
 *
 * Usage: node tools/sundarbans/verify_page.cjs
 *        node tools/sundarbans/verify_page.cjs --control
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
const { measure } = require('../chartfit.cjs');
const alive = require('../alive.cjs');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const ROOT = path.resolve(__dirname, '..', '..');
const PAGE = path.join(ROOT, 'chapters', 'sundarbans', 'index.html');
const JSONF = path.join(__dirname, 'data', 'sundarbans.json');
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
    let minx = 1e9, maxx = -1, miny = 1e9, maxy = -1, n = 0, h = 0;
    const seen = new Set();
    for (let y = 0; y < c.height; y++) for (let X = 0; X < c.width; X++) {
      const i = (y * c.width + X) * 4, r = px[i], g = px[i + 1], b = px[i + 2];
      h = (h * 31 + r + 7 * g + 13 * b) % 2147483647;
      if (Math.abs(r - 244) < 8 && Math.abs(g - 241) < 8 && Math.abs(b - 234) < 8) continue;
      n++; seen.add((r >> 3) * 1024 + (g >> 3) * 32 + (b >> 3));
      if (X < minx) minx = X; if (X > maxx) maxx = X;
      if (y < miny) miny = y; if (y > maxy) maxy = y;
    }
    return { w: c.width, h: c.height, minx, maxx, miny, maxy,
             ink: 100 * n / (c.width * c.height), shades: seen.size, hash: h };
  }, png.toString('base64'));
}

(async () => {
  if (process.argv.includes('--control')) return controls();
  const D = JSON.parse(fs.readFileSync(JSONF, 'utf8'));
  const br = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const errs = [];
  for (const [w, h, tag] of [[1440, 1000, '1440'], [834, 1112, '834'], [390, 844, '390']]) {
    const page = await br.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    page.on('pageerror', (e) => errs.push(`${tag}: ${e.message}`));
    page.on('console', (m) => { if (m.type() === 'error') errs.push(`${tag}: ${m.text()}`); });
    await page.addInitScript(WRAP);
    await page.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });

    // The wait is recorded as settled or broken. A swallowed wait makes a page
    // that never built itself indistinguishable from one that did.
    let settled = true;
    try {
      await page.waitForFunction(() => window.__sundarbansReady
        && window.__sundarbansReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
    } catch (e) { settled = false; }
    if (!check(`P1/${tag} the figure finished building (wait settled)`, settled)) {
      const msg = await page.evaluate(() => ({ shown: !document.getElementById('nogl').hidden,
        text: document.getElementById('nogl').textContent.slice(0, 140) }));
      console.log(`        nogl: ${JSON.stringify(msg)}`);
      await page.close(); continue;
    }
    const ready = await page.evaluate(() => window.__sundarbansReady);
    const draws = await page.evaluate(() => window.__draws.slice(-1)[0]);
    const want = D.grid.render_width * D.grid.render_height;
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

    await page.addStyleTag({ content: '.card,.legend,.readout{visibility:hidden!important}' });
    await page.waitForTimeout(500);
    const s = await stats(page);
    // The shade floor is set from what THIS page can produce, not copied from
    // a page with a continuous colour ramp. The marks are boxes, so a fragment
    // takes one of five face normals, and the colour takes one of five class
    // colours: about 25 distinct 5-bit colours if every class is on screen,
    // and about 6 if only one is. Measured here: 44 to 128 depending on how
    // much the canvas blends at its edges. A floor of 24 therefore sits
    // between "one class drawn" and "all five", which is the thing the check
    // is for -- a floor of 400, copied from the chars page, failed a page that
    // was drawing perfectly.
    check(`P7/${tag} the figure is drawn, not blank or flat`,
      s.ink > 10 && s.shades >= 24, `${s.ink.toFixed(1)}% ink, ${s.shades} shades`);
    const fw = (s.maxx - s.minx + 1) / s.w, fh = (s.maxy - s.miny + 1) / s.h;
    const clipped = s.minx <= 0 && s.maxx >= s.w - 1 && s.miny <= 0 && s.maxy >= s.h - 1;
    check(`P8/${tag} the object fills the frame and is not clipped away`,
      fw > 0.65 && fh > 0.60 && !clipped,
      `${(100 * fw).toFixed(0)}% w, ${(100 * fh).toFixed(0)}% h`);
    // This chapter has NO chart SVG at all -- measured across five cases, not
    // assumed -- so a copied text-fit check here would be a check that cannot
    // fail. What is worth asserting is the zero itself: if a chart is ever
    // added to this page, this goes red and whoever added it has to add the
    // fit checks (tools/chartfit.cjs) with it.
    const fit = await measure(page);
    check(`P32/${tag} this page has no chart SVG, and a new one needs fit checks`,
      fit.svgs.length === 0, `${fit.svgs.length} chart SVG(s)`);
    await page.close();
  }
  check('P9 no console or page errors at any width', errs.length === 0, errs.join(' | '));

  // The readout must agree with the measured table, at several settings.
  const page = await br.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  await page.addInitScript(WRAP);
  await page.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
  await page.waitForFunction(() => window.__sundarbansReady
    && window.__sundarbansReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
  const taus = [...new Set(D.settings.map((r) => r.tau))].sort((a, b) => a - b);
  const mnds = [...new Set(D.settings.map((r) => r.mndwi))].sort((a, b) => a - b);
  const nbsp = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  let agree = 0, disagree = [];
  for (const [li, ti, ei] of [[1, 2, 7], [0, 5, 7], [2, 0, 4], [1, 4, 3]]) {
    await page.locator(`[data-layer="${li}"]`).click();
    await page.locator('#tau').fill(String(ti));
    await page.locator('#scrub').fill(String(ei));
    await page.waitForTimeout(350);
    const txt = await page.locator('#ledger').innerText();
    const row = D.settings.find((r) => r.mndwi === mnds[li] && Math.abs(r.tau - taus[ti]) < 1e-9);
    const wantTxt = `${nbsp(row.land_km2[ei])} km² land · −${nbsp(row.lost_by_epoch_km2[ei])} km² · +${nbsp(row.gained_by_epoch_km2[ei])} km²`;
    if (txt === wantTxt) agree++; else disagree.push(`${txt} != ${wantTxt}`);
  }
  check('P10 the readout matches the 30 m measurement table at four settings',
    agree === 4, disagree.join(' | '));

  await page.close();

  // The knobs must change the picture, and the same state twice must not.
  // The camera rock has to be off for that, and the page reads
  // prefers-reduced-motion ONCE at start -- emulating it afterwards changes
  // nothing and every pair of screenshots differs, which makes "the same state
  // twice is the same picture" fail and "moving tau changes it" pass for the
  // wrong reason. So the preference is set when the page is created.
  const page2 = await br.newPage({ viewport: { width: 1440, height: 1000 },
    deviceScaleFactor: 1, reducedMotion: 'reduce' });
  await page2.addInitScript(WRAP);
  await page2.goto('file://' + PAGE, { waitUntil: 'load', timeout: 90000 });
  await page2.waitForFunction(() => window.__sundarbansReady
    && window.__sundarbansReady.frames > 3, null, { timeout: WAIT_MS, polling: 250 });
  await page2.addStyleTag({ content: '.card,.legend,.readout{visibility:hidden!important}' });
  const shot = async (li, ti, ei) => {
    await page2.locator(`[data-layer="${li}"]`).click();
    await page2.locator('#tau').fill(String(ti));
    await page2.locator('#scrub').fill(String(ei));
    await page2.waitForTimeout(650);
    return (await stats(page2)).hash;
  };
  const a1 = await shot(1, 2, 0), b1 = await shot(1, 2, 7);
  const c1 = await shot(1, 5, 7), d1 = await shot(0, 5, 7);
  const a2 = await shot(1, 2, 0);
  check('P11 moving the epoch changes the picture', a1 !== b1, `${a1} vs ${b1}`);
  check('P12 moving tau changes the picture', b1 !== c1, `${b1} vs ${c1}`);
  check('P13 moving the index cut-off changes the picture', c1 !== d1, `${c1} vs ${d1}`);
  check('P14 the same state twice is the same picture', a1 === a2, `${a1} vs ${a2}`);

  // The classes that carry the argument must actually appear, and must not
  // appear in the epoch everything is measured against -- where, by
  // definition, nothing has been lost or gained yet.
  const classPix = async (ei) => {
    await page2.locator('[data-layer="1"]').click();
    await page2.locator('#tau').fill('2');
    await page2.locator('#scrub').fill(String(ei));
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
      // hue-only test: the pale green is bright and green-dominant, blue is blue-dominant, and the
      // other three classes are desaturated or near-black, so neither can be
      // produced by shading one of them.
      let pale = 0, blue = 0;
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i], g = px[i + 1], b = px[i + 2];
        if (g > r + 24 && g > b + 9 && g > 120) pale++;
        if (b > r + 36 && b > g + 18 && b > 70) blue++;
      }
      return { pale, blue };
    }, png.toString('base64'));
  };
  const last = await classPix(7), first = await classPix(0);
  check('P15 ground lost and ground gained are both drawn in the last epoch',
    last.pale > 200 && last.blue > 200, JSON.stringify(last));
  check('P16 neither is drawn in the epoch everything is measured against',
    first.pale === 0 && first.blue === 0, JSON.stringify(first));
  // ---- alive on arrival -------------------------------------------------
  // Added 29 December with the fix it tests. This page shipped frozen: it
  // drew one frame and waited for a click, and every check in this file
  // passed, because they all set the state themselves. The instrument reads
  // the scrubber rather than the canvas, because the idle camera sway makes
  // the PICTURE change on a frozen page too.
  await alive.emitChecks(br, 'file://' + PAGE, check, {
    ready: () => window.__sundarbansReady && window.__sundarbansReady.frames > 3,
  });

  await br.close();

  console.log(`\n${PASSES.length} passed, ${FAILS.length} failed`);
  process.exit(FAILS.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

// ------------------------------------------------------------- the controls

function getControls() { return [
  // P11 asserts this page has no chart SVG. The control gives it one, so the
  // assertion is a tripwire rather than a sentence about today -- a chart
  // added here without the fit checks in tools/chartfit.cjs turns it red.
  { name: 'a chart SVG appears on a page that is supposed to have none',
    file: PAGE, find: '</body>',
    repl: '<svg viewBox="0 0 20 10"><text x="2" y="8">x</text></svg></body>' },
  { name: 'payload truncated (the figure must say so, not draw a lie)',
    file: PAGE, find: '"payload":"', repl: '"payload":"eJzT0' },
  { name: 'tau uniform pinned (the knob stops changing the picture)',
    file: PAGE, find: 'gl.uniform1f(U.uCut, 1 - DATA.taus[tauI]);',
    repl: 'gl.uniform1f(U.uCut, 0.55);' },
  { name: 'cut-off uniform pinned (the index knob stops changing the picture)',
    file: PAGE, find: 'gl.uniform1f(U.uLayer, layer);',
    repl: 'gl.uniform1f(U.uLayer, 1);' },
  { name: 'readout reads the wrong epoch (numbers stop matching the table)',
    file: PAGE, find: "ledger.textContent = km2(s.land_km2[i])",
    repl: "ledger.textContent = km2(s.land_km2[Math.max(0, i - 1)])" },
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

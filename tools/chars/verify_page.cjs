#!/usr/bin/env node
/**
 * Checks on the built chapter page, in a real browser with the real data.
 *
 *   node tools/chars/verify_page.cjs
 *   node tools/chars/verify_page.cjs --control    deliberately break the page
 *                                                 and report which checks miss it
 *
 * Every defect this project has shipped was invisible in the markup and only
 * appeared in the rendered page at a particular width, so these run at two
 * widths and read pixels rather than the DOM wherever the DOM would lie.
 */
const { measure } = require('../chartfit.cjs');
const alive = require('../alive.cjs');
const fs = require('fs');
const path = require('path');
const { createRequire } = require('module');
// Resolve playwright from this repository first and only then from a globally
// installed copy. The hard-coded '/opt/npm-tools/x.js' that used to be here is
// a path in one particular development sandbox; on a GitHub runner it does not
// exist, so this file threw MODULE_NOT_FOUND before it ran a single check. The
// suite had only ever been run by hand, in the one place where that path was
// real, which is how a sandbox detail became a dependency.
const { chromium } = (() => {
  try { return require('playwright'); } catch (e) { /* not installed here */ }
  for (const p of ['/opt/npm-tools/x.js', '/usr/lib/node_modules/x.js']) {
    try { return createRequire(p)('playwright'); } catch (e) { /* try the next */ }
  }
  throw new Error('playwright not found: run `npm install` in the repository root');
})();

// Playwright's default screenshot timeout is 30 s. On a runner with no GPU
// every frame is a software rasterisation of tens of thousands of instanced
// marks, and a screenshot waits for a stable frame, so 30 s is a coin toss
// rather than a limit: this is what turned `main` red on 7 December 2026 with
// no defect in the page at all. Every screenshot here carries an explicit,
// generous timeout for that reason -- the job's own timeout-minutes is the
// real backstop.
const SHOT_MS = 120000;

const ROOT = path.resolve(__dirname, '..', '..');
const PAGE = path.join(ROOT, 'chapters', 'chars', 'index.html');
const DATA = path.join(__dirname, 'data', 'chars.json');

let runSeq = 0;
const results = [];
const check = (id, name, ok, detail = '') => {

  results.push({ id, name, ok });
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${id} ${name}${detail ? '  -- ' + detail : ''}`);
};

// Three widths, not two. The legend was being clipped out of the figure
// entirely between 561 and 720 px, and passed at both 390 and 1440 -- every
// layout defect this project has shipped was visible at exactly one width.
const WIDTHS = [[1440, 900, 'desktop'], [640, 900, 'tablet'], [390, 844, 'phone']];

async function run(html) {
  results.length = 0;
  const d = JSON.parse(fs.readFileSync(DATA, 'utf8'));
  // Unique per process and per call: a fixed path means two runs of this
  // script -- a baseline and a control, say -- silently serve each other's
  // page, and the failures that produces look like real defects in whichever
  // run notices first.
  const tmp = path.join(require('os').tmpdir(),
    `chars-verify-${process.pid}-${runSeq++}.html`);
  fs.writeFileSync(tmp, html);
  const browser = await chromium.launch();

  for (const [w, h, tag] of WIDTHS) {
    const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    // Record the instance counts the page really passes to WebGL. The page
    // cannot report this honestly about itself -- an instrument inside the
    // thing being measured is mutated along with it -- so the GL call is
    // wrapped from outside before any page script runs.
    await page.addInitScript(() => {
      const P = WebGL2RenderingContext.prototype;
      const orig = P.drawElementsInstanced;
      window.__drawSeen = {};
      P.drawElementsInstanced = function (mode, count, type, offset, instanceCount) {
        window.__drawSeen[instanceCount] = true;
        return orig.call(this, mode, count, type, offset, instanceCount);
      };
    });
    const errs = [];
    page.on('pageerror', e => errs.push('pageerror: ' + e.message));
    page.on('console', m => { if (m.type() === 'error') errs.push('console: ' + m.text()); });
    await page.goto('file://' + tmp, { waitUntil: 'load' });
    await page.waitForTimeout(2200);

    check(`P1/${tag}`, 'loads with no console or page errors', errs.length === 0, errs.join(' | '));

    const ready = await page.evaluate(() => window.__charsReady || null);
    check(`P2/${tag}`, 'WebGL 2 initialised and the figure reported itself',
      !!ready, ready ? JSON.stringify(ready) : 'window.__charsReady is absent');
    const wantMarks = d.n_char_cells + d.n_river_only_cells;
    const held = ready ? ready.nChar + ready.nRiver : 0;
    check(`P3/${tag}`, 'holds every cell the measurement produced',
      held === wantMarks, `${held} held, ${wantMarks} measured`);
    // from the wrapped GL call, not from anything the page says about itself
    // the distinct instance counts the page asked WebGL to draw; the figure
    // issues one call per layer, so these should sum to every measured cell
    const counts = await page.evaluate(() => Object.keys(window.__drawSeen || {}).map(Number));
    const drawn = counts.reduce((a, b) => a + b, 0);
    check(`P12/${tag}`, 'actually draws every cell it holds',
      drawn === wantMarks, `${drawn} drawn, ${wantMarks} measured, calls ${JSON.stringify(counts)}`);

    const geo = await page.evaluate(() => {
      const r = document.getElementById('stage').getBoundingClientRect();
      const q = s => document.querySelector(s).getBoundingClientRect();
      const ov = (a, b) => !(a.right <= b.left || b.right <= a.left ||
                             a.bottom <= b.top || b.bottom <= a.top);
      const card = q('.card'), ro = q('.readout'), lg = q('.legend');
      const f = q('.frame'), s = q('#stage');
      return {
        legendIn: lg.width > 0 && lg.height > 0 &&
                  lg.top >= f.top - 1 && lg.bottom <= f.bottom + 1,
        legend: [Math.round(lg.top), Math.round(lg.bottom), Math.round(lg.width)],
        slack: Math.round(f.bottom - s.bottom),
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        visible: Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0)) / r.height,
        overlaps: [ov(card, ro), ov(card, lg), ov(ro, lg)],
        noglHidden: document.getElementById('nogl').hidden,
      };
    });
    check(`P4/${tag}`, 'no horizontal overflow', geo.overflow === 0, `${geo.overflow}px`);
    check(`P5/${tag}`, 'the figure is not mostly below the fold',
      geo.visible >= 0.97, `${(100 * geo.visible).toFixed(0)}% visible`);
    check(`P6/${tag}`, 'card, readout and legend do not overlap',
      geo.overlaps.every(x => !x), JSON.stringify(geo.overlaps));
    check(`P14/${tag}`, 'the legend is inside the figure and not clipped away',
      geo.legendIn, JSON.stringify(geo.legend));
    check(`P15/${tag}`, 'the canvas fills the frame, with no dead strip',
      geo.slack <= 4, `${geo.slack}px unused below the canvas`);

    // pixels, from a screenshot: readPixels on the default framebuffer is
    // undefined after compositing and reports a black canvas that is not black
    const box = await page.evaluate(() => {
      const r = document.getElementById('stage').getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: Math.min(r.height, innerHeight - r.y) };
    });
    const png = await page.screenshot({ clip: box, timeout: SHOT_MS });
    const stats = await page.evaluate(async (b64) => {
      const img = new Image();
      img.src = 'data:image/png;base64,' + b64;
      await img.decode();
      const c = document.createElement('canvas');
      c.width = img.width; c.height = img.height;
      const x = c.getContext('2d'); x.drawImage(img, 0, 0);
      const px = x.getImageData(0, 0, c.width, c.height).data;
      let bg = 0; const seen = new Set();
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i], g = px[i + 1], bl = px[i + 2];
        if (Math.abs(r - 244) < 7 && Math.abs(g - 241) < 7 && Math.abs(bl - 234) < 7) bg++;
        else seen.add((r >> 3) * 1024 + (g >> 3) * 32 + (bl >> 3));
      }
      const n = px.length / 4;
      return { ink: 100 * (n - bg) / n, shades: seen.size };
    }, png.toString('base64'));
    // The shade count scales with the canvas, so the floor has to as well: a
    // phone canvas has a twelfth of the desktop's pixels and cannot show as
    // many distinct shades however well it draws. The point of the check is
    // that the figure is lit geometry rather than a blank or a flat silhouette.
    const minShades = Math.max(120, Math.min(400, Math.round(box.width * box.height / 1800)));
    check(`P7/${tag}`, 'the figure is drawn, not blank',
      stats.ink > 3 && stats.shades > minShades,
      `${stats.ink.toFixed(1)}% ink, ${stats.shades} distinct shades (floor ${minShades})`);

    // the scrubber must move the readout, not only the geometry
    const scrubbed = await page.evaluate((n) => {
      const s = document.getElementById('scrub');
      const before = document.getElementById('year').textContent;
      s.value = String(n - 1);
      s.dispatchEvent(new Event('input', { bubbles: true }));
      return { before, after: document.getElementById('year').textContent };
    }, d.years_measured.length);
    check(`P8/${tag}`, 'the year readout follows the scrubber',
      scrubbed.after === String(d.years_measured[d.years_measured.length - 1]),
      `${scrubbed.before} -> ${scrubbed.after}`);

    if (tag === 'desktop') {
      // The camera rocks, so two screenshots of the same season differ and a
      // naive comparison passes however broken the animation is. The page
      // holds the camera still under prefers-reduced-motion, so the season is
      // the only thing left varying -- and the reduced-motion path gets
      // exercised at the same time.
      const still = await browser.newPage({
        viewport: { width: w, height: h }, deviceScaleFactor: 1, reducedMotion: 'reduce' });
      await still.goto('file://' + tmp, { waitUntil: 'load' });
      await still.waitForTimeout(2200);
      // The year readout, the card and the legend sit over the canvas, so a
      // screenshot of the canvas rectangle contains their text. Comparing two
      // seasons that way passes on the changing year label alone, however
      // broken the figure is -- so the overlays are hidden for this comparison
      // and only the drawn geometry is left in the frame.
      await still.addStyleTag({
        content: '.card,.readout,.legend{visibility:hidden!important}' });
      const sbox = await still.evaluate(() => {
        const r = document.getElementById('stage').getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: Math.min(r.height, innerHeight - r.y) };
      });
      const same1 = (await still.screenshot({ clip: sbox, timeout: SHOT_MS })).toString('base64');
      await still.waitForTimeout(900);
      const same2 = (await still.screenshot({ clip: sbox, timeout: SHOT_MS })).toString('base64');
      check('P13', 'the camera is still under prefers-reduced-motion',
        same1 === same2, same1 === same2 ? '' : 'two shots of one season differ');
      // Order matters: moving the scrubber puts the page into one-season mode
      // on purpose, so the season is set first and the mode chosen after it.
      const shot = async (v, mode) => {
        await still.evaluate(([v, mode]) => {
          const s = document.getElementById('scrub');
          s.value = String(v); s.dispatchEvent(new Event('input', { bubbles: true }));
          document.querySelector(`[data-mode="${mode}"]`).click();
        }, [v, mode]);
        // Wait for the figure to settle rather than for a guessed number of
        // milliseconds. The mode transition eases over about 1.1 s at 60 fps
        // and about 3.6 s in a throttled headless tab, so any fixed wait is
        // either flaky or slow; two identical frames in a row is the actual
        // condition being waited for.
        let prev = null;
        for (let i = 0; i < 12; i++) {
          await still.waitForTimeout(500);
          const now = (await still.screenshot({ clip: sbox, timeout: SHOT_MS })).toString('base64');
          if (now === prev) return now;
          prev = now;
        }
        return prev;
      };
      // Comparing PNG bytes is not enough: the mode transition eases
      // exponentially and never settles exactly, so two shots of the SAME
      // season differ in their last bits and any byte comparison passes
      // however broken the figure is. These compare pixels with a tolerance
      // and require a real fraction of the frame to have moved.
      const differs = (p, q) => still.evaluate(async ([x, y]) => {
        const load = async (b64) => {
          const im = new Image(); im.src = 'data:image/png;base64,' + b64;
          await im.decode();
          const c = document.createElement('canvas');
          c.width = im.width; c.height = im.height;
          const g = c.getContext('2d'); g.drawImage(im, 0, 0);
          return g.getImageData(0, 0, c.width, c.height).data;
        };
        const A = await load(x), B = await load(y);
        if (A.length !== B.length) return 100;
        let n = 0;
        for (let i = 0; i < A.length; i += 4)
          if (Math.abs(A[i] - B[i]) > 8 || Math.abs(A[i + 1] - B[i + 1]) > 8 ||
              Math.abs(A[i + 2] - B[i + 2]) > 8) n++;
        return 100 * n / (A.length / 4);
      }, [p, q]);
      const a = await shot(0, 1), b = await shot(17, 1), c = await shot(34, 1);
      const d1 = await differs(a, b), d2 = await differs(b, c), d3 = await differs(a, c);
      check('P9', 'three different seasons render three visibly different figures',
        Math.min(d1, d2, d3) > 2,
        `${d1.toFixed(1)}% / ${d2.toFixed(1)}% / ${d3.toFixed(1)}% of pixels differ`);
      const aa = await shot(0, 1);
      const same = await differs(a, aa);
      check('P16', 'the same season twice is the same figure',
        same < 0.5, `${same.toFixed(2)}% of pixels differ`);
      const all = await shot(0, 0);
      const d4 = await differs(all, a);
      check('P10', '"all seasons" is a visibly different picture from one season',
        d4 > 2, `${d4.toFixed(1)}% of pixels differ`);
      await still.close();
    }
    // This chapter has NO chart SVG at all -- measured across five cases, not
    // assumed -- so a copied text-fit check here would be a check that cannot
    // fail. What is worth asserting is the zero itself: if a chart is ever
    // added to this page, this goes red and whoever added it has to add the
    // fit checks (tools/chartfit.cjs) with it.
    const fit = await measure(page);
    check('P32', 'this page has no chart SVG, and a new one needs fit checks',
      fit.svgs.length === 0, `${fit.svgs.length} chart SVG(s)`);
    await page.close();
  }

  // the prose must agree with the measurement it was built from
  // Numerals on the page use a thin space (U+2009) as the group separator.
  // JS \s matches it, so the page text collapses it to a plain space; the
  // wanted strings are built the same way so the two are comparable.
  const flat = s => String(s).replace(/[\u2009\u00a0\s]+/g, ' ');
  const text = flat(html.replace(/<script[\s\S]*?<\/script>/g, '')
                        .replace(/<[^>]+>/g, ' ')
                        .replace(/&mdash;/g, '-').replace(/&nbsp;/g, ' '));
  const nbsp = s => flat(String(s).replace(/\B(?=(\d{3})+(?!\d))/g, ' '));
  const want = [
    ['seasons measured', String(d.years_measured.length)],
    ['ever-island area', nbsp(Math.round(d.ever_char_km2)) + ' km'],
    ['first-season island count', String(d.epochs[0].n_chars)],
    ['last-season island count', String(d.epochs[d.epochs.length - 1].n_chars)],
    ['long-run area rate', (100 * d.long_run.area_rate).toFixed(1) + '%'],
    ['corridor area', String(Math.round(d.corridor.corridor_km2))],
    ['cells that were an island once', nbsp(d.persistence_histogram[1])],
  ];
  for (const [name, s] of want)
    check('P11', `the page states the measured ${name} (${s})`, text.includes(flat(s)));

  // ---- alive on arrival -------------------------------------------------
  // Added 29 December with the fix it tests. This page shipped frozen: it
  // drew one frame and waited for a click, and every check in this file
  // passed, because they all set the state themselves. The instrument reads
  // the scrubber rather than the canvas, because the idle camera sway makes
  // the PICTURE change on a frozen page too.
  await alive.emitChecks(browser, 'file://' + PAGE, check, {
    ready: () => !!window.__charsReady,   // this page's flag carries no frame counter
  });

  await browser.close();
  try { fs.unlinkSync(tmp); } catch (e) { /* best effort */ }
  return results;
}

(async () => {
  const html = fs.readFileSync(PAGE, 'utf8');
  if (!process.argv.includes('--control')) {
    console.log('checking ' + PAGE);
    const r = await run(html);
    const bad = r.filter(x => !x.ok);
    console.log(`\n${r.length - bad.length} passed, ${bad.length} failed`);
    process.exit(bad.length ? 1 : 0);
  }

  // ---- negative controls
  const CONTROLS = {
    // P11 asserts this page has no chart SVG, so the control gives it one.
    'a chart SVG appears on a page that is supposed to have none':
      h => h.replace('</body>',
        '<svg viewBox="0 0 20 10"><text x="2" y="8">x</text></svg></body>'),
    'the figure is never started (a blank canvas)':
      h => h.replace(/\nstart\(\{/, '\nfalse && start({'),
    'the scrubber no longer updates the readout':
      h => h.replace("    label();            // the readout must follow", "    void 0; // "),
    'every season is drawn as the same season':
      h => h.replace('gl.uniform1f(U.uEpoch, uEpochSent);',
                     'gl.uniform1f(U.uEpoch, 0.0);'),
    'half the cells never reach the figure':
      h => h.replace('const DRAW = { char: DATA.nChar, river: DATA.nRiver };',
                     'DATA.nChar = Math.floor(DATA.nChar / 2);\n  const DRAW = { char: DATA.nChar, river: DATA.nRiver };'),
    'the draw call quietly renders half of what it holds':
      h => h.replace('gl.UNSIGNED_SHORT, 0, DRAW.char);',
                     'gl.UNSIGNED_SHORT, 0, Math.floor(DRAW.char / 2));'),
    'the headline number is wrong by a factor of ten':
      h => h.replace(/>638 km/g, '>63 km').replace(/ 638 km/g, ' 63 km'),
  };
  console.log('baseline\n');
  const base = (await run(html)).map(x => ({ ...x }));
  if (base.some(x => !x.ok)) {
    console.log('\nbaseline is not clean; controls would be meaningless');
    process.exit(2);
  }
  const rows = [];
  for (const [name, mutate] of Object.entries(CONTROLS)) {
    const broken = mutate(html);
    if (broken === html) { console.log(`\n!! control "${name}" changed nothing`); rows.push([name, [], base.map(x => x.id)]); continue; }
    console.log(`\n--- control: ${name}`);
    const r = await run(broken);
    rows.push([name, r.filter(x => !x.ok).map(x => x.id), r.filter(x => x.ok).map(x => x.id)]);
  }
  console.log('\n' + '='.repeat(72));
  console.log('WHICH CHECKS EACH BREAK DOES *NOT* FAIL');
  console.log('='.repeat(72));
  let miss = 0;
  for (const [name, failed, passed] of rows) {
    console.log(`\n${name}`);
    console.log('  caught by: ' + ([...new Set(failed)].join(', ') || 'NOTHING'));
    console.log('  blind to : ' + [...new Set(passed)].join(', '));
    if (!failed.length) { miss = 1; console.log('  ^ no check catches this break'); }
  }
  process.exit(miss);
})();

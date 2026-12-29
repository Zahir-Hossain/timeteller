#!/usr/bin/env node
/**
 * Page checks for the night-lights chapter, at three widths, with controls.
 *
 * Written around four things this project has already been burned by:
 *
 *  1. `require('playwright')` FIRST. A hard-coded /opt path exists in one
 *     sandbox and nowhere else, and it threw MODULE_NOT_FOUND on the runner
 *     before a single check ran.
 *  2. `waitForFunction` polls on requestAnimationFrame by default, and under a
 *     software rasteriser rAF stalls for seconds. Every wait passes an
 *     explicit `polling`, and nothing here reads a wall clock.
 *  3. A page cannot honestly measure itself, so the instance count is taken by
 *     wrapping `drawElementsInstanced` from OUTSIDE, before any page script.
 *  4. Comparing whole screenshots is usually vacuous. Overlays are hidden, the
 *     camera is held still with reduced motion, and the suite checks that the
 *     SAME state twice is the SAME picture before it believes that a different
 *     state is a different picture.
 */

'use strict';

const fs = require('fs');
const { emitChecks: chartFit } = require('../chartfit.cjs');
const alive = require('../alive.cjs');
const os = require('os');
const path = require('path');

let chromium;
try { ({ chromium } = require('playwright')); }
catch (e) {
  const { createRequire } = require('module');
  ({ chromium } = createRequire('/opt/npm-tools/x.js')('playwright'));
}

// The first argument that is NOT a flag. Reading argv[2] blindly made
// `--control=x` the page path, and the suite died on ENOENT before any check.
const PAGE = process.argv.slice(2).find(a => !a.startsWith('--'))
          || path.join(__dirname, '..', '..', 'chapters', 'lights', 'index.html');
const CONTROL = (process.argv.find(a => a.startsWith('--control=')) || '').split('=')[1];
const WIDTHS = [390, 700, 1440];

const results = [];
function check(name, ok, detail) {
  results.push({ name, ok });
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? '  ' + detail : ''}`);
  return ok;
}

// Unique per process AND per call: a fixed temp path makes a baseline run and
// a background control run serve each other's HTML, and the failures look
// exactly like real defects.
let serial = 0;

// Playwright's default screenshot timeout is 30 s. On a runner with no GPU
// every frame is a software rasterisation of tens of thousands of instanced
// marks, and a screenshot waits for a stable frame, so 30 s is a coin toss
// rather than a limit: this is what turned `main` red on 7 December 2026 with
// no defect in the page at all. Every screenshot here carries an explicit,
// generous timeout for that reason -- the job's own timeout-minutes is the
// real backstop.
const SHOT_MS = 120000;
function stage(html) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), `lights-${process.pid}-`));
  const p = path.join(dir, `page-${serial++}.html`);
  fs.writeFileSync(p, html);
  return p;
}

const CONTROLS = {
  'chart-box-shrunk': {
    what: "shrink the chart's viewBox by 140 units, leaving its contents put",
    // The box only, not W, so the series and their direct labels stay exactly
    // where they are and simply no longer fit. This page sets
    // `#chart svg{overflow:visible}`, so the labels are painted outside and
    // never cut: P30 cannot see this and P31 is the only check that can.
    apply: h => h.replace('viewBox="0 0 ${W} ${H}"',
                          'viewBox="0 0 ${W - 140} ${H}"'),
  },
  'readout-css': {
    what: 'remove the narrow-width rule that moves the readout off the card',
    apply: h => h.replace(
      /\.readout\{top:auto;bottom:clamp\(12px,3%,22px\);right:clamp\(14px,3%,30px\);text-align:right\}/,
      '.readout{}'),
  },
  'box-camera': {
    what: 'fit the camera to the bounding box instead of the country\'s hull',
    apply: h => h.replace(
      /const out = \[\];\n    for \(const \[i, j\] of hull\) \{[\s\S]*?\n    \}\n    return out;/,
      `const out = [];
    let a0=1e9,a1=-1e9,b0=1e9,b1=-1e9;
    for (const [i,j] of hull){a0=Math.min(a0,i);a1=Math.max(a1,i);b0=Math.min(b0,j);b1=Math.max(b1,j);}
    for (const i of [a0,a1]) for (const j of [b0,b1]) {
      const x=(i-CX)*CELL, z=(j-CY)*CELL;
      out.push([x,0,z],[x,TOPY,z]);
    }
    return out;`),
  },
  'frozen-epoch': {
    what: 'always upload epoch 0, so the object stops following the year',
    apply: h => h.replace(
      'gl.bindBuffer(gl.ARRAY_BUFFER, bA); gl.bufferSubData(gl.ARRAY_BUFFER, 0, R[i0]);',
      'gl.bindBuffer(gl.ARRAY_BUFFER, bA); gl.bufferSubData(gl.ARRAY_BUFFER, 0, R[0]);')
      .replace(
      'gl.bindBuffer(gl.ARRAY_BUFFER, bB); gl.bufferSubData(gl.ARRAY_BUFFER, 0, R[Math.min(NE - 1, i0 + 1)]);',
      'gl.bindBuffer(gl.ARRAY_BUFFER, bB); gl.bufferSubData(gl.ARRAY_BUFFER, 0, R[0]);'),
  },
  'scrub-no-label': {
    what: 'drop the label() call from the scrubber, so the card stops following it',
    apply: h => h.replace(
      "    label();              // the readout follows the scrubber, not only playback",
      "    /* removed */"),
  },
  'chart-labels-collide': {
    what: 'remove the push-apart that keeps two right-hand labels from overprinting',
    apply: h => h.replace(
      'if (ends[i].y - ends[i - 1].y < 34) ends[i].y = ends[i - 1].y + 34;',
      ';'),
  },
};

const INIT = `
window.__draws = [];
window.__measure = null;
(function(){
  const f = WebGL2RenderingContext.prototype.drawElementsInstanced;
  WebGL2RenderingContext.prototype.drawElementsInstanced =
    function(mode, count, type, offset, primcount){
      const r = f.call(this, mode, count, type, offset, primcount);
      window.__draws.push(primcount);
      // Measure the object INSIDE the draw call, before the browser composites
      // the frame. Reading the canvas afterwards -- with drawImage, or with
      // readPixels from an event handler -- returns undefined contents, and it
      // does not return an error: it returns a full frame of nothing, which
      // measures as 100% coverage and passes a 'does it fill the frame' check
      // on a page that is mostly empty. That is how the first version of this
      // suite reported 100% x 100% at every width.
      if (window.__measure === true) {
        window.__measure = false;
        const gl = this;
        const W = gl.drawingBufferWidth, H = gl.drawingBufferHeight;
        const px = new Uint8Array(W * H * 4);
        gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, px);
        let x0 = 1e9, x1 = -1, y0 = 1e9, y1 = -1, n = 0;
        for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
          const i = (y * W + x) * 4;
          if (px[i] + px[i+1] + px[i+2] < 629) {
            n++;
            if (x < x0) x0 = x; if (x > x1) x1 = x;
            if (y < y0) y0 = y; if (y > y1) y1 = y;
          }
        }
        // readPixels has its origin at the BOTTOM left; flip to page coords.
        window.__geo = { x0, x1, y0: H - 1 - y1, y1: H - 1 - y0, W, H, n };
      }
      return r;
    };
})();
`;

async function open(browser, file, width) {
  const ctx = await browser.newContext({
    viewport: { width, height: 900 }, deviceScaleFactor: 1,
    reducedMotion: 'reduce',
  });
  const errors = [];
  await ctx.addInitScript(INIT);
  const page = await ctx.newPage();
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 180)); });
  page.on('pageerror', e => errors.push('pageerror: ' + String(e).slice(0, 180)));
  await page.goto('file://' + file, { waitUntil: 'load', timeout: 180000 });
  await page.waitForFunction(() => !!window.__lightsReady, null,
                             { timeout: 120000, polling: 250 });
  // Wait for the condition -- some instanced draws have actually happened --
  // never for a number of milliseconds.
  await page.waitForFunction(() => window.__draws.length >= 2, null,
                             { timeout: 120000, polling: 250 });
  return { ctx, page, errors };
}

async function measure(page) {
  await page.evaluate(() => { window.__geo = null; window.__measure = true; });
  await page.waitForFunction(() => window.__geo !== null && window.__geo !== undefined,
                             null, { timeout: 60000, polling: 100 });
  return page.evaluate(() => window.__geo);
}

async function bare(page) {
  await page.addStyleTag({ content: '.card,.legend,.readout{visibility:hidden!important}' });
  await page.waitForFunction(() => {
    const n = window.__draws.length;
    window.__mark = n; return true;
  }, null, { timeout: 30000, polling: 100 });
  await page.waitForFunction(() => window.__draws.length > window.__mark + 1, null,
                             { timeout: 60000, polling: 100 });
  const buf = await (await page.$('#frame')).screenshot({ timeout: SHOT_MS });
  await page.addStyleTag({ content: '.card,.legend,.readout{visibility:visible!important}' });
  return buf;
}

function ink(png) {
  // Decode just enough: compare via raw pixel differences using sharp-free maths
  // is not available here, so the caller compares buffers byte-wise and the
  // geometry check is done in-page instead.
  return png.length;
}

async function run() {
  const raw = fs.readFileSync(PAGE, 'utf8');
  let html = raw;
  if (CONTROL) {
    const c = CONTROLS[CONTROL];
    if (!c) { console.error('unknown control ' + CONTROL); process.exit(2); }
    html = c.apply(raw);
    if (html === raw) {
      console.error(`control ${CONTROL} changed NOTHING -- it cannot test anything`);
      process.exit(2);
    }
    console.log(`### control: ${CONTROL} -- ${c.what}\n`);
  }
  const file = stage(html);
  const browser = await chromium.launch({ args: ['--use-angle=swiftshader'] });
  const allErrors = [];

  for (const w of WIDTHS) {
    console.log(`\n-- ${w}px`);
    const { ctx, page, errors } = await open(browser, file, w);

    const ready = await page.evaluate(() => ({ ...window.__lightsReady }));
    const draws = await page.evaluate(() => window.__draws.slice(-4));
    check(`P1@${w} every block is actually drawn`,
          draws.length > 0 && draws.every(d => d === ready.marks),
          `drawElementsInstanced primcount ${JSON.stringify(draws)} vs ${ready.marks} blocks`);

    // Geometry of the drawn object. The overlays are HTML over the canvas and
    // are not in the GL buffer at all, so nothing needs hiding here.
    const geo = await measure(page);
    const fw = (geo.x1 - geo.x0 + 1) / geo.W, fh = (geo.y1 - geo.y0 + 1) / geo.H;
    check(`P2@${w} the object fills the frame`,
          fw > 0.70 && fh > 0.35,
          `width ${(fw * 100).toFixed(1)}%  height ${(fh * 100).toFixed(1)}%`);
    check(`P3@${w} the object touches no edge of the frame`,
          geo.x0 > 0 && geo.y0 > 0 && geo.x1 < geo.W - 1 && geo.y1 < geo.H - 1,
          `bbox ${geo.x0},${geo.y0} .. ${geo.x1},${geo.y1} in ${geo.W}x${geo.H}`);
    const cx = (geo.x0 + geo.x1) / 2 / geo.W, cy = (geo.y0 + geo.y1) / 2 / geo.H;
    check(`P4@${w} the object is centred`,
          Math.abs(cx - 0.5) < 0.10 && Math.abs(cy - 0.5) < 0.12,
          `centre ${cx.toFixed(2)}, ${cy.toFixed(2)}`);

    // the overprint defect: the readout must not sit on the card
    const boxes = await page.evaluate(() => {
      const r = document.querySelector('.readout').getBoundingClientRect();
      const c = document.querySelector('.card').getBoundingClientRect();
      return { r: [r.left, r.top, r.right, r.bottom], c: [c.left, c.top, c.right, c.bottom] };
    });
    const over = !(boxes.r[0] >= boxes.c[2] || boxes.r[2] <= boxes.c[0]
                || boxes.r[1] >= boxes.c[3] || boxes.r[3] <= boxes.c[1]);
    check(`P5@${w} the readout does not overprint the card`, !over,
          `readout ${boxes.r.map(Math.round)} card ${boxes.c.map(Math.round)}`);

    check(`P6@${w} the page does not scroll sideways`,
          await page.evaluate(() => document.documentElement.scrollWidth
                                  <= window.innerWidth + 1));

    // same state twice must be the same picture, BEFORE believing any
    // different-state comparison
    const a1 = await bare(page);
    const a2 = await bare(page);
    check(`P7@${w} the same year twice is the same picture`,
          Buffer.compare(a1, a2) === 0, `${a1.length} vs ${a2.length} bytes`);

    // scrubbing must move BOTH the card and the object
    const readAt = async v => {
      await page.evaluate(x => {
        const s = document.getElementById('scrub');
        s.value = String(x);
        s.dispatchEvent(new Event('input', { bubbles: true }));
      }, v);
      await page.waitForFunction(() => window.__draws.length > 0, null,
                                 { timeout: 20000, polling: 100 });
      const txt = await page.evaluate(() => document.getElementById('year').textContent
                                          + '|' + document.getElementById('yearnote').textContent);
      const img = await bare(page);
      return { txt, img };
    };
    const first = await readAt(0);
    const last = await readAt(14);
    check(`P8@${w} scrubbing changes the readout`, first.txt !== last.txt,
          `${first.txt.split('|')[0]} -> ${last.txt.split('|')[0]}`);
    check(`P9@${w} scrubbing changes the object`,
          Buffer.compare(first.img, last.img) !== 0,
          `${first.img.length} vs ${last.img.length} bytes`);

    // the threshold must move the object too
    const t2 = await page.evaluate(async () => {
      document.querySelector('[data-thr="20"]').click();
      return window.__lightsReady.thresh;
    });
    await page.waitForFunction(() => window.__draws.length > 0, null,
                               { timeout: 20000, polling: 100 });
    const hi = await bare(page);
    check(`P10@${w} the threshold control changes the object`,
          t2 === 20 && Buffer.compare(last.img, hi) !== 0, `threshold now ${t2}`);
    await page.evaluate(() => document.querySelector('[data-thr="5"]').click());

    // the chart
    const chart = await page.evaluate(() => {
      const svg = document.querySelector('#chart svg');
      if (!svg) return null;
      const labs = [...svg.querySelectorAll('text.slab')].map(t => ({
        s: t.textContent, y: +t.getAttribute('y') }));
      return { paths: svg.querySelectorAll('path[stroke-width="2"]').length, labs,
               hits: svg.querySelectorAll('circle.hit').length };
    });
    check(`P11@${w} the chart draws three series`, chart && chart.paths === 3,
          chart ? `${chart.paths} paths, ${chart.hits} hover targets` : 'no svg');
    // Across EVERY threshold, not just the default one. At the default the
    // three series end far apart and the push-apart that keeps them legible is
    // never exercised -- a control that removed it broke nothing at all, which
    // is a control firing into empty space rather than a passing check.
    const gaps = [];
    for (const t of [2, 5, 10, 20]) {
      await page.evaluate(x => document.querySelector(`[data-thr="${x}"]`).click(), t);
      await page.waitForFunction(x => window.__lightsReady.thresh === x, t,
                                 { timeout: 20000, polling: 100 });
      const ys = await page.evaluate(() =>
        [...document.querySelectorAll('#chart text.slab')]
          .map(e => +e.getAttribute('y')).sort((a, b) => a - b));
      const g = ys.length < 2 ? 99 : Math.min(...ys.slice(1).map((v, i) => v - ys[i]));
      gaps.push(`T${t}:${g.toFixed(0)}`);
      // Chart text fit AT EVERY THRESHOLD, for the same reason P12 runs here:
      // at the default the three series end far apart, and a direct label that
      // runs off the figure only does so at a setting the reader can choose.
      // This page sets `#chart svg{overflow:visible}` (template line 112), so a
      // runaway label is painted outside the figure rather than cut -- P30
      // cannot see that and P31 is the only thing that can.
      await chartFit(page, `${w}T${t}`, check, { svgs: 1, allowOutside: [] });
    }
    const worstGap = Math.min(...gaps.map(s => +s.split(':')[1]));
    check(`P12@${w} the chart's labels never overprint, at any threshold`,
          worstGap >= 30, `closest pair by threshold ${gaps.join(' ')}`);
    await page.evaluate(() => document.querySelector('[data-thr="5"]').click());

    // Height must follow the year, not just arrival. A block appearing when it
    // is first lit already changes the picture, so every other check here is
    // satisfied by the arrival path alone and none of them noticed a control
    // that froze the radiance upload outright. Count the drawn ink instead.
    //
    // Measured, 2012 -> 2026, at the three widths this suite uses:
    //    width    with heights     radiance frozen
    //    390px        +0.276%           -0.133%
    //    700px        +0.651%           -0.076%
    //   1440px        +0.792%           -0.078%
    // The two cases fall on opposite sides of zero at every width, so the
    // floor is 0.1% -- under the smallest true value by a factor of 2.8, and
    // on the far side of zero from every frozen one.
    const inkAt = async v => {
      await page.evaluate(x => {
        const s = document.getElementById('scrub');
        s.value = String(x);
        s.dispatchEvent(new Event('input', { bubbles: true }));
      }, v);
      return (await measure(page)).n;
    };
    const ink0 = await inkAt(0);
    const ink14 = await inkAt(14);
    const grew = (ink14 - ink0) / ink0;
    check(`P15@${w} the relief grows across the record, so height follows the year`,
          grew >= 0.001, `ink ${ink0} -> ${ink14}  ${(grew * 100).toFixed(3)}%`);

    // the satellite switch must change what the record covers
    await page.evaluate(() => document.querySelector('[data-sat="noaa20"]').click());
    await page.waitForFunction(() => window.__lightsReady.sat === 'noaa20', null,
                               { timeout: 20000, polling: 100 });
    const nmax = await page.evaluate(() => +document.getElementById('scrub').max);
    check(`P13@${w} the satellite switch shortens the record`, nmax === 7,
          `NOAA-20 offers ${nmax + 1} epochs`);

    allErrors.push(...errors.map(e => `${w}px: ${e}`));
    await ctx.close();
  }

  check('P14 no console or page errors at any width', allErrors.length === 0,
        allErrors.slice(0, 4).join(' | '));

  // ---- alive on arrival -------------------------------------------------
  // Added 29 December with the fix it tests. This page shipped frozen: it
  // drew one frame and waited for a click, and every check in this file
  // passed, because they all set the state themselves. The instrument reads
  // the scrubber rather than the canvas, because the idle camera sway makes
  // the PICTURE change on a frozen page too.
  await alive.emitChecks(browser, 'file://' + PAGE, check, {
    ready: () => !!window.__lightsReady,  // this page's flag carries no frame counter
    // Measured 0.8% over the first two years, 11.7% between 15% and 85% of the
    // record. That IS this chapter: for its first decade almost nothing new
    // lit up. The floor asks only that something did.
    moves: 0.3,
  });

  await browser.close();
  const failed = results.filter(r => !r.ok);
  console.log(`\n${results.length} page checks, ${results.length - failed.length} passed, `
            + `${failed.length} failed`);
  if (CONTROL) {
    console.log(`  -> caught by ${failed.length}: `
              + (failed.map(f => f.name.split('@')[0].split(' ')[0])
                      .filter((v, i, a) => a.indexOf(v) === i).join(', ') || 'NOTHING'));
    const missedNames = results.filter(r => r.ok).map(r => r.name.split('@')[0].split(' ')[0])
                               .filter((v, i, a) => a.indexOf(v) === i);
    console.log(`  -> NOT caught by: ${missedNames.join(', ') || 'none'}`);
    process.exit(failed.length ? 0 : 3);   // a control that breaks nothing is the failure
  }
  failed.forEach(f => console.log(`  FAILED: ${f.name}`));
  process.exit(failed.length ? 1 : 0);
}

run().catch(e => { console.error(e); process.exit(2); });

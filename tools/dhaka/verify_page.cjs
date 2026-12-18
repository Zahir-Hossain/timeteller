#!/usr/bin/env node
/**
 * Checks on the built chapter page, each with a control that must break it.
 *
 * Run: node tools/dhaka/verify_page.cjs [path/to/index.html]
 *
 * A check that cannot fail proves nothing. So every check here is run again
 * against four deliberately broken copies of the page, and the report names,
 * for each control, which checks it did *not* disturb. The run exits non-zero
 * if a check fails on the real page, or if any control slips past all of them.
 *
 * The temporary copies go in a directory unique to this run. An earlier harness
 * in this repository wrote every variant to one fixed path, so a baseline run
 * and a control run served each other's HTML and produced failures that looked
 * exactly like real page defects. That cost an hour; it does not recur here.
 */
const { chromium } = require('playwright');
const fs = require('fs');
const { measure } = require('../chartfit.cjs');
const os = require('os');
const path = require('path');

const PAGE = process.argv[2] ||
  path.join(__dirname, '..', '..', 'chapters', 'dhaka-water', 'index.html');
const WIDTHS = [[1440, 960, 'desktop'], [760, 900, 'tablet'], [390, 844, 'phone']];
const GL = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'];
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'dhaka-verify-'));

const num = s => parseFloat(String(s).replace(/−/g, '-').replace(/[ \s,%]/g, ''));
const close = (a, b, tol) => Math.abs(a - b) <= tol;

// Playwright's default screenshot timeout is 30 s. On a runner with no GPU
// every frame is a software rasterisation of tens of thousands of instanced
// marks, and a screenshot waits for a stable frame, so 30 s is a coin toss
// rather than a limit: this is what turned `main` red on 7 December 2026 with
// no defect in the page at all. Every screenshot here carries an explicit,
// generous timeout for that reason -- the job's own timeout-minutes is the
// real backstop.
const SHOT_MS = 120000;


// The baseline is probed at three widths because layout defects hide at
// particular widths -- a legend clipped out of the figure in this repository's
// chars chapter passed at 390 and 1440 and lived between 561 and 720. The
// controls are probed at one width only: a control exists to show a check can
// fail, and it shows that just as well once.
async function probe(browser, file, widths) {
  const out = { errors: [], widths: {} };
  for (const [w, h, tag] of (widths || WIDTHS)) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    const p = await ctx.newPage();
    p.on('console', m => { if (m.type() === 'error') out.errors.push(`${tag}: ${m.text()}`); });
    p.on('pageerror', e => out.errors.push(`${tag}: PAGEERROR ${e.message}`));
    await p.goto('file://' + path.resolve(file), { waitUntil: 'load', timeout: 180000 });
    await p.waitForTimeout(2600);
    // leave the intro animation and settle in the structural view
    await p.evaluate(() => {
      const m = document.getElementById('bMode');
      if (m.getAttribute('aria-pressed') === 'true') m.click();
    });
    await p.waitForTimeout(700);

    const r = { tag };
    r.overflow = await p.evaluate(() =>
      document.documentElement.scrollWidth - document.documentElement.clientWidth);
    const started = await p.evaluate(() =>
      !!(window.__D && document.getElementById('marksn')));
    if (!started) { out.errors.push(`${tag}: page did not start`); await ctx.close(); continue; }
    r.marks = await p.evaluate(() => document.getElementById('marksn').textContent);

    // --- the object actually drew, and is inside the frame ---
    await p.evaluate(() => { document.querySelector('.card').style.visibility = 'hidden'; });
    const shot = path.join(TMP, `cv-${path.basename(file, '.html')}-${tag}.png`);
    await p.locator('#stage').screenshot({ path: shot, timeout: SHOT_MS });
    r.ink = await p.evaluate(async () => {
      const cv = document.getElementById('stage');
      const g = cv.getContext('webgl2', { preserveDrawingBuffer: true });
      return g ? 1 : 0;                       // presence only; pixels measured below
    });
    r.shot = shot;
    await p.evaluate(() => { document.querySelector('.card').style.visibility = ''; });

    // --- the headline agrees with the table it is drawn from ---
    r.settings = [];
    for (const [ti, pi, ri] of [[2, 1, 26], [0, 0, 10], [5, 4, 4], [7, 5, 20]]) {
      const s = await p.evaluate(([ti, pi, ri]) => {
        const set = (id, v) => {
          const el = document.getElementById(id);
          el.value = String(v);
          el.dispatchEvent(new Event('input', { bubbles: true }));
        };
        set('cThr', ti); set('cPers', pi); set('cRad', ri);
        return new Promise(res => setTimeout(() => res({
          pc: document.getElementById('bigpc').textContent,
          was: document.getElementById('rWas').textContent,
          now: document.getElementById('rNow').textContent,
          lost: document.getElementById('rLost').textContent,
          gained: document.getElementById('rGained').textContent,
          kept: document.getElementById('rKept').textContent,
          rule: document.getElementById('rRule').textContent,
          truth: window.__D.swing[ti][pi].map(a => a[ri]),
        }), 160));
      }, [ti, pi, ri]);
      r.settings.push({ ti, pi, ri, ...s });
    }

    // --- the scrubber and play move time ---
    //
    // Both halves wait for the condition, not for the clock. Under
    // --use-angle=swiftshader one frame of this page is a software
    // rasterisation of every mark, and requestAnimationFrame then arrives in
    // bursts with multi-second stalls between them. Counted here by wrapping
    // rAF before any page script ran: 6 callbacks by t=1s, still 6 at t=3s,
    // 12 at t=6s. The earlier version of these checks slept 220 ms and
    // 1400 ms and then read the value, so the play half failed on every
    // machine without a GPU -- including this repository's CI, where this
    // suite had never once passed. That is a property of the rasteriser, not
    // of the page: given six seconds the page reaches season 11 on its own.
    //
    // The poll interval is given explicitly because Playwright's default
    // polling for waitForFunction is 'raf' -- the very clock that stalls.
    // Polling on rAF to find out whether rAF is running cannot work.
    const POLL = { polling: 250, timeout: 30000 };
    const settle = (fn, arg, fallback) => p.waitForFunction(fn, arg, POLL)
      .then(h => h.jsonValue()).catch(() => fallback);

    r.scrub = await p.evaluate(() => {
      const before = document.getElementById('sparkyear').textContent;
      const el = document.getElementById('cSeason');
      el.value = '20';
      el.dispatchEvent(new Event('input', { bubbles: true }));
      return { before };
    });
    r.scrub.after = await settle(
      b => { const t = document.getElementById('sparkyear').textContent;
             return t !== b ? t : false; },
      r.scrub.before, r.scrub.before);

    r.play = await p.evaluate(() => {
      const el = document.getElementById('cSeason');
      el.value = '0'; el.dispatchEvent(new Event('input', { bubbles: true }));
      const btn = document.getElementById('bPlay');
      btn.click();
      return { a: +el.value, pressed: btn.getAttribute('aria-pressed') };
    });
    r.play.b = await settle(
      a => { const v = +document.getElementById('cSeason').value;
             return v > a ? v : false; },
      r.play.a, r.play.a);
    // leave the page paused so the next step is not racing the animation
    await p.evaluate(() => {
      const btn = document.getElementById('bPlay');
      if (btn.getAttribute('aria-pressed') === 'true') btn.click();
    });
    // Chart text fit, measured here and asserted below with everything else.
    r.fit = await measure(p);
    out.widths[tag] = r;
    await ctx.close();
  }
  return out;
}

function inkOf(file) {
  // measured out of process so the GL back buffer is never read after compositing
  const { execFileSync } = require('child_process');
  const py = `
from PIL import Image
import numpy as np, sys
a=np.asarray(Image.open(sys.argv[1]).convert("RGB")).astype(int)
m=(np.abs(a-np.array([242,239,232])).max(2)>10)[2:-2,2:-2]
H,W=m.shape
ys,xs=np.nonzero(m)
if len(xs)==0: print("0 0 0 1"); sys.exit()
x0,x1,y0,y1=xs.min(),xs.max(),ys.min(),ys.max()
print(m.mean(), (x1-x0+1)/W, (y1-y0+1)/H,
      int(x0<=1 or y0<=1 or x1>=W-2 or y1>=H-2))
`;
  const o = execFileSync('python3', ['-I', '-c', py, file], { encoding: 'utf8' }).trim().split(/\s+/);
  return { ink: +o[0], fillX: +o[1], fillY: +o[2], clipped: o[3] === '1' };
}

function judge(probeOut) {
  const c = {};
  const W = probeOut.widths;
  c.no_console_errors = probeOut.errors.length === 0;
  c.page_started = Object.keys(W).length === probeOut.expectWidths;
  c.no_horizontal_overflow = Object.values(W).every(r => r.overflow <= 0);
  c.mark_count_matches_payload = Object.values(W).every(r => num(r.marks) === probeOut.expectMarks);
  c.object_drawn_and_in_frame = Object.values(W).every(r => {
    const m = inkOf(r.shot);
    r.measured = m;
    return m.ink > 0.06 && !m.clipped && m.fillX > 0.4 && m.fillY > 0.4;
  });
  // the four numbers on the card must be the four in the table, and the two
  // identities between them must hold: was = lost + kept, now = gained + kept
  c.headline_matches_table = Object.values(W).every(r => r.settings.every(s => {
    const [was, now, lost, gained, kept] = s.truth;
    return close(num(s.was), was, 0.06) && close(num(s.now), now, 0.06) &&
           close(num(s.lost), lost, 0.06) && close(num(s.gained), gained, 0.06) &&
           close(num(s.kept), kept, 0.06) &&
           close(was, lost + kept, 0.02) && close(now, gained + kept, 0.02) &&
           (was <= 0 || close(num(s.pc), Math.round(100 * (now - was) / was), 1.01));
  }));
  c.controls_change_the_headline = Object.values(W).every(r => {
    const pcs = new Set(r.settings.map(s => s.pc));
    const rules = new Set(r.settings.map(s => s.rule));
    return pcs.size >= 3 && rules.size === r.settings.length;
  });
  // Split in two, because the one combined check could not say which half
  // had failed, and the two halves fail for unrelated reasons: the scrubber is
  // an input listener and play is an animation loop.
  // The sparkline deliberately hangs these four year labels a few pixels
  // outside its viewBox -- measured at 5.7 px left for "1990" and 2.3 px below
  // for the rest -- and they render because the template sets
  // `#spark{overflow:visible}` at line 113. Chrome's default for a root <svg>
  // is `hidden` (measured, not assumed), so deleting that one declaration cuts
  // all four, which is what chart_text_not_clipped fails on. Nothing asserted
  // that declaration before.
  const SPARK_OVERHANG = ['1990', '2000', '2010', '2020'];
  c.chart_text_not_clipped = Object.values(W).every(r => r.fit.clipped.length === 0);
  // The name AND a bound: a list of names alone excuses a declared label
  // however far it travels, and the box-shrink control below was caught by
  // nothing until this bound existed. Measured overhang is 5.7 px at worst
  // (the "1990" label at 1440 px), so 8 px allows it with headroom.
  const SPARK_OVERHANG_PX = 8;
  c.chart_text_only_declared_labels_outside = Object.values(W).every(r =>
    r.fit.outside.every(o => SPARK_OVERHANG.includes(o.text)
                             && o.px <= SPARK_OVERHANG_PX));
  c.chart_svg_rendered = Object.values(W).every(r => r.fit.svgs.length === 1);
  c.scrub_moves_time = Object.values(W).every(r => r.scrub.before !== r.scrub.after);
  c.play_advances_time = Object.values(W).every(r =>
    r.play.pressed === 'true' && r.play.b > r.play.a);
  return c;
}

const MUTANTS = {
  // The sparkline's four year labels hang a few pixels outside its viewBox on
  // purpose and survive only because the template sets
  // `#spark{...overflow:visible}`. Delete that one declaration and Chrome's
  // default for a root <svg> -- `hidden`, measured -- cuts all four. Nothing
  // asserted that declaration before chart_text_not_clipped existed.
  spark_overflow_clipped: h => h.replace(
    '#spark{display:block;width:100%;height:auto;overflow:visible}',
    '#spark{display:block;width:100%;height:auto}'),
  // And the other half of the pair: the box shrunk under its own contents,
  // which is NOT clipped here (overflow is visible) and so is caught by
  // chart_text_only_declared_labels_outside alone.
  // 560, not 660. At 660 this control was CAUGHT BY NOTHING: every year label
  // sits at user x < 631, so a box 660 wide still contained all of them and
  // the mutation fired into empty space. At 560 the "2020" label hangs about
  // 133 px past the right edge, far outside the 8 px the declared overhang
  // allows.
  spark_box_shrunk: h => h.replace('viewBox="0 0 760 92"', 'viewBox="0 0 560 92"'),
  // the header lies about how many marks the payload holds
  mark_count_halved: h => h.replace(/"marks":(\d+),"stride"/, (m, n) =>
    `"marks":${Math.floor(+n / 2)},"stride"`),
  // one swing entry is inflated, so the card and its own table disagree
  swing_table_corrupted: h => h.replace(/"swing":\[\[\[\[/, '"swing":[[[[9999,'),
  // the season control is disconnected: dragging the scrubber does nothing.
  // Note this leaves the play loop working, because play writes the slider and
  // calls sparkMark itself -- so it is a control for the scrub half only.
  time_frozen: h => h.replace(
    "sSeason.addEventListener('input', () => {",
    "sSeason.addEventListener('input', () => { if (1) return;"),
  // the play loop runs but the clock never advances: the button toggles to
  // Pause, the page redraws, and the season stays where it was. Before this
  // control existed nothing in this file tested the animation loop at all.
  play_does_not_advance: h => h.replace(
    'season += (t - last) / 1000 * 2.2;', 'season += 0;'),
  // relief collapses: the object is a flat sheet with almost no ink
  object_not_drawn: h => h.replace('gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, N);',
    'gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, 1);'),
};

(async () => {
  const html = fs.readFileSync(PAGE, 'utf8');
  const hdr = JSON.parse(fs.readFileSync(path.join(__dirname, 'data', 'marks.json'), 'utf8'));
  // Expose the embedded data so the page's own numbers can be checked against
  // the table they are drawn from. The whole call has to be rewritten, not just
  // its opening: replacing "start(" alone leaves "window.__D={...});" behind,
  // which is a syntax error, and the page then silently never starts.
  const call = /<script>start\((.*)\);<\/script>/s;
  if (!call.test(html)) { console.error('could not find the start() call'); process.exit(2); }
  const basePath = path.join(TMP, 'base.html');
  fs.writeFileSync(basePath, html.replace(call,
    (m, d) => `<script>window.__D=${d};start(window.__D);</script>`));

  const browser = await chromium.launch({ args: GL });
  const base = await probe(browser, basePath, WIDTHS);
  base.expectMarks = hdr.marks; base.expectWidths = WIDTHS.length;
  const bv = judge(base);
  console.log('baseline:', JSON.stringify(bv));
  for (const [t, r] of Object.entries(base.widths))
    console.log(`  ${t}: ink ${r.measured.ink.toFixed(3)} fill ` +
                `${r.measured.fillX.toFixed(2)}x${r.measured.fillY.toFixed(2)} ` +
                `clipped ${r.measured.clipped} overflow ${r.overflow}`);
  if (base.errors.length) console.log('  errors:', base.errors.slice(0, 6));

  let missed = [];
  for (const [name, fn] of Object.entries(MUTANTS)) {
    const f = path.join(TMP, `${name}.html`);
    const src = fs.readFileSync(basePath, 'utf8');
    const mutated = fn(src);
    if (mutated === src) { console.log(`control ${name}: DID NOT APPLY`); missed.push(name); continue; }
    fs.writeFileSync(f, mutated);
    const r = await probe(browser, f, [WIDTHS[0]]);
    r.expectMarks = hdr.marks; r.expectWidths = 1;
    const cv = judge(r);
    const broke = Object.keys(bv).filter(k => bv[k] && !cv[k]);
    const blind = Object.keys(bv).filter(k => bv[k] && cv[k]);
    console.log(`control ${name}: breaks [${broke.join(', ') || 'NOTHING'}];` +
                ` does not break [${blind.join(', ')}]`);
    if (!broke.length) missed.push(name);
  }
  await browser.close();

  const failed = Object.keys(bv).filter(k => !bv[k]);
  console.log('\nbaseline failures:', failed.length ? failed.join(', ') : 'none');
  console.log('controls nothing noticed:', missed.length ? missed.join(', ') : 'none');
  fs.rmSync(TMP, { recursive: true, force: true });
  process.exit(failed.length || missed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

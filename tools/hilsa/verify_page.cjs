#!/usr/bin/env node
/**
 * Checks on the built chapter page, each with a control that must break it.
 *
 * Run: node tools/hilsa/verify_page.cjs [path/to/index.html]
 *
 * Written with four lessons from this repository already applied, because
 * each of them produced a test suite that looked green and proved nothing:
 *
 *  - Wait for the condition, not the clock. Under --use-angle=swiftshader a
 *    frame of this page is a software rasterisation of every mark, and
 *    requestAnimationFrame then arrives in bursts with multi-second stalls.
 *    Every wait here is a waitForFunction with an explicit poll interval,
 *    because Playwright's default polling is 'raf' -- the clock that stalls.
 *  - A test that compares whole screenshots is almost always vacuous: the
 *    overlays change, the easing never arrives. Overlays are hidden, the
 *    camera is never touched, reduced motion is on so nothing autoplays, and
 *    there is a check that the SAME state twice gives the SAME picture. That
 *    one check is what makes the others mean anything.
 *  - The page cannot honestly measure itself. The ink is measured out of
 *    process from a PNG.
 *  - A harness writing to a fixed temp path is a race. This one uses a
 *    directory unique to the run.
 */
const { chromium } = require('playwright');
const fs = require('fs');
const { measure } = require('../chartfit.cjs');
const os = require('os');
const path = require('path');

const PAGE = process.argv[2] ||
  path.join(__dirname, '..', '..', 'chapters', 'hilsa', 'index.html');
const WIDTHS = [[1440, 960, 'desktop'], [760, 900, 'tablet'], [390, 844, 'phone']];
const GL = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'];
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'hilsa-verify-'));
const POLL = { polling: 250, timeout: 30000 };

const num = s => parseFloat(String(s).replace(/−/g, '-').replace(/[\s,%]/g, ''));


// 1 March (day 60) four reaches are closed; 1 June (day 152) none is; 1 December
// (day 335) only the Andharmanik is.
const DAYS = [60, 152, 335];

// Playwright's default screenshot timeout is 30 s. On a runner with no GPU
// every frame is a software rasterisation of tens of thousands of instanced
// marks, and a screenshot waits for a stable frame, so 30 s is a coin toss
// rather than a limit: this is what turned `main` red on 7 December 2026 with
// no defect in the page at all. Every screenshot here carries an explicit,
// generous timeout for that reason -- the job's own timeout-minutes is the
// real backstop.
const SHOT_MS = 120000;

async function settle(p, fn, arg, fallback) {
  return p.waitForFunction(fn, arg, POLL).then(h => h.jsonValue()).catch(() => fallback);
}

async function shoot(p, file) {
  await p.evaluate(() => {
    document.querySelector('.card').style.visibility = 'hidden';
    document.getElementById('nogl').style.visibility = 'hidden';
  });
  await p.locator('#stage').screenshot({ path: file, timeout: SHOT_MS });
  await p.evaluate(() => {
    document.querySelector('.card').style.visibility = '';
    document.getElementById('nogl').style.visibility = '';
  });
}

async function setDay(p, d) {
  await p.evaluate(day => {
    const el = document.getElementById('cDay');
    el.value = String(day);
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }, d);
  await settle(p, d => document.getElementById('cDay').value === String(d) ? 1 : false,
               d, 0);
  // one painted frame after the change
  await p.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))
    .catch(() => {});
}

async function probe(browser, file, widths) {
  const out = { errors: [], widths: {} };
  for (const [w, h, tag] of (widths || WIDTHS)) {
    const ctx = await browser.newContext({
      viewport: { width: w, height: h }, deviceScaleFactor: 1,
      reducedMotion: 'reduce',           // nothing autoplays; the camera is still
    });
    const p = await ctx.newPage();
    p.on('console', m => { if (m.type() === 'error') out.errors.push(`${tag}: ${m.text()}`); });
    p.on('pageerror', e => out.errors.push(`${tag}: PAGEERROR ${e.message}`));
    await p.goto('file://' + path.resolve(file), { waitUntil: 'load', timeout: 180000 });
    const ok = await settle(p, () => (window.__D && document.getElementById('marksn')
      && document.getElementById('marksn').textContent !== '—') ? 1 : false, null, 0);
    const r = { tag };
    if (!ok) { out.errors.push(`${tag}: page did not start`); await ctx.close(); continue; }

    r.overflow = await p.evaluate(() =>
      document.documentElement.scrollWidth - document.documentElement.clientWidth);
    r.marks = await p.evaluate(() => document.getElementById('marksn').textContent);

    // --- the card against the calendar it is drawn from ---
    r.days = [];
    for (const d of DAYS) {
      await setDay(p, d);
      r.days.push(await p.evaluate(day => ({
        day,
        n: document.getElementById('bignum').textContent,
        which: document.getElementById('rWhich').textContent,
        area: document.getElementById('rArea').textContent,
        truthN: window.__D.calendar.per_day[day - 1],
        truthNames: window.__D.sanctuaries
          .filter(s => s.closed_doy.includes(day)).map(s => s.name),
      }), d));
    }

    // --- pictures: a closed day, an open day, and the closed day again ---
    await setDay(p, DAYS[0]);
    const a1 = path.join(TMP, `${tag}-closed-a.png`); await shoot(p, a1);
    await setDay(p, DAYS[1]);
    const b1 = path.join(TMP, `${tag}-open.png`); await shoot(p, b1);
    await setDay(p, DAYS[0]);
    const a2 = path.join(TMP, `${tag}-closed-b.png`); await shoot(p, a2);
    r.shots = { closedA: a1, open: b1, closedB: a2 };

    // --- the corridor slider moves both the number and the picture ---
    r.corridor = [];
    for (const i of [0, 3]) {
      await p.evaluate(ix => {
        const el = document.getElementById('cRadius');
        el.value = String(ix);
        el.dispatchEvent(new Event('input', { bubbles: true }));
      }, i);
      await settle(p, ix => document.getElementById('cRadius').value === String(ix) ? 1 : false, i, 0);
      const f = path.join(TMP, `${tag}-rad${i}.png`); await shoot(p, f);
      r.corridor.push({ i, total: await p.evaluate(() =>
        document.getElementById('rTotal').textContent), shot: f });
    }
    await p.evaluate(() => {
      const el = document.getElementById('cRadius');
      el.value = '1'; el.dispatchEvent(new Event('input', { bubbles: true }));
    });

    // --- the scrubber and play move time ---
    r.scrub = await p.evaluate(() => {
      const before = document.getElementById('rDate').textContent;
      const el = document.getElementById('cDay');
      el.value = '200'; el.dispatchEvent(new Event('input', { bubbles: true }));
      return { before };
    });
    r.scrub.after = await settle(p, b => {
      const t = document.getElementById('rDate').textContent;
      return t !== b ? t : false;
    }, r.scrub.before, r.scrub.before);

    r.play = await p.evaluate(() => {
      const el = document.getElementById('cDay');
      el.value = '1'; el.dispatchEvent(new Event('input', { bubbles: true }));
      const btn = document.getElementById('bPlay');
      btn.click();
      return { a: +el.value, pressed: btn.getAttribute('aria-pressed') };
    });
    r.play.b = await settle(p, a => {
      const v = +document.getElementById('cDay').value;
      return v > a ? v : false;
    }, r.play.a, r.play.a);
    await p.evaluate(() => {
      const b = document.getElementById('bPlay');
      if (b.getAttribute('aria-pressed') === 'true') b.click();
    });

    r.fit = await measure(p);
    out.widths[tag] = r;
    await ctx.close();
  }
  return out;
}

// --- pixels, measured out of process -----------------------------------
const PY = `
from PIL import Image
import numpy as np, sys
def arr(p): return np.asarray(Image.open(p).convert("RGB")).astype(int)
a = arr(sys.argv[1])
m = (np.abs(a - np.array([242,240,232])).max(2) > 10)[2:-2,2:-2]
H,W = m.shape
ys,xs = np.nonzero(m)
if len(xs)==0:
    print("0 0 0 1", end="")
else:
    x0,x1,y0,y1 = xs.min(),xs.max(),ys.min(),ys.max()
    print(m.mean(), (x1-x0+1)/W, (y1-y0+1)/H,
          int(x0<=1 or y0<=1 or x1>=W-2 or y1>=H-2), end="")
if len(sys.argv) > 2:
    b = arr(sys.argv[2])
    if b.shape != a.shape: print(" 1.0", end="")
    else: print(" %.8f" % ((np.abs(a-b).max(2) > 8).mean()), end="")
`;
function px(file, other) {
  const { execFileSync } = require('child_process');
  const args = ['-I', '-c', PY, file].concat(other ? [other] : []);
  const o = execFileSync('python3', args, { encoding: 'utf8' }).trim().split(/\s+/);
  return { ink: +o[0], fillX: +o[1], fillY: +o[2], clipped: o[3] === '1',
           diff: o.length > 4 ? +o[4] : null };
}

function judge(o) {
  const c = {};
  const W = o.widths;
  // map(...).every, not every(...): Array.every short-circuits, so the first
  // failing width left the other two without their measurements and the
  // report crashed trying to print them. A check should measure every width
  // whether or not the first one passed.
  const every = f => Object.values(W).map(f).every(Boolean);
  c.no_console_errors = o.errors.length === 0;
  c.page_started = Object.keys(W).length === o.expectWidths;
  // This chapter has NO chart SVG at all -- measured across five cases, not
  // assumed -- so a copied text-fit check here would be a check that cannot
  // fail. What is worth asserting is the zero itself: if a chart is ever added
  // to this page, this goes red and whoever added it has to add the fit checks
  // (tools/chartfit.cjs) with it.
  c.page_has_no_chart_svg = every(r => r.fit.svgs.length === 0);
  c.no_horizontal_overflow = every(r => r.overflow <= 0);
  c.mark_count_matches_payload = every(r => num(r.marks) === o.expectMarks);
  c.object_drawn_and_in_frame = every(r => {
    const m = px(r.shots.closedA);
    r.measured = m;
    return m.ink > 0.012 && !m.clipped && m.fillX > 0.25 && m.fillY > 0.4;
  });
  c.card_matches_calendar = every(r => r.days.every(d =>
    num(d.n) === d.truthN &&
    (d.truthN === 0 ? /No hilsa sanctuary is closed/.test(d.which)
                    : d.truthNames.every(nm => d.which.includes(nm)))));
  // A closed day and an open day must not look the same, and the same day
  // twice must. Without the second half the first proves nothing, because
  // two renders of one state already differ.
  c.same_state_twice_is_the_same_picture = every(r =>
    (r.sameDiff = px(r.shots.closedA, r.shots.closedB).diff) < 0.004);
  c.closed_reaches_stand_up = every(r =>
    (r.dayDiff = px(r.shots.closedA, r.shots.open).diff) > 0.008);
  c.corridor_changes_number_and_picture = every(r => {
    const [a, b] = r.corridor;
    r.corridorDiff = px(a.shot, b.shot).diff;
    return num(b.total) > num(a.total) * 1.5 && r.corridorDiff > 0.01;
  });
  c.scrub_moves_time = every(r => r.scrub.before !== r.scrub.after);
  c.play_advances_time = every(r => r.play.pressed === 'true' && r.play.b > r.play.a);
  return c;
}

const MUTANTS = {
  // page_has_no_chart_svg asserts this page has no chart SVG; the control
  // gives it one, so the assertion is a tripwire and not a sentence.
  chart_svg_added: h => h.replace('</body>',
    '<svg viewBox="0 0 20 10"><text x="2" y="8">x</text></svg></body>'),
  mark_count_halved: h => h.replace(/"marks":(\d+),"thresholds"/, (m, n) =>
    `"marks":${Math.floor(+n / 2)},"thresholds"`),
  // The day-by-day calendar no longer matches the windows the card computes
  // from. This is the control that proves card_matches_calendar compares the
  // card against the DATA rather than computing the same thing twice.
  //
  // The first version of this mutant changed only the first day of the array.
  // The suite probes days 60, 152 and 335, so it changed a day nobody looked
  // at and broke nothing -- a control that fires into empty space says as
  // little as a check that cannot fail.
  calendar_corrupted: h => h.replace(/"per_day":\[[0-9,]+\]/,
    () => '"per_day":[' + new Array(400).fill(0).join(',') + ']'),
  // the day control is disconnected
  time_frozen: h => h.replace("sDay.addEventListener('input', () => {",
                              "sDay.addEventListener('input', () => { if (1) return;"),
  // play runs but the clock never advances
  play_does_not_advance: h => h.replace('day += dt * 42;', 'day += 0;'),
  // nothing is drawn
  object_not_drawn: h => h.replace(
    'gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, N);',
    'gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, 1);'),
  // every reach stands up all year: height stops meaning "in force today"
  always_in_force: h => h.replace('float lit = inCorridor ? uLit[sid] : 0.0;',
                                  'float lit = inCorridor ? 1.0 : 0.0;'),
  // the corridor slider is ignored by the shader
  corridor_ignored: h => h.replace('aRad <= uRadIdx + 0.5', 'aRad <= 99.0'),
};

(async () => {
  const html = fs.readFileSync(PAGE, 'utf8');
  const hdr = JSON.parse(fs.readFileSync(path.join(__dirname, 'data', 'hilsa.json'), 'utf8'));
  // Expose the payload so the page's own numbers can be checked against the
  // table they are drawn from. The whole call is rewritten, not just its
  // opening: replacing `start(` alone leaves the closing paren behind and the
  // page then silently never starts.
  const call = /<script>start\((\{.*\}), "([A-Za-z0-9+/=]*)"\);<\/script>/s;
  if (!call.test(html)) { console.error('could not find the start() call'); process.exit(2); }
  const basePath = path.join(TMP, 'base.html');
  fs.writeFileSync(basePath, html.replace(call,
    (m, d, b) => `<script>window.__D=${d};start(window.__D, "${b}");</script>`));

  const browser = await chromium.launch({ args: GL });
  const base = await probe(browser, basePath, WIDTHS);
  base.expectMarks = hdr.marks; base.expectWidths = WIDTHS.length;
  const bv = judge(base);
  console.log('baseline:', JSON.stringify(bv));
  const f4 = v => (typeof v === 'number' ? v.toFixed(4) : '--');
  for (const [t, r] of Object.entries(base.widths))
    console.log(`  ${t}: ink ${f4(r.measured && r.measured.ink)} fill ` +
                `${f4(r.measured && r.measured.fillX)}x${f4(r.measured && r.measured.fillY)} ` +
                `clipped ${r.measured && r.measured.clipped} overflow ${r.overflow} ` +
                `same ${f4(r.sameDiff)} day ${f4(r.dayDiff)} ` +
                `corridor ${f4(r.corridorDiff)}`);
  if (base.errors.length) console.log('  errors:', base.errors.slice(0, 6));

  const missed = [];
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

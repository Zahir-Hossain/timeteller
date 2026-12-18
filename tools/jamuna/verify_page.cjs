/*
 * Checks the two sections tools/jamuna/build_page.py adds to chapter one.
 *
 *   node tools/jamuna/verify_page.cjs            # checks at three widths
 *   node tools/jamuna/verify_page.cjs --controls # break the page five ways
 *
 * THREE WIDTHS, not two. This repository has found four layout defects that
 * were each visible at exactly one width, and a legend clipped out of a figure
 * entirely between 561 and 720 px that passed at both 390 and 1440.
 *
 * WAITS. Nothing here sleeps on a clock. The page has no WebGL and no
 * animation in these sections, so the only wait is for fonts and layout, and
 * that is waited for as a condition.
 *
 * THE CHECK THAT MATTERS IS D1. It parses the numbers out of the rendered page
 * and compares them with data/when.json, so the prose and the measurement
 * cannot drift apart. Every other check here would pass on a page quoting
 * invented figures.
 */
const fs = require('fs');
const { emitChecks } = require('../chartfit.cjs');
const os = require('os');
const path = require('path');

let chromium;
try { ({ chromium } = require('playwright')); }
catch (e) {
  // Fallback only, and only for the one sandbox that has this path. A
  // committed file must never REQUIRE it: tools/chars/verify_page.cjs did and
  // died with MODULE_NOT_FOUND on its first CI run.
  ({ chromium } = require('module').createRequire('/opt/npm-tools/x.js')('playwright'));
}

const ROOT = path.resolve(__dirname, '..', '..');
const PAGE = path.join(ROOT, 'chapters', 'jamuna', 'index.html');
const DATA = JSON.parse(fs.readFileSync(path.join(__dirname, 'data', 'when.json'), 'utf8'));
const WIDTHS = [[1440, 1100], [720, 1000], [390, 844]];
const SHOT_MS = 120000;   // not Playwright's 30 s default; a GPU-less runner misses it

const out = [];
const chk = (n, ok, d) => { out.push([n, !!ok, d || '']); return !!ok; };

function num(s) { return parseFloat(String(s).replace(/[,\s]/g, '').replace(/[^\d.+-]/g, '')); }

async function checkPage(file) {
  out.length = 0;
  const browser = await chromium.launch({ args: ['--use-angle=swiftshader'] });
  const errors = [];
  for (const [w, h] of WIDTHS) {
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    page.on('pageerror', e => errors.push(`${w}px pageerror: ${e.message}`));
    page.on('console', m => { if (m.type() === 'error') errors.push(`${w}px console: ${m.text()}`); });
    await page.goto('file://' + file);
    await page.waitForFunction(() => document.fonts && document.fonts.status === 'loaded',
      null, { timeout: 30000, polling: 250 }).catch(() => {});
    await page.waitForFunction(() =>
      document.querySelectorAll('.chart svg').length >= 4, null,
      { timeout: 30000, polling: 250 }).catch(() => {});

    const r = await page.evaluate(() => {
      const secs = [...document.querySelectorAll('section')];
      const find = t => secs.find(s => s.querySelector('h2')?.textContent.includes(t));
      const when = find('When it moved'), frag = find('one day of difference');
      // Null-safe on purpose: a control that DELETES a variant must be caught
      // by A2, not crash the harness inside page.evaluate. It did exactly that
      // once, and a control that crashes the suite reports nothing at all.
      const vis = el => { if (!el) return false;
        const b = el.getBoundingClientRect();
        return b.width > 0 && b.height > 0 && getComputedStyle(el).display !== 'none'; };
      const charts = [...document.querySelectorAll('.chart')];
      const shown = charts.map(c => ({
        wide: vis(c.querySelector('.wide')), narrow: vis(c.querySelector('.narrow')),
        overflow: Math.round(
          [...c.querySelectorAll('svg')].filter(vis)
            .reduce((m, s) => Math.max(m, s.getBoundingClientRect().right
              - c.getBoundingClientRect().right), -999)),
        aria: [...c.querySelectorAll('svg')].map(s => (s.getAttribute('aria-label') || '').length),
      }));
      const svgDots = charts.map(c => {
        const v = [...c.querySelectorAll('svg')].find(vis);
        return v ? v.querySelectorAll('circle').length : -1;
      });
      const variants = charts.map(c => ({ wide: !!c.querySelector('.wide'),
                                          narrow: !!c.querySelector('.narrow') }));
      // Contrast, over the WHOLE page, not just the new sections. The token
      // that failed here (--ink-faint) carries every table header, caption and
      // chart axis label on this page, so an audit scoped to the new blocks
      // would have passed once the new blocks alone were fixed and left seven
      // pre-existing failures in place. tools/contrast.cjs audits the product's
      // top-level page only; this chapter was never covered.
      const lum = c => { const t = c.map(v => { v /= 255;
        return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
        return 0.2126 * t[0] + 0.7152 * t[1] + 0.0722 * t[2]; };
      const rgb = s => (s.match(/\d+(\.\d+)?/g) || [0, 0, 0]).slice(0, 3).map(Number);
      const bgOf = el => { let n = el; while (n) {
        const b = getComputedStyle(n).backgroundColor;
        if (b && !/rgba\(0, 0, 0, 0\)|transparent/.test(b)) return rgb(b);
        n = n.parentElement; } return [0, 0, 0]; };
      const cr = (a, b) => { const l1 = lum(a), l2 = lum(b);
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
      const belowAA = [];
      document.querySelectorAll('.wrap *').forEach(el => {
        const t = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
        if (!t.length) return;
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden') return;
        const fs = parseFloat(cs.fontSize), fw = parseInt(cs.fontWeight) || 400;
        const need = (fs >= 24 || (fs >= 18.66 && fw >= 700)) ? 3 : 4.5;
        const r = cr(rgb(cs.color), bgOf(el));
        if (r < need) belowAA.push(`${el.tagName} ${fs}px ${r.toFixed(2)}<${need} `
          + `"${t[0].textContent.trim().slice(0, 30)}"`);
      });
      const tbl = frag ? frag.querySelector('table') : null;
      const figs = [...document.querySelectorAll('.fig')].map(f => ({
        b: f.querySelector('b').textContent.trim(),
        s: f.querySelector('small').textContent.trim() }));
      return {
        hasWhen: !!when, hasFrag: !!frag,
        whenText: when ? when.textContent.replace(/\s+/g, ' ') : '',
        fragText: frag ? frag.textContent.replace(/\s+/g, ' ') : '',
        bodyText: document.body.textContent.replace(/\s+/g, ' '),
        shown, svgDots, figs, variants, belowAA,
        tblRows: tbl ? tbl.querySelectorAll('tbody tr').length : -1,
        tblCols: tbl ? tbl.querySelectorAll('thead th').length : -1,
        scrollX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      };
    });

    const tag = `@${w}px`;
    chk(`A1 ${tag} both new sections are present`, r.hasWhen && r.hasFrag);
    chk(`A2 ${tag} both chart renderings exist and exactly one is visible`,
      r.shown.length === 2
      && r.variants.every(v => v.wide && v.narrow)
      && r.shown.every(s => s.wide !== s.narrow),
      `present ${JSON.stringify(r.variants.map(v => [v.wide, v.narrow]))}, `
      + `visible ${JSON.stringify(r.shown.map(s => [s.wide, s.narrow]))}`);
    chk(`A3 ${tag} the visible chart is the right one for this width`,
      r.shown.every(s => (w <= 560 ? s.narrow : s.wide)), `w=${w}`);
    chk(`A4 ${tag} no chart overflows its card`,
      r.shown.every(s => s.overflow <= 1), JSON.stringify(r.shown.map(s => s.overflow)));
    chk(`A5 ${tag} every chart carries a non-trivial text alternative`,
      r.shown.every(s => s.aria.every(n => n > 80)), JSON.stringify(r.shown.map(s => s.aria)));
    chk(`A6 ${tag} the page does not scroll sideways`, r.scrollX <= 1, `${r.scrollX}px`);
    chk(`A7 ${tag} survival chart draws one point per measured season`,
      r.svgDots[0] === DATA.years_measured.length,
      `${r.svgDots[0]} vs ${DATA.years_measured.length}`);
    chk(`A8 ${tag} bank chart draws one marker per reading`,
      r.svgDots[1] === DATA.cross_sensor.rows.length + 1,
      `${r.svgDots[1]} vs ${DATA.cross_sensor.rows.length + 1}`);
    chk(`C1 ${tag} every text node on the page meets WCAG AA`,
      r.belowAA.length === 0, r.belowAA.slice(0, 4).join(' | '));
    chk(`A9 ${tag} the fragility table has four readings in five columns`,
      r.tblRows === 4 && r.tblCols === 5, `${r.tblRows} rows, ${r.tblCols} cols`);

    if (w === WIDTHS[0][0]) {
      const sat = DATA.saturation, by = {};
      sat.by_year.forEach(p => { by[p.year] = p; });
      const cs = DATA.cross_sensor;

      chk('B1 the contested bank figure is no longer a headline figure',
        !r.figs.some(f => f.b === '1.4 km' && /westward move of the east bank/.test(f.s)),
        JSON.stringify(r.figs.map(f => f.b)));
      chk('B2 the headline figure is the saturation finding',
        r.figs.some(f => f.b === `half by ${sat.half_gone_by}`),
        JSON.stringify(r.figs.map(f => f.b)));
      chk('B3 the belt-width figure is marked as sensor-dependent',
        r.figs.some(f => /6.6/.test(f.b) && /one of the two satellites/.test(f.s)));
      chk('B4 the sentence the chapter outgrew is gone',
        !/nothing here says when it moved/.test(r.bodyText));
      chk('B5 the original figure is kept and explained, not deleted',
        /used to report the east bank/.test(r.fragText)
        && /1.4\s*km west/.test(r.fragText));

      // D1: the page's numbers must come from the measurement.
      const want = [
        ['half-gone year', String(sat.half_gone_by), r.whenText],
        ['loss by 1994', `${Math.round(by[1994].share_of_total_loss * 100)}%`, r.whenText],
        ['churn median', `${Math.round(DATA.churn.median_iou * 100)}%`, r.whenText],
        ['seasons', String(DATA.years_measured.length), r.whenText],
        ['bank span km', (cs.d_east_span_m / 1000).toFixed(1), r.fragText],
        ['area agreement', `${Math.round(cs.rows[0].iou_vs_landsat_same_week * 100)}%`, r.fragText],
      ];
      for (const [name, v, hay] of want) {
        chk(`D1 ${name} on the page matches when.json`, hay.includes(v), `looked for "${v}"`);
      }
      // and the table's own numbers
      const lsKm2 = DATA.cross_sensor.landsat_2026.river_km2.toFixed(1);
      chk('D2 the table quotes the measured Landsat channel area',
        r.fragText.includes(lsKm2), `looked for ${lsKm2}`);
      chk('D3 the overlap quoted still matches the measurement',
        r.bodyText.includes(`${(DATA.overlap_1988_2026.share_of_union * 100).toFixed(1)}%`)
        || r.fragText.includes(`${Math.round(DATA.overlap_1988_2026.share_of_union * 100)}%`),
        'overlap');
    }
    // Chart text fit. Chapter one shows two of its four chart variants at any
    // width -- the media query that chapter nine is missing works here -- and
    // nothing on this page clips, so P31 is the half of the pair that is armed.
    await emitChecks(page, String(w), chk, { svgs: 2, allowOutside: [] });
    await page.close();
  }
  await browser.close();
  chk('A0 no console or page errors at any width', errors.length === 0,
    errors.slice(0, 3).join(' | '));
  return out.map(x => x.slice());
}

const CONTROLS = {
  chart_box_shrunk: [
    'the wide survival chart\'s box shrunk by 98 units under its own labels',
    // Nothing on this page clips, so the labels are PAINTED outside rather
    // than cut and P30 cannot see this. P31 is the only check that can, which
    // is the whole reason the pair exists.
    h => h.replace('viewBox="0 0 618 300"', 'viewBox="0 0 520 300"')],
  numbers_scrambled: [
    'every number in the two new sections multiplied by seven',
    h => h.replace(/<!-- BEGIN when-section -->[\s\S]*?<!-- END fragility-section -->/,
      m => m.replace(/>(\s*)(\d+(?:\.\d+)?)(%|\b)/g,
        (s, sp, n, suf) => `>${sp}${(parseFloat(n) * 7).toFixed(0)}${suf}`))],
  narrow_variant_removed: [
    'the phone rendering of each chart deleted',
    h => h.replace(/<div class="narrow">[\s\S]*?<\/div>/g, '')],
  media_query_dropped: [
    'the media query that swaps the two renderings removed',
    h => h.replace(/@media \(max-width:560px\)\{\.chart\{padding:12px 8px 8px\}[\s\S]*?\}\}/, '')],
  survival_points_halved: [
    'half the points dropped from the survival chart',
    h => h.replace(/<!-- BEGIN when-section -->[\s\S]*?<!-- END when-section -->/,
      m => { let i = 0; return m.replace(/<circle [^>]*\/>/g, s => (i++ % 2 ? '' : s)); })],
  contrast_token_reverted: [
    'the --ink-faint token put back to the value that fails WCAG AA',
    // Matched by pattern, not by the literal current value. The first version
    // of this control hard-coded the hex the token had when it was written;
    // the token was then tuned again and the mutation silently matched
    // nothing. The harness caught it -- it reports a control whose mutation
    // changes no bytes as dead -- but only on the runner, because the control
    // was added and `--controls` was never re-run locally before pushing.
    h => h.replace(/--ink-faint:#[0-9a-fA-F]{6}/, '--ink-faint:#5f5a52')],
  old_headline_restored: [
    'the contested bank figure put back as a headline figure',
    h => h.replace(/<div class="fig"><b>half by \d+<\/b><small>[\s\S]*?<\/small><\/div>/,
      '<div class="fig"><b>1.4 km</b><small>median westward move of the east bank in 38 years, about 36 m a year.</small></div>')],
};

(async () => {
  const base = await checkPage(PAGE);
  const passed = new Set(base.filter(c => c[1]).map(c => c[0]));
  console.log(`${base.length} page checks`);
  for (const [n, ok, d] of base) console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${n}${d ? `   [${d}]` : ''}`);
  const nfail = base.filter(c => !c[1]).length;
  console.log(`\n${base.length} checks, ${base.length - nfail} passed, ${nfail} failed`);
  if (!process.argv.includes('--controls')) process.exit(nfail ? 1 : 0);
  if (nfail) { console.log('\nbaseline is red; controls mean nothing until it is green'); process.exit(1); }

  console.log('\nnegative controls -- each writes a mutated page to its own path');
  const src = fs.readFileSync(PAGE, 'utf8');
  const dead = [];
  for (const [name, [what, mutate]] of Object.entries(CONTROLS)) {
    // Unique per process AND per call: a harness writing to one fixed temp
    // path made a baseline run and a control run serve each other's HTML in
    // this repository once, and the failures looked exactly like real defects.
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), `jamuna-${process.pid}-`));
    const f = path.join(dir, 'index.html');
    const mutated = mutate(src);
    if (mutated === src) { dead.push(name); console.log(`\n  ${name}: ${what}\n    MUTATION CHANGED NOTHING -- the control never fired`); continue; }
    fs.writeFileSync(f, mutated);
    let after;
    try { after = await checkPage(f); }
    catch (e) {
      dead.push(name);
      console.log(`\n  ${name}: ${what}\n    THE SUITE CRASHED on this control `
        + `(${e.message.split('\n')[0]}) -- a crash is not a catch`);
      fs.rmSync(dir, { recursive: true, force: true });
      continue;
    }
    const short = n => n.split(' ').slice(0, 2).join(' ');
    const broke = after.filter(c => !c[1] && passed.has(c[0])).map(c => c[0]);
    console.log(`\n  ${name}: ${what}`);
    if (broke.length) {
      const survived = [...passed].filter(n => !broke.includes(n));
      console.log(`    caught by ${broke.length}: ${[...new Set(broke.map(short))].join(', ')}`);
      console.log(`    does NOT fail ${survived.length}: `
        + `${[...new Set(survived.map(short))].join(', ')}`);
    } else { dead.push(name); console.log('    CAUGHT BY NOTHING'); }
    fs.rmSync(dir, { recursive: true, force: true });
  }
  console.log();
  if (dead.length) { console.log(`${dead.length} control(s) caught by nothing: ${dead.join(', ')}`); process.exit(1); }
  console.log(`all ${Object.keys(CONTROLS).length} controls caught`);
})();

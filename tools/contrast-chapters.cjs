/**
 * WCAG AA contrast audit for every chapter page, at three widths.
 *
 * WHY THIS EXISTS SEPARATELY FROM `contrast.cjs`. That tool audits the
 * product's top-level page only. On 9 December chapter one turned out to have
 * 15 text nodes below AA, seven of them pre-existing, and nothing had ever
 * looked at the other six chapters. A single ink token can carry every caption,
 * table header and axis label on a page, so an audit scoped to whatever is new
 * passes while the page as a whole fails.
 *
 * The colour maths lives in `contrast-lib.cjs`, shared with `contrast.cjs`.
 * Writing this tool is what exposed the bug in it: see that file's header.
 *
 * Usage: node tools/contrast-chapters.cjs [chapter ...]
 *        node tools/contrast-chapters.cjs --controls
 *
 * `--controls` mutates the pages and the auditor itself, in a child process per
 * control, and reports which controls the audit notices. Two of them matter:
 * reverting a chapter's ink token must be caught, and reverting the background
 * resolution in `contrast-lib.cjs` must be caught too -- that bug passed on a
 * dark page for weeks, so a check that cannot see it is not evidence.
 */
const { chromium } = require('playwright');
const { AUDIT } = require('./contrast-lib.cjs');
const http = require('http'), fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..');
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json' };

function serve(dir) {
  return new Promise((r) => {
    const s = http.createServer((q, p) => {
      const f = path.join(dir, q.url.split('?')[0]);
      fs.readFile(f, (e, b) => {
        if (e) { p.statusCode = 404; p.end('x'); return; }
        p.setHeader('Content-Type', TYPES[path.extname(f)] || 'application/octet-stream');
        p.end(b);
      });
    });
    s.listen(0, '127.0.0.1', () => r({ server: s, port: s.address().port }));
  });
}

/** Each control: a label, a file, and a find/replace that undoes one fix. */
const CONTROLS = [
  {
    name: 'ink_faint_reverted (chars)',
    file: 'chapters/chars/index.html',
    find: '--ink-faint:#646c69',
    repl: '--ink-faint:#8d9390',
    pages: ['chars'],
  },
  {
    name: 'inline_colour_reverted (dhaka-water)',
    file: 'chapters/dhaka-water/index.html',
    find: 'style="color:var(--ink-faint)"',
    repl: 'style="color:#8d9390"',
    pages: ['dhaka-water'],
  },
  {
    // This control MUST run against a PALE page. Run against the dark `guests`
    // chapter it is noticed by nothing, because a wrongly-black background is
    // approximately the right answer on a dark page and every ratio comes out
    // roughly right. That is exactly why the bug survived in `contrast.cjs` for
    // weeks: the only page it audited was dark. Measured on 10 December --
    // caught on `chars`, invisible on `guests`.
    //
    // The mutation has to land on the REGEX branch. A transparent element
    // computes to the string "rgba(0, 0, 0, 0)", never the keyword
    // "transparent", so mutating the keyword branch changes nothing and the
    // control reports a clean run -- which it did, twice, before this comment.
    name: 'background_resolution_reverted (the original bug, on a pale page)',
    file: 'tools/contrast-lib.cjs',
    find: '      return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];',
    repl: '      return [p[0], p[1], p[2], 1];',
    pages: ['chars'],
  },
];

async function runControls() {
  const { execFileSync } = require('child_process');
  const fail = (args) => {
    try {
      const out = execFileSync(process.execPath, [__filename, ...args], { cwd: ROOT, encoding: 'utf8' });
      return { code: 0, out };
    } catch (e) { return { code: e.status ?? 1, out: (e.stdout || '') + (e.stderr || '') }; }
  };
  const base = fail(['chars', 'dhaka-water', 'guests']);
  console.log(`baseline: exit ${base.code} — ${base.code === 0 ? 'clean' : 'ALREADY FAILING, controls are meaningless'}`);
  if (base.code !== 0) { console.log(base.out); process.exit(2); }
  const filter = process.argv.find((a) => a.startsWith('--only='));
  const chosen = filter ? CONTROLS.filter((c) => c.name.includes(filter.slice(7))) : CONTROLS;
  let missed = 0;
  for (const c of chosen) {
    const abs = path.join(ROOT, c.file);
    const orig = fs.readFileSync(abs, 'utf8');
    if (!orig.includes(c.find)) { console.log(`${c.name}: MUTATION DID NOT APPLY — dead control`); missed++; continue; }
    fs.writeFileSync(abs, orig.replace(c.find, c.repl));
    const r = fail(c.pages);
    fs.writeFileSync(abs, orig);
    const n = (r.out.match(/below AA/g) || []).length;
    const totals = /TOTAL: (\d+) contrast failures/.exec(r.out);
    if (r.code === 0) { console.log(`${c.name}: NOTICED BY NOTHING — the audit cannot see this`); missed++; }
    else console.log(`${c.name}: caught — exit ${r.code}, ${totals ? totals[1] : '?'} failures reported over ${n} page/width runs`);
  }
  console.log(missed ? `\n${missed} control(s) not caught` : '\nevery control caught');
  process.exit(missed ? 1 : 0);
}

(async () => {
  const only = process.argv.slice(2).filter((a) => a !== '--controls' && !a.startsWith('--only='));
  if (process.argv.includes('--controls')) return runControls();
  const chapters = (only.length ? only : fs.readdirSync(path.join(ROOT,'chapters')))
    .filter((c) => fs.existsSync(path.join(ROOT,'chapters',c,'index.html')));
  const { server, port } = await serve(ROOT);
  const br = await chromium.launch();
  let bad = 0, thin = 0;
  const WIDTHS = [[1440,1000,'1440'],[834,1112,'834'],[390,844,'390']];
  // Overridable so a negative control can force the wait to time out and
  // check that a timed-out wait is reported rather than swallowed.
  const WAIT_TIMEOUT_MS = Number(process.env.WAIT_TIMEOUT_MS || 60000);
  const WAIT_STABLE_TICKS = Number(process.env.WAIT_STABLE_TICKS || 3);
  for (const ch of chapters) {
    for (const [w,h,tag] of WIDTHS) {
      const ctx = await br.newContext({ viewport:{width:w,height:h}, deviceScaleFactor:1 });
      // reducedMotion, because from 29 December these pages ANIMATE on load.
      // A contrast audit of a moving page measures whichever frame it caught:
      // the first run of this tool after autoplay landed reported a failure on
      // the lights page that the same page did not have a moment earlier, and
      // the CSS was byte-identical. Contrast is a static property; measure it
      // in the one state that is determinate.
      const pg = await ctx.newPage({ reducedMotion: 'reduce' });
      // Everything the pages need is embedded; block the rest so the audit does
      // not depend on a third party being up.
      await pg.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
      await pg.goto(`http://127.0.0.1:${port}/chapters/${ch}/index.html`, { waitUntil:'domcontentloaded' });
      // Wait for the condition, not the clock: text nodes stop appearing.
      let settled = true;
      try {
        // `ticks` is passed as an argument: the predicate runs in the page,
        // where a Node-side constant does not exist.
        await pg.waitForFunction((ticks) => {
          const n = document.querySelectorAll('body *').length;
          if (window.__last === n) { window.__stable = (window.__stable||0)+1; } else { window.__stable = 0; }
          window.__last = n; return window.__stable >= ticks;
        }, WAIT_STABLE_TICKS, { timeout: WAIT_TIMEOUT_MS, polling: 300 });
      } catch { settled = false; }
      const a = await pg.evaluate(AUDIT, { skipSelectors: [] });
      // A timed-out wait is not a settled page. Swallowing it made an audit
      // taken too early indistinguishable from a clean one, and the thin-page
      // floor is far too loose to tell them apart: a control that audited the
      // top-level page immediately after domcontentloaded still measured 220
      // of 222 text nodes.
      if (!settled) {
        console.log(`${ch} @${tag}px: WAIT DID NOT SETTLE in ${WAIT_TIMEOUT_MS} ms — the audit below was taken on an unfinished page, treat as BROKEN`);
        bad++;
      }
      const flag = a.measured < 25 ? '  MEASURED TOO LITTLE — treat as BROKEN' : '';
      if (a.measured < 25) thin++;
      console.log(`${ch} @${tag}px: ${a.measured} text nodes, ${a.fails.length} below AA${flag}`);
      a.fails.forEach((f) => console.log('    ' + JSON.stringify(f)));
      bad += a.fails.length;
      await ctx.close();
    }
  }
  server.close(); await br.close();
  console.log(`\nTOTAL: ${bad} contrast failures, ${thin} pages measured too little`);
  process.exit(bad || thin ? 1 : 0);
})().catch((e) => { console.error('ERR', e); process.exit(2); });

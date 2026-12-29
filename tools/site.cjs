// Checks on the site's index page: that every link it offers actually resolves,
// that it carries exactly the ten chapters, that it does not overflow, and that
// BOTH themes pass AA -- the contrast audit in tools/contrast.cjs only ever sees
// whichever theme the browser defaults to, so the night palette shipped
// unmeasured until this file existed.
//
// Run: node tools/site.cjs        (add --controls for the negative controls)
const { chromium } = require('playwright');
const { AUDIT } = require('./contrast-lib.cjs');
const http = require('http'), fs = require('fs'), path = require('path');
const ROOT = process.env.ROOT || path.resolve(__dirname, '..');
const PAGE = process.env.PAGE || '/index.html';
const CONTROLS = process.argv.includes('--controls');

function serve(d) {
  return new Promise((r) => {
    const s = http.createServer((q, p) => {
      let u = decodeURIComponent(q.url.split('?')[0]);
      if (u.endsWith('/')) u += 'index.html';
      const f = path.join(d, u);
      fs.readFile(f, (e, b) => {
        if (e) { p.statusCode = 404; p.end('missing'); return; }
        p.setHeader('Content-Type', 'text/html'); p.end(b);
      });
    });
    s.listen(0, '127.0.0.1', () => r({ server: s, port: s.address().port }));
  });
}

let pass = 0, fail = 0;
const ok = (id, msg, extra) => { pass++; console.log(`PASS  ${id} ${msg}${extra ? '   [' + extra + ']' : ''}`); };
const no = (id, msg, extra) => { fail++; console.log(`FAIL  ${id} ${msg}${extra ? '   [' + extra + ']' : ''}`); };

(async () => {
  const { server, port } = await serve(ROOT);
  const br = await chromium.launch();
  const base = 'http://127.0.0.1:' + port;

  // ---- S1/S2: links ----
  {
    const ctx = await br.newContext({ viewport: { width: 1440, height: 1000 } });
    const pg = await ctx.newPage();
    await pg.goto(base + PAGE, { waitUntil: 'domcontentloaded' });

    const hrefs = await pg.$$eval('a[href]', (as) =>
      as.map((a) => a.getAttribute('href')).filter((h) => h && !/^(https?:|mailto:|#)/.test(h)));
    const uniq = [...new Set(hrefs)];
    const broken = [];
    for (const h of uniq) {
      const u = new URL(h, base + PAGE).pathname;
      const res = await pg.request.get(base + u);
      if (!res.ok()) broken.push(h + ' -> ' + res.status());
    }
    broken.length
      ? no('S1', 'every internal link resolves', broken.join(', '))
      : ok('S1', 'every internal link resolves', uniq.length + ' distinct targets');

    const chapterLinks = await pg.$$eval('a[href^="chapters/"]', (as) =>
      [...new Set(as.map((a) => a.getAttribute('href')))]);
    chapterLinks.length === 10
      ? ok('S2', 'the index offers exactly the ten chapters', chapterLinks.length + ' chapter links')
      : no('S2', 'the index offers exactly the ten chapters', 'found ' + chapterLinks.length);

    // Every chapter directory on disk must be reachable from the index: a new
    // chapter that nobody linked would otherwise be published and invisible.
    const onDisk = fs.readdirSync(path.join(ROOT, 'chapters'), { withFileTypes: true })
      .filter((d) => d.isDirectory() && fs.existsSync(path.join(ROOT, 'chapters', d.name, 'index.html')))
      .map((d) => 'chapters/' + d.name + '/');
    const missing = onDisk.filter((d) => !chapterLinks.includes(d));
    missing.length
      ? no('S3', 'no chapter on disk is missing from the index', missing.join(', '))
      : ok('S3', 'no chapter on disk is missing from the index', onDisk.length + ' on disk');

    await ctx.close();
  }

  // ---- S4/S5: layout and console, both widths ----
  for (const [w, h, tag] of [[1440, 1000, '1440px'], [390, 844, '390px']]) {
    const ctx = await br.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 2 });
    const pg = await ctx.newPage();
    const errs = [];
    pg.on('pageerror', (e) => errs.push(String(e)));
    pg.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
    await pg.goto(base + PAGE, { waitUntil: 'load' });
    const over = await pg.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    over <= 0
      ? ok('S4 @' + tag, 'no horizontal overflow', 'scrollWidth equals clientWidth')
      : no('S4 @' + tag, 'no horizontal overflow', over + 'px wider than the viewport');
    errs.length
      ? no('S5 @' + tag, 'no page or console errors', errs.slice(0, 3).join(' | '))
      : ok('S5 @' + tag, 'no page or console errors');
    await ctx.close();
  }

  // ---- S6: contrast in BOTH themes ----
  for (const theme of ['paper', 'night']) {
    for (const [w, h, tag] of [[1440, 1000, '1440px'], [390, 844, '390px']]) {
      const ctx = await br.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 2 });
      const pg = await ctx.newPage();
      await pg.goto(base + PAGE, { waitUntil: 'load' });
      await pg.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
      // The control forces a palette that must fail, so that a run reporting
      // zero failures is known to be capable of reporting one.
      if (CONTROLS && theme === 'night') {
        await pg.evaluate(() => document.documentElement.style.setProperty('--ink-2', '#2a323a'));
      }
      const a = await pg.evaluate(AUDIT, { skipSelectors: [] });
      const id = `S6 ${theme} @${tag}`;
      if (a.measured < 60) no(id, 'measured enough text to mean anything', 'only ' + a.measured + ' nodes');
      else if (a.fails.length === 0) ok(id, 'every text node meets AA', a.measured + ' nodes measured');
      else no(id, 'every text node meets AA', a.fails.length + ' below AA: ' + JSON.stringify(a.fails.slice(0, 3)));
      await ctx.close();
    }
  }

  server.close(); await br.close();
  console.log(`\n${pass + fail} site checks, ${pass} passed, ${fail} failed`);
  if (CONTROLS) {
    console.log('CONTROL RUN: the night-theme contrast checks are expected to FAIL above.');
    console.log('Checks the control does NOT exercise: link resolution, chapter count, overflow, console errors — those prove nothing here.');
  }
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error('HARNESS ERROR', e); process.exit(2); });

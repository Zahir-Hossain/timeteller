/**
 * The front page as a visitor gets it.  node tools/home/verify_page.cjs [--control]
 *
 * --control kills the strokes, then the seasons, and expects V3 and V4 to say so.
 */
const { chromium } = require('playwright');
const fs = require('fs'), os = require('os'), path = require('path');
const SRC = path.resolve(__dirname, '..', '..', 'home', 'index.html');
let bad = 0, failed = [];
const check = (n, ok, d = '') => { if (!ok) { bad++; failed.push(n.split(' ')[0]); } console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${n}${d !== '' ? '  -- ' + d : ''}`); };
async function run(file) {
  const br = await chromium.launch({ args: ['--enable-unsafe-swiftshader'] });
  const open = async (w, h, o = {}) => { const p = await br.newPage({ viewport: { width: w, height: h }, ...o }); p.errs = []; p.on('pageerror', (e) => p.errs.push(e.message));
    await p.addInitScript(() => { const P = WebGL2RenderingContext.prototype, u = P.uniformMatrix4fv; let f = null; P.uniformMatrix4fv = function (l, t, v) { if (!f && window.__hold) f = Float32Array.from(v); return u.call(this, l, t, window.__hold ? f : v); }; });
    await p.goto('file://' + file, { waitUntil: 'load', timeout: 60000 }); await p.waitForFunction(() => window.__home, null, { timeout: 60000, polling: 200 }); return p; };
  for (const [w, h] of [[1440, 900], [848, 477], [390, 844]]) {
    const p = await open(w, h, { reducedMotion: 'reduce' });
    check(`V1/${w} draws with no errors and no sideways scroll`, !p.errs.length && await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), p.errs.join());
    const hit = await p.evaluate(() => { const r = (s) => document.querySelector(s).getBoundingClientRect(), a = r('.panel'), b = r('.when'), k = r('.key'), x = (p, q) => p.width && q.width && p.left < q.right && q.left < p.right && p.top < q.bottom && q.top < p.bottom; return [x(a, b), x(a, k), x(b, k)]; });
    check(`V2/${w} nothing sits on top of anything else`, !hit.some(Boolean), JSON.stringify(hit)); await p.close();
  }
  const p = await open(848, 477);
  await p.addStyleTag({ content: '.bar,.when,.panel,.key{visibility:hidden!important}' }); await p.evaluate(() => { window.__hold = true; });
  const shot = async () => (await p.locator('#river').screenshot({ timeout: 60000 })).toString('base64');
  const diff = (a, b) => p.evaluate(async ([a, b]) => { const px = async (s) => { const i = new Image(); i.src = 'data:image/png;base64,' + s; await i.decode(); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height; const x = c.getContext('2d'); x.drawImage(i, 0, 0); return x.getImageData(0, 0, c.width, c.height).data; }; const A = await px(a), B = await px(b); let n = 0; for (let i = 0; i < A.length; i += 4) if (Math.abs(A[i] - B[i]) + Math.abs(A[i + 1] - B[i + 1]) + Math.abs(A[i + 2] - B[i + 2]) > 40) n++; return 400 * n / A.length; }, [a, b]);
  await p.click('#play', { force: true }).catch(() => {}); await p.evaluate(() => { const b = document.getElementById('play'); if (b.textContent !== 'Play') b.click(); });
  await p.waitForTimeout(400); const s0 = await shot(); await p.waitForTimeout(700); const s1 = await shot(), flow = await diff(s0, s1);
  check('V3 the river flows while the season stands still, camera held', flow > 1, `${flow.toFixed(1)}% of the frame`);
  const y0 = await p.evaluate(() => window.__home.epoch); await p.evaluate(() => document.getElementById('play').click());
  await p.waitForFunction((v) => window.__home.epoch >= v + 4, y0, { timeout: 60000, polling: 100 }).catch(() => {});
  // Land and banks only: the strokes are masked out by asking for big, slow change.
  const y1 = await p.evaluate(() => window.__home.epoch), s2 = await shot(), move = await diff(s1, s2);
  check('V4 and the seasons go by on their own', y1 >= y0 + 4 && move > 1, `season ${y0} -> ${y1}, ${move.toFixed(1)}% of the frame`); await p.close();
  const q = await open(848, 477, { reducedMotion: 'reduce' }), a = (await q.screenshot()).toString('base64'); await q.waitForTimeout(2500);
  check('V5 under reduced motion it holds still', a === (await q.screenshot()).toString('base64')); await br.close();
}
(async () => {
  if (!process.argv.includes('--control')) { await run(SRC); console.log(`\n${bad} failed`); process.exit(bad ? 1 : 0); }
  let missed = 0;
  for (const [what, find, repl, want] of [['the strokes stop', "const PACE = 0.52;", "const PACE = 0; st.fill = st.fill;", 'V3'], ['the seasons stop', 'T += dt / HOLD;', '', 'V4']]) {
    const src = fs.readFileSync(SRC, 'utf8'); if (!src.includes(find)) { console.log('DEAD CONTROL', what); missed++; continue; }
    const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'home-')), 'index.html'); fs.writeFileSync(f, src.replace(find, repl)); bad = 0; failed = []; console.log('\ncontrol: ' + what); await run(f);
    const ok = failed.includes(want); if (!ok) missed++; console.log(`  => ${ok ? 'caught by ' + failed.join(', ') : 'NOT CAUGHT'}`);
  }
  process.exit(missed ? 1 : 0);
})();

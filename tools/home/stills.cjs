/**
 * The picture on each chapter's card, photographed from the chapter itself:
 * its own figure, overlays hidden, nothing redrawn.  node tools/home/stills.cjs [slug ...]
 */
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..'), OUT = path.join(ROOT, 'home', 'stills');
const SPEC = { jamuna: {}, dhaka: { at: 1 }, guests: {}, chars: { at: .6 }, 'dhaka-water': { at: 0 }, hilsa: { at: .22 },
  lights: { at: 1 }, sundarbans: { at: 1 }, haors: { at: .2 }, radar: { at: .3 } };
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const br = await chromium.launch({ args: ['--enable-unsafe-swiftshader'] });
  for (const slug of process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(SPEC)) {
    const p = await br.newPage({ viewport: { width: 1200, height: 900 }, reducedMotion: 'reduce' });
    await p.goto('file://' + path.join(ROOT, 'chapters', slug, 'index.html'), { waitUntil: 'load', timeout: 90000 });
    await p.waitForTimeout(5000);
    if (SPEC[slug].at !== undefined) await p.evaluate((f) => { const n = document.querySelector('input[type=range]'); if (!n) return; n.value = Math.round(+n.min + (n.max - n.min) * f); n.dispatchEvent(new Event('input', { bubbles: true })); }, SPEC[slug].at);
    await p.waitForTimeout(2500);
    const sel = await p.evaluate(() => { const big = [...document.querySelectorAll('canvas,svg,img')].map((n) => [n, n.getBoundingClientRect()]).filter(([, r]) => r.width > 300 && r.height > 180).sort((a, b) => (b[0].tagName === 'CANVAS') - (a[0].tagName === 'CANVAS') || b[1].width * b[1].height - a[1].width * a[1].height)[0]; if (!big) return null; const n = big[0]; n.id = n.id || '__still'; for (let up = n; up.parentElement && up.parentElement !== document.body && up.parentElement.getBoundingClientRect().height < 1400; up = up.parentElement) for (const s of up.parentElement.children) if (s !== up) s.style.visibility = 'hidden'; return '#' + n.id; });
    const png = await (await p.$(sel)).screenshot({ timeout: 90000 });
    const webp = await p.evaluate(async (b64) => { const i = new Image(); i.src = 'data:image/png;base64,' + b64; await i.decode(); const W = 960, H = 600, c = document.createElement('canvas'); c.width = W; c.height = H; const x = c.getContext('2d'); const s = Math.max(W / i.width, H / i.height); x.drawImage(i, (W - i.width * s) / 2, (H - i.height * s) / 2, i.width * s, i.height * s); return c.toDataURL('image/webp', .82).split(',')[1]; }, png.toString('base64'));
    fs.writeFileSync(path.join(OUT, slug + '.webp'), Buffer.from(webp, 'base64'));
    console.log(slug, sel, (webp.length * .75 / 1024).toFixed(0) + ' KB'); await p.close();
  }
  await br.close();
})();

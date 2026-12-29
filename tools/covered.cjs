/**
 * How much of the drawn object do the page's own panels hide?
 *
 *     node tools/covered.cjs [chapter ...]
 *
 * The founder opened a chapter and said "one of the blocks ... it's on the
 * map". Every suite checked that panels do not overlap EACH OTHER and none
 * checked that they keep off the data. This hides the panels, finds which
 * canvas pixels differ from the page ground, and reports what share of them
 * lie under each panel.
 */
const path = require('path');
const WIDTHS = [[1440, 900], [834, 1100], [390, 844]];
async function covered(br, url, { ready = null, width, height, panels = ['.card', '.legend', '.readout'], canvas = '#stage' }) {
  const p = await br.newPage({ viewport: { width, height }, reducedMotion: 'reduce' });
  await p.goto(url, { waitUntil: 'load', timeout: 90000 });
  if (ready) await p.waitForFunction(ready, null, { timeout: 120000, polling: 250 });
  await p.waitForTimeout(ready ? 600 : 7000);
  const boxes = await p.evaluate(([sel, cv]) => {
    const s = document.querySelector(cv).getBoundingClientRect();
    return sel.map((q) => { const n = document.querySelector(q); if (!n) return null; const r = n.getBoundingClientRect(); return [q, r.left - s.left, r.top - s.top, r.right - s.left, r.bottom - s.top]; }).filter(Boolean);
  }, [panels, canvas]);
  await p.addStyleTag({ content: panels.join(',') + '{visibility:hidden!important}' });
  await p.waitForTimeout(300);
  const png = (await p.locator(canvas).screenshot({ timeout: 90000 })).toString('base64');
  const out = await p.evaluate(async ([b64, bx]) => {
    const im = new Image(); im.src = 'data:image/png;base64,' + b64; await im.decode();
    const c = document.createElement('canvas'); c.width = im.width; c.height = im.height;
    const x = c.getContext('2d'); x.drawImage(im, 0, 0); const d = x.getImageData(0, 0, c.width, c.height).data;
    // The ground is the commonest colour round the canvas edge, not one corner
    // pixel: several of these frames open with a rule or a vignette there.
    const n = {}; const add = (i, j) => { const o = 4 * (j * c.width + i), k = (d[o] >> 2) + ',' + (d[o + 1] >> 2) + ',' + (d[o + 2] >> 2); n[k] = (n[k] || 0) + 1; };
    for (let i = 4; i < c.width - 4; i++) { add(i, 4); add(i, c.height - 5); } for (let j = 4; j < c.height - 4; j++) { add(4, j); add(c.width - 5, j); }
    const g = Object.entries(n).sort((a, b) => b[1] - a[1])[0][0].split(',').map((v) => 4 * v + 2); let all = 0; const under = bx.map(() => 0);
    for (let j = 0; j < c.height; j++) for (let i = 0; i < c.width; i++) {
      const o = 4 * (j * c.width + i);
      if (Math.abs(d[o] - g[0]) + Math.abs(d[o + 1] - g[1]) + Math.abs(d[o + 2] - g[2]) < 60) continue;
      all++; bx.forEach((b, k) => { if (i >= b[1] && i < b[3] && j >= b[2] && j < b[4]) under[k]++; });
    }
    return { object: all / (c.width * c.height), under: bx.map((b, k) => [b[0], 100 * under[k] / Math.max(1, all)]) };
  }, [png, boxes]);
  await p.close();
  return out;
}
module.exports = { covered, WIDTHS };
if (require.main === module) (async () => {
  const { chromium } = require('playwright');
  const all = ['dhaka', 'chars', 'dhaka-water', 'hilsa', 'lights', 'sundarbans', 'haors', 'radar'];
  for (const s of process.argv.length > 2 ? process.argv.slice(2) : all) for (const [width, height] of WIDTHS) {
    const br = await chromium.launch({ args: ['--enable-unsafe-swiftshader'] });
    const r = await covered(br, 'file://' + path.resolve(__dirname, '..', 'chapters', s, 'index.html'), { width, height }).catch((e) => ({ err: e.message.slice(0, 90) }));
    console.log(s.padEnd(12), String(width).padEnd(5), r.err || `object ${(100 * r.object).toFixed(0)}% of frame; under ` + r.under.map(([q, v]) => `${q} ${v.toFixed(1)}%`).join('  '));
    await br.close();
  }
})();

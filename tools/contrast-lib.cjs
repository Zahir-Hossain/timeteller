/**
 * WCAG AA contrast auditing, shared by `contrast.cjs` and
 * `contrast-chapters.cjs`.
 *
 * WHY THIS FILE EXISTS. Both tools used to carry their own copy of a colour
 * helper with the same bug in it. `px()` painted the colour onto an opaque
 * black pixel and read the alpha back, so a transparent background --
 * `rgba(0, 0, 0, 0)`, which is what every element without an explicit
 * background reports -- came back as [0, 0, 0, alpha 1]: PURE OPAQUE BLACK.
 * The `p[3] > 0.95` test then passed on the first element tried and the walk up
 * the ancestor chain never ran. No background was ever actually resolved.
 *
 * On TimeTeller's dark top-level page that was invisible, because black is
 * roughly the right answer there and the ratios came out roughly right. Pointed
 * at a pale chapter page it reported 2,625 failures with `bg: rgb(0,0,0)`
 * against near-black ink, which is how the bug was finally found: the
 * instrument disagreed with the page so loudly that the instrument was the
 * suspect.
 *
 * The fix is to read alpha from the computed string instead of inferring it
 * from a composite, and to composite the ancestor chain by hand.
 */

/** Serialised as a string for `page.evaluate`, so it must be self-contained. */
const AUDIT = function audit(opts) {
  const skipSel = (opts && opts.skipSelectors) || [];
  /** Parse any computed colour into [r, g, b, a]. Computed values are always rgb()/rgba(). */
  const parse = (c) => {
    const m = /^rgba?\(([^)]+)\)$/.exec(c.trim());
    if (m) {
      const p = m[1].split(/[,\s/]+/).filter((s) => s.length).map(Number);
      return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
    }
    if (c === 'transparent') return [0, 0, 0, 0];
    // Anything else (named colours, color(srgb ...)): recover it by painting
    // over white and over black and solving for alpha.
    const cv = document.createElement('canvas'); cv.width = cv.height = 1;
    const cx = cv.getContext('2d', { willReadFrequently: true });
    const over = (base) => { cx.clearRect(0, 0, 1, 1); cx.fillStyle = base; cx.fillRect(0, 0, 1, 1);
      cx.fillStyle = c; cx.fillRect(0, 0, 1, 1); return cx.getImageData(0, 0, 1, 1).data; };
    const w = over('#fff'), b = over('#000');
    const a = 1 - (w[0] - b[0]) / 255;
    return a <= 0.0001 ? [0, 0, 0, 0] : [b[0] / a, b[1] / a, b[2] / a, a];
  };
  const comp = (fg, bg) => {
    const a = fg[3];
    return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1];
  };
  const lum = (r) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r[0]) + 0.7152 * f(r[1]) + 0.0722 * f(r[2]); };

  /** Composite every background from the first opaque ancestor down to `el`. */
  const bgOf = (el) => {
    const stack = [];
    let n = el, opaque = false;
    while (n) {
      const c = parse(getComputedStyle(n).backgroundColor);
      if (c[3] > 0) stack.push(c);
      if (c[3] >= 0.999) { opaque = true; break; }
      n = n.parentElement;
    }
    // Nothing opaque anywhere: the canvas shows through, which is white.
    let base = opaque ? stack.pop() : [255, 255, 255, 1];
    for (let i = stack.length - 1; i >= 0; i--) base = comp(stack[i], base);
    return base;
  };

  const out = []; const skipped = []; let measured = 0;
  document.querySelectorAll('body *').forEach((el) => {
    const tag = el.tagName;
    if (tag === 'CANVAS' || tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT' || tag === 'TEXTAREA') return;
    for (const s of skipSel) if (el.closest(s)) { skipped.push(s); return; }
    for (const n of el.childNodes) {
      if (n.nodeType !== 3) continue;
      const t = n.nodeValue.trim(); if (!t) continue;
      const r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) continue;
      const cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none') continue;
      // Effective opacity: a fully opaque node inside a faded wrapper is faded.
      let eff = 1, anc = el;
      while (anc && anc !== document.documentElement) { eff *= Number(getComputedStyle(anc).opacity); anc = anc.parentElement; }
      if (eff < 0.95) continue;
      measured++;
      const bg = bgOf(el);
      const fg = comp(parse(cs.color), bg);
      const L1 = lum(fg), L2 = lum(bg);
      const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
      const size = parseFloat(cs.fontSize), bold = Number(cs.fontWeight) >= 700;
      const need = (size >= 24 || (size >= 18.66 && bold)) ? 3 : 4.5;
      if (ratio < need) {
        out.push({ t: t.slice(0, 46), ratio: +ratio.toFixed(2), need, size: +size.toFixed(1),
          fg: cs.color, bg: `rgb(${Math.round(bg[0])},${Math.round(bg[1])},${Math.round(bg[2])})`,
          sel: tag.toLowerCase() + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : '') });
      }
      break;
    }
  });
  return { measured, fails: out, skipped: [...new Set(skipped)] };
};

module.exports = { AUDIT };

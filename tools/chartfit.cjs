/**
 * Is any chart text CLIPPED?  One instrument, shared by every chapter's page
 * suite, because the same three lines copied into eight files is eight files
 * to fix when the question turns out to be slightly wrong -- which it did.
 *
 * WHY THIS IS NOT tools/radar/verify_page.cjs's P30, WHICH IT REPLACES.
 *
 * That check selected `svg.chart` and compared each <text>'s getBBox() with
 * the SVG's viewBox. Three problems, all found by running it on the other
 * nine chapters:
 *
 *   1. `svg.chart` is a class the radar and haor templates carry and no other
 *      page does, so a literal copy selects NOTHING in six of ten chapters and
 *      passes vacuously. Hence `svgs` below, and the companion check that
 *      asserts the page has the number of charts it is supposed to have.
 *   2. getBBox() is pre-transform and in the element's own user space, so a
 *      rotated or translated label is compared against the wrong box. Client
 *      rects are transform-aware and ask the user-visible question.
 *   3. Text outside the viewBox is only a DEFECT IF SOMETHING CLIPS IT. The
 *      root <svg> of an HTML document clips by default -- measured, Chrome
 *      computes `hidden` for a bare <svg> -- which is why the radar legend's
 *      "-18 dB" was cut in half. But chapter five's sparkline sets
 *      `#spark{overflow:visible}` and deliberately hangs its four year labels
 *      a few pixels outside the box, where they render perfectly. Failing that
 *      page would be a check reporting its own assumption.
 *
 * So the invariant is CLIPPING, not containment: every <text> must lie inside
 * the intersection of every box that actually clips it -- its own <svg> if
 * that <svg> clips, and every ancestor that clips. `outside` is reported
 * alongside, not as a failure, because a page that relies on overflow being
 * visible is relying on one CSS declaration and the suite should say so.
 */

const PROBE = (tol) => {
  const CLIPS = (v) => v === 'hidden' || v === 'clip' || v === 'auto' || v === 'scroll';
  const svgs = [], clipped = [], outside = [];
  let closest = -Infinity;      // how near ANY text gets to a clipping edge

  for (const svg of document.querySelectorAll('svg')) {
    const vb = svg.viewBox && svg.viewBox.baseVal;
    if (!vb || !(vb.width > 0) || !(vb.height > 0)) continue;
    const cs = getComputedStyle(svg);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const sr = svg.getBoundingClientRect();
    if (!(sr.width > 0) || !(sr.height > 0)) continue;

    const id = svg.getAttribute('aria-labelledby') || svg.getAttribute('aria-label')
            || svg.getAttribute('id') || svg.getAttribute('class') || '(unnamed)';
    const name = String(id).slice(0, 48);
    svgs.push({ name, overflow: cs.overflow, vb: `${vb.width}x${vb.height}` });

    // The box that actually clips: the SVG's own if it clips, intersected with
    // every ancestor that clips. Unbounded if nothing clips at all.
    let clip = { left: -Infinity, top: -Infinity, right: Infinity, bottom: Infinity };
    const narrow = (r) => {
      clip = { left: Math.max(clip.left, r.left), top: Math.max(clip.top, r.top),
               right: Math.min(clip.right, r.right), bottom: Math.min(clip.bottom, r.bottom) };
    };
    if (CLIPS(cs.overflowX) || CLIPS(cs.overflowY)) narrow(sr);
    for (let n = svg.parentElement; n; n = n.parentElement) {
      const ps = getComputedStyle(n);
      if (CLIPS(ps.overflowX) || CLIPS(ps.overflowY)) narrow(n.getBoundingClientRect());
    }

    for (const t of svg.querySelectorAll('text')) {
      const s = (t.textContent || '').trim();
      if (!s) continue;
      const tc = getComputedStyle(t);
      if (tc.display === 'none' || tc.visibility === 'hidden') continue;
      const r = t.getBoundingClientRect();
      if (!(r.width > 0) && !(r.height > 0)) continue;

      const over = (box) => Math.max(box.left - r.left, r.right - box.right,
                                     box.top - r.top, r.bottom - box.bottom);
      const oClip = over(clip), oSelf = over(sr);
      if (Number.isFinite(oClip) && oClip > closest) closest = oClip;
      if (oClip > tol) {
        clipped.push({ svg: name, text: s.slice(0, 40), px: +oClip.toFixed(1) });
      }
      if (oSelf > tol) {
        outside.push({ svg: name, text: s.slice(0, 40), px: +oSelf.toFixed(1),
                       overflow: cs.overflow });
      }
    }
  }
  // `closest` is negative when every text sits inside the box that clips it;
  // its magnitude is the headroom. -Infinity means nothing on the page clips.
  return { svgs, clipped, outside,
           closest: Number.isFinite(closest) ? +closest.toFixed(2) : null };
};

/**
 * Tolerance in CSS pixels, derived rather than guessed. Measured across all ten
 * chapters at five cases (1440, 834, 720, 390, and 390 with the web fonts
 * blocked): the closest any text gets to a box that clips it is -1.71 px on the
 * radar page and -2.64 px on the haor page -- that is, 1.7 px INSIDE. Every
 * other chapter's charts do not clip at all. So nothing on any page sits within
 * 1 px of a clipping edge, and 1.0 px is not masking a near-miss.
 */
const TOL = 1.0;

async function measure(page, tol = TOL) { return page.evaluate(PROBE, tol); }

/**
 * The three checks, emitted through the host suite's own check function so each
 * suite keeps its own reporting. `opts.svgs` is how many chart SVGs this page
 * renders; `opts.allowOutside` is the text of labels this page DELIBERATELY
 * hangs outside its viewBox.
 *
 * WHY TWO CHECKS AND NOT ONE. The ten chapters fall into two CSS regimes and
 * neither check covers both:
 *
 *   - The radar and haor templates let their charts clip (Chrome's default for
 *     a root <svg> is `hidden`, measured, not assumed). There a stray label is
 *     CUT, which is how the radar legend's "-18 dB" was found cut in half after
 *     two days live. P30 catches that; P31 catches it too.
 *   - Chapter five's `#spark` and chapter seven's `#chart svg` set
 *     `overflow:visible`. There a stray label is painted outside the box and
 *     never clipped, so P30 can never fire -- and P31 is the only thing that
 *     would notice a label walking off a figure.
 *
 * P30 is still worth having on the second group, because it is ARMED rather
 * than dormant: delete `#spark{overflow:visible}` and chapter five's four year
 * labels stop being a deliberate overhang and start being cut, which P30 fails.
 * That one CSS declaration had nothing asserting it before this.
 *
 * P32 exists because a copied check that selects nothing passes. Six of ten
 * chapters have no `svg.chart` at all and three have no <svg> at all, so
 * without a count the other two would report green on an empty page.
 */
async function emitChecks(page, tag, emit, opts) {
  const fit = await measure(page);
  emit(`P30/${tag} no chart text is clipped by its own figure`,
    fit.clipped.length === 0, JSON.stringify(fit.clipped));
  // An allow-list by TEXT ALONE excuses a label however far it travels, which
  // is how chapter five's box-shrink control came to be caught by nothing: the
  // four year labels are the declared overhang, so moving them further out was
  // still "declared". A declared overhang therefore carries a BOUND as well as
  // a name. Measured on chapter five at four widths, the overhang is 5.7 px at
  // its worst (the "1990" label at 1440); 8 px allows that with headroom and
  // still fails a label that has walked off the figure.
  const allow = opts.allowOutside || [];
  const bound = opts.allowOutsidePx === undefined ? 8 : opts.allowOutsidePx;
  const stray = fit.outside.filter((o) => !(allow.includes(o.text) && o.px <= bound));
  emit(`P31/${tag} no chart text runs outside its viewBox but the declared labels`,
    stray.length === 0, JSON.stringify(stray));
  emit(`P32/${tag} the page renders the ${opts.svgs} chart SVG(s) it is supposed to`,
    fit.svgs.length === opts.svgs, `${fit.svgs.length} of ${opts.svgs}`);
  return fit;
}

module.exports = { PROBE, measure, emitChecks, TOL };

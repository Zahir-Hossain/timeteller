/**
 * Is the figure ALIVE ON ARRIVAL, or does it wait to be clicked?
 *
 * One instrument, shared by every chapter's page suite, for the same reason
 * tools/chartfit.cjs exists: the same checks copied into five files are five
 * files to fix when the question turns out to be slightly wrong.
 *
 * WHY THIS EXISTS. Every WebGL chapter in this portfolio shipped with
 * `playing = false`. The page drew one frame and stopped, and nothing in any
 * suite noticed, because every check either set the state itself through the
 * scrubber or measured a single frame. The founder found it by opening one:
 * "you see a chunk of map and there's no animation". Two chapters -- Dhaka and
 * the hilsa sanctuaries -- had always auto-started; five had not.
 *
 * WHY IT IS NOT A SCREENSHOT COMPARISON. The obvious check is to hash the
 * canvas twice and require the two to differ. That check PASSES ON A FROZEN
 * PAGE, because these pages also sway the camera gently while idle: the
 * picture changes whether or not the time axis is moving, so a hash difference
 * says nothing about the thing being claimed. It is the project's own
 * recurring lesson -- a check can be satisfied by the wrong mechanism -- and
 * it would have been very easy to ship here.
 *
 * So the instrument reads the TIME AXIS: the scrubber's own value, which only
 * the animation advances. A camera sway cannot move it and a frozen page
 * cannot either.
 */
// How long a page gets to show that it is moving. Sized from the SLOWEST page
// measured, not from a comfortable one: under the software rasteriser here and
// on the CI runner, one step of the time axis took 1.5 s on the lights page,
// 1.8 s on chars, 3.6 s on radar, 8.5 s on haors and 13.4 s on the Sundarbans
// coast, which has the most instances to push. 12 s failed that last page
// while it was running perfectly -- the check reported "scrub 1 -> 2 in
// 13420ms", which is to say it moved just after being given up on.
//
// A generous budget costs nothing on a page that works, because the wait
// returns the moment the axis moves. It costs only on a page that is actually
// frozen, which is the case worth being slow and certain about.
const ALIVE_MS = Number(process.env.ALIVE_MS || 30000);

async function axis(page, scrub) {
  return page.$eval(scrub, (n) => Number(n.value));
}

/**
 * @param br       a launched browser
 * @param url      file:// url of the built page
 * @param emit     the host suite's own check function
 * @param opts     { ready, scrub = '#scrub', play = '#play', budget }
 *                 `ready` is evaluated IN THE PAGE and must return truthy once
 *                 the figure has drawn.
 */
async function emitChecks(br, url, emit, opts) {
  const { ready, scrub = '#scrub', play = '#play', budget = ALIVE_MS } = opts;
  const open = async (reduced) => {
    const p = await br.newPage({ viewport: { width: 1280, height: 900 },
      deviceScaleFactor: 1, ...(reduced ? { reducedMotion: 'reduce' } : {}) });
    await p.goto(url, { waitUntil: 'load', timeout: 90000 });
    await p.waitForFunction(ready, null, { timeout: 120000, polling: 250 });
    return p;
  };

  // ---- 1. it moves by itself --------------------------------------------
  // WAIT FOR THE EVENT, DO NOT GUESS A DURATION. A fixed settle has to be
  // sized for the slowest machine that will ever run this, and these pages
  // are drawn by a software rasteriser both here and on the CI runner: at
  // ~4 frames a second over 82,863 instances, with the per-frame step capped
  // at 50 ms, one step of the time axis takes about four seconds of wall
  // clock where it takes 0.8 s on a real GPU. A 1.6 s settle reported this
  // page as frozen when it was running correctly. Waiting for the change is
  // fast when it happens and definite when it does not.
  const p = await open(false);
  const from = await axis(p, scrub);
  const max = await p.$eval(scrub, (n) => Number(n.max));
  const t0 = Date.now();
  let moved = true;
  try {
    await p.waitForFunction(([sel, v]) => Number(document.querySelector(sel).value) !== v,
      [scrub, from], { timeout: budget, polling: 100 });
  } catch { moved = false; }
  const took = Date.now() - t0;
  const to = await axis(p, scrub);
  emit(`P21 the figure is alive on arrival: the time axis advances with no click`,
    moved, `scrub ${from} -> ${to} in ${took}ms (budget ${budget}ms)`);
  // A page that opened at the last step of its own axis could only move by
  // wrapping, and a one-step axis could not move at all. Both would make the
  // check above meaningless, so the room to move is asserted beside it.
  emit(`P21.1 and it had somewhere to go: the axis opens short of its end`,
    max > 0 && from < max, `opens at ${from} of ${max}`);
  // The control must not lie about the state it is in: a button reading
  // "Play" over a figure that is already playing stops it when pressed.
  const label = await p.$eval(play, (n) => n.textContent.trim());
  const pressed = await p.$eval(play, (n) => n.getAttribute('aria-pressed'));
  emit(`P22 and the control says so, in its label and to a screen reader`,
    label === 'Pause' && pressed === 'true', `"${label}", aria-pressed=${pressed}`);
  await p.close();

  // ---- 1b. and it is the PICTURE that moves, not only the counter ---------
  // P21 reads the scrubber, and chapter four passed it with a frozen figure:
  // the year advanced in a mode where the year changes nothing. The camera
  // sways, so two raw screenshots differ on a dead page as well. So the camera
  // is stopped from OUTSIDE -- every matrix upload is replaced by the first
  // one -- and nobody touches a control. Whatever still changes is the figure.
  const m = await br.newPage({ viewport: { width: 760, height: 620 }, deviceScaleFactor: 1 });
  await m.addInitScript(() => {
    const P = WebGL2RenderingContext.prototype, u = P.uniformMatrix4fv; let first = null;
    P.uniformMatrix4fv = function (l, t, v) { if (!first && window.__holdCamera) first = Float32Array.from(v); return u.call(this, l, t, first || v); };
  });
  await m.goto(url, { waitUntil: 'load', timeout: 90000 });
  await m.waitForFunction(ready, null, { timeout: 120000, polling: 250 });
  const cv = opts.canvas || '#stage';
  await m.evaluate((sel) => { for (const n of document.querySelector(sel).parentElement.children) if (n.tagName !== 'CANVAS') n.style.visibility = 'hidden'; window.__holdCamera = true; }, cv);
  await m.waitForTimeout(600);
  const grab = async () => (await (await m.$(cv)).screenshot({ timeout: 90000 })).toString('base64');
  const s0 = await axis(m, scrub), p0 = await grab();
  // Two whole steps, so a page easing between seasons has had time to arrive.
  await m.waitForFunction(([sel, v]) => Math.abs(Number(document.querySelector(sel).value) - v) >= 2,
    [scrub, s0], { timeout: budget * 3, polling: 100 }).catch(() => {});
  const p1 = await grab();
  const pct = await m.evaluate(async ([a, b]) => {
    const px = async (s) => { const i = new Image(); i.src = 'data:image/png;base64,' + s; await i.decode();
      const c = document.createElement('canvas'); c.width = i.width; c.height = i.height;
      const x = c.getContext('2d'); x.drawImage(i, 0, 0); return x.getImageData(0, 0, c.width, c.height).data; };
    const A = await px(a), B = await px(b), bg = [A[0], A[1], A[2]]; let ink = 0, ch = 0;
    for (let i = 0; i < A.length; i += 4) { const d = (P) => Math.abs(P[i] - bg[0]) + Math.abs(P[i + 1] - bg[1]) + Math.abs(P[i + 2] - bg[2]);
      if (d(A) > 24 || d(B) > 24) ink++;
      if (Math.abs(A[i] - B[i]) + Math.abs(A[i + 1] - B[i + 1]) + Math.abs(A[i + 2] - B[i + 2]) > 24) ch++; }
    return 100 * ch / Math.max(ink, 1); }, [p0, p1]);
  emit(`P24 and the picture itself changes, with the camera held and nothing touched`,
    pct >= (opts.moves ?? 1), `${pct.toFixed(1)}% of the figure changed over two steps`);
  await m.close();

  // ---- 2. and it holds still when asked to -------------------------------
  // Autoplaying motion is exactly what prefers-reduced-motion exists to turn
  // off, so the still path is not a fallback, it is the other half of the
  // claim. It is also the path every screenshot check in these suites runs
  // against, which is why it has to keep working.
  //
  // The wait here is DERIVED from the measurement above rather than guessed:
  // holding still for less time than the live page needed to move would prove
  // nothing about this machine. Twice as long, and never under three seconds.
  const q = await open(true);
  const c = await axis(q, scrub);
  // Twice what the live page needed, floored at 3 s so it is never trivially
  // short, and capped at 20 s so the slowest page does not spend a minute
  // proving a negative.
  const still = Math.max(3000, Math.min((moved ? took : budget) * 2, 20000));
  await q.waitForTimeout(still);
  const d = await axis(q, scrub);
  emit(`P23 and it holds still under prefers-reduced-motion`,
    c === d, `scrub ${c} -> ${d} over ${still}ms, twice what it took to move`);
  const rlabel = await q.$eval(play, (n) => n.textContent.trim());
  emit(`P23.1 and there the control reads Play, because it is not playing`,
    rlabel === 'Play', `"${rlabel}"`);
  await q.close();
}

module.exports = { emitChecks, axis, ALIVE_MS };

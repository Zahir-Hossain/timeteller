// ---- payload -------------------------------------------------------------
function decode(b64) {
  const s = atob(b64), n = s.length, u = new Uint8Array(n);
  for (let i = 0; i < n; i++) u[i] = s.charCodeAt(i);
  return u;
}
// Byte layout, written by build_page.py in exactly this order:
//   ii : u16[n]            block column
//   jj : u16[n]            block row
//   snpp   : u8[nE_snpp][n]    colour-map grey level of the block mean
//   noaa20 : u8[nE_n20 ][n]
function slabs(u8, n, counts) {
  let o = 0;
  const take = b => { const s = u8.slice(o, o + b); o += b; return s; };
  const ii = new Uint16Array(take(n * 2).buffer);
  const jj = new Uint16Array(take(n * 2).buffer);
  const grey = {};
  for (const [sat, ne] of counts) {
    const rows = [];
    for (let e = 0; e < ne; e++) rows.push(take(n));
    grey[sat] = rows;
  }
  return { ii, jj, grey };
}

// ---- geometry ------------------------------------------------------------
function boxGeom() {
  const F = [
    { n: [1, 0, 0], v: [[.5,0,.5],[.5,0,-.5],[.5,1,-.5],[.5,1,.5]] },
    { n: [-1,0, 0], v: [[-.5,0,-.5],[-.5,0,.5],[-.5,1,.5],[-.5,1,-.5]] },
    { n: [0, 0, 1], v: [[-.5,0,.5],[.5,0,.5],[.5,1,.5],[-.5,1,.5]] },
    { n: [0, 0,-1], v: [[.5,0,-.5],[-.5,0,-.5],[-.5,1,-.5],[.5,1,-.5]] },
    { n: [0, 1, 0], v: [[-.5,1,.5],[.5,1,.5],[.5,1,-.5],[-.5,1,-.5]] },
  ];
  const p = [], nn = [], idx = [];
  for (const f of F) {
    const b = p.length / 3;
    for (const v of f.v) { p.push(v[0], v[1], v[2]); nn.push(f.n[0], f.n[1], f.n[2]); }
    idx.push(b, b + 1, b + 2, b, b + 2, b + 3);
  }
  return { p: new Float32Array(p), n: new Float32Array(nn), i: new Uint16Array(idx) };
}

const NBSP = ' ';
const group = v => Math.round(v).toString().replace(/\B(?=(\d{3})+(?!\d))/g, NBSP);

function start(DATA) {
  const M = DATA.marks, N = M.count;
  const SATS = Object.keys(M.satellites);
  const S = slabs(decode(DATA.payload), N,
                  SATS.map(s => [s, M.satellites[s].length]));

  // The published colour map, inverted once. Every radiance on this page comes
  // through this table and no other, so there is exactly one quantisation
  // between the served pixel and the drawn column.
  const MIDS = Float32Array.from(M.grey_to_radiance_mid.map(v => v === null ? 0 : v));
  const rad = {};                         // rad[sat][epoch] -> Float32Array(N)
  for (const sat of SATS) {
    rad[sat] = S.grey[sat].map(g => {
      const a = new Float32Array(N);
      for (let i = 0; i < N; i++) a[i] = MIDS[g[i]];
      return a;
    });
  }

  let sat = 'snpp';
  let thresh = DATA.reference_threshold;
  const state = () => ({ years: M.satellites[sat], R: rad[sat] });

  // ---- first-lit epoch, with the persistence rule -----------------------
  // A block's first-lit epoch is the earliest epoch at which it reaches the
  // threshold AND does so in at least half of the epochs from there to the end
  // of that satellite's record. Without the second half, one noisy year paints
  // a block as lit for the whole record; with it, a block has to stay lit.
  const first = new Float32Array(N);
  function recomputeFirst() {
    const { R } = state(), NE = R.length;
    const lit = new Uint8Array(NE);
    for (let i = 0; i < N; i++) {
      let total = 0;
      for (let e = 0; e < NE; e++) { lit[e] = R[e][i] >= thresh ? 1 : 0; total += lit[e]; }
      let f = -1, after = total;
      for (let e = 0; e < NE; e++) {
        if (lit[e] && after * 2 >= (NE - e)) { f = e; break; }
        after -= lit[e];
      }
      first[i] = f;
    }
  }

  // ---- gl ---------------------------------------------------------------
  const cv = document.getElementById('stage');
  const gl = cv.getContext('webgl2', { antialias: true, alpha: false });
  if (!gl) {
    document.getElementById('nogl').hidden = false;
    document.getElementById('stagewrap').hidden = true;
    buildChart(); label();
    return;
  }
  const prog = (() => {
    const mk = (t, src) => {
      const s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const p = gl.createProgram();
    gl.attachShader(p, mk(gl.VERTEX_SHADER, VERT));
    gl.attachShader(p, mk(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    return p;
  })();
  gl.useProgram(prog);
  const U = {};
  for (const k of ['uVP','uCentre','uCell','uVert','uMix','uEpoch','uThresh','uTop','uPlate','uNE'])
    U[k] = gl.getUniformLocation(prog, k);
  const A = {};
  for (const k of ['aVert','aNorm','aCell','aRadA','aRadB','aFirst'])
    A[k] = gl.getAttribLocation(prog, k);

  const box = boxGeom();
  const mkBuf = (target, data, usage) => {
    const b = gl.createBuffer(); gl.bindBuffer(target, b);
    gl.bufferData(target, data, usage || gl.STATIC_DRAW); return b;
  };
  const bPos = mkBuf(gl.ARRAY_BUFFER, box.p);
  const bNrm = mkBuf(gl.ARRAY_BUFFER, box.n);
  const bIdx = mkBuf(gl.ELEMENT_ARRAY_BUFFER, box.i);

  const cells = new Float32Array(N * 2);
  for (let i = 0; i < N; i++) { cells[i*2] = S.ii[i]; cells[i*2+1] = S.jj[i]; }
  const bCell = mkBuf(gl.ARRAY_BUFFER, cells);
  const bA = mkBuf(gl.ARRAY_BUFFER, new Float32Array(N), gl.DYNAMIC_DRAW);
  const bB = mkBuf(gl.ARRAY_BUFFER, new Float32Array(N), gl.DYNAMIC_DRAW);
  const bF = mkBuf(gl.ARRAY_BUFFER, first, gl.DYNAMIC_DRAW);

  const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
  const pointer = (loc, buf, size, divisor) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
    if (divisor) gl.vertexAttribDivisor(loc, 1);
  };
  pointer(A.aVert, bPos, 3, 0);
  pointer(A.aNorm, bNrm, 3, 0);
  pointer(A.aCell, bCell, 2, 1);
  pointer(A.aRadA, bA, 1, 1);
  pointer(A.aRadB, bB, 1, 1);
  pointer(A.aFirst, bF, 1, 1);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, bIdx);
  gl.bindVertexArray(null);

  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.CULL_FACE);
  gl.clearColor(0.949, 0.941, 0.918, 1);

  // ---- camera -----------------------------------------------------------
  const CELL = M.block_km, VERT_KM = 34, PLATE_KM = 1.6, TOP_RAD = 38.2, FOV = 0.56;
  let minI = Infinity, maxI = -Infinity, minJ = Infinity, maxJ = -Infinity;
  for (let i = 0; i < N; i++) {
    if (S.ii[i] < minI) minI = S.ii[i];
    if (S.ii[i] > maxI) maxI = S.ii[i];
    if (S.jj[i] < minJ) minJ = S.jj[i];
    if (S.jj[i] > maxJ) maxJ = S.jj[i];
  }
  const CX = (minI + maxI) / 2, CY = (minJ + maxJ) / 2;
  const TOPY = PLATE_KM + VERT_KM;
  const TARGET = [0, TOPY * 0.22, 0];

  // Solve the camera distance from the shape the data actually occupies, every
  // frame, so it fills the frame at any viewport and anywhere in the orbit.
  //
  // Fitting the eight corners of the BOUNDING BOX instead -- which is the
  // obvious thing, and was the first version -- leaves the object at about
  // half the frame. Bangladesh is a blob and the box's corners are empty sea,
  // and it is one of those empty corners that ends up setting the distance.
  // Measured with the overlays hidden, box-fitting filled 54% of the width and
  // 47% of the height at 1440px. So fit the convex hull of the blocks instead:
  // a few dozen points, computed once, that the country actually reaches.
  const CORNERS = (() => {
    const pts = [];
    for (let i = 0; i < N; i++) pts.push([S.ii[i], S.jj[i]]);
    pts.sort((p, q) => p[0] - q[0] || p[1] - q[1]);
    const cr = (o, a2, b) =>
      (a2[0] - o[0]) * (b[1] - o[1]) - (a2[1] - o[1]) * (b[0] - o[0]);
    const half = src => {
      const h = [];
      for (const p of src) {
        while (h.length >= 2 && cr(h[h.length - 2], h[h.length - 1], p) <= 0) h.pop();
        h.push(p);
      }
      h.pop();
      return h;
    };
    const hull = half(pts).concat(half(pts.slice().reverse()));
    const out = [];
    for (const [i, j] of hull) {
      const x = (i - CX) * CELL, z = (j - CY) * CELL;
      out.push([x, 0, z], [x, TOPY, z]);
    }
    return out;
  })();

  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const AZ0 = -0.62;
  // A portrait frame -- a phone -- shows a shallow view of a wide country as a
  // thin band with empty page above and below it. Tilting towards overhead
  // makes the silhouette taller and fills the frame. Measured with the
  // overlays hidden: at 390px this takes the vertical fill from 30% to 54%.
  // Once the reader drags, their angle wins and this stops applying.
  const elFor = asp => Math.min(1.26, Math.max(0.74, 0.74 + (1.62 - asp) * 0.40));
  let az = AZ0, el = 0.80, clock = 0, userTurned = false, drag = null;
    // ALIVE ON ARRIVAL. This was `playing = false` until 29 December, so every
  // page in this portfolio loaded a single frozen frame and waited to be
  // clicked -- which is how the founder found it: "you see a chunk of map and
  // there's no animation". The reference these pages are built against moves
  // the moment you land on it, and house-style rule 4 says time is the thing
  // that animates. It now does, by default.
  //
  // Tied to prefers-reduced-motion rather than switched on unconditionally,
  // because autoplaying motion is exactly what that preference exists to turn
  // off. The page suite already creates its comparison page with
  // reducedMotion: 'reduce', so the still path stays the one the screenshot
  // checks run against.
  let epochF = 0, playing = !reduced, sentA = -1;

  function resize() {
    const r = cv.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = Math.max(2, Math.round(r.width * dpr));
    cv.height = Math.max(2, Math.round(r.height * dpr));
  }
  new ResizeObserver(resize).observe(cv);
  resize();

  cv.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY }; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener('pointerup', () => { drag = null; });
  cv.addEventListener('pointermove', e => {
    if (!drag) return;
    userTurned = true;
    az -= (e.clientX - drag.x) * 0.006;
    el = Math.min(1.45, Math.max(0.24, el - (e.clientY - drag.y) * 0.005));
    drag = { x: e.clientX, y: e.clientY };
  });

  // ---- ui ---------------------------------------------------------------
  const yearEl = document.getElementById('year');
  const noteEl = document.getElementById('yearnote');
  const scrub = document.getElementById('scrub');
  const playBtn = document.getElementById('play');
  // The control must not lie about the state it is in. With autoplay on, a
  // button reading "Play" is wrong the instant the page loads, and a reader
  // who presses it STOPS the thing they were trying to start.
  playBtn.textContent = playing ? 'Pause' : 'Play';
  playBtn.setAttribute('aria-pressed', String(playing));
  const satBtns = [...document.querySelectorAll('[data-sat]')];
  const thrBtns = [...document.querySelectorAll('[data-thr]')];
  const legendEl = document.getElementById('legendyears');

  function stopPlay() {
    playing = false;
    playBtn.textContent = 'Play';
    playBtn.setAttribute('aria-pressed', 'false');
  }

  function setSat(s) {
    sat = s;
    satBtns.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.sat === s)));
    const years = state().years;
    scrub.max = String(years.length - 1);
    epochF = Math.min(epochF, years.length - 1);
    recomputeFirst();
    if (gl) { gl.bindBuffer(gl.ARRAY_BUFFER, bF); gl.bufferSubData(gl.ARRAY_BUFFER, 0, first); }
    sentA = -1;
    legendYears();
    buildChart(); label();
  }
  function setThr(t) {
    thresh = t;
    thrBtns.forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.thr === t)));
    recomputeFirst();
    if (gl) { gl.bindBuffer(gl.ARRAY_BUFFER, bF); gl.bufferSubData(gl.ARRAY_BUFFER, 0, first); }
    buildChart(); label();
  }
  satBtns.forEach(b => b.addEventListener('click', () => { stopPlay(); setSat(b.dataset.sat); }));
  thrBtns.forEach(b => b.addEventListener('click', () => setThr(+b.dataset.thr)));
  playBtn.addEventListener('click', () => {
    // Opening on the last year means Play would otherwise do nothing visible
    // for one frame and then jump. Rewind first.
    if (!playing && epochF >= state().years.length - 1) { epochF = 0; label(); }
    playing = !playing;
    playBtn.textContent = playing ? 'Pause' : 'Play';
    playBtn.setAttribute('aria-pressed', String(playing));
  });
  scrub.addEventListener('input', () => {
    stopPlay();
    epochF = +scrub.value;
    label();              // the readout follows the scrubber, not only playback
  });

  function legendYears() {
    const y = state().years;
    legendEl.textContent = `${y[0]} → ${y[y.length - 1]}`;
  }

  function label() {
    const { years, R } = state(), NE = years.length;
    const i = Math.max(0, Math.min(NE - 1, Math.round(epochF)));
    const y = years[i];
    yearEl.textContent = y;
    const mea = DATA.measured[sat][String(y)];
    const acc = DATA.access.series[String(y)];
    const km = mea ? mea.lit_km2[String(thresh)] : null;
    const pct = km === null ? null : 100 * km / DATA.mask.area_km2;
    const bits = [];
    if (km !== null) bits.push(`${group(km)} km² lit · ${pct.toFixed(2)}% of the country`);
    bits.push(acc === undefined
      ? 'electricity access — not yet published for this year'
      : `${acc}% of people had electricity`);
    noteEl.textContent = bits.join('\n');
    if (+scrub.value !== i) scrub.value = String(i);
  }

  // ---- the chart --------------------------------------------------------
  // Three series on ONE axis, each indexed to its own first year = 100. Lit
  // area is in km2 and access is in per cent; putting them on two y-scales
  // would let the shapes be dialled into any story at all. Indexing is the
  // honest way to compare two quantities that do not share a unit, and the
  // shapes are the whole point: access climbs and then flattens, the light
  // stays flat and then climbs.
  const COL = { snpp: '#1d6fa8', noaa20: '#7a7a1a', access: '#a63f6e' };
  function series() {
    const out = [];
    for (const s of SATS) {
      const years = M.satellites[s];
      const v = years.map(y => DATA.measured[s][String(y)].lit_km2[String(thresh)]);
      out.push({ key: s, name: DATA.satellite_names[s], years, v,
                 col: COL[s], dash: null, muted: s !== sat });
    }
    const ay = Object.keys(DATA.access.series).map(Number)
      .filter(y => y >= M.satellites.snpp[0]).sort((a, b) => a - b);
    out.push({ key: 'access', name: 'Electricity access', years: ay,
               v: ay.map(y => DATA.access.series[String(y)]),
               col: COL.access, dash: '5 4', muted: false, reference: true });
    return out;
  }

  function buildChart() {
    const host = document.getElementById('chart');
    const all = series();
    const W = 820, H = 340, PL = 54, PR = 158, PT = 26, PB = 42;
    const years = M.satellites.snpp;
    const x0 = years[0], x1 = years[years.length - 1];
    const base = {};
    const snppIdx = (() => {
      const s = all.find(x => x.key === 'snpp');
      return y => 100 * s.v[s.years.indexOf(y)] / s.v[0];
    })();
    const idx = all.map(s => {
      // Suomi NPP and the reference series are indexed to their own first
      // year. NOAA-20 is pinned to Suomi NPP's index in the first year the two
      // share, so one line continues the other and their slopes -- which is
      // all that is being compared -- sit on one scale.
      const anchor = s.key === 'noaa20' ? snppIdx(s.years[0]) : 100;
      base[s.key] = anchor;
      return s.v.map(v => anchor * v / s.v[0]);
    });
    let hi = 100;
    for (const a of idx) for (const v of a) hi = Math.max(hi, v);
    hi = Math.ceil(hi / 25) * 25;
    const sx = y => PL + (y - x0) / (x1 - x0) * (W - PL - PR);
    const sy = v => H - PB - (v - 50) / (hi - 50) * (H - PT - PB);

    const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    let g = '';
    for (let v = 100; v <= hi; v += 50)
      g += `<line class="grid" x1="${PL}" x2="${W - PR}" y1="${sy(v).toFixed(1)}" y2="${sy(v).toFixed(1)}"/>`
         + `<text class="tick" x="${PL - 8}" y="${(sy(v) + 4).toFixed(1)}" text-anchor="end">${v}</text>`;
    for (const y of years) if (y % 3 === 2012 % 3 || y === x1)
      g += `<text class="tick" x="${sx(y).toFixed(1)}" y="${H - PB + 18}" text-anchor="middle">${y}</text>`;
    g += `<line class="axis" x1="${PL}" x2="${W - PR}" y1="${sy(100).toFixed(1)}" y2="${sy(100).toFixed(1)}"/>`;

    // Right-hand labels, pushed apart so two series ending at a similar level
    // do not print through each other.
    const ends = all.map((s, k) => ({ k, y: sy(idx[k][idx[k].length - 1]) }))
                    .sort((p, q) => p.y - q.y);
    for (let i = 1; i < ends.length; i++)
      if (ends[i].y - ends[i - 1].y < 34) ends[i].y = ends[i - 1].y + 34;
    const labelY = [];
    ends.forEach(e => { labelY[e.k] = e.y; });

    let paths = '', labels = '', dots = '';
    all.forEach((s, k) => {
      const d = s.years.map((y, i) => `${i ? 'L' : 'M'}${sx(y).toFixed(1)} ${sy(idx[k][i]).toFixed(1)}`).join(' ');
      paths += `<path d="${d}" fill="none" stroke="${s.col}" stroke-width="2"`
            + `${s.dash ? ` stroke-dasharray="${s.dash}"` : ''}`
            + ` stroke-linecap="round" opacity="${s.muted ? 0.45 : 1}"/>`;
      const ly = labelY[k], ty = sy(idx[k][idx[k].length - 1]);
      if (Math.abs(ly - ty) > 2)
        labels += `<path d="M${(W - PR - 2).toFixed(1)} ${ty.toFixed(1)}`
               + ` L${(W - PR + 4).toFixed(1)} ${ly.toFixed(1)}" fill="none"`
               + ` stroke="${s.col}" stroke-width="1" opacity=".5"/>`;
      labels += `<text class="slab" x="${W - PR + 8}" y="${(ly + 4).toFixed(1)}" fill="${s.col}">`
             + `${esc(s.name)}</text>`
             + `<text class="sval" x="${W - PR + 8}" y="${(ly + 19).toFixed(1)}">`
             + `${Math.round(idx[k][idx[k].length - 1])}</text>`;
      s.years.forEach((y, i) => {
        dots += `<circle class="hit" r="9" cx="${sx(y).toFixed(1)}" cy="${sy(idx[k][i]).toFixed(1)}"`
             + ` data-s="${esc(s.name)}" data-y="${y}" data-i="${Math.round(idx[k][i])}"`
             + ` data-v="${s.reference ? s.v[i] + '% of people' : group(s.v[i]) + ' km²'}"/>`;
      });
    });
    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Indexed change in lit area and in electricity access, 2012 to 2026">`
      + `<title>Lit area and electricity access, each indexed to its first year = 100</title>`
      + g + paths + labels + dots + `</svg><div id="tip" hidden></div>`;
    const tip = host.querySelector('#tip');
    host.querySelectorAll('.hit').forEach(c => {
      const show = () => {
        tip.hidden = false;
        tip.textContent = `${c.dataset.s} · ${c.dataset.y}\n${c.dataset.v} · index ${c.dataset.i}`;
        const b = c.getBoundingClientRect(), h = host.getBoundingClientRect();
        tip.style.left = `${b.left - h.left + 14}px`;
        tip.style.top = `${b.top - h.top - 6}px`;
      };
      c.addEventListener('pointerenter', show);
      c.addEventListener('focus', show);
      c.addEventListener('pointerleave', () => { tip.hidden = true; });
      c.addEventListener('blur', () => { tip.hidden = true; });
      c.setAttribute('tabindex', '0');
    });
  }

  // ---- frame ------------------------------------------------------------
  let last = performance.now();
  // ROOM FOR THE TEXT PANEL. On a wide screen the panel stands beside the
  // object, never on it: the share of the canvas it takes from the left is
  // measured from the page itself, the camera is fitted to what is left, and
  // the picture is slid into the middle of that. On a narrow screen the panel
  // is above the canvas and takes nothing. tools/covered.cjs measures it.
  let padL = 0, padAt = -1e9;
  function room(now) {
    if (now - padAt < 400) return padL;
    padAt = now;
    const c = document.querySelector('.card'), h = document.querySelector('header');
    const s = cv.getBoundingClientRect();
    if (!c || !h || !s.width || getComputedStyle(c).position !== 'absolute') return (padL = 0);
    document.documentElement.style.setProperty('--head', h.offsetHeight + 'px');
    const right = Math.max(c.getBoundingClientRect().right, h.getBoundingClientRect().right);
    return (padL = Math.min(0.5, Math.max(0, (right - s.left + 8) / s.width)));
  }
  function slide(m, k) { for (let i = 0; i < 4; i++) m[4 * i] += k * m[4 * i + 3]; return m; }

  function frame(t) {
    const dt = Math.min((t - last) / 1000, 0.05); last = t;
    clock += dt;
    if (!drag && !userTurned) {
      el = elFor(cv.width / cv.height);
      if (!reduced) az = AZ0 + 0.16 * Math.sin(clock * 0.14);
    }
    const { years, R } = state(), NE = years.length;
    if (playing) {
      epochF += dt / 0.58;
      if (epochF > NE - 1) epochF = 0;
      label();
    }
    const ef = Math.max(0, Math.min(NE - 1, epochF));
    const i0 = Math.min(NE - 2, Math.floor(ef)), fr = Math.max(0, ef - i0);
    if (i0 !== sentA) {
      gl.bindBuffer(gl.ARRAY_BUFFER, bA); gl.bufferSubData(gl.ARRAY_BUFFER, 0, R[i0]);
      gl.bindBuffer(gl.ARRAY_BUFFER, bB); gl.bufferSubData(gl.ARRAY_BUFFER, 0, R[Math.min(NE - 1, i0 + 1)]);
      sentA = i0;
    }
    const asp = cv.width / cv.height;
    const pad = room(performance.now()), aspIn = asp * (1 - pad);
    const dir = [Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)];
    const right = norm(cross([0, 1, 0], dir));
    const up = cross(dir, right);
    const tt = 1 / Math.tan(FOV / 2);
    let need = 0;
    for (const c of CORNERS) {
      const r = sub(c, TARGET);
      const q = dot(r, dir);
      const d = q + Math.max(Math.abs(dot(r, right)) * tt / aspIn, Math.abs(dot(r, up)) * tt);
      if (d > need) need = d;
    }
    const dist = need / 0.97;
    const eye = [TARGET[0] + dir[0] * dist, TARGET[1] + dir[1] * dist, TARGET[2] + dir[2] * dist];
    const VP = M4.mul(M4.persp(FOV, asp, 1, 4000), M4.look(eye, TARGET, [0, 1, 0]));
    gl.viewport(0, 0, cv.width, cv.height);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(prog);
    slide(VP, pad);
    gl.uniformMatrix4fv(U.uVP, false, VP);
    gl.uniform2f(U.uCentre, CX, CY);
    gl.uniform1f(U.uCell, CELL);
    gl.uniform1f(U.uVert, VERT_KM);
    gl.uniform1f(U.uPlate, PLATE_KM);
    gl.uniform1f(U.uMix, fr);
    gl.uniform1f(U.uEpoch, ef);
    gl.uniform1f(U.uThresh, thresh);
    gl.uniform1f(U.uTop, TOP_RAD);
    gl.uniform1f(U.uNE, NE);
    gl.bindVertexArray(vao);
    gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, N);
    gl.bindVertexArray(null);
    requestAnimationFrame(frame);
  }

  window.__lightsReady = {
    marks: N, satellites: SATS,
    epochs: Object.fromEntries(SATS.map(s => [s, M.satellites[s].length])),
    get sat() { return sat; },
    get thresh() { return thresh; },
    get epoch() { return Math.round(epochF); },
    get firstLitCount() { let c = 0; for (let i = 0; i < N; i++) if (first[i] >= 0) c++; return c; },
  };
  setSat('snpp'); setThr(thresh);
  epochF = state().years.length - 1; label();
  requestAnimationFrame(frame);
}

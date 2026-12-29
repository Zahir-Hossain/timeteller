// ---- payload -------------------------------------------------------------
function decode(b64) {
  const s = atob(b64), n = s.length, u = new Uint8Array(n);
  for (let i = 0; i < n; i++) u[i] = s.charCodeAt(i);
  return u;
}

// marks.bin: per mark, u16 col, u16 row, then 17 bytes holding one 4-bit value
// per season. The value is the number of offered MNDWI thresholds the block
// cleared that season, so "water at threshold index t" is exactly "value > t",
// and 15 means the season did not measure the block.
function unpack(u8, n, stride, slots) {
  const col = new Uint16Array(n), row = new Uint16Array(n);
  const nib = new Uint8Array(n * slots);
  for (let i = 0; i < n; i++) {
    const o = i * stride;
    col[i] = u8[o] | (u8[o + 1] << 8);
    row[i] = u8[o + 2] | (u8[o + 3] << 8);
    for (let s = 0; s < slots; s++) {
      const b = u8[o + 4 + (s >> 1)];
      nib[i * slots + s] = (s & 1) ? (b >> 4) : (b & 15);
    }
  }
  return { col, row, nib };
}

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

const fmt = (x, nd = 0) => x.toLocaleString('en-GB',
  { minimumFractionDigits: nd, maximumFractionDigits: nd }).replace(/,/g, ' ');
const signed = (x, nd = 0) => (x > 0 ? '+' : x < 0 ? '−' : '') + fmt(Math.abs(x), nd);

function start(DATA) {
  const cv = document.getElementById('stage');
  const gl = cv && cv.getContext('webgl2', { antialias: true, alpha: false });
  if (!gl) {
    const g = document.getElementById('nogl'); if (g) g.hidden = false;
    const s = document.getElementById('stagewrap'); if (s) s.hidden = true;
    return;
  }
  const H = DATA.marks, N = H.marks, SLOTS = H.season_slots;
  const S = unpack(decode(DATA.payload), N, H.stride, SLOTS);
  const YEARS = H.years, NS = YEARS.length;
  const NT = DATA.thresholds.length, NP = DATA.persistence.length;
  const W = H.window_seasons;

  // ---- per-mark state that depends on the threshold and the rule ----------
  const count = new Float32Array(N);
  const cat = new Float32Array(N);
  const wet = new Uint32Array(N * 2);
  const meas = new Uint32Array(N * 2);
  const dist = new Float32Array(N);
  const cell = new Float32Array(N * 2);
  {
    const [ox, oy] = H.origin_utm, [cx, cy] = H.centre_utm, m = H.block_m;
    for (let i = 0; i < N; i++) {
      cell[i*2] = S.col[i]; cell[i*2+1] = S.row[i];
      const x = ox + m * (S.col[i] + 0.5), y = oy - m * (S.row[i] + 0.5);
      dist[i] = Math.hypot(x - cx, y - cy) / 1000;
    }
    // the measured mask never changes with the threshold
    for (let i = 0; i < N; i++) {
      let lo = 0, hi = 0;
      for (let s = 0; s < NS; s++) {
        if (S.nib[i * SLOTS + s] !== H.unmeasured)
          { if (s < 32) lo |= (1 << s); else hi |= (1 << (s - 32)); }
      }
      meas[i*2] = lo >>> 0; meas[i*2+1] = hi >>> 0;
    }
  }

  // The early and the late window, as indices into the season list.
  const EARLY = [], LATE = [];
  for (let s = 0; s < W; s++) { EARLY.push(s); LATE.push(NS - W + s); }

  function rebuild(ti, pi) {
    const p = DATA.persistence[pi];
    for (let i = 0; i < N; i++) {
      const base = i * SLOTS;
      let c = 0, lo = 0, hi = 0;
      for (let s = 0; s < NS; s++) {
        const v = S.nib[base + s];
        if (v === H.unmeasured) continue;
        if (v > ti) { c++; if (s < 32) lo |= (1 << s); else hi |= (1 << (s - 32)); }
      }
      count[i] = c; wet[i*2] = lo >>> 0; wet[i*2+1] = hi >>> 0;
      let w0 = 0, n0 = 0, w1 = 0, n1 = 0;
      for (const s of EARLY) { const v = S.nib[base+s]; if (v !== H.unmeasured) { n0++; if (v > ti) w0++; } }
      for (const s of LATE)  { const v = S.nib[base+s]; if (v !== H.unmeasured) { n1++; if (v > ti) w1++; } }
      const a = n0 > 0 && w0 / n0 >= p, b = n1 > 0 && w1 / n1 >= p;
      cat[i] = (n0 === 0 || n1 === 0) ? 0 : a && b ? 1 : a ? 2 : b ? 3 : 0;
    }
  }

  // ---- gl ----------------------------------------------------------------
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
  for (const k of ['uVP','uCentre','uCell','uVert','uSeason','uMode','uRadius','uMax'])
    U[k] = gl.getUniformLocation(prog, k);
  const A = {};
  for (const k of ['aVert','aNorm','aCell','aDist','aCount','aCat','aWet','aMeas'])
    A[k] = gl.getAttribLocation(prog, k);

  const box = boxGeom();
  const buf = (target, data, usage) => {
    const b = gl.createBuffer(); gl.bindBuffer(target, b);
    gl.bufferData(target, data, usage || gl.STATIC_DRAW); return b;
  };
  const bPos = buf(gl.ARRAY_BUFFER, box.p);
  const bNrm = buf(gl.ARRAY_BUFFER, box.n);
  const bIdx = buf(gl.ELEMENT_ARRAY_BUFFER, box.i);
  const bCell = buf(gl.ARRAY_BUFFER, cell);
  const bDist = buf(gl.ARRAY_BUFFER, dist);
  const bMeas = buf(gl.ARRAY_BUFFER, meas);
  const bCount = buf(gl.ARRAY_BUFFER, count, gl.DYNAMIC_DRAW);
  const bCat = buf(gl.ARRAY_BUFFER, cat, gl.DYNAMIC_DRAW);
  const bWet = buf(gl.ARRAY_BUFFER, wet, gl.DYNAMIC_DRAW);

  const vao = gl.createVertexArray();
  gl.bindVertexArray(vao);
  const fattr = (loc, b, size, div) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
    if (div) gl.vertexAttribDivisor(loc, 1);
  };
  fattr(A.aVert, bPos, 3, 0); fattr(A.aNorm, bNrm, 3, 0);
  fattr(A.aCell, bCell, 2, 1); fattr(A.aDist, bDist, 1, 1);
  fattr(A.aCount, bCount, 1, 1); fattr(A.aCat, bCat, 1, 1);
  for (const [loc, b] of [[A.aWet, bWet], [A.aMeas, bMeas]]) {
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribIPointer(loc, 2, gl.UNSIGNED_INT, 0, 0);
    gl.vertexAttribDivisor(loc, 1);
  }
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, bIdx);
  gl.bindVertexArray(null);

  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.CULL_FACE);
  gl.clearColor(0.949, 0.937, 0.910, 1);

  function upload() {
    gl.bindBuffer(gl.ARRAY_BUFFER, bCount); gl.bufferSubData(gl.ARRAY_BUFFER, 0, count);
    gl.bindBuffer(gl.ARRAY_BUFFER, bCat); gl.bufferSubData(gl.ARRAY_BUFFER, 0, cat);
    gl.bindBuffer(gl.ARRAY_BUFFER, bWet); gl.bufferSubData(gl.ARRAY_BUFFER, 0, wet);
  }

  // ---- camera ------------------------------------------------------------
  // Relief is deliberately shallow. A 90 m block is a third of a pixel at this
  // zoom, so tall columns stop being marks on a map and become a thicket that
  // hides whatever is behind it -- at 7.2 km of relief the river occluded the
  // wetland and the picture read as the opposite of the measurement. The whole
  // record of 33 seasons is 1.9 km of height against a 53 km frame.
  const CELL = H.block_m / 1000, VERT_KM = 1.9, FOV = 0.58;
  // Centre on the marks, not on the grid: the drawn blocks fill a quarter of
  // the frame's area and sit off its middle, so centring the grid put the
  // object to one side with empty page on the other. Span is the diagonal of
  // their bounding box, because the plate turns -- fitting the longer side
  // alone clipped the corners at every yaw but one.
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (let i = 0; i < N; i++) {
    const x = S.col[i], y = S.row[i];
    if (x < x0) x0 = x; if (x > x1) x1 = x;
    if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  const ctr = [(x0 + x1) / 2, (y0 + y1) / 2];
  const span = Math.hypot((x1 - x0 + 1) * CELL, (y1 - y0 + 1) * CELL);
  let yaw = -0.42, pitch = 0.96, zoom = 1, drag = null;
  let mode = 0, season = 0, playing = false, raf = 0;

  // Fit the frame rather than guess a distance: the stage is much wider than it
  // is tall at desktop widths and much squarer on a phone, so a fixed multiple
  // of the span overflowed at one width and left the object small at another.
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

  function fitDistance(asp) {
    const t = Math.tan(FOV / 2);
    const half = span * 0.5;
    return Math.max(half / t, half / (t * Math.max(asp, 0.001))) * 1.02;
  }

  function view() {
    const asp0 = Math.max(cv.width / Math.max(cv.height, 1), 0.001);
    const pad = room(performance.now());
    const r = fitDistance(asp0 * (1 - pad)) / zoom;
    const e = [Math.sin(yaw) * Math.cos(pitch) * r,
               Math.sin(pitch) * r,
               Math.cos(yaw) * Math.cos(pitch) * r];
    return slide(M4.mul(M4.persp(FOV, asp0, span * 0.04, span * 12), M4.look(e, [0,0,0], [0,1,0])), pad);
  }

  function resize() {
    const r = cv.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    gl.viewport(0, 0, cv.width, cv.height);
  }

  let radius = DATA.radii_km.indexOf(DATA.default_radius);
  if (radius < 0) radius = DATA.radii_km.length - 1;
  let thr = DATA.thresholds.indexOf(DATA.default_threshold);
  if (thr < 0) thr = 2;
  let pers = DATA.default_persistence_index;

  function draw() {
    resize();
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(prog);
    gl.uniformMatrix4fv(U.uVP, false, view());
    gl.uniform2f(U.uCentre, ctr[0], ctr[1]);
    gl.uniform1f(U.uCell, CELL);
    gl.uniform1f(U.uVert, VERT_KM);
    gl.uniform1f(U.uSeason, season);
    gl.uniform1f(U.uMode, mode);
    gl.uniform1f(U.uRadius, DATA.radii_km[radius]);
    gl.uniform1f(U.uMax, NS);
    gl.bindVertexArray(vao);
    gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, N);
    gl.bindVertexArray(null);
  }
  let pending = false;
  function render() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; draw(); });
  }

  // ---- readouts ----------------------------------------------------------
  const el = id => document.getElementById(id);
  function readout() {
    const sw = DATA.swing[thr][pers];
    const was = sw[0][radius], now = sw[1][radius];
    const lost = sw[2][radius], gained = sw[3][radius], kept = sw[4][radius];
    const pc = was > 0 ? 100 * (now - was) / was : NaN;
    el('bigpc').textContent = isFinite(pc) ? signed(Math.round(pc)) + '%' : '—';
    el('bigpc').dataset.sign = pc > 1 ? 'up' : pc < -1 ? 'down' : 'flat';
    el('bigwhat').textContent = pc < 0 ? 'less water than in the 1990s'
                               : pc > 0 ? 'more water than in the 1990s'
                               : 'the same water as in the 1990s';
    el('rWas').textContent = fmt(was, 1);
    el('rNow').textContent = fmt(now, 1);
    el('rLost').textContent = fmt(lost, 1);
    el('rGained').textContent = fmt(gained, 1);
    el('rKept').textContent = fmt(kept, 1);
    el('rRule').textContent =
      `MNDWI > ${DATA.thresholds[thr] >= 0 ? '+' : '\u2212'}` +
      `${Math.abs(DATA.thresholds[thr]).toFixed(2)}\n` +
      `wet in ${DATA.persistence_labels[pers]} seasons\n` +
      `within ${DATA.radii_km[radius]} km of the centre`;
    el('vThr').textContent = (DATA.thresholds[thr] >= 0 ? '+' : '−') +
      Math.abs(DATA.thresholds[thr]).toFixed(2);
    el('vPers').textContent = DATA.persistence_labels[pers];
    el('vRad').textContent = DATA.radii_km[radius] + ' km';
    sparkMark();
  }

  // ---- the season series, drawn once, marked live ------------------------
  const SPARK = { w: 760, h: 92, pad: 6 };
  function sparkInit() {
    const s = el('spark'); if (!s) return;
    const ser = DATA.season_water_km2[DATA.series_threshold_index];  // held at MNDWI > 0
    const mx = Math.max(...ser), mn = 0;
    const X = i => SPARK.pad + i * (SPARK.w - 2 * SPARK.pad) / (NS - 1);
    const Y = v => SPARK.h - SPARK.pad - (v - mn) / (mx - mn) * (SPARK.h - 2 * SPARK.pad);
    let bars = '';
    for (let i = 0; i < NS; i++) {
      bars += `<rect x="${(X(i) - 3.1).toFixed(1)}" y="${Y(ser[i]).toFixed(1)}" ` +
              `width="6.2" height="${(SPARK.h - SPARK.pad - Y(ser[i])).toFixed(1)}" ` +
              `rx="1" class="sb" data-i="${i}"></rect>`;
      if (YEARS[i] % 10 === 0)
        bars += `<text x="${X(i).toFixed(1)}" y="${SPARK.h - 0.5}" class="sx">${YEARS[i]}</text>`;
    }
    s.innerHTML =
      `<line x1="${SPARK.pad}" y1="${SPARK.h - SPARK.pad}" x2="${SPARK.w - SPARK.pad}" ` +
      `y2="${SPARK.h - SPARK.pad}" class="sa"></line>${bars}` +
      `<rect id="sparkcur" x="0" y="0" width="6.2" height="0" rx="1" class="sc"></rect>`;
    el('sparkmax').textContent = fmt(mx, 0);
    SPARK.X = X; SPARK.Y = Y; SPARK.ser = ser;
  }
  function sparkMark() {
    const c = el('sparkcur'); if (!c || !SPARK.X) return;
    const i = Math.round(season);
    c.setAttribute('x', (SPARK.X(i) - 3.1).toFixed(1));
    c.setAttribute('y', SPARK.Y(SPARK.ser[i]).toFixed(1));
    c.setAttribute('height', (SPARK.h - SPARK.pad - SPARK.Y(SPARK.ser[i])).toFixed(1));
    el('sparkyear').textContent = YEARS[i];
    el('sparkval').textContent = fmt(SPARK.ser[i], 0);
    const sc = DATA.scenes[String(YEARS[i])];
    el('sparkmeta').textContent = sc
      ? `${sc.date} · ${sc.platform.replace('landsat-', 'Landsat ')} · ` +
        `${Math.round(sc.measured_frac * 100)}% of the frame measured`
      : '';
  }

  // ---- controls ----------------------------------------------------------
  const sThr = el('cThr'), sPers = el('cPers'), sRad = el('cRad'), sSeason = el('cSeason');
  sThr.max = NT - 1; sThr.value = thr;
  sPers.max = NP - 1; sPers.value = pers;
  sRad.max = DATA.radii_km.length - 1; sRad.value = radius;
  sSeason.max = NS - 1; sSeason.value = 0;

  let rebuildTimer = 0;
  function scheduleRebuild() {
    el('busy').hidden = false;
    clearTimeout(rebuildTimer);
    rebuildTimer = setTimeout(() => {
      rebuild(thr, pers); upload(); el('busy').hidden = true; render();
    }, 30);
  }
  sThr.addEventListener('input', () => { thr = +sThr.value; readout(); scheduleRebuild(); });
  sPers.addEventListener('input', () => { pers = +sPers.value; readout(); scheduleRebuild(); });
  sRad.addEventListener('input', () => { radius = +sRad.value; readout(); render(); });
  sSeason.addEventListener('input', () => {
    season = +sSeason.value; if (!mode) setMode(1); sparkMark(); render();
  });

  const bMode = el('bMode');
  function setMode(m) {
    mode = m;
    bMode.setAttribute('aria-pressed', String(!!m));
    bMode.textContent = m ? 'Show the whole record' : 'Show one season';
    el('seasonrow').dataset.active = String(!!m);
    render();
  }
  bMode.addEventListener('click', () => { if (mode) stop(); setMode(mode ? 0 : 1); });

  const bPlay = el('bPlay');
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let last = 0;
  function tick(t) {
    if (!playing) return;
    if (!last) last = t;
    season += (t - last) / 1000 * 2.2;
    last = t;
    if (season >= NS - 1) { season = NS - 1; stop(); setMode(0); }
    sSeason.value = Math.round(season);
    sparkMark(); draw();
    if (playing) raf = requestAnimationFrame(tick);
  }
  function play() {
    if (!mode) setMode(1);
    if (season >= NS - 1) season = 0;
    playing = true; last = 0;
    bPlay.setAttribute('aria-pressed', 'true'); bPlay.textContent = 'Pause';
    raf = requestAnimationFrame(tick);
  }
  function stop() {
    playing = false; cancelAnimationFrame(raf);
    bPlay.setAttribute('aria-pressed', 'false'); bPlay.textContent = 'Play';
  }
  bPlay.addEventListener('click', () => playing ? stop() : play());
  window.addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'BUTTON') return;
    if (e.code === 'Space') { e.preventDefault(); playing ? stop() : play(); }
  });

  // ---- pointer -----------------------------------------------------------
  cv.addEventListener('pointerdown', e => {
    drag = { x: e.clientX, y: e.clientY, yaw, pitch };
    cv.setPointerCapture(e.pointerId);
  });
  cv.addEventListener('pointermove', e => {
    if (!drag) return;
    yaw = drag.yaw - (e.clientX - drag.x) * 0.006;
    pitch = Math.min(1.45, Math.max(0.22, drag.pitch + (e.clientY - drag.y) * 0.005));
    render();
  });
  const end = e => { if (drag) { drag = null; try { cv.releasePointerCapture(e.pointerId); } catch (_) {} } };
  cv.addEventListener('pointerup', end);
  cv.addEventListener('pointercancel', end);
  cv.addEventListener('wheel', e => {
    e.preventDefault();
    zoom = Math.min(3.2, Math.max(0.72, zoom * Math.exp(-e.deltaY * 0.0014)));
    render();
  }, { passive: false });

  new ResizeObserver(render).observe(cv);
  window.addEventListener('resize', render);

  // ---- go ----------------------------------------------------------------
  rebuild(thr, pers); upload();
  sparkInit(); readout(); setMode(0);
  el('busy').hidden = true;
  el('marksn').textContent = fmt(N, 0);
  draw();
  if (!reduce) setTimeout(() => { if (!playing && !drag) play(); }, 900);
}

function start(DATA, BIN) {
  const el = id => document.getElementById(id);
  const cv = el('stage');
  const gl = cv.getContext('webgl2', { antialias: true, alpha: false });
  if (!gl) { el('fallback').hidden = false; return; }

  // ---- payload -------------------------------------------------------
  const raw = Uint8Array.from(atob(BIN), c => c.charCodeAt(0));
  const N = DATA.marks;
  const dv = new DataView(raw.buffer);
  const cell = new Float32Array(N * 2), sid = new Float32Array(N), rad = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    const o = i * 6;
    cell[i * 2] = dv.getUint16(o, true);
    cell[i * 2 + 1] = dv.getUint16(o + 2, true);
    sid[i] = dv.getUint8(o + 4);
    rad[i] = dv.getUint8(o + 5) === 255 ? 99 : dv.getUint8(o + 5);
  }
  el('marksn').textContent = N.toLocaleString('en-GB');

  const CELL = DATA.frame.block_m / 1000;            // km per block
  const NS = DATA.sanctuaries.length;
  const DAYS = new Float32Array(6);
  DATA.sanctuaries.forEach(s => { DAYS[s.index] = s.closed_days; });
  // 92 days must be visibly taller than 61 without the plate becoming a wall:
  // the frame is 207 km tall, so a day is worth a fifth of a kilometre.
  const VERT = 0.2;

  // closed[sanctuaryIndex][dayOfYear-1]
  const closed = DATA.sanctuaries.map(s => {
    const a = new Uint8Array(DATA.ndays);
    s.closed_doy.forEach(d => { a[d - 1] = 1; });
    return a;
  });

  // ---- geometry ------------------------------------------------------
  const box = (() => {
    const p = [], n = [], idx = [];
    const F = [[[0,0,1],[[-.5,-.5,.5],[.5,-.5,.5],[.5,.5,.5],[-.5,.5,.5]]],
               [[0,0,-1],[[.5,-.5,-.5],[-.5,-.5,-.5],[-.5,.5,-.5],[.5,.5,-.5]]],
               [[1,0,0],[[.5,-.5,.5],[.5,-.5,-.5],[.5,.5,-.5],[.5,.5,.5]]],
               [[-1,0,0],[[-.5,-.5,-.5],[-.5,-.5,.5],[-.5,.5,.5],[-.5,.5,-.5]]],
               [[0,1,0],[[-.5,.5,.5],[.5,.5,.5],[.5,.5,-.5],[-.5,.5,-.5]]]];
    F.forEach(([nn, vs]) => {
      const b = p.length / 3;
      vs.forEach(v => { p.push(...v); n.push(...nn); });
      idx.push(b, b + 1, b + 2, b, b + 2, b + 3);
    });
    return { p: new Float32Array(p), n: new Float32Array(n), i: new Uint16Array(idx) };
  })();

  const M4 = {
    persp(f, a, n, fa) { const t = 1 / Math.tan(f / 2);
      return [t / a,0,0,0, 0,t,0,0, 0,0,(fa+n)/(n-fa),-1, 0,0,2*fa*n/(n-fa),0]; },
    look(e, c, u) {
      const z = nrm(sub(e, c)), x = nrm(cross(u, z)), y = cross(z, x);
      return [x[0],y[0],z[0],0, x[1],y[1],z[1],0, x[2],y[2],z[2],0,
              -dot(x,e),-dot(y,e),-dot(z,e),1]; },
    mul(a, b) { const o = new Array(16).fill(0);
      for (let i=0;i<4;i++) for (let j=0;j<4;j++) for (let k=0;k<4;k++)
        o[i*4+j] += a[k*4+j]*b[i*4+k];
      return o; }
  };
  const sub=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]];
  const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
  const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const nrm=a=>{const l=Math.hypot(...a)||1;return [a[0]/l,a[1]/l,a[2]/l];};

  function compile(t, src) {
    const s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }
  const prog = gl.createProgram();
  gl.attachShader(prog, compile(gl.VERTEX_SHADER, VS));
  gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, FS));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));

  const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
  const buf = (data, loc, n, div) => {
    const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, n, gl.FLOAT, false, 0, 0);
    if (div) gl.vertexAttribDivisor(loc, 1);
  };
  buf(box.p, 0, 3, 0); buf(box.n, 1, 3, 0);
  buf(cell, 2, 2, 1); buf(sid, 3, 1, 1); buf(rad, 4, 1, 1);
  const ib = gl.createBuffer();
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, box.i, gl.STATIC_DRAW);
  gl.bindVertexArray(null);

  const U = {};
  ['uVP','uCentre','uCell','uVert','uRadIdx'].forEach(k => U[k] = gl.getUniformLocation(prog, k));
  U.uLit = gl.getUniformLocation(prog, 'uLit');
  U.uDays = gl.getUniformLocation(prog, 'uDays');
  gl.enable(gl.DEPTH_TEST);
  gl.clearColor(0.949, 0.941, 0.910, 1);

  // ---- camera: fit the data, never guess a distance -------------------
  let x0=Infinity,x1=-Infinity,y0=Infinity,y1=-Infinity;
  for (let i = 0; i < N; i++) {
    const x = cell[i*2], y = cell[i*2+1];
    if (x<x0) x0=x; if (x>x1) x1=x; if (y<y0) y0=y; if (y>y1) y1=y;
  }
  const ctr = [((x0+x1)/2+0.5)*CELL, ((y0+y1)/2+0.5)*CELL];
  const span = Math.hypot((x1-x0+1)*CELL, (y1-y0+1)*CELL);
  const FOV = 0.62;
  let yaw = -0.68, pitch = 0.90, zoom = 1, drag = null;
  // The subject is 100 km wide and 207 km tall. A fixed multiple of its
  // diagonal -- which is what the earlier chapters use, on roughly square
  // subjects -- left it small with empty page around it on a wide stage and
  // pushed it off the bottom on a narrow one. So the distance is SOLVED:
  // project the data's own bounding box, including its relief, and scale the
  // distance until the box fills the frame. Six iterations is far more than
  // it needs; the projection is close to inverse in the distance.
  const corners = [];
  const hx0 = (x0 + 0) * CELL - ctr[0], hx1 = (x1 + 1) * CELL - ctr[0];
  const hz0 = (y0 + 0) * CELL - ctr[1], hz1 = (y1 + 1) * CELL - ctr[1];
  const hy = 92 * VERT;                       // the tallest a mark can stand
  for (const X of [hx0, hx1]) for (const Y of [0, hy]) for (const Z of [hz0, hz1])
    corners.push([X, Y, Z, 1]);
  function viewAt(r, asp) {
    const e = [Math.sin(yaw)*Math.cos(pitch)*r, Math.sin(pitch)*r, Math.cos(yaw)*Math.cos(pitch)*r];
    return M4.mul(M4.persp(FOV, asp, Math.max(span*0.02, r*0.02), span*12),
                  M4.look(e, [0,0,0], [0,1,0]));
  }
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

  let fitKey = '', fitR = span;
  function fitDistance(asp, pad) {
    const key = `${asp.toFixed(4)}|${pad.toFixed(3)}|${yaw.toFixed(3)}|${pitch.toFixed(3)}`;
    if (key === fitKey) return fitR;
    let r = span;
    for (let k = 0; k < 6; k++) {
      const vp = viewAt(r, asp);
      let mx = 1e-6;
      for (const c of corners) {
        const w = vp[3]*c[0] + vp[7]*c[1] + vp[11]*c[2] + vp[15];
        if (w <= 1e-6) { mx = 1e9; break; }
        mx = Math.max(mx,
          Math.abs((vp[0]*c[0] + vp[4]*c[1] + vp[8]*c[2] + vp[12]) / w) / (1 - pad),
          Math.abs((vp[1]*c[0] + vp[5]*c[1] + vp[9]*c[2] + vp[13]) / w));
      }
      r *= mx / 0.95;                         // 5% of the frame as margin
    }
    fitKey = key; fitR = r;
    return r;
  }
  function view() {
    const asp = Math.max(cv.width / Math.max(cv.height, 1), 0.001);
    const pad = room(performance.now());
    return slide(viewAt(fitDistance(asp, pad) / zoom, asp), pad);
  }
  function resize() {
    const r = cv.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, Math.round(r.width*dpr)), h = Math.max(1, Math.round(r.height*dpr));
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    gl.viewport(0, 0, cv.width, cv.height);
  }

  // ---- state ---------------------------------------------------------
  let day = 60;                       // 1 March, the first day of the closure
  // Play moves `day` in fractions, and the calendar is indexed by whole days.
  // Indexing it with the fraction gave undefined, which reads as "open", so for
  // three weeks the year ran past with no sanctuary ever closing and a date of
  // "7.600000000000108 August" beside it. Everything that looks a day up uses this.
  const today = () => Math.max(1, Math.min(DATA.ndays, Math.floor(day)));
  let radIdx = DATA.radii_km.indexOf(DATA.default_radius_km);
  if (radIdx < 0) radIdx = 1;
  const lit = new Float32Array(6);
  const target = new Float32Array(6);

  function setTargets() {
    for (let i = 1; i <= NS; i++) target[i] = closed[i-1][today()-1] ? 1 : 0;
  }
  function draw() {
    resize();
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(prog);
    gl.uniformMatrix4fv(U.uVP, false, view());
    gl.uniform2f(U.uCentre, ctr[0], ctr[1]);
    gl.uniform1f(U.uCell, CELL);
    gl.uniform1f(U.uVert, VERT);
    gl.uniform1f(U.uRadIdx, radIdx);
    gl.uniform1fv(U.uLit, lit);
    gl.uniform1fv(U.uDays, DAYS);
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

  // ---- readouts ------------------------------------------------------
  const MON = ['January','February','March','April','May','June','July',
               'August','September','October','November','December'];
  const MLEN = [31,28,31,30,31,30,31,31,30,31,30,31];
  function dateOf(d) {
    let m = 0, k = d;
    while (k > MLEN[m]) { k -= MLEN[m]; m++; }
    return { m, d: k, text: k + ' ' + MON[m] };
  }
  function areaAt(radiusIdx) {
    const r = DATA.radii_km[radiusIdx], t = DATA.default_threshold;
    return DATA.sensitivity.find(s => s.radius_km === r && s.threshold === t);
  }
  function readout() {
    const dt = dateOf(today());
    el('rDate').textContent = dt.text;
    const row = areaAt(radIdx);
    const on = DATA.sanctuaries.filter(s => closed[s.index-1][today()-1]);
    const km2 = on.reduce((a, s) => a + row.by_sanctuary[s.key], 0);
    el('bignum').textContent = on.length;
    el('bigof').textContent = 'of the ' + NS + ' mapped sanctuaries closed';
    el('bignum').dataset.zero = String(on.length === 0);
    el('rArea').textContent = km2 < 1 ? '0' : Math.round(km2).toLocaleString('en-GB');
    el('rWhich').textContent = on.length
      ? on.map(s => s.name).join(', ')
      : 'No hilsa sanctuary is closed on this date.';
    el('rRadius').textContent = DATA.radii_km[radIdx].toFixed(0) + ' km';
    el('rDate2').textContent = dt.text;
    el('vRadius').textContent = DATA.radii_km[radIdx].toFixed(0) + ' km';
    el('rTotal').textContent = Math.round(row.protected_km2).toLocaleString('en-GB');
    // brood ban is a different instrument over an area this page cannot draw
    const bb = today() >= 281 && today() <= 302;          // 8-29 October, the 2026 dates
    el('rBrood').hidden = !bb;
    dayMark();
  }

  // ---- the year strip -------------------------------------------------
  const strip = el('strip'), sctx = strip.getContext('2d');
  function drawStrip() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const r = strip.getBoundingClientRect();
    strip.width = Math.round(r.width*dpr); strip.height = Math.round(r.height*dpr);
    const W = strip.width, H = strip.height;
    sctx.clearRect(0,0,W,H);
    const n = DATA.ndays, bw = W / n;
    for (let d = 0; d < n; d++) {
      const k = DATA.calendar.per_day[d];
      sctx.fillStyle = k === 0 ? '#e4e0d4' : (k === 1 ? '#8aa3c9' : '#9c3f5d');
      sctx.fillRect(d*bw, 0, Math.max(bw, 1), H);
    }
    const x = (day - 0.5) * bw;
    sctx.fillStyle = '#1b1d1c';
    sctx.fillRect(Math.max(0, x - dpr), 0, 2*dpr, H);
  }
  function dayMark() { drawStrip(); }

  // ---- controls -------------------------------------------------------
  const sDay = el('cDay'), sRad = el('cRadius'), bPlay = el('bPlay');
  sDay.max = String(DATA.ndays);
  sDay.value = String(day);
  sRad.max = String(DATA.radii_km.length - 1);
  sRad.value = String(radIdx);
  sDay.addEventListener('input', () => {
    day = +sDay.value;
    setTargets();
    // Snap when the reader is scrubbing. The easing lives in the play loop,
    // so without this the card changed and the object did not: dragging the
    // scrubber moved the date and left every reach at the height it had.
    // Found by the page suite, not by looking at it.
    if (!playing) for (let i = 1; i <= NS; i++) lit[i] = target[i];
    readout(); render();
  });
  sRad.addEventListener('input', () => { radIdx = +sRad.value; readout(); render(); });

  let playing = false, raf = 0, last = 0;
  function tick(t) {
    if (!playing) return;
    if (!last) last = t;
    const dt = Math.min((t - last) / 1000, 0.2);
    last = t;
    day += dt * 42;                             // six weeks a second
    if (day > DATA.ndays) day = 1;
    sDay.value = String(Math.round(day));
    setTargets(); ease(dt); readout(); draw();
    if (playing) raf = requestAnimationFrame(tick);
  }
  function ease(dt) {
    // snap-free but bounded: a closure arrives over about a fifth of a second
    const k = Math.min(1, dt * 6.5);
    for (let i = 1; i <= NS; i++) lit[i] += (target[i] - lit[i]) * k;
  }
  function play() {
    playing = true; last = 0;
    bPlay.setAttribute('aria-pressed', 'true'); bPlay.textContent = 'Pause';
    raf = requestAnimationFrame(tick);
  }
  function stop() {
    playing = false; cancelAnimationFrame(raf);
    bPlay.setAttribute('aria-pressed', 'false'); bPlay.textContent = 'Play';
    for (let i = 1; i <= NS; i++) lit[i] = target[i];
    render();
  }
  bPlay.addEventListener('click', () => playing ? stop() : play());
  window.addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'BUTTON') return;
    if (e.code === 'Space') { e.preventDefault(); playing ? stop() : play(); }
  });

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
  const end = e => { if (drag) { cv.releasePointerCapture(e.pointerId); drag = null; } };
  cv.addEventListener('pointerup', end); cv.addEventListener('pointercancel', end);
  window.addEventListener('resize', () => { drawStrip(); render(); });

  setTargets();
  for (let i = 1; i <= NS; i++) lit[i] = target[i];
  readout(); drawStrip(); draw();
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!reduce) setTimeout(() => { if (!playing && !drag) play(); }, 900);
}

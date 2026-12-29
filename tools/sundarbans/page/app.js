// ---- payload -------------------------------------------------------------
function b64bytes(b64) {
  const s = atob(b64), n = s.length, u = new Uint8Array(n);
  for (let i = 0; i < n; i++) u[i] = s.charCodeAt(i);
  return u;
}
// The occurrence grid is deflated before it is base64'd: 2.08 MB of bytes
// become 0.88 MB, and a page that has to carry every setting the reader can
// choose cannot afford the raw form. If the browser has no DecompressionStream
// the figure is dropped and the reader is told, because every number in the
// prose was measured in Python and still holds without it.
async function inflate(bytes) {
  if (typeof DecompressionStream !== 'function') throw new Error('no DecompressionStream');
  const ds = new DecompressionStream('deflate');
  const r = new Response(new Blob([bytes]).stream().pipeThrough(ds));
  return new Uint8Array(await r.arrayBuffer());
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

const nbsp = (s) => String(s).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
const km2 = (v) => nbsp(Math.round(v)) + ' km²';

function fail(msg) {
  const n = document.getElementById('nogl');
  n.textContent = msg;
  n.hidden = false;
  document.getElementById('figure').hidden = true;
}

// ---- renderer ------------------------------------------------------------
async function start(DATA) {
  const G = DATA.grid, NE = DATA.epochs.length;
  const cv = document.getElementById('stage');
  const gl = cv.getContext('webgl2', { antialias: true, alpha: false });
  if (!gl) {
    fail('This figure needs WebGL 2, which this browser has not provided. '
       + 'Every number quoted below was measured in Python and still holds.');
    return;
  }
  let cells;
  try {
    cells = await inflate(b64bytes(DATA.payload));
  } catch (e) {
    fail('This figure needs DecompressionStream, which this browser has not '
       + 'provided. Every number quoted below was measured in Python and still holds.');
    return;
  }
  const want = G.nc * G.nr * NE * 3;
  if (cells.length !== want) {
    fail('The figure’s data did not arrive intact (' + cells.length + ' bytes, '
       + 'expected ' + want + ').');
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
  for (const k of ['uVP','uOcc','uGrid','uCentre','uCell','uVert','uEpoch','uLayer','uCut','uMode'])
    U[k] = gl.getUniformLocation(prog, k);
  const A = {};
  for (const k of ['aVert','aNorm','aCell']) A[k] = gl.getAttribLocation(prog, k);

  // one R8 texture: epochs across, the three cut-offs down
  const TW = G.nc * NE, TH = G.nr * 3;
  const maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE);
  if (TW > maxTex || TH > maxTex) {
    fail('This figure needs a ' + TW + '×' + TH + ' texture and this browser '
       + 'allows ' + maxTex + '. Every number quoted below still holds.');
    return;
  }
  const packed = new Uint8Array(TW * TH);
  for (let layer = 0; layer < 3; layer++)
    for (let e = 0; e < NE; e++)
      for (let y = 0; y < G.nr; y++) {
        const src = ((layer * NE + e) * G.nr + y) * G.nc;
        packed.set(cells.subarray(src, src + G.nc), (layer * G.nr + y) * TW + e * G.nc);
      }
  const tex = gl.createTexture();
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, TW, TH, 0, gl.RED, gl.UNSIGNED_BYTE, packed);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.uniform1i(U.uOcc, 0);

  const box = boxGeom();
  const buffer = (target, data) => {
    const b = gl.createBuffer(); gl.bindBuffer(target, b);
    gl.bufferData(target, data, gl.STATIC_DRAW); return b;
  };
  const N = G.nc * G.nr;
  const cellIdx = new Float32Array(N * 2);
  for (let y = 0, i = 0; y < G.nr; y++) for (let x = 0; x < G.nc; x++, i++) {
    cellIdx[i * 2] = x; cellIdx[i * 2 + 1] = y;
  }
  const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
  const bPos = buffer(gl.ARRAY_BUFFER, box.p);
  gl.enableVertexAttribArray(A.aVert); gl.vertexAttribPointer(A.aVert, 3, gl.FLOAT, false, 0, 0);
  const bNrm = buffer(gl.ARRAY_BUFFER, box.n);
  gl.enableVertexAttribArray(A.aNorm); gl.vertexAttribPointer(A.aNorm, 3, gl.FLOAT, false, 0, 0);
  buffer(gl.ARRAY_BUFFER, cellIdx);
  gl.enableVertexAttribArray(A.aCell); gl.vertexAttribPointer(A.aCell, 2, gl.FLOAT, false, 0, 0);
  gl.vertexAttribDivisor(A.aCell, 1);
  buffer(gl.ELEMENT_ARRAY_BUFFER, box.i);
  gl.bindVertexArray(null);

  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.CULL_FACE);
  gl.clearColor(0.957, 0.945, 0.918, 1);

  const CELL = G.render_res_m / 1000, VERT_KM = 3.4, FOV = 0.56;
  const CX = (G.nc - 1) / 2, CY = (G.nr - 1) / 2;
  const HX = G.nc / 2 * CELL, HZ = G.nr / 2 * CELL;
  const TARGET = [0, VERT_KM * 0.34, 0];
  // The drawn marks fill the window completely -- every cell of the grid is an
  // instance, water included -- so here the convex hull of the mark positions
  // IS the rectangle, and its eight corners are the whole of it. The camera
  // distance is solved from them every frame, so the object fills the frame at
  // any viewport and anywhere in the orbit.
  const CORNERS = [];
  for (const sx of [-1, 1]) for (const sy of [0, 1]) for (const sz of [-1, 1])
    CORNERS.push([sx * HX, sy * VERT_KM, sz * HZ]);

  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  // The window is 88 km north to south against 60 km across, so which way it
  // should be turned depends on the shape of the frame it is being drawn in.
  // In a landscape frame north goes to the left and the long axis runs the
  // long way across; in a portrait frame north goes back to the top. Measured:
  // turning it took a 1440 px frame from 45% to 77% of its width, and leaving
  // it turned would have cost a 390 px frame the same thing in reverse. The
  // compass in the legend is driven from the camera, so it stays true at any
  // aspect and after any drag.
  const AZ_LAND = -1.44, AZ_PORT = -0.12;
  let az = AZ_LAND, el = 0.92, clock = 0, drag = null, userTurned = false;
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
  let epochF = 0, playing = !reduced, layer = 1, tauI = 2, mode = 0;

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
    el = Math.min(1.46, Math.max(0.22, el - (e.clientY - drag.y) * 0.005));
    drag = { x: e.clientX, y: e.clientY };
  });

  const epochEl = document.getElementById('epoch');
  const noteEl = document.getElementById('epochnote');
  const scrub = document.getElementById('scrub');
  const playBtn = document.getElementById('play');
  // The control must not lie about the state it is in. With autoplay on, a
  // button reading "Play" is wrong the instant the page loads, and a reader
  // who presses it STOPS the thing they were trying to start.
  playBtn.textContent = playing ? 'Pause' : 'Play';
  playBtn.setAttribute('aria-pressed', String(playing));
  const tau = document.getElementById('tau');
  const tauOut = document.getElementById('tauout');
  const compass = document.getElementById('compass');
  const cutOut = document.getElementById('cutout');
  const ledger = document.getElementById('ledger');
  scrub.max = String(NE - 1);
  tau.max = String(DATA.taus.length - 1);
  tau.value = String(tauI);

  function setting() {
    return DATA.settings[layer * DATA.taus.length + tauI];
  }
  function label() {
    const i = Math.max(0, Math.min(NE - 1, Math.round(epochF)));
    const e = DATA.epochs[i], s = setting();
    epochEl.textContent = e.label;
    noteEl.textContent = e.n_scenes + ' scenes · '
      + e.platforms.map(p => p.replace('landsat-', 'L')).join(' ');
    ledger.textContent = km2(s.land_km2[i]) + ' land'
      + (i ? ' · −' + km2(s.lost_by_epoch_km2[i]) + ' · +' + km2(s.gained_by_epoch_km2[i])
           : ' · the baseline');
    tauOut.textContent = Math.round(DATA.taus[tauI] * 100) + '%';
    cutOut.textContent = (DATA.mndwi[layer] >= 0 ? '+' : '−')
      + Math.abs(DATA.mndwi[layer]).toFixed(2);
    if (+scrub.value !== i) scrub.value = String(i);
  }
  playBtn.addEventListener('click', () => {
    playing = !playing;
    playBtn.textContent = playing ? 'Pause' : 'Play';
    playBtn.setAttribute('aria-pressed', String(playing));
  });
  scrub.addEventListener('input', () => {
    playing = false; playBtn.textContent = 'Play';
    playBtn.setAttribute('aria-pressed', 'false');
    epochF = +scrub.value; label();
  });
  tau.addEventListener('input', () => { tauI = +tau.value; label(); });
  document.querySelectorAll('[data-layer]').forEach(b => b.addEventListener('click', () => {
    layer = +b.dataset.layer;
    document.querySelectorAll('[data-layer]').forEach(x =>
      x.setAttribute('aria-pressed', String(+x.dataset.layer === layer)));
    label();
  }));
  document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => {
    mode = +b.dataset.mode;
    document.querySelectorAll('[data-mode]').forEach(x =>
      x.setAttribute('aria-pressed', String(+x.dataset.mode === mode)));
    document.getElementById('stagewrap').dataset.mode = String(mode);
  }));

  let last = performance.now(), drawn = 0, lastDeg = 999;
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
    const aspNow = cv.width / Math.max(cv.height, 1);
    const turn = Math.max(0, Math.min(1, (aspNow - 0.82) / 0.46));
    const azBase = AZ_PORT + (AZ_LAND - AZ_PORT) * turn;
    if (!drag && !userTurned) az = azBase + (reduced ? 0 : 0.17 * Math.sin(clock * 0.15));
    if (playing) {
      epochF += dt / 0.80;
      if (epochF > NE - 1) epochF = 0;
      label();
    }
    const asp = cv.width / cv.height;
    const pad = room(performance.now()), aspIn = asp * (1 - pad);
    // A portrait frame gets a steeper view. A shallow look at a tall subject in
    // a tall frame is a band with empty page above and below it; lifting the
    // camera towards overhead as the frame gets taller than it is wide puts the
    // silhouette back into the space available. The reader's own drag wins.
    const elAuto = Math.min(1.32, 0.92 + 0.46 * Math.max(0, 1 - asp));
    const elUse = userTurned ? el : elAuto;
    const dir = [Math.sin(az) * Math.cos(elUse), Math.sin(elUse), Math.cos(az) * Math.cos(elUse)];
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
    const dist = need / 0.985;
    const eye = [TARGET[0] + dir[0] * dist, TARGET[1] + dir[1] * dist, TARGET[2] + dir[2] * dist];
    const VP = M4.mul(M4.persp(FOV, asp, 1, 4000), M4.look(eye, TARGET, [0, 1, 0]));
    gl.viewport(0, 0, cv.width, cv.height);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(prog);
    slide(VP, pad);
    gl.uniformMatrix4fv(U.uVP, false, VP);
    gl.uniform3f(U.uGrid, G.nc, G.nr, NE);
    gl.uniform2f(U.uCentre, CX, CY);
    gl.uniform1f(U.uCell, CELL);
    gl.uniform1f(U.uVert, VERT_KM);
    gl.uniform1f(U.uEpoch, Math.max(0, Math.min(NE - 1, epochF)));
    gl.uniform1f(U.uLayer, layer);
    gl.uniform1f(U.uCut, 1 - DATA.taus[tauI]);
    gl.uniform1f(U.uMode, mode);
    gl.bindVertexArray(vao);
    gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, N);
    gl.bindVertexArray(null);
    // Which way north points on screen, written into the legend. North is -z
    // in the grid, because row 0 of the raster is its northern edge.
    const nx = dot([0, 0, -1], right), ny = dot([0, 0, -1], up);
    const deg = Math.atan2(nx, ny) * 180 / Math.PI;
    if (compass && Math.abs(deg - lastDeg) > 1) {
      compass.style.transform = 'rotate(' + deg.toFixed(0) + 'deg)';
      lastDeg = deg;
    }
    drawn++;
    window.__sundarbansReady = { instances: N, epochs: NE, frames: drawn,
                                 texture: [TW, TH] };
    requestAnimationFrame(frame);
  }
  label();
  requestAnimationFrame(frame);
}

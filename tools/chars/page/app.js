// ---- payload -------------------------------------------------------------
function decode(b64) {
  const s = atob(b64), n = s.length, u = new Uint8Array(n);
  for (let i = 0; i < n; i++) u[i] = s.charCodeAt(i);
  return u;
}
function slabs(u8, nC, nR) {
  // byte layout, written by build_page.py in this order
  let o = 0;
  const take = (bytes) => { const s = u8.slice(o, o + bytes); o += bytes; return s; };
  const bits0 = new Uint32Array(take(nC * 4).buffer);
  const bits1 = new Uint32Array(take(nC * 4).buffer);
  const cx = new Uint16Array(take(nC * 2).buffer);
  const cy = new Uint16Array(take(nC * 2).buffer);
  const cnt = take(nC);
  const rx = new Uint16Array(take(nR * 2).buffer);
  const ry = new Uint16Array(take(nR * 2).buffer);
  return { bits0, bits1, cx, cy, cnt, rx, ry };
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

// ---- renderer ------------------------------------------------------------
function start(DATA) {
  const cv = document.getElementById('stage');
  const gl = cv.getContext('webgl2', { antialias: true, alpha: false });
  if (!gl) {
    document.getElementById('nogl').hidden = false;
    document.getElementById('stagewrap').hidden = true;
    return;
  }
  const S = slabs(decode(DATA.payload), DATA.nChar, DATA.nRiver);
  const G = DATA.grid, YEARS = DATA.years, NE = YEARS.length;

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
  for (const k of ['uVP','uCentre','uCell','uVert','uEpoch','uMode','uMax','uFlat'])
    U[k] = gl.getUniformLocation(prog, k);
  const A = {};
  for (const k of ['aVert','aNorm','aCell','aCount','aBits'])
    A[k] = gl.getAttribLocation(prog, k);

  const box = boxGeom();
  function buffer(target, data) {
    const b = gl.createBuffer(); gl.bindBuffer(target, b);
    gl.bufferData(target, data, gl.STATIC_DRAW); return b;
  }
  const bPos = buffer(gl.ARRAY_BUFFER, box.p);
  const bNrm = buffer(gl.ARRAY_BUFFER, box.n);
  const bIdx = buffer(gl.ELEMENT_ARRAY_BUFFER, box.i);

  function instanceVao(cx, cy, cnt, bits0, bits1, n) {
    const cells = new Float32Array(n * 2);
    for (let i = 0; i < n; i++) { cells[i*2] = cx[i]; cells[i*2+1] = cy[i]; }
    const counts = new Float32Array(n);
    if (cnt) for (let i = 0; i < n; i++) counts[i] = cnt[i];
    const bits = new Uint32Array(n * 2);
    if (bits0) for (let i = 0; i < n; i++) { bits[i*2] = bits0[i]; bits[i*2+1] = bits1[i]; }
    else bits.fill(0xffffffff);

    const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, bPos);
    gl.enableVertexAttribArray(A.aVert); gl.vertexAttribPointer(A.aVert, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, bNrm);
    gl.enableVertexAttribArray(A.aNorm); gl.vertexAttribPointer(A.aNorm, 3, gl.FLOAT, false, 0, 0);
    buffer(gl.ARRAY_BUFFER, cells);
    gl.enableVertexAttribArray(A.aCell); gl.vertexAttribPointer(A.aCell, 2, gl.FLOAT, false, 0, 0);
    gl.vertexAttribDivisor(A.aCell, 1);
    buffer(gl.ARRAY_BUFFER, counts);
    gl.enableVertexAttribArray(A.aCount); gl.vertexAttribPointer(A.aCount, 1, gl.FLOAT, false, 0, 0);
    gl.vertexAttribDivisor(A.aCount, 1);
    buffer(gl.ARRAY_BUFFER, bits);
    gl.enableVertexAttribArray(A.aBits); gl.vertexAttribIPointer(A.aBits, 2, gl.UNSIGNED_INT, 0, 0);
    gl.vertexAttribDivisor(A.aBits, 1);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, bIdx);
    gl.bindVertexArray(null);
    return vao;
  }

  const vaoChar = instanceVao(S.cx, S.cy, S.cnt, S.bits0, S.bits1, DATA.nChar);
  const rCnt = new Uint8Array(DATA.nRiver); rCnt.fill(1);
  const vaoRiver = instanceVao(S.rx, S.ry, rCnt, null, null, DATA.nRiver);

  const DRAW = { char: DATA.nChar, river: DATA.nRiver };
  let uEpochSent = -1;
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.CULL_FACE);
  gl.clearColor(0.957, 0.945, 0.918, 1);

  const CELL = G.cell_m / 1000, VERT_KM = 0.46, FOV = 0.56;
  const B = DATA.bbox;                       // drawn-cell bounds, in cell indices
  const CX = (B[0] + B[2]) / 2, CY = (B[1] + B[3]) / 2;
  const HX = (B[2] - B[0]) / 2 * CELL, HZ = (B[3] - B[1]) / 2 * CELL;
  const TOP = DATA.maxCount * VERT_KM;
  // 0.52, not 0.30. The camera looks at this point, so raising it lifts the
  // object in the frame. At 0.30 the fit reserved room above for the tallest
  // spikes and the reach sat in the bottom two thirds with a band of empty
  // page over it.
  const TARGET = [0, TOP * 0.52, 0];
  // The eight corners of the box the data actually occupies. The camera
  // distance is solved from these every frame, so the object fills the frame
  // at any viewport and at any point in the orbit rather than being framed
  // for one screen by a number somebody typed.
  // THE CONVEX HULL OF THE MARKS, NOT THE CORNERS OF THEIR BOX.
  //
  // This fitted to the eight corners of the bounding box until 29 December,
  // which is the failure rule 7 of the house style was written about and which
  // nobody had applied to this chapter. The subject here is a braided river
  // reach: a thin ribbon running diagonally across a 42 by 62 km box, so the
  // box's corners are empty floodplain, and an empty corner set the camera
  // distance. Measured before: the object spanned about 31% of a 1440 px
  // frame, floating in dead page.
  //
  // The hull is a few dozen points over ~92,000 cells, computed once at load
  // by a monotone chain, and the per-frame fit loop is unchanged -- it just
  // runs over points that are actually occupied.
  function hull(pts) {
    pts = pts.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const cross2 = (o, a, b) =>
      (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const half = (src) => {
      const out = [];
      for (const q of src) {
        while (out.length >= 2 && cross2(out[out.length - 2], out[out.length - 1], q) <= 0) out.pop();
        out.push(q);
      }
      out.pop();
      return out;
    };
    return half(pts).concat(half(pts.slice().reverse()));
  }
  const SAMPLE = (() => {
    const pts = [];
    const add = (xs, ys, n) => {
      if (!xs) return;
      // Every 7th cell is plenty for a hull over tens of thousands of marks,
      // and the extremes are kept explicitly so the sample cannot shrink it.
      let minx = Infinity, maxx = -Infinity, miny = Infinity, maxy = -Infinity;
      for (let i = 0; i < n; i++) {
        const X = (xs[i] - CX) * CELL, Z = (ys[i] - CY) * CELL;
        if (i % 7 === 0) pts.push([X, Z]);
        if (X < minx) minx = X; if (X > maxx) maxx = X;
        if (Z < miny) miny = Z; if (Z > maxy) maxy = Z;
      }
      pts.push([minx, miny], [minx, maxy], [maxx, miny], [maxx, maxy]);
    };
    add(S.cx, S.cy, DATA.nChar);
    add(S.rx, S.ry, DATA.nRiver);
    return pts;
  })();
  const HULL_XZ = (() => {
    const h = SAMPLE.length > 2 ? hull(SAMPLE) : SAMPLE;
    return h.length > 2 ? h : [[-HX, -HZ], [HX, -HZ], [HX, HZ], [-HX, HZ]];
  })();

  // WHICH WAY ROUND THE OBJECT IS, SOLVED RATHER THAN TYPED -- house-style
  // rule 12, which this chapter never had. The azimuth was the constant
  // -1.02 rad, so the reach ran DIAGONALLY across the frame and its own
  // length was what limited the fit: measured, 31% of a 1440 px frame with
  // dead page either side, and fitting the camera to the convex hull instead
  // of the bounding box changed that by nothing, because the hull of a
  // diagonal ribbon is still diagonal.
  //
  // This subject is a river reach: a long thin thing with one obvious axis.
  // The axis is the dominant eigenvector of the marks' own 2x2 covariance,
  // and the screen's horizontal direction is proportional to
  // (cos az, -sin az), so putting the long axis across a landscape frame is
  // just az = atan2(-uz, ux). A portrait frame wants it the other way, which
  // is a quarter turn, interpolated on the frame's aspect exactly as rule 12
  // describes.
  const PRINCIPAL = (() => {
    let mx = 0, mz = 0;
    for (const [X, Z] of SAMPLE) { mx += X; mz += Z; }
    mx /= SAMPLE.length; mz /= SAMPLE.length;
    let sxx = 0, szz = 0, sxz = 0;
    for (const [X, Z] of SAMPLE) {
      const dx = X - mx, dz = Z - mz;
      sxx += dx * dx; szz += dz * dz; sxz += dx * dz;
    }
    // Dominant eigenvector of [[sxx, sxz], [sxz, szz]].
    const tr = sxx + szz, det = sxx * szz - sxz * sxz;
    const lam = tr / 2 + Math.sqrt(Math.max(0, tr * tr / 4 - det));
    let ux = sxz, uz = lam - sxx;
    if (Math.abs(ux) + Math.abs(uz) < 1e-9) { ux = 1; uz = 0; }
    const L = Math.hypot(ux, uz);
    return [ux / L, uz / L];
  })();
  const AZ_LAND = Math.atan2(-PRINCIPAL[1], PRINCIPAL[0]);
  const AZ_PORT = AZ_LAND + Math.PI / 2;
  const CORNERS = [];
  for (const [X, Z] of HULL_XZ) for (const sy of [0, 1]) CORNERS.push([X, sy * TOP, Z]);
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const AZ0 = -1.02;
  let az = AZ0, el = 0.84, dist = 120, azBase = AZ0, clock = 0;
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
  let epochF = 0, playing = !reduced, mode = 0, modeTarget = 0, userTurned = false;
  let drag = null;

  // Only the drawing buffer is set here. Writing cv.style.width/height as
  // well fights the layout: the canvas is sized by CSS, and setting its style
  // from the parent's box makes it overflow a flex column and then be shrunk,
  // leaving the buffer the wrong size for the box it ends up in.
  function resize() {
    const r = cv.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = Math.max(2, Math.round(r.width * dpr));
    cv.height = Math.max(2, Math.round(r.height * dpr));
  }
  new ResizeObserver(resize).observe(cv);
  resize();

  cv.addEventListener('pointerdown', e => { drag = { x: e.clientX, y: e.clientY }; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener('pointerup', e => { drag = null; });
  cv.addEventListener('pointermove', e => {
    if (!drag) return;
    userTurned = true;
    az -= (e.clientX - drag.x) * 0.006;
    el = Math.min(1.45, Math.max(0.22, el - (e.clientY - drag.y) * 0.005));
    drag = { x: e.clientX, y: e.clientY };
  });

  const yearEl = document.getElementById('year');
  const noteEl = document.getElementById('yearnote');
  const scrub = document.getElementById('scrub');
  const playBtn = document.getElementById('play');
  // The control must not lie about the state it is in. With autoplay on, a
  // button reading "Play" is wrong the instant the page loads, and a reader
  // who presses it STOPS the thing they were trying to start.
  playBtn.textContent = playing ? 'Pause' : 'Play';
  playBtn.setAttribute('aria-pressed', String(playing));
  const modeBtns = [...document.querySelectorAll('[data-mode]')];
  scrub.max = String(NE - 1);

  function setMode(m) {
    modeTarget = m;
    modeBtns.forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.mode === m)));
    document.getElementById('timebar').dataset.active = m ? 'yes' : 'no';
  }
  modeBtns.forEach(b => b.addEventListener('click', () => setMode(+b.dataset.mode)));
  playBtn.addEventListener('click', () => {
    playing = !playing;
    if (playing && modeTarget === 0) setMode(1);
    playBtn.textContent = playing ? 'Pause' : 'Play';
    playBtn.setAttribute('aria-pressed', String(playing));
  });
  scrub.addEventListener('input', () => {
    playing = false; playBtn.textContent = 'Play'; playBtn.setAttribute('aria-pressed', 'false');
    if (modeTarget === 0) setMode(1);
    epochF = +scrub.value;
    label();            // the readout must follow the scrubber, not only playback
  });

  function label() {
    const i = Math.round(epochF), y = YEARS[Math.max(0, Math.min(NE - 1, i))];
    yearEl.textContent = y;
    const e = DATA.epochs[Math.max(0, Math.min(NE - 1, i))];
    if (e) {
      const ha = Math.round(e.char_ha).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '\u202f');
      const d = new Date(e.date + 'T00:00:00Z');
      const when = d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
      noteEl.textContent = `${e.n_chars} islands · ${ha} ha\n${e.platform.replace('landsat-', 'Landsat ')} · ${when} ${YEARS[i]}`;
    } else noteEl.textContent = '';
    if (+scrub.value !== i) scrub.value = String(i);
  }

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
    // A gentle rock rather than a full orbit: a long thin subject in a wide
    // frame has one good orientation, and spinning past it costs more than it
    // gives. Dragging takes over completely.
    // Rule 12: long axis across a landscape frame, up a portrait one.
    {
      const aspNow = cv.width / Math.max(cv.height, 1);
      const turn = Math.max(0, Math.min(1, (aspNow - 0.82) / 0.46));
      azBase = AZ_PORT + (AZ_LAND - AZ_PORT) * turn;
    }
    if (!drag && !userTurned) az = azBase + (reduced ? 0 : 0.20 * Math.sin(clock * 0.16));
    mode += (modeTarget - mode) * Math.min(1, dt * 6);
    // Snap once it is close. An exponential ease never actually arrives, and
    // the residual moves every edge by a fraction of a pixel for ever, which
    // makes two renders of one season differ and any check comparing them
    // meaningless.
    if (Math.abs(modeTarget - mode) < 0.002) mode = modeTarget;
    if (playing) {
      epochF += dt / 0.62;
      if (epochF > NE - 1) epochF = 0;
      label();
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
    // 1.02, not 0.96: the object is drawn slightly LARGER than the frame so
    // that it reaches the edges and the relief bleeds off the top and bottom,
    // the way the reference crops its own subject. The horizontal extent is
    // what carries the measurement here -- it is a river reach, and cropping
    // its ends would remove measured ground -- so the overfill is kept small
    // and the frame is tall rather than the object being cut in half.
    dist = need / 1.02;
    const eye = [TARGET[0] + dir[0] * dist, TARGET[1] + dir[1] * dist, TARGET[2] + dir[2] * dist];
    const VP = M4.mul(M4.persp(FOV, asp, 1, 1600), M4.look(eye, TARGET, [0, 1, 0]));
    gl.viewport(0, 0, cv.width, cv.height);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(prog);
    slide(VP, pad);
    gl.uniformMatrix4fv(U.uVP, false, VP);
    gl.uniform2f(U.uCentre, CX, CY);
    gl.uniform1f(U.uCell, CELL);
    gl.uniform1f(U.uVert, VERT_KM);
    gl.uniform1f(U.uMax, DATA.maxCount);
    gl.uniform1f(U.uMode, mode);
    uEpochSent = Math.max(0, Math.min(NE - 1, epochF));
    gl.uniform1f(U.uEpoch, uEpochSent);

    gl.uniform1f(U.uFlat, 1);
    gl.bindVertexArray(vaoRiver);
    gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, DRAW.river);
    gl.uniform1f(U.uFlat, 0);
    gl.bindVertexArray(vaoChar);
    gl.drawElementsInstanced(gl.TRIANGLES, box.i.length, gl.UNSIGNED_SHORT, 0, DRAW.char);
    gl.bindVertexArray(null);
    requestAnimationFrame(frame);
  }
  window.__charsReady = { nChar: DATA.nChar, nRiver: DATA.nRiver, epochs: NE };
  // Open in the mode Play opens in. Autoplay was added by flipping `playing`,
  // which skipped the one other thing the Play button does here: switch to one
  // season at a time. So the year counted up over a picture that never changed,
  // and the founder said three times that there was no animation while a check
  // that read the year said there was.
  label(); mode = playing ? 1 : 0; setMode(mode);
  requestAnimationFrame(frame);
}

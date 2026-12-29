// The river. A slab of real ground, 35 measured channel maps, and a few
// thousand strokes carried down whichever channels existed that season.
(async function () {
  const cv = document.getElementById('river'), yearEl = document.getElementById('year'),
        facts = document.getElementById('facts'), btn = document.getElementById('play');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const E = FLOW.epochs, NE = E.length, W = FLOW.w, H = FLOW.h, ND = FLOW.ndir, KM = FLOW.cell_m / 1000;
  const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const cube = new Uint8Array(await new Response(new Blob([b64(FLOWZ)]).stream()
    .pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
  const label = e => { yearEl.textContent = E[e].year; facts.textContent = E[e].river_km2.toFixed(0) + '\u00a0km² of river · ' + E[e].n_chars + ' islands'; };
  const gl = cv.getContext('webgl2', { antialias: true, alpha: true, premultipliedAlpha: true });
  if (!gl) { label(NE - 1); btn.remove(); cv.style.background = 'center/cover url(' + LAND + ')'; return; }

  // ---- crop the slab to the ground the river has used, plus a margin
  let c0 = W, c1 = 0;
  for (let i = 0; i < cube.length; i++) if (cube[i] > 1) { const c = i % W; if (c < c0) c0 = c; if (c > c1) c1 = c; }
  c0 = Math.max(0, c0 - 34); c1 = Math.min(W, c1 + 34);
  const HX = H * KM / 2, HZ = (c1 - c0) * KM / 2, CC = (c0 + c1) / 2, THICK = 1.5;

  // ---- programs
  const prog = (v, f) => { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) { const o = gl.createShader(t); gl.shaderSource(o, '#version 300 es\nprecision highp float;precision highp int;\n' + s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); gl.attachShader(p, o); } gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p)); const u = {}; for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) { const n = gl.getActiveUniform(p, i).name; u[n] = gl.getUniformLocation(p, n); } return { p, u }; };
  // World: x runs south (downstream), z runs west, y is up. North is left.
  const slab = prog(`in vec3 aP; uniform mat4 uVP; uniform vec3 uHalf; out vec3 vW; void main(){ vW = aP * uHalf; gl_Position = uVP * vec4(vW, 1.0); }`,
  `precision highp sampler2DArray; in vec3 vW; out vec4 o;
   uniform sampler2D uLand; uniform sampler2DArray uCube; uniform float uE; uniform vec3 uHalf; uniform vec4 uMap; // cell km, centre col, W, H
   void main(){
     if (vW.y < -0.001) { float d = clamp(-vW.y / (2.0 * uHalf.y), 0., 1.); o = vec4(mix(vec3(.080,.092,.095), vec3(.03,.035,.04), d), 1.); return; }
     vec2 p = vec2(uMap.y - vW.z / uMap.x, vW.x / uMap.x + uMap.w * .5);        // col, row
     float g = texture(uLand, p / uMap.zw).r;
     vec3 land = mix(mix(vec3(.022,.050,.055), vec3(.085,.125,.115), smoothstep(.0,.5,g)), vec3(.27,.335,.30), smoothstep(.45,1.,g));
     int e = int(uE); float t = fract(uE);
     vec2 q = p / uMap.zw; vec2 s = mix(texture(uCube, vec3(q, float(e))).rg, texture(uCube, vec3(q, float(min(e + 1, ${NE - 1})))).rg, smoothstep(.0, 1., t));
     float w = smoothstep(.30, .56, s.x);
     vec3 isl = mix(vec3(.10,.160,.145), vec3(.37,.46,.40), g);
     vec3 c = mix(land, isl, s.y * .85);
     c = mix(c, vec3(.010,.050,.105) + vec3(.0,.045,.085) * g, w);
     c += vec3(.02,.11,.19) * smoothstep(.08,.36,s.x) * (1. - w);               // a lit bank
     o = vec4(c, 1.);
   }`);
  const K = 13, TW = 512;
  const strokes = prog(`uniform sampler2D uHist; uniform mat4 uVP; uniform vec2 uPx; uniform int uRing, uRows; uniform vec4 uMap; uniform float uWide;
   flat out float vNew; out float vA; out float vS;
   vec4 at(int id, int k){ int r = (uRing - k + ${K * 2}) % ${K}; return texelFetch(uHist, ivec2(id % ${TW}, id / ${TW} + r * uRows), 0); }
   vec4 clip(vec2 p){ return uVP * vec4((p.y - uMap.w * .5) * uMap.x, .05, (uMap.y - p.x) * uMap.x, 1.); }
   void main(){ int id = gl_InstanceID, k = gl_VertexID >> 1; float side = float(gl_VertexID & 1) * 2. - 1.;
     vec4 h = at(id, 0); int age = int(h.z); int kk = min(k, age), k2 = min(kk + 1, age);
     vec4 a = clip(at(id, kk).xy), b = clip(at(id, k2).xy);
     if (k2 == kk) { b = a; a = clip(at(id, max(kk - 1, 0)).xy); }
     vec2 d = (a.xy / a.w - b.xy / b.w) / uPx; d = length(d) > 1e-4 ? normalize(d) : vec2(1., 0.);
     float f = float(k) / ${K - 1}.; vec4 c = clip(at(id, kk).xy);
     c.xy += vec2(-d.y, d.x) * side * uPx * uWide * (1. - f * .82) * c.w; gl_Position = c;
     vNew = floor(h.w); vA = fract(h.w) / .99 * (1. - f) * (1. - f * .35); vS = side; }`,
  `flat in float vNew; in float vA; in float vS; out vec4 o; void main(){ float e = 1. - smoothstep(.45, 1., abs(vS));
     float h = vA * vA; vec3 c = vNew > .5 ? mix(vec3(.16,.62,.50), vec3(.84,1.,.92), h) : mix(vec3(.05,.27,.74), vec3(.34,.66,1.), h);
     o = vec4(c * sqrt(vA) * e, 0.); }`);
  const shade = prog(`in vec3 aP; uniform mat4 uVP; uniform vec3 uHalf; out vec2 vQ; void main(){ vQ = aP.xz; gl_Position = uVP * vec4(aP.x * uHalf.x * 1.28, -uHalf.y * 2. - 2.6, aP.z * uHalf.z * 1.45 + 2.5, 1.); }`,
  `in vec2 vQ; out vec4 o; void main(){ vec2 q = max(abs(vQ) - vec2(.62,.52), 0.) / vec2(.38,.48); o = vec4(vec3(.03,.09,.13), 1.) * .34 * pow(clamp(1. - length(q), 0., 1.), 1.7); }`);

  // ---- geometry: a box, top at y = 0
  const P = [], quad = (a, b, c, d) => P.push(...a, ...b, ...c, ...a, ...c, ...d);
  quad([-1,0,-1],[-1,0,1],[1,0,1],[1,0,-1]);
  quad([-1,0,1],[-1,-2,1],[1,-2,1],[1,0,1]); quad([1,0,-1],[1,-2,-1],[-1,-2,-1],[-1,0,-1]);
  quad([1,0,1],[1,-2,1],[1,-2,-1],[1,0,-1]); quad([-1,0,-1],[-1,-2,-1],[-1,-2,1],[-1,0,1]);
  const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(P), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.bindVertexArray(null);
  const none = gl.createVertexArray();

  // ---- textures
  const tex = (unit, target, fn) => { const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(target, t); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(target, k, v); fn(t); return t; };
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  const img = new Image(); img.src = LAND; await img.decode();
  tex(0, gl.TEXTURE_2D, () => { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img); gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); });
  // Drawn masks are the measured ones softened by one cell, so a bank is a bank
  // and not a staircase. The strokes still read the unsoftened map.
  const soft = new Uint8Array(cube.length * 2), t1 = new Float32Array(W * H);
  for (let e = 0; e < NE; e++) for (let ch = 0; ch < 2; ch++) {
    const o = e * W * H, on = i => ch ? (cube[o + i] === 1 ? 1 : 0) : (cube[o + i] > 1 ? 1 : 0);
    for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i++) t1[i] = (on(x ? i - 1 : i) + 2 * on(i) + on(x < W - 1 ? i + 1 : i)) / 4;
    for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i++) soft[(o + i) * 2 + ch] = 255 * (t1[y ? i - W : i] + 2 * t1[i] + t1[y < H - 1 ? i + W : i]) / 4;
  }
  tex(1, gl.TEXTURE_2D_ARRAY, () => { gl.texImage3D(gl.TEXTURE_2D_ARRAY, 0, gl.RG8, W, H, NE, 0, gl.RG, gl.UNSIGNED_BYTE, soft); for (const f of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D_ARRAY, f, gl.LINEAR); });

  // ---- strokes
  const N = Math.min(innerWidth, screen.width || 9999) < 620 ? 5120 : 9728, ROWS = Math.ceil(N / TW);
  const st = new Float32Array(TW * ROWS * 4), life = new Float32Array(N), age = new Float32Array(N);
  const hist = tex(2, gl.TEXTURE_2D, () => gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, TW, ROWS * K, 0, gl.RGBA, gl.FLOAT, null));
  const cosT = new Float32Array(256), sinT = new Float32Array(256);
  for (let v = 3; v < 256; v++) { const a = (v - 2.5) / ND * 2 * Math.PI; cosT[v] = Math.cos(a); sinT[v] = Math.sin(a); }
  const wet = E.map((_, e) => { const o = []; for (let i = e * W * H, j = 0; j < W * H; i++, j++) if (cube[i] > 2) o.push(j); return Uint32Array.from(o); });
  const at = (x, y, e) => { const c = x | 0, r = y | 0; return c < 0 || r < 0 || c >= W || r >= H ? 0 : cube[e * W * H + r * W + c]; };
  const born = (i, e) => { const j = wet[e][Math.random() * wet[e].length | 0]; st[i * 4] = j % W + Math.random(); st[i * 4 + 1] = (j / W | 0) + Math.random(); age[i] = 0; life[i] = 70 + Math.random() * 170; };
  let ring = 0;
  const PACE = 0.52;                                             // cells a step, the same for every stroke
  function step(e) {
    ring = (ring + 1) % K;
    for (let i = 0; i < N; i++) {
      const o = i * 4; let x = st[o], y = st[o + 1];
      if (age[i] >= life[i]) { born(i, e); x = st[o]; y = st[o + 1]; }
      else {
        const v = at(x, y, e);
        if (v < 3) { life[i] = Math.min(life[i], age[i] + 9); }   // the channel left: fade out where it was
        else {
          let dx = cosT[v] * PACE, dy = sinT[v] * PACE, ok = false;
          for (const a of [0, .5, -.5, 1.1, -1.1]) { const c = Math.cos(a), s = Math.sin(a), nx = x + dx * c - dy * s, ny = y + dx * s + dy * c; if (ny >= H - .5) { life[i] = age[i]; break; } if (at(nx, ny, e) > 2) { x = nx; y = ny; ok = true; break; } }
          if (!ok) life[i] = Math.min(life[i], age[i] + 6);
        }
        age[i]++;
      }
      st[o] = x; st[o + 1] = y; st[o + 2] = age[i];
      const fade = Math.max(0, Math.min(1, age[i] / 14, (life[i] - age[i]) / 12));
      const fresh = e > 0 && at(x, y, e) > 1 && at(x, y, e - 1) < 2 ? 1 : 0;
      st[o + 3] = fresh + fade * .99 * [1, .62, .8, .5, .9, .7, .55][i % 7];
    }
    gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, hist);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, ring * ROWS, TW, ROWS, gl.RGBA, gl.FLOAT, st);
  }

  // ---- camera
  const mul = (a, b) => { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; };
  const cross = (a, b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]], dot = (a, b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
  const unit = a => { const l = Math.hypot(...a); return a.map(v => v / l); };
  let mx = 0, my = 0, sx = 0, sy = 0, clock = 0;
  addEventListener('pointermove', e => { mx = e.clientX / innerWidth - .5; my = e.clientY / innerHeight - .5; }, { passive: true });
  function camera() {
    const asp = cv.width / cv.height, wide = Math.max(0, Math.min(1, (asp - .75) / .65)), F = 1 / Math.tan(.30);
    // Wide frame: the river runs across it. Tall frame: north goes up and it runs down.
    const az = (1 - wide) * Math.PI / 2 + (reduced ? 0 : .055 * Math.sin(clock * .13)) - sx * .10;
    const el = .92 + (1 - wide) * .16 + (reduced ? 0 : .025 * Math.sin(clock * .17 + 1)) + sy * .06;
    // Nearest distance at which the slab still covers the frame's long side
    // and spills over it: the object is cropped by the page, not fitted into it.
    const span = wide > .5 ? HX : HZ, dist = Math.min(span * F / asp * .80, HX * F * 1.05) + 6;
    const dir = [Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)];
    const right = unit(cross([0, 1, 0], dir)), up = cross(dir, right), tgt = [wide * 1.5, 0, wide * -2.6];
    const eye = tgt.map((v, i) => v + dir[i] * dist);
    const V = new Float32Array([right[0], up[0], dir[0], 0, right[1], up[1], dir[1], 0, right[2], up[2], dir[2], 0, -dot(right, eye), -dot(up, eye), -dot(dir, eye), 1]);
    const n = 1, f = 900; return mul(new Float32Array([F / asp, 0, 0, 0, 0, F, 0, 0, 0, 0, (f + n) / (n - f), -1, 0, 0, 2 * f * n / (n - f), 0]), V);
  }
  function resize() { const r = cv.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 2); cv.width = Math.max(2, r.width * d | 0); cv.height = Math.max(2, r.height * d | 0); }
  new ResizeObserver(() => { resize(); if (reduced || !running) draw(); }).observe(cv); resize();

  let T = reduced ? NE - 1 : 0, playing = !reduced, running = true, last = 0, acc = 0, shown = -1;
  const HOLD = 1.35;                                             // seconds a season
  // Hold each channel map still, then slide to the next: the river is what
  // moves between seasons, so the change has to be quick enough to see.
  const eased = t => { const e = Math.min(t | 0, NE - 1), f = t - e; return e >= NE - 1 ? NE - 1 : e + Math.max(0, (f - .55) / .45); };
  function draw() {
    const VP = camera(), e = eased(T);
    gl.viewport(0, 0, cv.width, cv.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.bindVertexArray(vao); gl.enable(gl.BLEND); gl.disable(gl.DEPTH_TEST); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(shade.p); gl.uniformMatrix4fv(shade.u.uVP, false, VP); gl.uniform3f(shade.u.uHalf, HX, THICK / 2, HZ); gl.drawArrays(gl.TRIANGLES, 0, 6);
    gl.enable(gl.DEPTH_TEST);
    gl.useProgram(slab.p); gl.uniformMatrix4fv(slab.u.uVP, false, VP); gl.uniform3f(slab.u.uHalf, HX, THICK / 2, HZ);
    gl.uniform4f(slab.u.uMap, KM, CC, W, H); gl.uniform1f(slab.u.uE, e); gl.uniform1i(slab.u.uLand, 0); gl.uniform1i(slab.u.uCube, 1); gl.drawArrays(gl.TRIANGLES, 0, 30);
    gl.bindVertexArray(none); gl.disable(gl.DEPTH_TEST); gl.blendFuncSeparate(gl.ONE, gl.ONE, gl.ZERO, gl.ONE); gl.blendEquationSeparate(gl.MAX, gl.FUNC_ADD);
    gl.useProgram(strokes.p); gl.uniformMatrix4fv(strokes.u.uVP, false, VP); gl.uniform2f(strokes.u.uPx, 2 / cv.width, 2 / cv.height);
    gl.uniform1i(strokes.u.uRing, ring); gl.uniform1i(strokes.u.uRows, ROWS); gl.uniform4f(strokes.u.uMap, KM, CC, W, H); gl.uniform1i(strokes.u.uHist, 2);
    gl.uniform1f(strokes.u.uWide, Math.max(1.15, cv.width / 1440 * 1.9)); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, K * 2, N);
    gl.blendEquation(gl.FUNC_ADD);
    window.__home = { epoch: Math.round(e), year: E[Math.round(e)].year, playing, strokes: N, T };
  }
  const season = () => { const e = Math.round(eased(T)); if (e !== shown) { shown = e; label(e); } return e; };
  function frame(t) {
    if (!running) return;
    const dt = Math.min((t - last) / 1000 || 0, .25); last = t; clock += dt; sx += (mx - sx) * .04; sy += (my - sy) * .04;
    if (playing) { T += dt / HOLD; if (T >= NE + 1.2) T = 0; }
    const e = season(); acc += dt * 60; let n = Math.min(acc | 0, 5); acc -= acc | 0; while (n-- > 0) step(e);
    draw(); requestAnimationFrame(frame);
  }
  for (let i = 0; i < N; i++) { born(i, Math.round(T)); age[i] = Math.random() * 60 | 0; }
  for (let i = 0; i < 50; i++) step(Math.min(Math.round(T), NE - 1));
  season();
  btn.textContent = playing ? 'Pause' : 'Play'; btn.setAttribute('aria-pressed', String(playing));
  if (reduced) { btn.remove(); draw(); return; }
  btn.addEventListener('click', () => { playing = !playing; btn.textContent = playing ? 'Pause' : 'Play'; btn.setAttribute('aria-pressed', String(playing)); });
  // Do no work nobody can see.
  new IntersectionObserver(([x]) => { const was = running; running = x.isIntersecting; if (running && !was) { last = performance.now(); requestAnimationFrame(frame); } }).observe(cv);
  last = performance.now(); requestAnimationFrame(frame);
})();

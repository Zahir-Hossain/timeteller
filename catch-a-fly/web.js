// An orb web as springs and weights. Plain mechanics: every thread pulls along its own length by the measured
// stretch curve of its silk, the air drags on it, and it snaps at its measured limit. SI units throughout.
const Silk = (() => {
  // Stress in pascals against strain. "env" is the first stretch. Coming back, dragline returns 35% of the work put in and turns the rest to heat.
  const drag = { rho: 1300, d: 3.9e-6, eb: 0.27, air: 6.5e-5, heat: 0.65, ey: 0.02, E: 10e9,
    env: (e) => e < 0.02 ? 10e9 * e : e < 0.17 ? 1e6 * (Math.exp(43.1 * (e - 0.02)) - 1 + 1000 * (e - 0.02)) + 200e6 : 1e6 * (Math.exp(6.465) - 1 + 150) + 200e6 + 2087.4e6 * (e - 0.17) };
  const K = 2.185, visc = { rho: 1300, d: 2.4e-6, eb: 2.7, heat: 0.65, ey: 0.4, E: 3e6, glue: 5e-8, air: 9e-5, env: (e) => 3e6 / K * (Math.exp(K * e) - 1) };
  const kev = { rho: 1440, d: 3.9e-6, eb: 0.0277, air: 6.5e-5, heat: 0, ey: 1, E: 130e9, env: (e) => 130e9 * e };
  const N = 1024;
  for (const m of [drag, visc, kev]) { m.A = Math.PI * m.d * m.d / 4; m.s = new Float64Array(N + 2); m.w = new Float64Array(N + 2); m.p = new Float64Array(N + 2); m.k = N / m.eb;
    for (let i = 0; i <= N + 1; i++) { const e = i / m.k; m.s[i] = m.env(e); if (i) m.w[i] = m.w[i - 1] + (m.s[i] + m.s[i - 1]) / 2 / m.k; }
    for (let i = 1; i <= N + 1; i++) { const e = i / m.k, h = m.heat * Math.min(1, Math.max(0, (e - m.ey) / (m.ey * 1.5))); m.p[i] = m.s[i] * e / ((1 - h) * m.w[i]) - 1; } m.p[0] = 1; }
  return { drag, visc, kev, N };
})();
class Web {
  constructor() { this.P = []; this.S = []; }
  node(x, y, z, fix) { this.P.push([x, y, z || 0, fix ? 1 : 0]); return this.P.length - 1; }
  // a thread from a to b: material, how many strands, resting stretch e0
  seg(a, b, mat, n, e0, kind) { this.S.push([a, b, mat, n, e0, kind]); }
  done(mu) {
    const n = this.n = this.P.length, m = this.m = this.S.length; this.x = new Float64Array(3 * n); this.v = new Float64Array(3 * n); this.f = new Float64Array(3 * n); this.g = new Float64Array(3 * n); this.mass = new Float64Array(n); this.cd = new Float64Array(n); this.fix = new Uint8Array(n); this.held = new Int8Array(n);
    this.a = new Int32Array(m); this.b = new Int32Array(m); this.L = new Float64Array(m); this.Ar = new Float64Array(m); this.em = new Float64Array(m); this.e = new Float32Array(m); this.F = new Float32Array(m); this.ok = new Uint8Array(m).fill(1); this.kind = new Uint8Array(m); this.mat = [];
    this.P.forEach((p, i) => { this.x.set(p.slice(0, 3), 3 * i); this.fix[i] = p[3]; });
    const fast = [], slow = []; let dt = 1;
    this.S.forEach(([a, b, mt, k, e0, kind], i) => { const l = Math.hypot(this.x[3 * a] - this.x[3 * b], this.x[3 * a + 1] - this.x[3 * b + 1], this.x[3 * a + 2] - this.x[3 * b + 2]); this.a[i] = a; this.b[i] = b; this.L[i] = l / (1 + e0); this.Ar[i] = mt.A * k; this.em[i] = e0; this.kind[i] = kind; this.mat.push(mt); const w = this.L[i] * (mt.A * k * mt.rho + (mt.glue || 0)); this.mass[a] += w / 2; this.mass[b] += w / 2; const c = (mu === undefined ? mt.air : mu) * l / 2; this.cd[a] += c; this.cd[b] += c; (mt === Silk.visc ? slow : fast).push(i); });
    const k = new Float64Array(n); for (const i of fast) { const q = this.mat[i].E * this.Ar[i] / this.L[i]; k[this.a[i]] += q; k[this.b[i]] += q; }
    const all = []; for (let i = 0; i < n; i++) if (k[i] && !this.fix[i]) all.push(Math.sqrt(2 * this.mass[i] / k[i])); all.sort((a, b) => a - b); dt = all.length ? all[Math.floor(all.length * 0.06)] : 1; this.extra = 0;
    for (let i = 0; i < n; i++) if (k[i]) { const q = k[i] * dt * dt / 2; if (q > this.mass[i]) { if (!this.fix[i]) this.extra += q - this.mass[i]; this.mass[i] = q; } }
    this.TS = new Float64Array(3 * (Silk.N + 2)); this.TP = new Float64Array(3 * (Silk.N + 2)); [Silk.drag, Silk.visc, Silk.kev].forEach((mt, q) => { this.TS.set(mt.s, q * (Silk.N + 2)); this.TP.set(mt.p, q * (Silk.N + 2)); });
    this.mi = Uint8Array.from(this.mat, (mt) => mt === Silk.visc ? 1 : mt.E > 1e11 ? 2 : 0); if (this.mat[0] && ![Silk.drag, Silk.visc, Silk.kev].includes(this.mat[0])) { this.TS.set(this.mat[0].s, 2 * (Silk.N + 2)); this.TP.set(this.mat[0].p, 2 * (Silk.N + 2)); }
    { const u = new Set(); for (const i of fast) { u.add(this.a[i]); u.add(this.b[i]); } this.fn = Int32Array.from([...u].filter((i) => !this.fix[i])); this.sn = Int32Array.from({ length: n }, (_, i) => i).filter((i) => !u.has(i) && !this.fix[i]); this.im = Float64Array.from(this.mass, (q) => 1 / q); } this.fast = Int32Array.from(fast); this.slow = Int32Array.from(slow); this.dt = fast.length ? dt * 0.8 : 2e-6; this.every = Math.max(1, Math.round(4.2e-6 / this.dt)); this.t = 0; this.air = 0; this.lost = 0; this.body = null; this.broke = []; this.n0 = 0; return this; }
  pull(list, f) { const { x, a, b, L, Ar, em, e, F, ok, mi, TS, TP } = this, ey = [0.02, 0, 1], eb = [Silk.drag.eb, Silk.visc.eb, this.mat[list[0]] && this.mi[list[0]] === 2 ? this.mat[list[0]].eb : 1], ks = eb.map((q) => Silk.N / q), E = [Silk.drag.E, 0, 130e9], n = list.length, W = Silk.N + 2;
    for (let q = 0; q < n; q++) { const i = list[q]; if (ok[i] === 0) continue; const A = 3 * a[i], B = 3 * b[i], dx = x[B] - x[A], dy = x[B + 1] - x[A + 1], dz = x[B + 2] - x[A + 2], l = Math.sqrt(dx * dx + dy * dy + dz * dz), s = l / L[i] - 1; e[i] = s; if (s <= 0) { F[i] = 0; continue; }
      const M = mi[i], mx = em[i], y = ey[M]; let r;
      if (s < y && mx < y) { r = E[M] * s; if (s > mx) em[i] = s; }
      else if (M === 1 && s < 0.4 && mx < 0.4) { if (s > mx) em[i] = s; const u = s * ks[1], j = u | 0, o = W + j; r = TS[o] + (TS[o + 1] - TS[o]) * (u - j); }
      else if (s >= mx) { if (s >= eb[M]) { ok[i] = 0; F[i] = 0; this.broke.push(i); continue; } em[i] = s; const u = s * ks[M], j = u | 0, o = M * W + j; r = TS[o] + (TS[o + 1] - TS[o]) * (u - j); }
      else { const u = mx * ks[M], j = u | 0, w = u - j, o = M * W + j; r = (TS[o] + (TS[o + 1] - TS[o]) * w) * Math.pow(s / mx, TP[o] + (TP[o + 1] - TP[o]) * w); }
      const T = r * Ar[i], k = T / l; F[i] = T; f[A] += k * dx; f[A + 1] += k * dy; f[A + 2] += k * dz; f[B] -= k * dx; f[B + 1] -= k * dy; f[B + 2] -= k * dz; } }
  // One outer step: soft sticky threads once, stiff dragline four times.
  step() { const { x, v, f, g, mass, cd, fix, held, n, dt, every: E } = this, B = this.body; g.fill(0); this.pull(this.slow, g);
    const H = dt * E, ex = this.ex || (this.ex = Float64Array.from(cd, (c, i) => Math.exp(-c * H / mass[i]))); if (B && B.on) { B.g[0] = B.g[1] = B.g[2] = 0; for (const i of B.nodes) for (let k = 0; k < 3; k++) B.g[k] += g[3 * i + k]; }
    for (let i = 0; i < n; i++) { if (fix[i] || held[i]) continue; const w = H * this.im[i], q = 3 * i; v[q] += g[q] * w; v[q + 1] += g[q + 1] * w; v[q + 2] += g[q + 2] * w; const c = ex[i], s = v[q] * v[q] + v[q + 1] * v[q + 1] + v[q + 2] * v[q + 2]; this.air += mass[i] / 2 * s * (1 - c * c); v[q] *= c; v[q + 1] *= c; v[q + 2] *= c; }
    if (B && B.on) for (let k = 0; k < 3; k++) B.v[k] += B.g[k] / B.M * H;
    const fn = this.fn, sn = this.sn, im = this.im; for (let r = 0; r < E; r++) { for (let c = 0; c < fn.length; c++) { const q = 3 * fn[c]; f[q] = f[q + 1] = f[q + 2] = 0; } this.pull(this.fast, f);
      if (B) { if (B.on) { let a0 = 0, a1 = 0, a2 = 0; for (const i of B.nodes) { a0 += f[3 * i]; a1 += f[3 * i + 1]; a2 += f[3 * i + 2]; } const w = dt / B.M; B.v[0] += a0 * w; B.v[1] += a1 * w; B.v[2] += a2 * w; } for (let k = 0; k < 3; k++) B.x[k] += B.v[k] * dt; }
      const b0 = B ? B.v[0] * dt : 0, b1 = B ? B.v[1] * dt : 0, b2 = B ? B.v[2] * dt : 0;
      for (let c = 0; c < fn.length; c++) { const i = fn[c], q = 3 * i; if (held[i]) { x[q] += b0; x[q + 1] += b1; x[q + 2] += b2; continue; } const w = dt * im[i]; x[q] += (v[q] += f[q] * w) * dt; x[q + 1] += (v[q + 1] += f[q + 1] * w) * dt; x[q + 2] += (v[q + 2] += f[q + 2] * w) * dt; }
      if (B && B.on) for (let c = 0; c < sn.length; c++) { const i = sn[c]; if (held[i]) { x[3 * i] += b0; x[3 * i + 1] += b1; x[3 * i + 2] += b2; } } }
    for (let c = 0; c < sn.length; c++) { const i = sn[c], q = 3 * i; if (held[i]) continue; x[q] += v[q] * H; x[q + 1] += v[q + 1] * H; x[q + 2] += v[q + 2] * H; }
    this.t += H;
    if (B && !B.on && !B.gone) this.touch(); if (B && B.on && this.broke.length !== this.n0) { this.n0 = this.broke.length; this.free(); } }
  throwIn(b) { if (this.body) for (const i of this.body.nodes) { this.held[i] = 0; for (let k = 0; k < 3; k++) this.v[3 * i + k] = this.body.v[k]; } this.body = { x: b.x.slice(), v: b.v.slice(), m: b.m, M: b.m, r: b.r, nodes: [], on: false, gone: false, g: [0, 0, 0], e0: b.m / 2 * (b.v[0] ** 2 + b.v[1] ** 2 + b.v[2] ** 2) }; this.book(); }
  // It sticks to whatever threads it meets when it reaches the sheet.
  touch() { const B = this.body, { x, v, mass } = this, c = []; if (Math.abs(B.x[2]) > 0.05) return; const alive = new Uint8Array(this.n); for (let i = 0; i < this.m; i++) if (this.ok[i]) alive[this.a[i]] = alive[this.b[i]] = 1;
    for (let i = 0; i < this.n; i++) { if (this.fix[i] || !alive[i]) continue; const d = Math.hypot(x[3 * i] - B.x[0], x[3 * i + 1] - B.x[1]); if (d < B.r + 2.2e-3) c.push([d, i]); }
    if (!c.length) { return; } let zz = 0; for (const [, i] of c) zz += x[3 * i + 2]; zz /= c.length; if ((B.x[2] - zz) * Math.sign(B.v[2]) < -Math.abs(B.v[2]) * this.dt * this.every) return;
    if (Math.abs(B.x[2] - zz) > 4e-3) { B.gone = true; return; } let M = B.m, p = [0, 1, 2].map((k) => B.m * B.v[k]); for (const [, i] of c) { B.nodes.push(i); this.held[i] = 1; M += mass[i]; for (let k = 0; k < 3; k++) p[k] += mass[i] * v[3 * i + k]; } const k0 = this.kinetic() + B.m / 2 * (B.v[0] ** 2 + B.v[1] ** 2 + B.v[2] ** 2); B.M = M; B.v = p.map((q) => q / M); B.on = true; B.t0 = this.t; B.z0 = B.x[2]; }
  free() { const B = this.body; let n = 0; for (let i = 0; i < this.m; i++) if (this.ok[i] && (this.held[this.a[i]] ^ this.held[this.b[i]])) n++; if (!n) { B.on = false; B.gone = true; } }
  kinetic() { let s = 0; for (let i = 0; i < this.n; i++) if (!this.held[i] && !this.fix[i]) s += this.mass[i] / 2 * (this.v[3 * i] ** 2 + this.v[3 * i + 1] ** 2 + this.v[3 * i + 2] ** 2); return s; }
  // Work done on each kind of thread since the throw, stored or turned to heat (joules).
  work() { const w = [0, 0]; for (let i = 0; i < this.m; i++) { const mt = this.mat[i], V = this.Ar[i] * this.L[i], u = Math.min(this.em[i] * mt.k, Silk.N), j = u | 0; let W = mt.w[j] + (mt.w[j + 1] - mt.w[j]) * (u - j); if (this.ok[i] && this.e[i] < this.em[i]) { const s = Math.max(0, this.e[i]), sm = mt.s[j], p = this.em[i] < mt.ey ? 1 : mt.p[j]; if (this.em[i] < mt.ey) { if (mt === Silk.visc) { const a = s * mt.k, b = a | 0; W = mt.w[b] + (mt.w[b + 1] - mt.w[b]) * (a - b); } else W = mt.E * s * s / 2; } else W -= sm / Math.pow(this.em[i], p) * (Math.pow(this.em[i], p + 1) - Math.pow(s, p + 1)) / (p + 1); } w[mt === Silk.visc ? 1 : 0] += W * V; } return w; }
  book() { this.w0 = this.work(); this.a0 = this.air; }
  shares() { const w = this.work(); return { radial: w[0] - this.w0[0], sticky: w[1] - this.w0[1], air: this.air - this.a0 }; }
  static orb(seed, mat) { let s = seed; const R = () => (s = (s * 16807) % 2147483647) / 2147483647, W = new Web(), n = 25, hub = W.node(0, 0.012, 0), A = [], an = 7;
    for (let i = 0; i < an; i++) { const t = (i + 0.5 + 0.34 * (R() - 0.5)) / an * 6.2832 + 0.25, r = 0.172 + 0.03 * R(); A.push([1.12 * r * Math.cos(t), r * Math.sin(t) - 0.004]); }
    const ray = (t) => { const dx = Math.cos(t), dy = Math.sin(t); for (let i = 0; i < an; i++) { const p = A[i], q = A[(i + 1) % an], ex = q[0] - p[0], ey = q[1] - p[1], D = dx * ey - dy * ex, X = p[0], Y = p[1] - 0.012, r = (X * ey - Y * ex) / D, u = (X * dy - Y * dx) / D; if (r > 0 && u >= 0 && u <= 1) return [r, i, u]; } };
    const an_ = A.map((p) => W.node(p[0], p[1], 0, 0)); A.forEach((p, i) => { const l = Math.hypot(...p); let o = an_[i]; for (let k = 1; k < 4; k++) { const q = W.node(p[0] * (1 + 0.011 * k / l), p[1] * (1 + 0.011 * k / l), 0, k === 3); W.seg(o, q, mat, 6, 0.004, 2); o = q; } });
    const fr = A.map(() => []), T = []; for (let i = 0; i < n; i++) T.push((i + 0.42 * (R() - 0.5)) / n * 6.2832); const pitch = 0.0043, r0 = 0.019, G = [];
    T.forEach((t, i) => { const [r, e, u] = ray(t), dx = Math.cos(t), dy = Math.sin(t), g = [], end = W.node(r * dx, 0.012 + r * dy, 0); fr[e].push([u, end]); let o = hub; for (const h of [0.004, 0.0075, 0.011]) { const q = W.node(h * dx, 0.012 + h * dy, 0); W.seg(o, q, mat, 1, 0.002, 0); o = q; g.push([q, h, 1]); }
      for (let k = 0; ; k++) { const h = r0 + pitch * (k + i / n) + 0.0004 * (R() - 0.5); if (h > r - 0.009) break; const q = W.node(h * dx, 0.012 + h * dy, 0); W.seg(o, q, mat, 1, 0.002, 0); o = q; g.push([q, h, 0]); } const rest = Math.max(1, Math.round((r - g[g.length - 1][1]) / 0.004)), h0 = g[g.length - 1][1]; for (let k = 1; k <= rest; k++) { const h = h0 + (r - h0) * k / rest, q = k === rest ? end : W.node(h * dx, 0.012 + h * dy, 0); W.seg(o, q, mat, 1, 0.002, 0); o = q; } G.push(g); });
    A.forEach((p, i) => { const l = fr[i].sort((a, b) => a[0] - b[0]); let o = an_[i], u0 = 0; const e = [...l, [1, an_[(i + 1) % an]]]; for (const [u, q] of e) { const a = W.P[o], b = W.P[q], len = Math.hypot(a[0] - b[0], a[1] - b[1]), k = Math.max(1, Math.round(len / 0.012)); let c = o; for (let j = 1; j <= k; j++) { const z = j === k ? q : W.node(a[0] + (b[0] - a[0]) * j / k, a[1] + (b[1] - a[1]) * j / k, 0); W.seg(c, z, mat, 4, 0.0025, 1); c = z; } o = q; u0 = u; } });
    for (let k = 0; k < 3; k++) for (let i = 0; i < n; i++) W.seg(G[i][k][0], G[(i + 1) % n][k][0], mat, 1, 0.0006, 3); // hub, dry silk
    for (let i = 0; i < n; i++) { const g = G[i], j = (i + 1) % n, h = G[j]; for (let k = 3; k < g.length; k++) { const z = h[j ? k : k + 1]; if (!z) continue; const a = W.P[g[k][0]], b = W.P[z[0]], c = 2; let o = g[k][0]; for (let q = 1; q <= c; q++) { const y = q === c ? z[0] : W.node(a[0] + (b[0] - a[0]) * q / c, a[1] + (b[1] - a[1]) * q / c, 0); W.seg(o, y, Silk.visc, 1, 0.25, 4); o = y; } } }
    W.done(); W.reach = 0.15; for (let i = 0; i < 2600; i++) { W.step(); if (i % 4 === 0) for (let k = 0; k < W.v.length; k++) W.v[k] *= 0.93; } W.v.fill(0); W.t = 0; W.air = 0; for (let i = 0; i < W.m; i++) W.em[i] = Math.max(W.e[i], 1e-5); W.broke = []; return W; }
}
if (typeof module !== 'undefined') module.exports = { Web, Silk };

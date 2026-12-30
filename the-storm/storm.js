// A sheet of brain cells as a neural field (Pinto and Ermentrout, 2001; the kind of model Huang and others used for spiral waves in 2004).
//   tau du/dt = -u - a + (1 - B) psi + sparks      u: how excited the cells at a point are
//   tau da/dt = e (k u - a)                        a: how tired they are
//   psi - s^2 Laplacian(psi) = fire(u - threshold) psi: what a point hears from its neighbours, fading over the distance s
// B is the brake: inhibition that arrives with the excitation and reaches as far. With no tiredness a straight front has an exact speed,
//   c = s/tau ((1 - B)/(2 threshold) - 1),  so a front stands still at B = 1 - 2 threshold.
class Storm {
  constructor(W, H, o = {}) { Object.assign(this, { W, H, s: 3.4, tau: 10, th: .12, e: .05, k: 12, dt: .05, soft: .04, B: 0, sweeps: 6, vary: 0, seed: 3 }, o); const n = this.n = W * H;
    for (const k of ['u', 'a', 'p', 'f', 'I']) this[k] = new Float32Array(n); this.T = new Float32Array(n).fill(this.th); this.t = 0; this.sp = [];
    // no two patches of brain are alike: the threshold wanders a little from place to place, in smooth blots
    if (this.vary) { const r = new Float32Array(n); for (let i = 0; i < n; i++) r[i] = this.rnd() - .5; for (let q = 0; q < 6; q++) this.blur(r, 4); let v = 0; for (let i = 0; i < n; i++) v += r[i] * r[i]; v = Math.sqrt(v / n); for (let i = 0; i < n; i++) this.T[i] = this.th * (1 + this.vary * Math.max(-2, Math.min(2, r[i] / v))); } }
  rnd() { this.seed = (this.seed * 48271) % 2147483647; return this.seed / 2147483647; }
  blur(r, m) { const { W, H } = this, q = new Float32Array(Math.max(W, H)); const line = (o, st, n) => { let s = 0; const g = (i) => r[o + st * Math.min(n - 1, Math.max(0, i))]; for (let i = -m; i <= m; i++) s += g(i); for (let i = 0; i < n; i++) { q[i] = s / (2 * m + 1); s += g(i + m + 1) - g(i - m); } for (let i = 0; i < n; i++) r[o + st * i] = q[i]; }; for (let y = 0; y < H; y++) line(y * W, 1, W); for (let x = 0; x < W; x++) line(x, W, H); }
  // a small group of cells pushed for a few thousandths of a second
  spark(x, y, r, amp, ms) { this.sp.push({ x, y, r, amp, end: this.t + ms }); }
  hear(sweeps) { const { W, H, p, f } = this, s2 = this.s * this.s, d = 1 / (1 + 4 * s2), om = this.om || (this.om = 2 / (1 + Math.sqrt(1 - Math.pow(4 * s2 * d, 2)) * 1.6));
    // the neighbours' chatter: red and black sweeps, starting from the last answer; the edge of the sheet lets nothing in or out
    for (let q = 0; q < sweeps; q++) for (let c = 0; c < 2; c++) for (let y = 0; y < H; y++) { const o = y * W, up = y ? -W : 0, dn = y < H - 1 ? W : 0; for (let x = (y + c) & 1; x < W; x += 2) { const i = o + x, g = (f[i] + s2 * (p[x ? i - 1 : i] + p[x < W - 1 ? i + 1 : i] + p[i + up] + p[i + dn])) * d; p[i] += om * (g - p[i]); } } }
  step() { const { W, H, n, u, a, p, f, I, T, dt, soft } = this, M = 1 - this.B, e = this.e, k = this.k, q = 1 / soft; let any = false;
    if (this.sp.length) { I.fill(0); any = true; for (const s of this.sp) { const R = Math.ceil(s.r * 2.2); for (let y = Math.max(0, Math.ceil(s.y - R)); y <= Math.min(H - 1, s.y + R); y++) for (let x = Math.max(0, Math.ceil(s.x - R)); x <= Math.min(W - 1, s.x + R); x++) { const d = ((x - s.x) ** 2 + (y - s.y) ** 2) / (s.r * s.r); I[y * W + x] += s.amp * Math.exp(-d); } } this.sp = this.sp.filter((s) => s.end > this.t); }
    for (let i = 0; i < n; i++) { const z = (u[i] - T[i]) * q + .5; f[i] = z <= 0 ? 0 : z >= 1 ? 1 : z * z * (3 - 2 * z); }
    this.hear(this.sweeps);
    for (let i = 0; i < n; i++) { const U = u[i]; u[i] = U + dt * (M * p[i] - U - a[i] + (any ? I[i] : 0)); a[i] += dt * e * (k * U - a[i]); }
    this.t += dt * this.tau; }
  // silence a stroke of tissue from one point to another: the cells there are left quiet and tired, so a wave crossing it is torn
  cut(x0, y0, x1, y1, r) { const { W, H } = this, dx = x1 - x0, dy = y1 - y0, L = dx * dx + dy * dy || 1; for (let y = Math.max(0, Math.floor(Math.min(y0, y1) - r)); y <= Math.min(H - 1, Math.max(y0, y1) + r); y++) for (let x = Math.max(0, Math.floor(Math.min(x0, x1) - r)); x <= Math.min(W - 1, Math.max(x0, x1) + r); x++) { const q = Math.max(0, Math.min(1, ((x - x0) * dx + (y - y0) * dy) / L)), d = (x - x0 - q * dx) ** 2 + (y - y0 - q * dy) ** 2; if (d < r * r) { const i = y * W + x; this.u[i] = 0; this.p[i] *= .3; this.a[i] = Math.max(this.a[i], .7); } } }
  // the middles of the whirls: points round which the cells run through their whole cycle once
  whirls(us = .3, as = .42) { const { W, H, u, a } = this, g = (j) => Math.atan2(a[j] - as, u[j] - us), P = [], tp = 2 * Math.PI, w = (d) => d - tp * Math.round(d / tp);
    for (let y = 3; y < H - 4; y++) for (let x = 3; x < W - 4; x++) { const i = y * W + x, A = u[i] > us, D = a[i] > as; if ((u[i + 1] > us) === A && (u[i + W] > us) === A && (u[i + W + 1] > us) === A) continue; if ((a[i + 1] > as) === D && (a[i + W] > as) === D && (a[i + W + 1] > as) === D) continue; const q = [g(i), g(i + 1), g(i + W + 1), g(i + W)]; const s = w(q[1] - q[0]) + w(q[2] - q[1]) + w(q[3] - q[2]) + w(q[0] - q[3]); if (Math.abs(s) > 3 && !P.some((p) => Math.hypot(p[0] - x, p[1] - y) < 9)) P.push([x, y, s > 0 ? 1 : -1]); } return P; }
  share() { let s = 0; for (let i = 0; i < this.n; i++) s += this.f[i]; return s / this.n; }
}
if (typeof module !== 'undefined') module.exports = { Storm };

// One nerve fibre, solved from its physics. No drawing in here.
//
// The fibre is a leaky cable: charge runs down the core, and leaks and is stored across the wall.
// Bare gaps in the insulation (nodes) carry sodium channels that open when the voltage rises.
//   channels   Chiu, Ritchie, Rogart, Stagg & Sweeney node, warm-blooded, 37 C (Sweeney et al. 1987)
//   check      Hodgkin & Huxley's 1952 squid axon, solved by the same code (see test.mjs)
// Units: cm, ms, mV, uA, mS, uF, kOhm. Voltage is measured from rest (-80 mV).
(function (root) {
  const SEG = 8;                                    // cable pieces per stretch of insulation
  const NODE = 1.5e-4, RHO = 0.0547, CNODE = 2.5, GNA = 1445, GL = 128, ENA = 115, EL = -0.01, LAM = 1.6e-6;
  const CAX = 1, GAX = 1, CMY = 0.1, GMY = 1, SPREAD = .11;   // myelin membrane as in McIntyre, Richardson & Grill 2002
  class Nerve {
    // um = outer diameter in micrometres; count = how many stretches are kept in memory
    constructor(um = 10, count = 26) {
      this.count = count; this.n = count * (SEG + 1); this.first = 0; this.t = 0; this.setSize(um);
      const N = this.n; this.V = new Float64Array(N); this.m = new Float64Array(N).fill(0.003); this.h = new Float64Array(N).fill(0.75); this.ina = new Float64Array(N);
      this.wrap = new Map(); this.spread = false; this.all = 1;       // wrap: stretch -> share of insulation left
      this.a = new Float64Array(N); this.b = new Float64Array(N); this.c = new Float64Array(N); this.d = new Float64Array(N); this.build();
    }
    setSize(um) { this.um = um; this.D = um * 1e-4; this.dia = 0.7 * this.D; this.L = 100 * this.D; this.full = Math.round((this.D - this.dia) / 2 / LAM); }
    share(k) { return this.wrap.has(k) ? this.wrap.get(k) : this.all; }
    build() {
      const N = this.n, dl = this.L / SEG, X = Math.PI * this.dia * this.dia / 4; this.cap = new Float64Array(N); this.leak = new Float64Array(N); this.gna = new Float64Array(N); this.gl = new Float64Array(N); this.gx = new Float64Array(N); this.pos = new Float64Array(N);
      for (let i = 0; i < N; i++) {
        const s = i % (SEG + 1), k = this.first + (i - s) / (SEG + 1), node = s === 0, len = node ? NODE : dl, area = Math.PI * this.dia * len; this.pos[i] = k * this.L + (node ? 0 : (s - .5) * dl);
        if (node) { this.cap[i] = CNODE * area; this.gna[i] = GNA * area; this.gl[i] = GL * area; this.leak[i] = 0; }
        else { const w = this.share(k) * this.full, bare = w < .5;                 // core membrane and 2w layers of myelin membrane, in series
          this.cap[i] = area / (1 / CAX + 2 * w / CMY); this.leak[i] = area / (1 / GAX + 2 * w / GMY); const f = bare && this.spread ? SPREAD : 0; this.gna[i] = GNA * f * area; this.gl[i] = GL * f * area; }
      }
      for (let i = 0; i < N - 1; i++) { const a = i % (SEG + 1) ? dl : NODE, b = (i + 1) % (SEG + 1) ? dl : NODE; this.gx[i] = X / (RHO * (a + b) / 2); }
    }
    step(dt, inject = 0) {
      const { n, V, m, h, cap, leak, gna, gl, gx, a, b, c, d, ina } = this;
      for (let i = 0; i < n; i++) {
        let g = leak[i], e = 0;
        if (gna[i] > 0) { const v = V[i], am = (97 + .363 * v) / (1 + Math.exp((31 - v) / 5.3)), bm = am / Math.exp((v - 23.8) / 4.17), bh = 15.6 / (1 + Math.exp((24 - v) / 10)), ah = bh / Math.exp((v - 5.5) / 5);
          m[i] += (am / (am + bm) - m[i]) * (1 - Math.exp(-dt * (am + bm))); h[i] += (ah / (ah + bh) - h[i]) * (1 - Math.exp(-dt * (ah + bh)));
          const G = gna[i] * m[i] * m[i] * h[i]; g += G + gl[i]; e += G * ENA + gl[i] * EL; }
        const L = i ? gx[i - 1] : 0, R = i < n - 1 ? gx[i] : 0, q = cap[i] / dt; a[i] = -L; c[i] = -R; b[i] = q + g + L + R; d[i] = q * V[i] + e + (i === 0 ? inject : 0);
      }
      for (let i = 1; i < n; i++) { const w = a[i] / b[i - 1]; b[i] -= w * c[i - 1]; d[i] -= w * d[i - 1]; }
      V[n - 1] = d[n - 1] / b[n - 1]; for (let i = n - 2; i >= 0; i--) V[i] = (d[i] - c[i] * V[i + 1]) / b[i];
      for (let i = 0; i < n; i++) ina[i] = gna[i] ? gna[i] * m[i] * m[i] * h[i] * (ENA - V[i]) : 0;
      this.t += dt;
    }
    // keep up with the pulse: drop one stretch behind, add a resting one ahead
    advance() { const w = SEG + 1, n = this.n; for (const k of ['V', 'm', 'h', 'ina']) this[k].copyWithin(0, w); this.V.fill(0, n - w); this.m.fill(.003, n - w); this.h.fill(.75, n - w); this.ina.fill(0, n - w); this.first++; this.build(); }
    // the front of the pulse, in stretches from the start of the fibre: the furthest point above half height
    front(level = 30) { const { V, pos, n } = this; for (let i = n - 2; i >= 0; i--) if (V[i] >= level && V[i + 1] < level) return (pos[i] + (V[i] - level) / (V[i] - V[i + 1]) * (pos[i + 1] - pos[i])) / this.L; return null; }
    peak() { let p = 0; for (let i = 0; i < this.n; i++) p = Math.max(p, this.V[i]); return p; }
  }
  Nerve.SEG = SEG;
  // Hodgkin and Huxley's own axon, for checking the method against their published speed.
  function squid({ T = 18.5, radius = 0.0238, dx = 0.02, len = 8, dt = 0.002 } = {}) {
    const n = Math.round(len / dx), phi = Math.pow(3, (T - 6.3) / 10), g = radius / (2 * 0.0354 * dx * dx), V = new Float64Array(n), m = new Float64Array(n).fill(.0529), h = new Float64Array(n).fill(.5961), k = new Float64Array(n).fill(.3177), a = new Float64Array(n), b = new Float64Array(n), c = new Float64Array(n), d = new Float64Array(n), hit = {};
    const x = (v, q) => Math.abs(v) < 1e-7 ? q : v / (Math.exp(v / q) - 1);
    for (let t = 0; t < 8; t += dt) {
      for (let i = 0; i < n; i++) { const v = V[i], am = .1 * x(25 - v, 10), bm = 4 * Math.exp(-v / 18), ah = .07 * Math.exp(-v / 20), bh = 1 / (Math.exp((30 - v) / 10) + 1), an = .01 * x(10 - v, 10), bn = .125 * Math.exp(-v / 80), u = (y, p, q) => p / (p + q) + (y - p / (p + q)) * Math.exp(-dt * phi * (p + q)); m[i] = u(m[i], am, bm); h[i] = u(h[i], ah, bh); k[i] = u(k[i], an, bn);
        const G = 120 * m[i] ** 3 * h[i], K = 36 * k[i] ** 4, L = i ? g : 0, R = i < n - 1 ? g : 0; a[i] = -L; c[i] = -R; b[i] = 1 / dt + G + K + .3 + L + R; d[i] = v / dt + G * 115 - K * 12 + .3 * 10.613 + (i < 5 && t < .3 ? 2000 : 0); }
      for (let i = 1; i < n; i++) { const w = a[i] / b[i - 1]; b[i] -= w * c[i - 1]; d[i] -= w * d[i - 1]; } V[n - 1] = d[n - 1] / b[n - 1]; for (let i = n - 2; i >= 0; i--) V[i] = (d[i] - c[i] * V[i + 1]) / b[i];
      for (const p of [.35, .65]) { const i = Math.round(n * p); if (!hit[p] && V[i] > 50) hit[p] = t; }
    }
    return (.3 * n * dx) / (hit[.65] - hit[.35]) * 10;       // m/s
  }
  root.Nerve = Nerve; root.squid = squid; if (typeof module !== 'undefined') module.exports = { Nerve, squid };
})(typeof globalThis !== 'undefined' ? globalThis : this);

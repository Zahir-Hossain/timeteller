// A memory made of N cells, each joined to every other (Hopfield, 1982, in the form for sparse pictures of Tsodyks and Feigelman, 1988).
//   A cell is on (1) or off (0). It listens to all the others: h_i = sum_j W_ij (S_j - a) - bar - calm (how many are on - how many should be)
//   and switches on if h_i > 0, off if not, one cell at a time, in random order. a: the usual share of cells that are on.
//   Seen once: W_ij gains (x_i - a)(x_j - a) for every drawing x. Cells that are on together get joined.
//   Practised: the wires are corrected until every drawing holds itself up. This is where repeated practice ends (Diederich and Opper, 1987).
class Memory {
  constructor(N, o = {}) { Object.assign(this, { N, calm: 2, keep: 1, practised: false, seed: 5, a: 0, fixA: 0 }, o); this.P = []; this.S = new Uint8Array(N); this.h = new Float32Array(N); this.W = new Float32Array(N * N); this.on = 0; }
  rnd() { this.seed = this.seed * 48271 % 2147483647; return this.seed / 2147483647; }
  learn(...ps) { for (const p of ps) this.P.push(Uint8Array.from(p)); this.wire(); }
  wire() { const { N, P, W } = this, p = P.length; W.fill(0); if (!p) return; let s = 0; for (const q of P) for (let i = 0; i < N; i++) s += q[i]; const a = this.a = this.fixA || s / N / p, X = P.map((q) => Float32Array.from(q, (v) => v - a)); let Y;
    if (!this.practised) { const g = 1 / (N * a * (1 - a)); Y = X.map((x) => x.map((v) => v * g)); }
    else { const Q = Memory.inverse(X.map((x) => X.map((y) => { let d = 0; for (let i = 0; i < N; i++) d += x[i] * y[i]; return d; }))); Y = X.map((_, k) => { const y = new Float32Array(N); for (let m = 0; m < p; m++) { const q = Q[k][m], x = X[m]; for (let i = 0; i < N; i++) y[i] += q * x[i]; } return y; }); }
    for (let k = 0; k < p; k++) { const x = X[k], y = Y[k]; for (let i = 0; i < N; i++) { const v = x[i], o = i * N; for (let j = 0; j < N; j++) W[o + j] += v * y[j]; } }
    // cut wires: each pair is either joined both ways or not at all, and the wires that are left pull harder to make up for it
    const c = this.keep, up = 1 / c; for (let i = 0; i < N; i++) { W[i * N + i] = 0; if (c < 1) for (let j = 0; j < i; j++) { let q = Math.imul(i * 7919 + j, 2654435761); q ^= q >>> 15; q = Math.imul(q, 2246822519); q ^= q >>> 13; if ((q >>> 0) / 4294967296 >= c) W[i * N + j] = W[j * N + i] = 0; else { W[i * N + j] *= up; W[j * N + i] *= up; } } } }
  static inverse(M) { const m = M.length, A = M.map((r, i) => [...r, ...r.map((_, j) => +(i === j))]); for (let i = 0; i < m; i++) { let b = i; for (let k = i; k < m; k++) if (Math.abs(A[k][i]) > Math.abs(A[b][i])) b = k; [A[i], A[b]] = [A[b], A[i]]; const q = A[i][i] || 1e-9; for (let j = 0; j < 2 * m; j++) A[i][j] /= q; for (let k = 0; k < m; k++) if (k !== i) { const f = A[k][i]; for (let j = 0; j < 2 * m; j++) A[k][j] -= f * A[i][j]; } } return A.map((r) => r.slice(m)); }
  // show it something
  start(s) { const { N, S, h, W, a } = this; S.set(s); this.on = 0; h.fill(0); for (let j = 0; j < N; j++) { this.on += S[j]; const v = S[j] - a, o = j * N; for (let i = 0; i < N; i++) h[i] += v * W[o + i]; } this.order = Uint16Array.from({ length: N }, (_, i) => i); this.pos = N; this.quiet = 0; this.sweeps = 0; }
  pull(i) { return this.h[i] - (.5 - this.a) - this.calm * (this.on / this.N - this.a); }
  // ask cells one at a time until one changes its mind; -1 when a whole round has passed with no change
  next() { const { N, S, h, W, order } = this; for (;;) { if (this.quiet >= N) return -1; if (this.pos >= N) { this.pos = 0; this.sweeps++; for (let k = N - 1; k > 0; k--) { const r = Math.floor(this.rnd() * (k + 1)), t = order[k]; order[k] = order[r]; order[r] = t; } } const i = order[this.pos++], s = this.pull(i) > 0 ? 1 : 0; if (s === S[i]) { this.quiet++; continue; } const d = s - S[i], o = i * N; S[i] = s; this.on += d; for (let j = 0; j < N; j++) h[j] += d * W[o + j]; this.quiet = 0; return i; } }
  settle(max = 40) { while (this.sweeps < max && this.next() >= 0); return this.quiet >= this.N; }
  // likeness: cells on in both, out of cells on in either
  like(k, S = this.S) { const q = this.P[k]; let i = 0, u = 0; for (let j = 0; j < this.N; j++) { i += S[j] & q[j]; u += S[j] | q[j]; } return u ? i / u : 0; }
}
if (typeof module !== 'undefined') module.exports = { Memory };

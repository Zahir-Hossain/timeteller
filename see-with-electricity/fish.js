// The electric sense of a black ghost knifefish. Lengths in centimetres, voltages in millivolts.
// The fish: a line of sources along the body and one sink at the tail, equal and opposite (after Chen and others, 2005).
// A ball in that field adds the field of a small dipole: change = C (E.r) a^3 / r^3 (Rasnow 1996; Nelson and MacIver 1999).
class Fish {
  constructor() { this.L = 15; this.n = 27; this.x = 0; this.z = 0; this.h = 0; this.w = 0; this.t = 0; this.P = new Float64Array(3 * this.n); this.q = new Float64Array(this.n).fill(1 / (this.n - 1)); this.q[this.n - 1] = -1; this.mid = new Float64Array(3 * 65); this.k = 1; this.pose();
    // strength set so that the field one centimetre from the middle of the flank is 1 mV/cm, the measured size
    const e = [0, 0, 0]; this.E(this.L * -.4, 0, this.half(.4)[0] + 1, e); this.k = 1 / Math.hypot(...e); }
  // half width and half height of the body, s from snout 0 to tail 1
  half(s) { const u = Math.min(1, s / .13), a = Math.sqrt(Math.max(0, 1 - (1 - u) * (1 - u))), b = s < .22 ? 1 : Math.max(0, 1 - (s - .22) / .78); const t = Math.pow(b, .92); return [.52 * a * (.10 + .90 * t), 1.02 * a * (.07 + .93 * t)]; }
  // the middle line bends with the turn: an arc behind the head
  pose() { const N = 64; let x = this.x, z = this.z, a = this.h; const ds = this.L / N; for (let i = 0; i <= N; i++) { this.mid[3 * i] = x; this.mid[3 * i + 1] = 0; this.mid[3 * i + 2] = z; const s = i / N; x -= Math.cos(a) * ds; z -= Math.sin(a) * ds; a -= (this.w * .11 * Math.min(1, s * 3) + .10 * Math.sin(this.t * 2.1 - s * 5) * s * s * .55) * ds; }
    for (let i = 0; i < this.n; i++) { const s = i < this.n - 1 ? .02 + .80 * i / (this.n - 2) : .97, q = s * N, j = Math.min(N - 1, q | 0), f = q - j; for (let k = 0; k < 3; k++) this.P[3 * i + k] = this.mid[3 * j + k] * (1 - f) + this.mid[3 * j + 3 + k] * f; } }
  E(x, y, z, o) { let a = 0, b = 0, c = 0; const P = this.P, q = this.q; for (let i = 0; i < this.n; i++) { const dx = x - P[3 * i], dy = y - P[3 * i + 1], dz = z - P[3 * i + 2], r2 = dx * dx + dy * dy + dz * dz + 1e-4, w = q[i] / (r2 * Math.sqrt(r2)); a += w * dx; b += w * dy; c += w * dz; } o[0] = a * this.k; o[1] = b * this.k; o[2] = c * this.k; return o; }
  phi(x, y, z) { let a = 0; for (let i = 0; i < this.n; i++) a += this.q[i] / Math.sqrt((x - this.P[3 * i]) ** 2 + (y - this.P[3 * i + 1]) ** 2 + (z - this.P[3 * i + 2]) ** 2 + 1e-4); return a * this.k; }
  // the ball b = {x, y, z, a, C}. C = 1 for metal, -1/2 for plastic or stone
  light(b) { b.e = this.E(b.x, b.y, b.z, b.e || [0, 0, 0]); return b; }
  static change(b, x, y, z) { const dx = x - b.x, dy = y - b.y, dz = z - b.z, r = Math.max(b.a, Math.sqrt(dx * dx + dy * dy + dz * dz)); return b.C * (b.e[0] * dx + b.e[1] * dy + b.e[2] * dz) * (b.a / r) ** 3; }
  total(b, x, y, z, o) { this.E(x, y, z, o); if (!b) return o; const dx = x - b.x, dy = y - b.y, dz = z - b.z, r2 = dx * dx + dy * dy + dz * dz, r = Math.sqrt(r2); if (r < b.a) { const g = b.C > 0 ? 3 : 1.5; o[0] = b.e[0] * g; o[1] = b.e[1] * g; o[2] = b.e[2] * g; return o; } const d = (b.e[0] * dx + b.e[1] * dy + b.e[2] * dz) / r2, k = b.C * (b.a / r) ** 3; for (let i = 0; i < 3; i++) o[i] += k * (3 * d * [dx, dy, dz][i] - b.e[i]); return o; }
  at(s) { const q = Math.min(.9999, Math.max(0, s)) * 64, j = q | 0, f = q - j, m = this.mid; return [m[3 * j] * (1 - f) + m[3 * j + 3] * f, 0, m[3 * j + 2] * (1 - f) + m[3 * j + 5] * f, m[3 * j] - m[3 * j + 3], m[3 * j + 2] - m[3 * j + 5]]; }
  // The picture on the flank nearest the ball: the change in voltage along a line from head to tail.
  image(b, N) { N = N || 240; const v = new Float64Array(N), xs = new Float64Array(N); let near = 1e9, side = 1; for (let i = 0; i < N; i++) { const s = (i + .5) / N, p = this.at(s), l = Math.hypot(p[3], p[4]), nx = -p[4] / l, nz = p[3] / l, g = Math.sign((b.x - p[0]) * nx + (b.z - p[2]) * nz) || 1, [hw, hh] = this.half(s); const c = Math.max(-1, Math.min(1, b.y / 2)), y = c * hh * .9, w = hw * Math.sqrt(1 - .81 * c * c); xs[i] = s * this.L; const X = p[0] + nx * g * w, Z = p[2] + nz * g * w; v[i] = Fish.change(b, X, y, Z); const d = Math.hypot(X - b.x, y - b.y, Z - b.z); if (d < near) { near = d; side = g; } } 
    let m = 0; for (let i = 0; i < N; i++) if (Math.abs(v[i]) > Math.abs(v[m])) m = i; const hf = v[m] / 2, cross = (d) => { let i = m; while (i + d >= 0 && i + d < N && v[i + d] / v[m] > .5) i += d; const j = i + d; if (j < 0 || j >= N) return null; const f = (v[i] - hf) / (v[i] - v[j]); return xs[i] + (xs[j] - xs[i]) * f; }, a = cross(-1), c = cross(1); 
    // over a flat patch of skin the picture is exactly 1.533 times as wide, at half its height, as the ball is far away
    const width = a !== null && c !== null ? c - a : a !== null ? 2 * (xs[m] - a) : c !== null ? 2 * (c - xs[m]) : null; return { v, xs, whole: a !== null && c !== null, peak: v[m], where: xs[m], width, guess: width && width / 1.5328, near, side }; }
}
if (typeof module !== 'undefined') module.exports = { Fish };

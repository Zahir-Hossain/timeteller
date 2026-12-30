// The falling cat, from its physics. No drawing in here.
//
// The cat is a set of equal masses filling its body. A pose bends the body: the spine curves by an angle
// in a chosen direction WITHOUT twisting, and the legs fold. Nothing outside pushes on it, and it is let go
// with no spin, so its total spin must stay exactly zero:
//        spin of the whole + spin from the parts moving = 0
// That one line gives the turning of the whole body at every instant. It is the only thing that turns the cat.
(function (root) {
  const HALF = .085, SH = [.118, -.02], EL = [.098, -.100], HP = [-.142, -.006], KN = [-.100, -.088], HK = [-.178, -.140];   // x, z of joints
  const ss = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
  // pose: [bend toward its left side, bend toward its belly, fore legs folded, hind legs folded, tail left, tail up]
  function place(p, q, out, o) {
    let x = p[0], y = p[1], z = p[2];
    // legs fold about their joints; the skin near a joint shares the turn
    if (x > .02 && q[2]) { const w = ss(-.028, -.062, z) * ss(.045, .075, x), lo = ss(-.088, -.112, z) * w; const c2 = Math.cos(-2.05 * q[2] * lo), s2 = Math.sin(-2.05 * q[2] * lo); let X = x - EL[0], Z = z - EL[1]; x = EL[0] + c2 * X + s2 * Z; z = EL[1] - s2 * X + c2 * Z; const c1 = Math.cos(.95 * q[2] * w), s1 = Math.sin(.95 * q[2] * w); X = x - SH[0]; Z = z - SH[1]; x = SH[0] + c1 * X + s1 * Z; z = SH[1] - s1 * X + c1 * Z; }
    if (x < -.03 && z < .0 && p[0] > -.215 && q[3]) { const w = ss(-.03, -.066, z) * ss(-.034, -.078, x), lo = ss(-.078, -.104, z) * w, ft = ss(-.133, -.150, z) * w; let X, Z; { const a = -1.15 * q[3] * ft, c = Math.cos(a), s = Math.sin(a); X = x - HK[0]; Z = z - HK[1]; x = HK[0] + c * X + s * Z; z = HK[1] - s * X + c * Z; } { const a = 1.25 * q[3] * lo, c = Math.cos(a), s = Math.sin(a); X = x - KN[0]; Z = z - KN[1]; x = KN[0] + c * X + s * Z; z = KN[1] - s * X + c * Z; } { const a = -.85 * q[3] * w, c = Math.cos(a), s = Math.sin(a); X = x - HP[0]; Z = z - HP[1]; x = HP[0] + c * X + s * Z; z = HP[1] - s * X + c * Z; } }
    // the tail curls on its own
    if (p[0] < -.205) { const L = -.205 - p[0], k = Math.min(1, L / .25); const ay = q[4] * k, az = q[5] * k; y += Math.sin(ay) * L * .62; z += Math.sin(az) * L * .62; x += L * (2 - Math.cos(ay * .8) - Math.cos(az * .8)) * .5; }
    // the spine curves evenly along its middle and does not twist
    const b = Math.hypot(q[0], q[1]); if (b > 1e-9) { const cy = q[0] / b, cz = -q[1] / b, u = Math.max(-1, Math.min(1, x / HALF)), al = b / 2 * u, R = 2 * HALF / b, over = x - u * HALF, ca = Math.cos(al), sa = Math.sin(al); const r = y * cy + z * cz, t = -y * cz + z * cy;   // r: along the bend, t: across it
      // centre line curls toward +r at both ends
      const X = R * sa + over * ca - r * sa, Y = R * (1 - ca) + over * sa + r * ca; out[o] = X; out[o + 1] = Y * cy - t * cz; out[o + 2] = Y * cz + t * cy; } else { out[o] = x; out[o + 1] = y; out[o + 2] = z; }
  }
  class Cat {
    constructor(masses) { this.n = masses.length / 3; this.m = masses; this.a = new Float64Array(masses.length); this.b = new Float64Array(masses.length); this.q = [0, 0, 0, 0, 0, 0]; this.R = [1, 0, 0, 0, 1, 0, 0, 0, 1]; this.c = [0, 0, 0]; this.fill(this.q, this.a); this.spin = 0; }
    fill(q, A) { const p = [0, 0, 0], n = this.n; let x = 0, y = 0, z = 0; for (let i = 0; i < n; i++) { p[0] = this.m[3 * i]; p[1] = this.m[3 * i + 1]; p[2] = this.m[3 * i + 2]; place(p, q, A, 3 * i); x += A[3 * i]; y += A[3 * i + 1]; z += A[3 * i + 2]; } x /= n; y /= n; z /= n; for (let i = 0; i < n; i++) { A[3 * i] -= x; A[3 * i + 1] -= y; A[3 * i + 2] -= z; } this.c = [x, y, z]; }
    // Move to a new pose. The turn of the whole body follows from zero spin.
    move(q2, parts = 1) {
      const q1 = this.q.slice(); for (let k = 1; k <= parts; k++) { const q = q1.map((v, i) => v + (q2[i] - v) * k / parts), A = this.a, B = this.b, n = this.n; this.fill(q, B);
        let xx = 0, yy = 0, zz = 0, xy = 0, xz = 0, yz = 0, lx = 0, ly = 0, lz = 0;
        for (let i = 0; i < 3 * n; i += 3) { const x = (A[i] + B[i]) / 2, y = (A[i + 1] + B[i + 1]) / 2, z = (A[i + 2] + B[i + 2]) / 2, u = B[i] - A[i], v = B[i + 1] - A[i + 1], w = B[i + 2] - A[i + 2]; xx += y * y + z * z; yy += x * x + z * z; zz += x * x + y * y; xy -= x * y; xz -= x * z; yz -= y * z; lx += y * w - z * v; ly += z * u - x * w; lz += x * v - y * u; }
        // turn = - I^-1 L, in the body's own frame
        const a = yy * zz - yz * yz, b = xz * yz - xy * zz, c = xy * yz - xz * yy, D = xx * a + xy * b + xz * c, e = xx * zz - xz * xz, f = xy * xz - xx * yz, g = xx * yy - xy * xy;
        const w = [-(a * lx + b * ly + c * lz) / D, -(b * lx + e * ly + f * lz) / D, -(c * lx + f * ly + g * lz) / D]; this.turn(w); this.a = B; this.b = A; this.q = q; }
    }
    turn(w) { const t = Math.hypot(...w); if (t < 1e-14) return; const [x, y, z] = w.map((v) => v / t), c = Math.cos(t), s = Math.sin(t), C = 1 - c, W = [c + x * x * C, x * y * C - z * s, x * z * C + y * s, y * x * C + z * s, c + y * y * C, y * z * C - x * s, z * x * C - y * s, z * y * C + x * s, c + z * z * C], R = this.R, o = []; for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) o.push(R[3 * i] * W[j] + R[3 * i + 1] * W[3 + j] + R[3 * i + 2] * W[6 + j]); this.R = o; }
    // how far the belly is from pointing at the ground, in degrees: 0 = feet down, 180 = on its back
    off() { return Math.acos(Math.max(-1, Math.min(1, this.R[8]))) * 180 / Math.PI; }
    set(R) { this.R = R.slice(); }
  }
  root.Cat = Cat; root.placeCat = place; if (typeof module !== 'undefined') module.exports = { Cat, place, HALF };
})(typeof globalThis !== 'undefined' ? globalThis : this);

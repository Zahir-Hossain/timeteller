// One body, two ways to go. Walking: the hips vault over a stiff leg. Running: the body bounces on a leg that is a spring.
// Metres, seconds, kilograms, newtons. The hips carry all the weight; the legs are light.
const Gait = (() => {
  const M = 64, L = .9;                       // body and leg of the average volunteer in Kram and others, 1997
  // Step length: people's own habit, as a formula in leg lengths, 2.5 V^0.6 for two steps, with V = speed / sqrt(gravity x leg).
  const V = (g, v) => v / Math.sqrt(g * L), habit = (g, v) => L * 1.25 * Math.pow(V(g, v), .6);
  // The hard limit of walking: above this speed the weight can no longer bend the path of the hips into an arc.
  const limit = (g) => Math.sqrt(g * L);
  // Where the change is made: 1.98 m/s on Earth (measured), the same V elsewhere, and never above what a stiff leg allows. Measured in Moon gravity: 1.42.
  const people = (g) => g >= 9.81 ? 1.98 * Math.sqrt(g / 9.81) : Math.min(.995 * limit(g), 1.98 * Math.pow(g / 9.81, Math.log(1.42 / 1.98) / Math.log(1.62 / 9.81)));
  const rk = (f, s, h) => { const a = f(s), b = f(s.map((q, i) => q + h / 2 * a[i])), c = f(s.map((q, i) => q + h / 2 * b[i])), d = f(s.map((q, i) => q + h * c[i])); return s.map((q, i) => q + h / 6 * (a[i] + 2 * b[i] + 2 * c[i] + d[i])); };
  // One walking step: a stiff leg tips from -a to a. Returns samples [time, hips past the foot, hip height, push along the leg].
  function vault(g, a, w0, n = 240) { const f = ([q, w]) => [w, g / L * Math.sin(q)]; let s = [-a, w0], t = 0; const h = 2 * a / w0 / n, out = []; for (let i = 0; i < 40 * n; i++) { out.push([t, L * Math.sin(s[0]), L * Math.cos(s[0]), M * (g * Math.cos(s[0]) - L * s[1] * s[1])]); const p = s; s = rk(f, s, h); t += h; if (s[1] <= 0) return null; if (s[0] >= a) { const u = (a - p[0]) / (s[0] - p[0]); t += (u - 1) * h; out.push([t, L * Math.sin(a), L * Math.cos(a), out[0][3]]); return out; } } return null; }
  function walk(g, v) { const d = Math.min(habit(g, v), 1.25 * L), a = Math.asin(d / 2 / L); let lo = Math.sqrt(2 * g / L * (1 - Math.cos(a))) * 1.0005, hi = lo + 3 * v / L; for (let i = 0; i < 46; i++) { const w = (lo + hi) / 2, s = vault(g, a, w); if (!s || d / s[s.length - 1][0] < v) lo = w; else hi = w; } const s = vault(g, a, hi), T = s[s.length - 1][0]; return { run: false, g, v, d, T, tc: T, air: 0, s, a, top: Math.max(...s.map((q) => q[3])), least: Math.min(...s.map((q) => q[3])) }; }
  // One bounce on a spring leg that lands at angle a ahead of the hips.
  function bounce(g, K, a, vx, vy, h = 5e-4) { const f = ([x, y, u, w]) => { const l = Math.hypot(x, y), F = K * (L - l) / M / l; return [u, w, F * x, F * y - g]; }; let s = [-L * Math.sin(a), L * Math.cos(a), vx, -vy], t = 0; const out = []; for (let i = 0; i < 8000; i++) { const l = Math.hypot(s[0], s[1]); out.push([t, s[0], s[1], Math.max(0, K * (L - l)), s[2], s[3]]); const p = s; s = rk(f, s, h); t += h; const m = Math.hypot(s[0], s[1]); if (m >= L && i > 2) { const u = (L - l) / (m - l), e = p.map((q, j) => q + u * (s[j] - q)); out.push([t + (u - 1) * h, e[0], e[1], 0, e[2], e[3]]); return out; } if (s[1] < .15) return null; } return null; }
  // Running: same spring and the same rise in flight on every world, as measured by He, Kram and McMahon, 1991. The landing angle is the one that sends the body off as it came.
  let K = 10000, RISE = .02; const tune = (k, r) => { K = k; RISE = r; }, spring = () => [K, RISE];
  function land(g, vx, vy) { let lo = 0, hi = 1.0, best = null; for (let i = 0; i < 40; i++) { const a = (lo + hi) / 2, s = bounce(g, K, a, vx, vy); if (!s) { hi = a; continue; } const e = s[s.length - 1]; best = [a, s]; if (e[4] > vx) lo = a; else hi = a; } return best; }
  function run(g, v) { const vy = Math.sqrt(2 * g * RISE), air = 2 * vy / g; let lo = v * .95, hi = v * 1.35, r; for (let i = 0; i < 22; i++) { const u = (lo + hi) / 2; r = land(g, u, vy); const s = r[1], e = s[s.length - 1], d = e[1] - s[0][1] + u * air, T = e[0] + air; r.push(d, T, u); if (d / T < v) lo = u; else hi = u; } const [a, s, d, T, u] = r, tc = s[s.length - 1][0]; return { run: true, g, v, d, T, tc, air, vy, u, a, s, top: Math.max(...s.map((q) => q[3])), least: 0 }; }
  const go = (g, v) => v > people(g) ? run(g, v) : walk(g, v);
  // A standing jump. The legs push with twice Earth weight over 40 cm: .4 m on Earth. The same legs everywhere.
  const jump = (g) => { const w = 2 * .4 * (2 * 9.81 - g); return w > 0 ? { v: Math.sqrt(w), h: w / 2 / g, air: 2 * Math.sqrt(w) / g } : { v: 0, h: 0, air: 0 }; };
  return { M, L, V, habit, limit, people, vault, walk, bounce, run, go, jump, tune, spring, land };
})();
if (typeof module !== 'undefined') module.exports = Gait;

// Eight small drawings, made for this page. Each is a list of strokes on a square from 0 to 40, y down.
const arc = (x, y, rx, ry, a, b, n = 16) => Array.from({ length: n + 1 }, (_, i) => { const t = (a + (b - a) * i / n) * Math.PI / 180; return [x + rx * Math.cos(t), y + ry * Math.sin(t)]; });
const DOODLES = {
  heart: [[...arc(13, 13, 7.5, 7, 150, 360), ...arc(28, 13, 7.5, 7, 180, 390), [20.5, 34], [6.5, 16.5]]],
  star: [Array.from({ length: 11 }, (_, i) => { const r = i % 2 ? 7 : 17, t = (-90 + 36 * i) * Math.PI / 180; return [20 + r * Math.cos(t), 21 + r * Math.sin(t)]; })],
  house: [[[8, 18], [8, 35], [32, 35], [32, 18]], [[4, 20], [20, 5], [36, 20]], [[16, 35], [16, 25], [23, 25], [23, 35]]],
  fish: [[...arc(23, 20, 13, 9, 200, 520, 26)], [[11, 18], [3, 11], [3, 29], [11, 22]], [[29, 17], [29.5, 17.5]], [[20, 15], [17, 20], [20, 25]]],
  cat: [[[8, 5], [7, 20], [11, 31], [20, 35], [29, 31], [33, 20], [32, 5], [25, 12], [15, 12], [8, 5]], [[14, 20], [14.5, 21]], [[26, 20], [25.5, 21]], [[17, 27], [20, 29], [23, 27]]],
  mug: [[[8, 10], [9, 34], [26, 34], [27, 10], [8, 10]], arc(27.5, 20, 7.5, 7, -80, 85), [[13, 6], [14, 2]], [[21, 6], [22, 2]]],
  boat: [[[4, 26], [9, 35], [31, 35], [36, 26], [4, 26]], [[19, 26], [19, 3], [32, 21], [19, 21]], [[16, 8], [7, 21], [16, 21]]],
  key: [[...arc(11, 12, 7.5, 7.5, 0, 360, 24)], [[16.5, 17], [35, 34]], [[29, 28.5], [33.5, 24]], [[33, 32], [37, 28]]],
};
function inkOf(strokes, N, r = 1.35) { const g = new Uint8Array(N * N), k = N / 40; for (const s of strokes) for (let i = 0; i < s.length; i++) { const a = s[i], b = s[Math.min(i + 1, s.length - 1)], dx = b[0] - a[0], dy = b[1] - a[1], L = dx * dx + dy * dy || 1, R = r; for (let y = Math.max(0, Math.floor((Math.min(a[1], b[1]) - R) * k)); y < Math.min(N, (Math.max(a[1], b[1]) + R) * k + 1); y++) for (let x = Math.max(0, Math.floor((Math.min(a[0], b[0]) - R) * k)); x < Math.min(N, (Math.max(a[0], b[0]) + R) * k + 1); x++) { const X = (x + .5) / k, Y = (y + .5) / k, q = Math.max(0, Math.min(1, ((X - a[0]) * dx + (Y - a[1]) * dy) / L)); if ((X - a[0] - q * dx) ** 2 + (Y - a[1] - q * dy) ** 2 < R * R) g[y * N + x] = 1; } } return g; }
if (typeof module !== 'undefined') module.exports = { DOODLES, inkOf };

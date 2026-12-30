const { Nerve, squid } = require('./nerve.js');
const speed = (o = {}) => { const n = new Nerve(o.um || 10, 26); if (o.all !== undefined) n.all = o.all; if (o.spread) n.spread = true; if (o.wrap) for (const [k, v] of o.wrap) n.wrap.set(k, v); n.build(); const dt = o.dt || 5e-4; const seen = {}; let last = 0; for (let t = 0; t < (o.T || 3); t += dt) { n.step(dt, t < .1 ? .004 * (o.um || 10) / 10 * (o.kick || 1) : 0); const f = n.front(); if (f != null) { last = Math.max(last, f); for (const p of [8, 18]) if (!seen[p] && f >= p) seen[p] = t; } if (seen[18]) break; } return { v: seen[18] ? 10 * n.L / (seen[18] - seen[8]) * 10 : 0, reached: +last.toFixed(1), peak: +n.peak().toFixed(0) }; };
console.log('squid 18.5C m/s', squid().toFixed(2), 'finer', squid({ dx: .01, dt: .001 }).toFixed(2));
for (const um of [4, 6, 8, 10, 14, 20]) { const s = speed({ um }); console.log(um, 'um', s.v.toFixed(1), 'm/s', (s.v / um).toFixed(2), 'per um', s.peak); }
console.log('dt half', speed({ dt: 2.5e-4 }).v.toFixed(2));
for (const all of [1, .5, .2, .1, .05, .02, .01, .005, 0]) console.log('wrap', all, JSON.stringify(speed({ all, T: 12 })));
console.log('bare+spread', JSON.stringify(speed({ all: 0, spread: true, T: 40, kick: 20 })));
for (const k of [1, 2, 3, 4, 5]) { const w = []; for (let i = 0; i < k; i++) w.push([10 + i, 0]); console.log('strip', k, 'in a row', JSON.stringify(speed({ wrap: w, T: 6 })), 'with spread', JSON.stringify(speed({ wrap: w, spread: true, T: 12 }))); }
const t0 = Date.now(), n = new Nerve(); for (let i = 0; i < 20000; i++) n.step(5e-4); console.log('steps/s', (20000 / (Date.now() - t0) * 1000).toFixed(0));

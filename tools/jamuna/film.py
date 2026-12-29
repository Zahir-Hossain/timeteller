"""Chapter one, moving: every measured dry season, played in order.

    python3 tools/jamuna/film.py            # pack the seasons and put them in the page
    python3 tools/jamuna/film.py --recolour # once: move the baked pictures off orange

The chapter was four still pictures of a river that moves. This takes the same
35 seasons its own "When it moved" section is computed from, through the same
``measure.season``, and plays them. Nothing is drawn between seasons except a
cross-fade: a colour changes on the date it was measured and at no other place.
"""
import base64
import io
import json
import os
import re
import sys
import zlib

import numpy as np

# Before measure, which puts the chars directory (and its build_page) first.
from build_page import PAGE, _splice
import measure as M

HERE = os.path.dirname(os.path.abspath(__file__))

CSS = """
<style>
/* --- the film, and the first screen --- */
#film{position:absolute;inset:0;width:100%;height:100%;opacity:0;transition:opacity .45s ease;object-fit:contain}
#film.on{opacity:1}
#filmyear{order:-1;display:flex;gap:12px;align-items:center;min-width:232px;font-family:var(--serif);font-size:44px;line-height:1;color:var(--ink);font-variant-numeric:tabular-nums}
#filmyear small{font:400 11px/1.5 var(--mono);color:var(--ink-soft)}
@media (max-width:560px){#filmctl{flex-wrap:wrap}#filmyear{flex:1 0 100%}}
#filmctl{display:flex;gap:16px;align-items:center;margin-top:12px}
#filmctl button{all:unset;cursor:pointer;font-size:13px;color:var(--ink);background:#23222a;padding:8px 16px;min-width:44px;text-align:center}
#filmctl button:focus-visible{outline:2px solid var(--came);outline-offset:2px}
#filmctl input{flex:1;min-width:120px;accent-color:var(--came)}
@media (prefers-reduced-motion:reduce){#film{transition:none}}
@media (min-width:1024px){
  .head{position:absolute;width:min(400px,34vw)}
  body .wrap{position:relative;padding-top:44px}
  .wrap .head h1{font-size:clamp(38px,3.9vw,54px)}
  .wrap .head .lede{font-size:16px}
  .wrap .stage{grid-template-columns:min(340px,30vw) minmax(0,1fr);margin-block:0 56px}
  .wrap .stage>.rail{order:-1;padding-top:calc(var(--head,300px) + 30px)}
  .wrap .stage>div:not(.rail){justify-self:end;width:min(100%,calc((100vh - 150px)*1037/1130))}
}
</style>
"""

JS = r"""
<script>
(async () => {
  const cv = document.getElementById('film'), box = document.getElementById('filmyear');
  const head = document.querySelector('.head');
  const setHead = () => document.documentElement.style.setProperty('--head', head.offsetHeight + 'px');
  setHead(); addEventListener('resize', setHead); if (document.fonts) document.fonts.ready.then(setHead);
  const F = JSON.parse(document.getElementById('filmdata').textContent), W = F.w, H = F.h, N = F.years.length;
  const raw = Uint8Array.from(atob(F.z), (c) => c.charCodeAt(0));
  const bits = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer());
  const per = Math.ceil(W * H / 8), S = [];
  for (let k = 0; k < N; k++) { const a = new Uint8Array(W * H); for (let i = 0; i < a.length; i++) a[i] = bits[k * per + (i >> 3)] >> (7 - (i & 7)) & 1; S.push(a); }
  const base = S[0].reduce((a, b) => a + b, 0), kept = S.map((s) => { let n = 0; for (let i = 0; i < s.length; i++) n += s[i] & S[0][i]; return 100 * n / base; });
  cv.width = W; cv.height = H;
  const g = cv.getContext('2d'), im = g.createImageData(W, H), px = new Uint32Array(im.data.buffer), st = new Uint8Array(W * H);
  // Ground, ground the 1988 river used to hold, river, newly river, newly not.
  const C = { land: [11, 10, 13], was: [22, 33, 52], river: [232, 226, 212], came: [108, 199, 171], left: [63, 120, 189] };
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t), pack = (c) => (255 << 24 | c[2] << 16 | c[1] << 8 | c[0]) >>> 0;
  const HOLD = 1.05; let T = 0, at = -1, drawn = -1, playing = !matchMedia('(prefers-reduced-motion: reduce)').matches, on = true, last = 0;
  const btn = document.getElementById('filmplay'), rng = document.getElementById('filmseason'); rng.max = N - 1;
  function step(k) { const a = S[Math.max(0, k - 1)], b = S[k], z = S[0]; for (let i = 0; i < st.length; i++) st[i] = z[i] << 2 | a[i] << 1 | b[i]; at = k; rng.value = k;
    box.innerHTML = F.years[k] + '<small>' + Math.round(kept[k]) + '% of the 1988 channel<br>is still channel</small>'; rng.setAttribute('aria-valuetext', 'dry season ' + F.years[k]); }
  function draw() { const k = Math.min(N - 1, Math.floor(T)), f = T - k; if (k !== at) step(k); if (T === drawn) return; drawn = T;
    const u = Math.min(1, f / .42), v = Math.max(0, Math.min(1, (f - .5) / .45)), lut = [];
    for (let s = 0; s < 8; s++) { const land = s & 4 ? C.was : C.land, a = s >> 1 & 1, b = s & 1;
      lut.push(pack((a && b ? C.river : !a && !b ? land : b ? (v ? mix(C.came, C.river, v) : mix(land, C.came, u)) : (v ? mix(C.left, land, v) : mix(C.river, C.left, u))).map(Math.round))); }
    for (let i = 0; i < px.length; i++) px[i] = lut[st[i]]; g.putImageData(im, 0, 0); window.__film = { season: k, year: F.years[k], playing, kept: kept[k] }; }
  function frame(t) { const dt = Math.min(.1, (t - last) / 1000); last = t; if (on) { if (playing) { T += dt / HOLD; if (T >= N) T = 0; } draw(); } requestAnimationFrame(frame); }
  const label = () => { btn.textContent = playing ? 'Pause' : 'Play'; btn.setAttribute('aria-pressed', playing); };
  btn.onclick = () => { playing = !playing; label(); }; rng.oninput = () => { playing = false; T = +rng.value + .999; label(); };
  window.__showFilm = (v) => { on = v; cv.classList.toggle('on', v); document.getElementById('filmctl').style.visibility = v ? '' : 'hidden'; };
  label(); if (!playing) T = .999; requestAnimationFrame(frame);
})();
</script>
"""


def payload():
    corr, _ = M.corridor()
    years = json.load(open(os.path.join(M.DATA, "when.json")))["years_measured"]
    rows = []
    for y in years:
        _, riv = M.season(y, corr=corr)
        rows.append(np.packbits(riv.ravel()))
        shape = riv.shape
    z = zlib.compress(np.concatenate(rows).tobytes(), 9)
    return {"w": shape[1], "h": shape[0], "years": years, "z": base64.b64encode(z).decode()}


def recolour(html):
    from PIL import Image
    want = {2: [((217, 164, 65), (63, 120, 189)), ((123, 160, 170), (108, 199, 171))],
            3: [((139, 168, 127), (169, 154, 208))]}
    ground, ivory = np.array([12., 11, 14]), np.array([232., 226, 212])
    for i, pairs in want.items():
        m = re.search(rf'(id="i{i}"[^>]*?base64,)([^"]+)(")', html)
        a = np.asarray(Image.open(io.BytesIO(base64.b64decode(m.group(2)))).convert("RGB")).astype(float)
        # Each pixel is ground plus so much of one of these inks: find which ink
        # explains it best and how much of it there is, then use the new ink.
        inks = [np.array(p, float) for p, _ in pairs] + [ivory]
        news = [np.array(n, float) for _, n in pairs] + [ivory]
        d = a - ground
        fit = []
        for k in inks:
            v = k - ground
            s = np.clip((d @ v) / (v @ v), 0, 1.1)
            fit.append((np.linalg.norm(d - s[..., None] * v, axis=-1), s))
        best = np.argmin([f[0] for f in fit], axis=0)
        out = a.copy()
        for n, (_, s) in enumerate(fit):
            hit = (best == n) & (s > .12) & (n < len(pairs))
            out[hit] = ground + s[hit][:, None] * (news[n] - ground)
        b = io.BytesIO()
        Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(b, "WEBP", quality=88, method=6)
        html = html[:m.start(2)] + base64.b64encode(b.getvalue()).decode() + html[m.end(2):]
    return html


def main():
    html = open(PAGE).read()
    if "--recolour" in sys.argv:
        html = recolour(html)
        html = html.replace('"Amber was river in 1988 and is land now. Blue was land and is river now.',
                            '"Blue was river in 1988 and is land now. Green was land and is river now.')
        html = html.replace("The channel is far wider in green.", "The channel is far wider, in lilac.")
    html = _splice(html, "film-css", CSS)
    if 'class="head"' not in html:
        a = html.index('<p class="eyebrow">')
        b = html.index('<div class="stage">')
        html = html[:a] + '<div class="head">' + html[a:b].rstrip() + "</div>\n\n  " + html[b:]
        html = html.replace('<img id="i0" class="on"', '<canvas id="film" class="on" role="img" aria-label="The Jamuna near Sirajganj in every measured dry season from 1988 to 2026, played in order. The channel keeps moving; little of the 1988 channel is left by the end."></canvas>\n        <img id="i0"', 1)
        i = html.index('<div class="rail">')
        j = html.rindex("</div>", 0, html.rindex("</div>", 0, i) + 6)
        html = html[:j] + '  <div id="filmctl"><div id="filmyear"></div><button id="filmplay">Pause</button><input id="filmseason" type="range" min="0" value="0" step="1" aria-label="Dry season"></div>\n    ' + html[j:]
        html = html.replace('<button role="tab" aria-selected="true"  data-i="0">', '<button role="tab" aria-selected="true" data-i="4">Every dry season <span class="when">35</span></button>\n        <button role="tab" aria-selected="false" data-i="0">', 1)
        html = html.replace("const tabs = [...document.querySelectorAll('.tabs button')];",
                            "CAPS.unshift(\"All 35 measured dry seasons, 1988 to 2026, in order. Four years had no clear image and are skipped.\");\n"
                            "KEYS.unshift([[\"--stayed\",\"River that season\"],[\"--came\",\"New since the season before\"],[\"--left\",\"Gone since the season before\"]]);\n"
                            "const tabs = [...document.querySelectorAll('.tabs button')];", 1)
        html = html.replace("imgs.forEach((im,i) => im.classList.toggle('on', i===n));",
                            "imgs.forEach((im,i) => im.classList.toggle('on', i===n-1));\n  if (window.__showFilm) window.__showFilm(n===0);", 1)
        html = html.replace("(i+1)%4", "(i+1)%5").replace("(i+3)%4", "(i+4)%5")
    data = '<script id="filmdata" type="application/json">' + json.dumps(payload(), separators=(",", ":")) + "</script>"
    body = data + JS
    if "BEGIN film-js" in html:
        html = _splice(html, "film-js", body)
    else:
        i = html.rindex("</body>")
        html = html[:i] + f"<!-- BEGIN film-js -->{body}<!-- END film-js -->\n" + html[i:]
    open(PAGE, "w").write(html)
    print(f"wrote {PAGE} ({os.path.getsize(PAGE) / 1024:.0f} kB)")


if __name__ == "__main__":
    main()

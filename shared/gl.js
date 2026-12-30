// Small WebGL2 helpers shared by the samples. No library.
const GL = {
  prog(gl, vs, fs) {
    const mk = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, '#version 300 es\nprecision highp float;precision highp int;precision highp sampler2D;\n' + s); gl.compileShader(o);
      if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o) + '\n' + s.split('\n').map((l, i) => (i + 4) + ' ' + l).join('\n').slice(0, 3000)); return o; };
    const p = gl.createProgram(); gl.attachShader(p, mk(gl.VERTEX_SHADER, vs)); gl.attachShader(p, mk(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const u = {}, n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
    for (let i = 0; i < n; i++) { const a = gl.getActiveUniform(p, i), k = a.name.replace(/\[0\]$/, ''); u[k] = gl.getUniformLocation(p, a.name); }
    return { p, u, a: (k) => gl.getAttribLocation(p, k) };
  },
  buf(gl, data, target, usage) { const b = gl.createBuffer(); gl.bindBuffer(target || gl.ARRAY_BUFFER, b); gl.bufferData(target || gl.ARRAY_BUFFER, data, usage || gl.STATIC_DRAW); return b; },
  attr(gl, loc, b, size, type, norm, stride, off, div, int) { if (loc < 0) return; gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(loc);
    if (int) gl.vertexAttribIPointer(loc, size, type, stride || 0, off || 0); else gl.vertexAttribPointer(loc, size, type || gl.FLOAT, !!norm, stride || 0, off || 0); if (div) gl.vertexAttribDivisor(loc, div); },
  tex(gl, w, h, ifmt, fmt, type, data, filter) { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.texImage2D(gl.TEXTURE_2D, 0, ifmt, w, h, 0, fmt, type, data || null);
    const f = filter || gl.NEAREST; gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, f); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, f); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE); return t; },
  persp(fov, asp, n, f) { const t = 1 / Math.tan(fov / 2); return new Float32Array([t / asp, 0, 0, 0, 0, t, 0, 0, 0, 0, (f + n) / (n - f), -1, 0, 0, 2 * f * n / (n - f), 0]); },
  look(e, c, up) { const s = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], x = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], n = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); }, d = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    const z = n(s(e, c)), X = n(x(up, z)), Y = x(z, X); return new Float32Array([X[0], Y[0], z[0], 0, X[1], Y[1], z[1], 0, X[2], Y[2], z[2], 0, -d(X, e), -d(Y, e), -d(z, e), 1]); },
  mul(a, b) { const o = new Float32Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; },
  // slide a picture sideways in the frame, so it can stand beside the words
  shift(m, x, y) { for (let i = 0; i < 4; i++) { m[4 * i] += x * m[4 * i + 3]; m[4 * i + 1] += (y || 0) * m[4 * i + 3]; } return m; },
  // An HDR target with multisampling, resolved to a texture. Falls back to 8 bit.
  hdr(gl) {
    const ok = gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float'); gl.getExtension('OES_texture_float_linear');
    const fmt = ok ? gl.RGBA16F : gl.RGBA8, type = ok ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE; let w = 0, h = 0, fb, rb, db, fr, tx, smp = ok ? Math.min(4, gl.getParameter(gl.MAX_SAMPLES)) : 4;
    return { get tex() { return tx; }, hdr: !!ok,
      begin(W, H) { if (W !== w || H !== h) { w = W; h = H; if (fb) { gl.deleteFramebuffer(fb); gl.deleteRenderbuffer(rb); gl.deleteRenderbuffer(db); gl.deleteFramebuffer(fr); gl.deleteTexture(tx); }
          fb = gl.createFramebuffer(); rb = gl.createRenderbuffer(); db = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, rb); gl.renderbufferStorageMultisample(gl.RENDERBUFFER, smp, fmt, w, h); gl.bindRenderbuffer(gl.RENDERBUFFER, db); gl.renderbufferStorageMultisample(gl.RENDERBUFFER, smp, gl.DEPTH_COMPONENT24, w, h);
          gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, rb); gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, db);
          tx = GL.tex(gl, w, h, fmt, gl.RGBA, type, null, gl.LINEAR); fr = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, fr); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tx, 0); }
        gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.viewport(0, 0, w, h); },
      end() { gl.bindFramebuffer(gl.READ_FRAMEBUFFER, fb); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, fr); gl.blitFramebuffer(0, 0, w, h, 0, 0, w, h, gl.COLOR_BUFFER_BIT, gl.NEAREST); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, w, h); } };
  },
  size(cv, cap) { const r = cv.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, cap || 2), w = Math.max(1, Math.round(r.width * d)), h = Math.max(1, Math.round(r.height * d)); if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; } return [w, h, d]; },
};
// Fetch a file and report real bytes as they arrive.
async function pull(url, onBytes) {
  const r = await fetch(url); if (!r.ok) throw new Error(url + ' ' + r.status);
  const rd = r.body.getReader(), out = []; let n = 0;
  for (;;) { const { done, value } = await rd.read(); if (done) break; out.push(value); n += value.length; if (onBytes) onBytes(n); }
  const u = new Uint8Array(n); let o = 0; for (const c of out) { u.set(c, o); o += c.length; }
  if (!/-packed\.json$/.test(url)) return u;
  // Packed data travels as text, one base64 string, so that every host serves it to every visitor.
  const s = atob(JSON.parse(new TextDecoder().decode(u))[0]), b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i); return b;
}
async function inflate(u8) { return new Uint8Array(await new Response(new Blob([u8]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer()); }
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
// Drag to turn, with a slow drift until the reader takes hold.
function orbit(cv, o) {
  let px = 0, py = 0, on = false, moved = 0; o.held = false;
  cv.addEventListener('pointerdown', (e) => { on = true; moved = 0; px = e.clientX; py = e.clientY; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener('pointermove', (e) => { if (!on) return; const dx = e.clientX - px, dy = e.clientY - py; moved += Math.abs(dx) + Math.abs(dy); px = e.clientX; py = e.clientY; if (moved > 5) o.held = true; o.az -= dx * .006; o.el = Math.max(o.min ?? -1.4, Math.min(o.max ?? 1.4, o.el + dy * .005)); });
  cv.addEventListener('pointerup', (e) => { on = false; if (moved < 6 && o.click) o.click(e); });
  cv.addEventListener('pointercancel', () => { on = false; });
  cv.addEventListener('keydown', (e) => { const k = { ArrowLeft: [-.1, 0], ArrowRight: [.1, 0], ArrowUp: [0, .08], ArrowDown: [0, -.08] }[e.key]; if (k) { o.held = true; o.az += k[0]; o.el += k[1]; e.preventDefault(); } });
}
// Finish: soft glow from the picture's own small copies, a gentle curve, a little grain against banding.
GL.post = (gl) => { const p = GL.prog(gl, 'out vec2 u;void main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);u=p;gl_Position=vec4(p*2.-1.,0.,1.);}', `uniform sampler2D T;uniform vec2 px;uniform float glow,ex;in vec2 u;out vec4 o;
  vec3 b(float l){vec2 s=px*exp2(l)*.75;return(textureLod(T,u+s*vec2(1,.4),l).rgb+textureLod(T,u+s*vec2(-1,-.4),l).rgb+textureLod(T,u+s*vec2(-.4,1),l).rgb+textureLod(T,u+s*vec2(.4,-1),l).rgb)*.25;}
  void main(){vec3 c=textureLod(T,u,0.).rgb;vec3 g=b(2.)*.34+b(3.5)*.30+b(5.)*.22+b(6.3)*.14;c+=g*glow;c*=ex;c=1.-exp(-c*(1.+c*.25));float n=fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453);o=vec4(pow(c,vec3(.93))+(n-.5)/255.,1.);}`);
  const va = gl.createVertexArray(); return (tex, w, h, glow, ex) => { gl.bindVertexArray(va); gl.useProgram(p.p); gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex); gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.uniform1i(p.u.T, 0); gl.uniform2f(p.u.px, 1 / w, 1 / h); gl.uniform1f(p.u.glow, glow); gl.uniform1f(p.u.ex, ex || 1); gl.drawArrays(gl.TRIANGLES, 0, 3); }; };

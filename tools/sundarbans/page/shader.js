// ---- maths ---------------------------------------------------------------
const M4 = {
  mul(a, b) {
    const o = new Float32Array(16);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
      let s = 0;
      for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k];
      o[i * 4 + j] = s;
    }
    return o;
  },
  persp(fovy, asp, n, f) {
    const t = 1 / Math.tan(fovy / 2);
    return new Float32Array([t / asp,0,0,0, 0,t,0,0, 0,0,(f+n)/(n-f),-1, 0,0,2*f*n/(n-f),0]);
  },
  look(e, c, up) {
    const z = norm(sub(e, c)), x = norm(cross(up, z)), y = cross(z, x);
    return new Float32Array([
      x[0],y[0],z[0],0, x[1],y[1],z[1],0, x[2],y[2],z[2],0,
      -dot(x,e), -dot(y,e), -dot(z,e), 1]);
  },
};
const sub = (a,b) => [a[0]-b[0],a[1]-b[1],a[2]-b[2]];
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const norm = a => { const l = Math.hypot(...a) || 1; return [a[0]/l,a[1]/l,a[2]/l]; };

// ---- shaders -------------------------------------------------------------
// Everything the reader can change -- the epoch, the water cut-off, tau, the
// colouring -- is a uniform, and the measurement itself is a texture. Nothing
// per-instance is ever rewritten. Stepping an epoch or dragging tau costs one
// uniform write, not a loop over 90,885 instances, which is the difference
// between a page that responds and a page that cannot even be screenshotted.
//
// The texture is one R8 image holding every setting: epochs run across it and
// the three MNDWI cut-offs run down it, so a cell's occurrence at any setting
// is a single texelFetch. A byte of 255 means "not enough valid observations",
// which is a third answer and not a zero.
const VERT = `#version 300 es
precision highp float;
precision highp int;
in vec3 aVert;            // unit box: 1x1 footprint in xz, y from 0 to 1
in vec3 aNorm;
in vec2 aCell;            // cell indices into the render grid
uniform mat4 uVP;
uniform sampler2D uOcc;
uniform vec3 uGrid;       // (cells across, cells down, epochs)
uniform vec2 uCentre;
uniform float uCell;      // cell size, km
uniform float uVert;      // km of height at occurrence zero
uniform float uEpoch;     // fractional index into the epochs
uniform float uLayer;     // which MNDWI cut-off, 0..2
uniform float uCut;       // occurrence at or below which a cell counts as land
uniform float uMode;      // 0 = state against the first epoch, 1 = how wet
out vec3 vN; out float vCls; out float vOcc; out float vTop; out float vMode;

float occAt(int e) {
  int nc = int(uGrid.x), nr = int(uGrid.y);
  int x = int(aCell.x) + e * nc;
  int y = int(aCell.y) + int(uLayer) * nr;
  return texelFetch(uOcc, ivec2(x, y), 0).r;
}

void main() {
  int ne = int(uGrid.z);
  int i0 = int(floor(uEpoch));
  int i1 = min(i0 + 1, ne - 1);
  float fr = uEpoch - float(i0);
  float v0 = occAt(i0), v1 = occAt(i1), vF = occAt(0);
  // 255 is the unmeasured marker. Interpolating across it would invent a
  // number, so a cell unmeasured at either end of the interpolation, or in the
  // first epoch it is being compared with, is unmeasured here too.
  bool un = v0 > 0.998 || v1 > 0.998 || vF > 0.998;
  float occ = mix(v0, v1, fr) * (255.0 / 254.0);
  float occF = vF * (255.0 / 254.0);

  bool landNow = occ <= uCut, landFirst = occF <= uCut;
  float cls = un ? 4.0
            : (landFirst && landNow) ? 1.0
            : (landFirst && !landNow) ? 2.0
            : (!landFirst && landNow) ? 3.0 : 0.0;

  // Height is the share of the epoch's observations in which the cell was NOT
  // water. It is the measurement itself, not a proxy for anything: no ground
  // elevation was measured anywhere on this page.
  float dry = clamp(1.0 - occ, 0.0, 1.0);
  float h = un ? uVert * 0.05 : max(dry, 0.028) * uVert;

  vec3 p = aVert;
  p.y *= h;
  p.x = (p.x + aCell.x - uCentre.x) * uCell;
  p.z = (p.z + aCell.y - uCentre.y) * uCell;
  gl_Position = uVP * vec4(p, 1.0);
  vN = aNorm;
  vCls = cls;
  vOcc = un ? -1.0 : occ;
  vTop = aNorm.y > 0.5 ? 1.0 : 0.0;
  vMode = uMode;
}`;

// Five classes, validated as a set rather than chosen by eye: every pair is at
// least 18.7 CIELAB units apart under protanopia, deuteranopia and
// tritanopia, and every one clears 3:1 against the page it sits on. The pair
// that carries the argument -- ground lost against ground gained -- is 74 to
// 86 units apart under all three. Height carries the same information a second
// time: ground that has become water is low by construction, and ground that
// has become land is high, so the figure survives being seen in greyscale.
const FRAG = `#version 300 es
precision highp float;
in vec3 vN; in float vCls; in float vOcc; in float vTop; in float vMode;
out vec4 o;

vec3 classColour(float c) {
  if (c < 0.5) return vec3(0.078, 0.114, 0.122);   // water in both epochs
  if (c < 1.5) return vec3(0.290, 0.373, 0.361);   // land in both
  if (c < 2.5) return vec3(0.694, 0.463, 0.165);   // was land, now water
  if (c < 3.5) return vec3(0.184, 0.435, 0.620);   // was water, now land
  return vec3(0.557, 0.545, 0.506);                // not enough observations
}

// How wet, as a ramp that darkens monotonically from dry ground to permanent
// water, so it reads as a relief even without colour.
vec3 wetRamp(float t) {
  vec3 c0 = vec3(0.361, 0.435, 0.408);
  vec3 c1 = vec3(0.208, 0.439, 0.494);
  vec3 c2 = vec3(0.082, 0.137, 0.180);
  return t < 0.5 ? mix(c0, c1, t / 0.5) : mix(c1, c2, (t - 0.5) / 0.5);
}

void main() {
  vec3 base = (vMode > 0.5 && vOcc >= 0.0) ? wetRamp(vOcc) : classColour(vCls);
  vec3 L = normalize(vec3(-0.45, 0.82, 0.36));
  float d = max(dot(normalize(vN), L), 0.0);
  float sh = 0.36 + 0.64 * d + 0.09 * vTop;
  o = vec4(base * sh, 1.0);
}`;

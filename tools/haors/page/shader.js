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
// Everything the reader can change -- the stage of the season, the water
// cut-off, the colouring -- is a uniform, and the measurement itself is a
// texture. Nothing per-instance is ever rewritten. Stepping a stage costs one
// uniform write, not a loop over 82,863 instances, which is the difference
// between a page that responds and a page that cannot even be screenshotted.
//
// The texture is one R8 image holding every setting: the six stages of the
// drawdown run across it and the three MNDWI cut-offs run down it, so a cell's
// occurrence at any setting is a single texelFetch. A byte of 255 means "not
// enough valid observations in that month of the season", which is a third
// answer and not a zero.
const VERT = `#version 300 es
precision highp float;
precision highp int;
in vec3 aVert;            // unit box: 1x1 footprint in xz, y from 0 to 1
in vec3 aNorm;
in vec2 aCell;            // cell indices into the render grid
uniform mat4 uVP;
uniform sampler2D uOcc;
uniform vec3 uGrid;       // (cells across, cells down, stages)
uniform vec2 uCentre;
uniform float uCell;      // cell size, km
uniform float uVert;      // km of height at occurrence one
uniform float uStage;     // fractional index into the six stages
uniform float uLayer;     // which MNDWI cut-off, 0..2
uniform vec2 uKeys;       // the two stages the swing is measured between
uniform float uMode;      // 0 = the swing, 1 = how wet at this stage
out vec3 vN; out float vSwing; out float vOcc; out float vTop; out float vMode;
out float vUn;

float occAt(int e) {
  int nc = int(uGrid.x), nr = int(uGrid.y);
  int x = int(aCell.x) + e * nc;
  int y = int(aCell.y) + int(uLayer) * nr;
  return texelFetch(uOcc, ivec2(x, y), 0).r;
}

void main() {
  int ns = int(uGrid.z);
  int i0 = int(floor(uStage));
  int i1 = min(i0 + 1, ns - 1);
  float fr = uStage - float(i0);
  float v0 = occAt(i0), v1 = occAt(i1);
  float vA = occAt(int(uKeys.x)), vB = occAt(int(uKeys.y));
  // 255 is the unmeasured marker. Interpolating across it would invent a
  // number, so a cell unmeasured at either end of the interpolation is
  // unmeasured here too -- and the swing is unmeasured unless BOTH of the
  // stages it is measured between were observed.
  bool unNow = v0 > 0.998 || v1 > 0.998;
  bool unSwing = vA > 0.998 || vB > 0.998;
  bool un = unNow || (uMode < 0.5 && unSwing);
  float occ = mix(v0, v1, fr) * (255.0 / 254.0);
  float swing = (vA - vB) * (255.0 / 254.0);

  // Height is the share of that month's observations in which the cell WAS
  // water -- so the surface rises and falls with the water through the season.
  // It is the measurement itself, not a depth: no water depth and no ground
  // elevation was measured anywhere on this page.
  float wet = clamp(occ, 0.0, 1.0);
  float h = un ? uVert * 0.04 : max(wet, 0.022) * uVert;

  vec3 p = aVert;
  p.y *= h;
  p.x = (p.x + aCell.x - uCentre.x) * uCell;
  p.z = (p.z + aCell.y - uCentre.y) * uCell;
  gl_Position = uVP * vec4(p, 1.0);
  vN = aNorm;
  vSwing = unSwing ? 0.0 : swing;
  vOcc = unNow ? -1.0 : occ;
  vUn = un ? 1.0 : 0.0;
  vTop = aNorm.y > 0.5 ? 1.0 : 0.0;
  vMode = uMode;
}`;

// Colour carries the SWING -- a cell's water occurrence in November minus its
// occurrence in March -- as a continuous diverging ramp, so there is no class
// boundary to argue about. Slate means the cell answers the same way all
// season; sea-green through pale green means its water goes away; blue means the
// perverse direction, wetter in March than in November.
//
// Permanent water and permanent land are both slate, and what separates them is
// HEIGHT across the animation: ground that is always wet stands tall in every
// stage, ground that is always dry is flat in every stage, and the ghost lake
// is tall in November and flat in March. The time axis does the work a second
// colour would have done, and the distinction survives a greyscale screenshot.
//
// The endpoints were validated rather than chosen; see docs/haors.md.
const FRAG = `#version 300 es
precision highp float;
in vec3 vN; in float vSwing; in float vOcc; in float vTop; in float vMode;
in float vUn;
out vec4 o;

const vec3 UNMEAS = vec3(0.557, 0.545, 0.506);     // not enough observations
const vec3 FLAT   = vec3(0.290, 0.373, 0.361);     // the same answer all season
const vec3 FOAM   = vec3(0.769, 0.902, 0.839);     // the water goes away
const vec3 SEA    = vec3(0.310, 0.635, 0.580);
const vec3 BLUE   = vec3(0.184, 0.435, 0.620);     // wetter in March: perverse

vec3 swingColour(float s) {
  if (s >= 0.0) {
    float t = clamp(s, 0.0, 1.0);
    return t < 0.5 ? mix(FLAT, SEA, t / 0.5) : mix(SEA, FOAM, (t - 0.5) / 0.5);
  }
  return mix(FLAT, BLUE, clamp(-s, 0.0, 1.0));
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
  vec3 base = vUn > 0.5 ? UNMEAS
            : (vMode > 0.5 && vOcc >= 0.0) ? wetRamp(vOcc) : swingColour(vSwing);
  vec3 L = normalize(vec3(-0.45, 0.82, 0.36));
  float d = max(dot(normalize(vN), L), 0.0);
  float sh = 0.36 + 0.64 * d + 0.09 * vTop;
  o = vec4(base * sh, 1.0);
}`;

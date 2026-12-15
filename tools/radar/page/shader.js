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
// Everything the reader can change -- the month of the water year, the decibel
// rung, the colouring -- is a uniform, and the measurement itself is a texture.
// Nothing per-instance is ever rewritten. Stepping a month costs one uniform
// write, not a loop over 82,863 instances, which is the difference between a
// page that responds and a page that cannot even be screenshotted.
//
// The texture is one R8 image holding every setting: the twelve months of the
// water year run across it and the three decibel rungs run down it, so a cell's
// occurrence at any setting is a single texelFetch. A byte of 255 means "fewer
// than eight pixel-observations in that month", which is a third answer and not
// a zero.
const VERT = `#version 300 es
precision highp float;
precision highp int;
in vec3 aVert;            // unit box: 1x1 footprint in xz, y from 0 to 1
in vec3 aNorm;
in vec2 aCell;            // cell indices into the render grid
uniform mat4 uVP;
uniform sampler2D uOcc;
uniform vec3 uGrid;       // (cells across, cells down, months)
uniform vec2 uCentre;
uniform float uCell;      // cell size, km
uniform float uVert;      // km of height at occurrence one
uniform float uMonth;     // fractional index into the twelve months
uniform float uLayer;     // which decibel rung, 0..2
uniform float uOnset;     // occurrence a cell must pass to count as dark
uniform float uMode;      // 0 = when it first goes dark, 1 = how dark this month
out vec3 vN; out float vOnset; out float vOcc; out float vTop; out float vMode;
out float vUn; out float vNever;

float occAt(int e) {
  int nc = int(uGrid.x), nr = int(uGrid.y);
  int x = int(aCell.x) + e * nc;
  int y = int(aCell.y) + int(uLayer) * nr;
  return texelFetch(uOcc, ivec2(x, y), 0).r;
}

void main() {
  int ns = int(uGrid.z);
  int i0 = int(floor(uMonth));
  int i1 = min(i0 + 1, ns - 1);
  float fr = uMonth - float(i0);
  float v0 = occAt(i0), v1 = occAt(i1);
  // 255 is the unmeasured marker. Interpolating across it would invent a
  // picture for a month nobody observed, so a cell unmeasured at either end of
  // the interpolation is unmeasured here too.
  bool unNow = v0 > 0.998 || v1 > 0.998;
  float occ = mix(v0, v1, fr) * (255.0 / 254.0);

  // HOW MANY MONTHS OF THE YEAR this cell is dark -- not when it first goes
  // dark. Onset was tried first and measured: 73% of the ever-dark area onsets
  // in June or July, two adjacent steps of a twelve-step ramp, and a page check
  // counting pixels at the ramp's far end found FIVE. A ramp whose data
  // occupies a sixth of its range is a ramp carrying almost no information.
  //
  // Duration uses the whole of it, because a haor basin is made of exactly this
  // gradient: 70 km2 of the window is dark for one month of the year, and 8 km2
  // is dark in all twelve. One is a field that floods; the other is a beel.
  int months = 0;
  int seen = 0;
  for (int e = 0; e < 12; e++) {
    if (e >= ns) break;
    float v = occAt(e);
    if (v > 0.998) continue;            // unmeasured month: no evidence either way
    seen++;
    if (v * (255.0 / 254.0) >= uOnset) months++;
  }
  bool never = months == 0;

  // Height is the share of that month's observations in which the cell came
  // back dark -- so the surface rises and falls with the flood through the
  // year. It is the measurement itself, not a depth and not a water fraction:
  // no water depth and no ground elevation was measured anywhere on this page.
  float wet = clamp(occ, 0.0, 1.0);
  float h = unNow ? uVert * 0.04 : max(wet, 0.022) * uVert;

  vec3 p = aVert;
  p.y *= h;
  p.x = (p.x + aCell.x - uCentre.x) * uCell;
  p.z = (p.z + aCell.y - uCentre.y) * uCell;
  gl_Position = uVP * vec4(p, 1.0);
  vN = aNorm;
  // t = 0 for a cell dark all twelve months, t = 1 for one month only, so the
  // ramp runs from permanent water to the briefest flood.
  vOnset = never ? 0.0 : 1.0 - float(months - 1) / float(ns - 1);
  vNever = (never || seen == 0) ? 1.0 : 0.0;
  vOcc = unNow ? -1.0 : occ;
  vUn = unNow ? 1.0 : 0.0;
  vTop = aNorm.y > 0.5 ? 1.0 : 0.0;
  vMode = uMode;
}`;

// Colour carries HOW MUCH OF THE YEAR the cell is dark: slate-blue for ground
// that answers dark in every month of the water year, through to amber for
// ground that is dark in only one, and near-black for ground that is never
// dark, which therefore draws only the shape of the basin.
//
// This is a departure from the portfolio's time ramp, and it was made on a
// measurement rather than on taste. Chapters two and seven colour a cell by the
// year a one-way change reached it, which is the right encoding for a city
// spreading or a grid being built. A flood is not a one-way change: it arrives
// and leaves every year, and "when it first arrives" turns out to be almost
// constant -- 73% of the ever-dark area onsets in June or July. Duration is the
// quantity that actually varies across this basin.
//
// The ramp is also no longer doing the job alone: WHICH months a cell is dark
// in is carried by the animation and the scrubber, and how dark it is this
// month by the height, so a reader who cannot separate the hues still has two
// independent encodings of the thing the chapter is about.
//
// The endpoints were validated rather than chosen; see docs/radar.md.
const FRAG = `#version 300 es
precision highp float;
in vec3 vN; in float vOnset; in float vOcc; in float vTop; in float vMode;
in float vUn; in float vNever;
out vec4 o;

// Audited in tools/radar/palette.py, which test_radar.py asserts against these
// very literals. #8e8b81, #1b1f21, #40708e, #b1762a.
const vec3 UNMEAS = vec3(0.557, 0.545, 0.506);     // fewer than eight looks
const vec3 NEVER  = vec3(0.106, 0.122, 0.129);     // never dark: the basin's shape
const vec3 SLATE  = vec3(0.251, 0.439, 0.557);     // dark before the rains
const vec3 AMBER  = vec3(0.694, 0.463, 0.165);     // dark only late in the year

// TWO stops, not three, and that is a measurement rather than a preference. The
// pale gold this portfolio's other time ramps end on measures 2.09:1 against
// this page; a search of 2,448 candidates found no third stop that clears 3:1
// against both the page and the unlit ground while staying more than 8.5 CIELAB
// units from the amber under protanopia, deuteranopia and tritanopia. A ramp on
// a pale page cannot be both light enough to separate from its own midpoint and
// dark enough to be seen.
vec3 onsetColour(float t) {
  return mix(SLATE, AMBER, clamp(t, 0.0, 1.0));
}

// How dark, as a ramp that deepens monotonically from bright ground to the
// darkest surfaces, so it reads as a relief even without colour.
vec3 wetRamp(float t) {
  vec3 c0 = vec3(0.361, 0.435, 0.408);
  vec3 c1 = vec3(0.208, 0.439, 0.494);
  vec3 c2 = vec3(0.082, 0.137, 0.180);
  return t < 0.5 ? mix(c0, c1, t / 0.5) : mix(c1, c2, (t - 0.5) / 0.5);
}

void main() {
  vec3 base = vUn > 0.5 ? UNMEAS
            : (vMode > 0.5 && vOcc >= 0.0) ? wetRamp(vOcc)
            : (vNever > 0.5 ? NEVER : onsetColour(vOnset));
  vec3 L = normalize(vec3(-0.45, 0.82, 0.36));
  float d = max(dot(normalize(vN), L), 0.0);
  float sh = 0.36 + 0.64 * d + 0.09 * vTop;
  o = vec4(base * sh, 1.0);
}`;

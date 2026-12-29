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
// Stepping a year costs ONE uniform write plus two attribute uploads at the
// epoch boundary, and nothing at all between boundaries. Changing the
// threshold costs one uniform. Nothing loops over the 71,491 instances on the
// CPU per frame: that is what makes a page of this size unusable, and it is
// the mistake the Dhaka chapter was rebuilt to remove.
//
// Height is radiance, on a log scale, measured ABOVE the threshold. A block
// below the threshold has no height at all and lies flat in the plate -- so
// the plate is the country and the relief is only ever light the sensor
// actually reported above a stated level. Nothing rises from the background.
const VERT = `#version 300 es
precision highp float;
in vec3 aVert;          // unit box: 1x1 footprint in xz, y from 0 to 1
in vec3 aNorm;
in vec2 aCell;          // block indices
in float aRadA;         // radiance at the epoch below the scrubber
in float aRadB;         // radiance at the epoch above it
in float aFirst;        // epoch this block first became lit; -1 if never
uniform mat4 uVP;
uniform vec2 uCentre;
uniform float uCell;    // block size, km
uniform float uVert;    // km of height at the top of the radiance scale
uniform float uMix;     // 0..1 between the two uploaded epochs
uniform float uEpoch;   // fractional epoch, for deciding what is lit yet
uniform float uThresh;  // radiance threshold, nW/(cm^2 sr)
uniform float uTop;     // radiance that maps to full height
uniform float uPlate;   // km of plate thickness
uniform float uNE;
out vec3 vN; out float vFirst; out float vLit; out float vTop; out float vAmp;

void main() {
  float r = mix(aRadA, aRadB, uMix);
  float over = max(r - uThresh, 0.0);
  // log1p so the scale is continuous at the threshold: a block exactly at the
  // threshold has zero height rather than jumping to a visible step.
  float amp = log(1.0 + over) / log(1.0 + max(uTop - uThresh, 1.0));
  amp = clamp(amp, 0.0, 1.0);

  // A block only has relief once it has been lit. Before its first-lit epoch
  // it stays in the plate even if a single noisy year pushed it over, because
  // aFirst already carries the persistence rule.
  float arrived = (aFirst >= 0.0 && uEpoch >= aFirst - 0.001) ? 1.0 : 0.0;
  amp *= arrived;

  float h = uPlate + amp * uVert;
  vec3 p = aVert;
  p.y *= h;
  p.x = (p.x + aCell.x - uCentre.x) * uCell;
  p.z = (p.z + aCell.y - uCentre.y) * uCell;
  gl_Position = uVP * vec4(p, 1.0);
  vN = aNorm;
  vFirst = aFirst < 0.0 ? -1.0 : aFirst / max(uNE - 1.0, 1.0);
  vLit = arrived;
  vAmp = amp;
  vTop = aNorm.y > 0.5 ? 1.0 : 0.0;
}`;

// Colour is the YEAR a block first became lit; height is this year's radiance.
// Two variables, so the figure is not readable in greyscale from colour alone
// -- which is why the year is also carried by the animation itself, by the
// scrubber, and by the chart below the object. Slate is light that was already
// there in the first year of the record; sea-green through near white is light that
// arrived later. Blocks that never reach the threshold stay the plate's own
// near-black and draw the country's outline.
const FRAG = `#version 300 es
precision highp float;
in vec3 vN; in float vFirst; in float vLit; in float vTop; in float vAmp;
out vec4 o;

vec3 ramp(float t) {
  vec3 c0 = vec3(0.325, 0.439, 0.533);   // already lit in the first year
  vec3 c1 = vec3(0.247, 0.604, 0.596);   // sea
  vec3 c2 = vec3(0.576, 0.827, 0.761);   // sea-glass
  vec3 c3 = vec3(0.925, 0.973, 0.902);   // near white, the newest light
  return t < 0.08 ? c0
       : t < 0.45 ? mix(c1, c2, (t - 0.08) / 0.37)
                  : mix(c2, c3, (t - 0.45) / 0.55);
}

void main() {
  vec3 dark = vec3(0.071, 0.082, 0.098);        // the unlit plate
  vec3 base = vFirst < 0.0 ? dark : mix(dark, ramp(vFirst), 0.30 + 0.70 * vLit);
  vec3 L = normalize(vec3(-0.42, 0.84, 0.34));
  float d = max(dot(normalize(vN), L), 0.0);
  float sh = 0.32 + 0.68 * d + 0.09 * vTop;
  // Taller light glows a little on its top face. The glow is a function of the
  // same amplitude as the height, so it adds no information of its own.
  vec3 c = base * sh + vTop * vAmp * vAmp * vec3(0.14, 0.24, 0.20);
  o = vec4(c, 1.0);
}`;

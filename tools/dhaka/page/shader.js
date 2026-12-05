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
// Two different things change here, and they are kept strictly apart.
//
// Moving the *season* is one uniform. Height, colour and brightness for a given
// season are decided in the vertex shader from per-instance bit masks and
// uSeason, so stepping a year costs a uniform write and not a loop over 97,215
// instances. Rewriting instance data per frame on the CPU is what makes a page
// like this unusable, and it is the mistake that had to be undone in the Dhaka
// built-surface chapter.
//
// Moving the *threshold* or the *persistence rule* genuinely changes what every
// mark means, so those do rebuild three instance attributes -- but in JS, once,
// on release of the control, not per frame.
//
// Moving the *boundary* is a uniform again: every mark already knows its own
// distance from the centre, so the ring is a comparison in the shader.
const VERT = `#version 300 es
precision highp float;
precision highp int;
in vec3 aVert;          // unit box: 1x1 footprint in xz, y from 0 to 1
in vec3 aNorm;
in vec2 aCell;          // block indices on the 90 m grid
in float aDist;         // km from the gazetteer centre of Dhaka
in float aCount;        // measured seasons this block held water, at uThr
in float aCat;          // 0 neither  1 kept  2 lost  3 gained
in uvec2 aWet;          // one bit per season: water at the chosen threshold
in uvec2 aMeas;         // one bit per season: measured at all that season
uniform mat4 uVP;
uniform vec2 uCentre;
uniform float uCell;    // block size, km
uniform float uVert;    // km of height per season of water
uniform float uSeason;  // fractional index into the measured seasons
uniform float uMode;    // 0 = whole record at once, 1 = one season at a time
uniform float uRadius;  // the boundary, km
uniform float uMax;
out vec3 vN; out float vCat; out float vT; out float vLit; out float vTop;
out float vIn; out float vGap;

bool bitAt(uvec2 b, int i) {
  if (i < 0 || i > 63) return false;
  return i < 32 ? ((b.x >> uint(i)) & 1u) != 0u
                : ((b.y >> uint(i - 32)) & 1u) != 0u;
}

void main() {
  int i0 = int(floor(uSeason));
  float fr = uSeason - float(i0);
  float wet = mix(bitAt(aWet, i0) ? 1.0 : 0.0, bitAt(aWet, i0 + 1) ? 1.0 : 0.0, fr);
  float meas = mix(bitAt(aMeas, i0) ? 1.0 : 0.0, bitAt(aMeas, i0 + 1) ? 1.0 : 0.0, fr);
  vLit = mix(1.0, wet, uMode);
  // A season with no measurement here is drawn as a gap, not as dry ground.
  // 1990 is a quarter cloud and this is where that shows.
  vGap = uMode * (1.0 - meas);

  // Relief is the number of seasons this block held water across the whole
  // record. It does not change with the season on screen, because how often a
  // place was wet is not a property of one February. In single-season mode the
  // ground that is dry this season sinks, it does not flatten: the relief is
  // still the measurement.
  float h = (aCount / uMax) * uVert * mix(1.0, 0.22 + 0.78 * wet, uMode);
  h = max(h, uVert * 0.018);

  vec3 p = aVert;
  p.y *= h;
  p.x = (p.x + aCell.x - uCentre.x) * uCell;
  p.z = (p.z + aCell.y - uCentre.y) * uCell;
  gl_Position = uVP * vec4(p, 1.0);
  vN = aNorm;
  vCat = aCat;
  vT = clamp(aCount / uMax, 0.0, 1.0);
  vTop = aNorm.y > 0.5 ? 1.0 : 0.0;
  vIn = aDist <= uRadius ? 1.0 : 0.0;
}`;

const FRAG = `#version 300 es
precision highp float;
in vec3 vN; in float vCat; in float vT; in float vLit; in float vTop;
in float vIn; in float vGap;
out vec4 o;

// Four categories, separated by lightness as well as hue so the figure reads in
// greyscale and to a colourblind reader: pale ochre for water that went, mid
// teal for water that arrived, dark navy for water that stayed, and near-black
// for ground that neither rule calls water.
vec3 category(float c) {
  if (c > 2.5) return vec3(0.153, 0.455, 0.431);   // gained
  if (c > 1.5) return vec3(0.800, 0.620, 0.318);   // lost
  if (c > 0.5) return vec3(0.055, 0.204, 0.263);   // kept
  return vec3(0.098, 0.125, 0.137);                // neither
}

void main() {
  vec3 base = category(vCat);
  // Height already carries how often the block was wet; a touch of the same
  // quantity in lightness keeps the two readings consistent rather than
  // introducing a second variable.
  base *= 0.74 + 0.26 * vT;
  vec3 L = normalize(vec3(-0.42, 0.84, 0.34));
  float d = max(dot(normalize(vN), L), 0.0);
  float sh = 0.36 + 0.64 * d + 0.09 * vTop;
  vec3 c = base * sh;
  c = mix(c * 0.32 + vec3(0.050, 0.058, 0.064) * 0.5, c, 0.24 + 0.76 * vLit);
  c = mix(c, vec3(0.180, 0.176, 0.165), vGap * 0.55);        // unmeasured
  c = mix(c * 0.30 + vec3(0.043, 0.047, 0.051), c, 0.22 + 0.78 * vIn);
  o = vec4(c, 1.0);
}`;

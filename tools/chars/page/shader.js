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
// The whole animation is one uniform. Height, colour and brightness are all
// decided in the vertex shader from a per-instance attribute and uEpoch, so
// stepping a year costs one uniform write and not a loop over 78,746
// instances. Rewriting instance data per frame on the CPU is what makes a page
// like this unusable.
const VERT = `#version 300 es
precision highp float;
precision highp int;
in vec3 aVert;          // unit box: footprint 1x1 in xz, y from 0 to 1
in vec3 aNorm;
in vec2 aCell;          // cell indices
in float aCount;        // dry seasons this cell was land enclosed by the river
in uvec2 aBits;         // one bit per measured dry season
uniform mat4 uVP;
uniform vec2 uCentre;   // centre of the drawn cells, in cell indices
uniform float uCell;    // cell size, km
uniform float uVert;    // km of height per season counted
uniform float uEpoch;   // fractional index into the measured seasons
uniform float uMode;    // 0 = all seasons at once, 1 = one season at a time
uniform float uMax;
uniform float uFlat;    // 1 for the flat channel tiles
out vec3 vN; out float vT; out float vLit; out float vTop;

bool bitAt(uvec2 b, int i) {
  if (i < 0 || i > 63) return false;
  return i < 32 ? ((b.x >> uint(i)) & 1u) != 0u
                : ((b.y >> uint(i - 32)) & 1u) != 0u;
}

void main() {
  int i0 = int(floor(uEpoch));
  float fr = uEpoch - float(i0);
  float a = bitAt(aBits, i0) ? 1.0 : 0.0;
  float b = bitAt(aBits, i0 + 1) ? 1.0 : 0.0;
  float lit = mix(a, b, fr);
  vLit = mix(1.0, lit, uMode);

  // In one-season mode the ground that is not an island this season sinks to a
  // quarter of its relief and dims. The relief itself never changes, because
  // the number of seasons a piece of ground was an island is not a property of
  // the season being shown.
  float h = aCount * uVert * mix(1.0, 0.25 + 0.75 * lit, uMode);
  h = max(h, uVert * 0.12) * (1.0 - uFlat) + uFlat * uVert * 0.06;

  vec3 p = aVert;
  p.y *= h;
  p.x = (p.x + aCell.x - uCentre.x) * uCell;
  p.z = (p.z + aCell.y - uCentre.y) * uCell;
  gl_Position = uVP * vec4(p, 1.0);
  vN = aNorm;
  vT = clamp(aCount / uMax, 0.0, 1.0);
  vTop = aNorm.y > 0.5 ? 1.0 : 0.0;
}`;

const FRAG = `#version 300 es
precision highp float;
in vec3 vN; in float vT; in float vLit; in float vTop;
uniform float uFlat;
out vec4 o;

// Colour carries the same quantity as height -- the number of dry seasons this
// ground was an island -- so the figure is readable in greyscale and to a
// colourblind reader, and no second variable is hidden in the hue.
// INVERTED 29 DECEMBER, AND THE REASON IS HOUSE-STYLE RULE 1.
//
// The ramp used to run pale cream (one season) to dark teal (thirty), which
// put the MASS of the object at the pale end -- most ground in a braided
// reach is an island for only a season or two -- so a pale object sat on a
// pale page and read as washed out rather than as the one dark luminous thing
// in the frame. "Pale page, dark object" was being violated from the other
// direction, and no check could see it, because every colour in it cleared
// contrast perfectly well.
//
// It now runs dark slate (one season) to pale sea-glass (thirty), which is also
// chapters two and seven's convention arriving here: slate for the ground
// that is barely ever land, sea-green through sea-glass for the ground that persists.
// The semantics improve with it -- land that lasts now GLOWS -- and the
// quantity each colour carries is unchanged, so no number on the page moves.
vec3 ramp(float t) {
  vec3 c0 = vec3(0.071, 0.118, 0.137);   // one season: the ephemeral mass
  vec3 c1 = vec3(0.114, 0.290, 0.322);
  vec3 c2 = vec3(0.247, 0.561, 0.533);
  vec3 c3 = vec3(0.804, 0.922, 0.863);   // thirty seasons: durable, and lit
  return t < 0.33 ? mix(c0, c1, t / 0.33)
       : t < 0.66 ? mix(c1, c2, (t - 0.33) / 0.33)
                  : mix(c2, c3, (t - 0.66) / 0.34);
}

void main() {
  vec3 base = uFlat > 0.5 ? vec3(0.094, 0.110, 0.125) : ramp(vT);
  vec3 L = normalize(vec3(-0.45, 0.82, 0.36));
  float d = max(dot(normalize(vN), L), 0.0);
  float sh = 0.34 + 0.66 * d + 0.10 * vTop;
  vec3 c = base * sh;
  c = mix(c * 0.34 + vec3(0.055, 0.062, 0.070) * 0.5, c, 0.22 + 0.78 * vLit);
  o = vec4(c, 1.0);
}`;

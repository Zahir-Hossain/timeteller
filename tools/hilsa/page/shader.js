// The whole animation is two uniforms: uLit[6], how lit each sanctuary is
// today, and uRadIdx, the corridor width the reader has chosen. Nothing is
// rewritten per frame. 95,000 instance matrices rebuilt on the CPU is what
// made an earlier chapter in this repository unscreenshottable.
const VS = `#version 300 es
precision highp float;
layout(location=0) in vec3 aPos;      // unit box
layout(location=1) in vec3 aNrm;
layout(location=2) in vec2 aCell;     // block col,row
layout(location=3) in float aSid;     // 0 = water in no sanctuary, 1..5
layout(location=4) in float aRad;     // smallest corridor index that includes it

uniform mat4 uVP;
uniform vec2 uCentre;
uniform float uCell;                  // metres per block, in scene units
uniform float uVert;                  // scene units per closed day
uniform float uRadIdx;
uniform float uLit[6];                // 0..1 per sanctuary, 0 = index unused
uniform float uDays[6];               // closed days a year per sanctuary

out vec3 vCol;
out float vShade;
out float vLit;

const vec3 C[6] = vec3[6](
  vec3(0.102,0.145,0.165),            // water in no sanctuary: deep slate
  vec3(0.788,0.333,0.231),            // Lower Meghna
  vec3(0.855,0.592,0.173),            // Shahbazpur Channel
  vec3(0.165,0.498,0.435),            // Tetulia
  vec3(0.255,0.361,0.686),            // Andharmanik
  vec3(0.545,0.282,0.549)             // Lower Padma
);

void main(){
  int sid = int(aSid + 0.5);
  bool inCorridor = sid > 0 && aRad <= uRadIdx + 0.5;
  float lit = inCorridor ? uLit[sid] : 0.0;
  float days = inCorridor ? uDays[sid] : 0.0;

  // Height is days-a-year-closed, shown only while that closure is in force.
  // Flat water keeps a sliver of thickness so the sheet reads as a surface.
  float h = 0.35 + days * uVert * lit;

  vec3 p = aPos;
  p.y = (p.y + 0.5) * h;
  p.x = p.x * uCell + (aCell.x + 0.5) * uCell - uCentre.x;
  p.z = p.z * uCell + (aCell.y + 0.5) * uCell - uCentre.y;

  vec3 base = C[inCorridor ? sid : 0];
  // Unlit sanctuary water is the slate of ordinary water, tinted a little so
  // the reach is still legible as a place when it is open.
  vCol = mix(mix(C[0], base, 0.22), base, lit);
  vShade = 0.56 + 0.44 * abs(aNrm.y);
  vLit = lit;
  gl_Position = uVP * vec4(p, 1.0);
}`;

const FS = `#version 300 es
precision highp float;
in vec3 vCol; in float vShade; in float vLit;
out vec4 o;
void main(){
  // a touch of lift on a raised, in-force reach, so the closed river reads
  // as the lit object on a pale page rather than a darker stain
  vec3 c = vCol * vShade + vec3(0.06, 0.05, 0.03) * vLit;
  o = vec4(c, 1.0);
}`;

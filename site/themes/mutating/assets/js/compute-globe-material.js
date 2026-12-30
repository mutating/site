import { createGlobeFallback } from './compute-globe-fallback.js';

const GL_LIMIT = 1536;
const CPU_LIMIT = 768;
const MIN_LIMIT = 448;

// The mesh and the projected device locations share the same slight irregularities.
function surfacePoint([x, y, z]) {
  const radius = 1 + .0025 * Math.sin(7*x + 4*y + 5*z) * Math.cos(6*z - 3*x + 2*y);
  return [x * radius, y * radius, z * radius];
}

const PRINT_RADIUS = .245;
const PINCH_RADIUS = .235;
// Depth is measured in full presses on untouched sand.
export const PRINT_DEPTH = .068;
export const MAX_COMPACTION = 6;
// Leave room for a hill at the silhouette inside the 84% diameter canvas.
const MAX_RISE = 2.45;
// A grazing footprint lengthens along the slide, not across it.
const SLIDE_STRETCH = .28;

// Resolve a push away from the camera into compression and sliding. Keep
// the length of the tangent (sin of the angle), so a head-on tap has none.
function contactForce({ center, view = center }, radius) {
  const cosine = center[0]*view[0] + center[1]*view[1] + center[2]*view[2];
  const [tx, ty, tz] = center.map((v, i) => (cosine*v - view[i]) / radius);
  return {
    normal: Math.max(0, Math.min(1, cosine)),
    slide: (dx, dy, dz) => dx*tx + dy*ty + dz*tz,
  };
}

// A sliding patch loses sand on the trailing side and deposits it ahead.
// The two sides of a break move together but less sand crosses the crease.
function transfer(slide, q, cut, fold) {
  const core = Math.max(0, 1 - q);
  return (3.25 - 1.15*cut - .82*fold) * slide * core * core;
}

// A rounded V keeps the slopes connected and the lighting smooth at the bend.
function roundedEdge(distance, width) {
  return Math.sqrt(distance*distance + width*width);
}

// Damp sand shears in connected slabs. Work in the tangent plane of the
// contact, in units of its radius, so a break has the same width at the poles.
function sandBreaks([x, y, z], radius, reach) {
  const [a, b, c] = Math.abs(y) < .9 ? [z, 0, -x] : [0, -z, y];
  const scale = 1 / (radius * Math.hypot(a, b, c));
  // The contact fixes the orientation and bends, independently of the
  // pointer path, elapsed time and the resolution of the current mesh.
  const angle = 13*x - 9*y + 16*z;
  const cos = Math.cos(angle) * scale, sin = Math.sin(angle) * scale;
  const bend = .16 * Math.sin(11*x + 7*y - 12*z);
  const middle = roundedEdge(bend, .055);
  return (dx, dy, dz) => {
    const s = a*dx + b*dy + c*dz;
    const t = (y*c - z*b)*dx + (z*a - x*c)*dy + (x*b - y*a)*dz;
    const u = s*cos + t*sin, v = t*cos - s*sin;

    // Offset two oblique edges along their length. The signed distance
    // moves each side together, with a narrow crease where they meet.
    const edge = roundedEdge(v - bend, .055);
    const fault = u + .68*edge - reach
      + .043*Math.sin(16*v + angle) - .019*Math.sin(28*v - angle);
    const across = .55*u + .83*v;
    const shoulder = -.83*u + .55*v + .51*roundedEdge(across + bend, .045)
      - .48 + .035*Math.sin(15*across - angle);
    const slip = fault / roundedEdge(fault, .085);
    const step = shoulder / roundedEdge(shoulder, .095);
    return {
      spread: .16*slip + .12*step, cut: 1 - slip*slip, fold: 1 - step*step,
      ridge: u + .55*(edge - middle), along: v,
    };
  };
}

// Each affected point stores its index, bed weight, bank weight and height,
// offset from the crest, rim height, disturbed footprint and lateral transfer.
const SAMPLE_STRIDE = 8;
function imprintProfile(points, mark) {
  const { center, trail } = mark;
  const { normal, slide } = contactForce(mark, PRINT_RADIUS);
  const samples = [];
  const breaks = sandBreaks(center, PRINT_RADIUS, .66);
  // The pushed bank can spread beyond the normal rim.
  const extent = trail[3] ? 2 : 1;
  for (let i = 0; i < points.length; i += 3) {
    const x = points[i] - center[0], y = points[i + 1] - center[1], z = points[i + 2] - center[2];
    // Distance to the closest point along the short drag groove.
    const t = Math.max(0, Math.min(1, (x*trail[0] + y*trail[1] + z*trail[2]) * trail[3]));
    const dx = x - t*trail[0], dy = y - t*trail[1], dz = z - t*trail[2];
    const shift = slide(dx, dy, dz);
    let q = (1.16*dx*dx + .88*dy*dy + dz*dz) / (PRINT_RADIUS * PRINT_RADIUS) - SLIDE_STRETCH*shift*shift;
    if (q >= 1.3 * extent) continue;
    // Anchor the breaks in the sand as the groove lengthens.
    const { spread, cut, fold } = breaks(x, y, z);
    q /= 1 + .8*spread + .12*cut - .1*fold;
    if (q >= extent) continue;
    const bed = Math.max(0, 1 - q / .8);
    const rim = .22 + .08*spread - .12*cut - .075*fold;
    samples.push(i / 3, normal * bed**4 * (4 - 3*bed), 0, 0, q - .5, rim, 0, transfer(shift, q, cut, fold));
  }
  // Measure the sweep from the middle of the whole groove so the bank
  // changes height smoothly even where the straight sides join the ends.
  const middle = center.map((v, i) => v + .5 * trail[i]);
  const radius = PRINT_RADIUS + .5 * Math.hypot(trail[0], trail[1], trail[2]);
  return { samples: new Float32Array(samples), middle, radius, normal };
}

// Reuse the groove samples on direction changes. Pressure and healing
// only scale the weights, so a resting bank needs no further shaping.
function updateBank(points, profile, push) {
  const { samples, middle, radius, normal } = profile;
  const [px, py, pz] = push;
  for (let j = 0; j < samples.length; j += SAMPLE_STRIDE) {
    const i = samples[j];
    // Leave a low trailing edge and pile up a crescent ahead of the finger.
    const forward = ((points[3*i] - middle[0])*px + (points[3*i + 1] - middle[1])*py
      + (points[3*i + 2] - middle[2])*pz) / radius;
    const sweep = Math.max(0, forward)**2;
    const lift = sweep / (.7 + sweep);
    // The inner wall stays steep while the loose sand spreads out
    // on the far side of the crest.
    const offset = samples[j + 4];
    const slope = offset / (offset > 0 ? .5 + lift : .5);
    const lip = Math.max(0, 1 - slope*slope);
    samples[j + 2] = lip**4;
    const swept = .85 * (.7*forward + 10*lift);
    samples[j + 3] = Math.min(MAX_RISE, samples[j + 5] * Math.max(0, normal + swept));
    // The entire bed and both sides of the crest have moved. Turning the
    // stroke back cannot put the old pattern on the bank again.
    samples[j + 6] = Math.max(samples[j + 6], offset <= 0 ? 1 : lip*lip);
  }
  // A quick swipe can sweep up a full bank before the bed settles.
  profile.rimGain = 1 + .6 * Math.hypot(px, py, pz);
  profile.push = push;
}

function pinchProfile(points, mark) {
  const { center } = mark;
  const { normal, slide } = contactForce(mark, PINCH_RADIUS);
  const samples = [];
  const breaks = sandBreaks(center, PINCH_RADIUS, .24);
  for (let i = 0; i < points.length; i += 3) {
    const dx = points[i] - center[0], dy = points[i + 1] - center[1], dz = points[i + 2] - center[2];
    const shift = slide(dx, dy, dz);
    let q = (dx*dx + dy*dy + dz*dz) / (PINCH_RADIUS * PINCH_RADIUS) - SLIDE_STRETCH*shift*shift;
    if (q >= 1.8) continue;
    // The bent crest runs through the contact. Stretch it along the
    // break and draw more sand from the two creases below it.
    const { spread, cut, fold, ridge, along } = breaks(dx, dy, dz);
    q += .23*(roundedEdge(ridge, .05) - .05) - .25*along*along;
    q /= 1 + .5*spread;
    if (q >= 1) continue;
    const trough = 3.6 + 2*spread + 3*cut + 2*fold;
    // A pinch pulls the same patch towards the viewer, reversing the slide.
    const peak = normal * (1 - q)**3 * (1 - trough*q);
    samples.push(i / 3, peak - transfer(shift, q, cut, fold), (1 - q*q)**2, q);
  }
  return new Float32Array(samples);
}

// The artwork breaks across the whole contact. The change of colour is
// concentrated closer to its centre and fades smoothly into the dry rim.
const MAX_MIX = 1.25;

function mixSand(mixing, i, strength, footprint, q) {
  const j = 2 * (i / 3);
  const core = Math.max(0, 1 - q);
  mixing[j] += strength * footprint;
  mixing[j + 1] += strength * core * core * core;
}

function settleSand(packing, banks, lift) {
  // Combine displaced sand before limiting the relief. A hollow has
  // more room to rise, and a trailing trough cannot dig indefinitely.
  for (let i = 0; i < lift.length; i++) {
    packing[i] -= banks[i] * Math.max(0, 1 - packing[i]);
    const delta = lift[i];
    if (!delta) continue;
    const room = delta > 0 ? MAX_RISE + packing[i] : Math.min(.85, MAX_COMPACTION - packing[i]);
    packing[i] -= delta * room / Math.sqrt(room*room + delta*delta);
  }
}

// Combine all live prints on the mesh so their count is independent of
// shader uniform limits. Overlapping prints cannot dig through the globe.
function createSandField(points) {
  const profiles = new WeakMap();
  const packing = new Float32Array(points.length / 3);
  const banks = new Float32Array(points.length / 3);
  const lift = new Float32Array(points.length / 3);
  // Renderers request mixing only for each vertex, skipping its two normal
  // samples. Hit testing and device projection only need the heights.
  return (imprints, mixing) => {
    mixing?.fill(0);
    if (!imprints.length) return null;
    packing.fill(0);
    banks.fill(0);
    lift.fill(0);
    for (const mark of imprints) {
      if (mark.pinch) {
        let samples = profiles.get(mark);
        if (!samples) {
          samples = pinchProfile(points, mark);
          profiles.set(mark, samples);
        }
        const disturbed = Math.min(MAX_MIX, mark.amount);
        for (let j = 0; j < samples.length; j += 4) {
          const i = samples[j] | 0;
          lift[i] += mark.amount * samples[j + 1];
          if (mixing && i % 3 === 0) mixSand(mixing, i, disturbed, samples[j + 2], samples[j + 3]);
        }
        continue;
      }
      // Each print owns a unique trail, replaced only as its groove grows.
      let profile = profiles.get(mark.trail);
      if (!profile) {
        profile = imprintProfile(points, mark);
        profiles.set(mark.trail, profile);
      }
      if (profile.push !== mark.push) updateBank(points, profile, mark.push);
      const { samples } = profile;
      // Repeated presses can deepen the bed after the rim has formed.
      const pressure = mark.amount / MAX_COMPACTION;
      // Older ridges must stay flattened as this younger print fades.
      const peak = Math.max(mark.amount, mark.peak ?? 0);
      const rim = Math.min(1, mark.amount * profile.rimGain);
      const disturbed = Math.min(MAX_MIX, mark.amount * profile.rimGain);
      for (let j = 0; j < samples.length; j += SAMPLE_STRIDE) {
        const i = samples[j] | 0;
        // Compact only the remaining loose sand, blending intersecting
        // prints without a sharp crease where their heights match.
        packing[i] += (MAX_COMPACTION - packing[i]) * pressure * samples[j + 1];
        banks[i] += (samples[j + 3] - banks[i]) * rim * samples[j + 2];
        // Press down raised sand under the finger before depositing this
        // stroke's own sideways ridge. Leave the hollows beside it intact.
        if (lift[i] > 0) {
          const loose = Math.max(0, 1 - peak * samples[j + 1]);
          lift[i] *= loose * loose;
        }
        lift[i] += mark.amount * samples[j + 7];
        // Mixing adds even when the heights of two gestures cancel out.
        if (mixing && i % 3 === 0) mixSand(mixing, i, disturbed, samples[j + 6], samples[j + 4] + .5);
      }
    }
    settleSand(packing, banks, lift);
    return packing;
  };
}

export function createGlobeProjection(units) {
  return createProjection(new Float32Array(units.flatMap(surfacePoint)));
}

function createProjection(points) {
  const sample = createSandField(points);
  return (rotate, imprints, mixing) => {
    const packing = sample(imprints, mixing);
    return i => {
      const packed = packing?.[i] ?? 0;
      const scale = 1 - PRINT_DEPTH * packed;
      const j = 3*i;
      const [x, y, z] = rotate([points[j] * scale, points[j + 1] * scale, points[j + 2] * scale]);
      return [x, y, z, packed];
    };
  };
}

// Luminance stores grain sampled from the computer cases and the relief shadows.
// R-Y and B-Y encode the local slopes so lighting follows the turning map.
const SAND = {
  // An unmarked 256px square of the same fine grain in the Pacific, clear
  // of shorelines and graticules. Its mean is the base tone of exposed sand.
  tile: [384, 736, 256],
  grainScale: 2.55,
  grainMean: .456,
  tintFloor: .465,
  tintGain: 1.15,
  maxTint: .18,
  fullExposure: .6,
  grainShift: [.023, -.017, .012],
  fullMix: .53,
  polarFade: .042,
  saturation: 2,
  occlusion: .3,
  key: [-.405, -.828, .388],
  base: [.857, .713, .580],
  grain: [.47, .69, .79],
  damp: [.105, .12, .135],
  reliefTint: [.88, 1, 1.04],
  shadow: [.695, .646, .606],
  bounce: [.158, .081, .068],
  edge: [.143, .135, .130],
  sky: [.016, .040, .063],
  softDirection: [-.415, -.724, .55],
  softLight: [.072, .091, .100],
};

const VERTEX_SHADER = `
  attribute vec3 aPoint, aAlong, aAcross, aPacking;
  attribute vec3 aUV;
  attribute vec2 aMixing;
  uniform mat3 uOrientation;
  varying vec3 vUV;
  varying vec3 vNormal;
  varying vec2 vLightUV;
  varying float vPacking;
  varying vec4 vSand;
  varying float vExposure;
  const vec3 key = vec3(${SAND.key});

  vec3 deform(vec3 p, float packing) {
    return uOrientation * (p * (1. - ${PRINT_DEPTH} * packing));
  }

  void main() {
    vec3 point = deform(aPoint, aPacking.x);
    vec3 tangent = normalize(deform(aAlong, aPacking.y) - point);
    vec3 bitangent = normalize(deform(aAcross, aPacking.z) - point);
    vNormal = normalize(cross(tangent, bitangent));
    // Resolve the fixed light along the turning meridians and parallels.
    vLightUV = vec2(dot(key, tangent), dot(key, bitangent));
    vPacking = aPacking.x;
    vec3 local = aPoint * (1. - ${PRINT_DEPTH} * aPacking.x);
    vSand = vec4(local * ${SAND.grainScale} + aMixing.x * vec3(${SAND.grainShift}), aMixing.x);
    vExposure = aMixing.y;
    vUV = aUV;
    gl_Position = vec4(point.x*.84, -point.y*.84, -point.z*.65, 1.);
  }
`;

const FRAGMENT_SHADER = `
  precision highp float;
  uniform sampler2D uAtlas, uGrain;
  uniform mat3 uOrientation;
  varying vec3 vUV;
  varying vec2 vLightUV;
  varying vec3 vNormal;
  varying float vPacking;
  varying vec4 vSand;
  varying float vExposure;

  // Project grain onto the actual walls and floor in globe coordinates.
  // Blending three planes avoids pulling a flat texture down a steep wall.
  float looseGrain(vec3 normal) {
    vec3 weight = normal * uOrientation;
    weight *= weight;
    vec3 grain = vec3(texture2D(uGrain, vSand.yz).g,
                      texture2D(uGrain, vSand.zx).g,
                      texture2D(uGrain, vSand.xy).g);
    // Preserve the grain contrast where several projections overlap.
    return dot(grain - ${SAND.grainMean}, normalize(weight)) + ${SAND.grainMean};
  }

  void main() {
    vec2 uv = vec2(vUV.x / max(vUV.z, .00001), vUV.y);
    // The atlas already stretches each grain across more texels at high latitudes.
    float bias = log2(clamp(2. * vUV.z, .005, 1.));
    vec3 texel = texture2D(uAtlas, uv, bias).rgb;
    float sand = dot(texel, vec3(.299, .587, .114));
    // The atlas has no unique tangent direction at a pole. Keep the grain
    // and the imprint normal there, fading only the atlas relief.
    vec2 slope = (texel.rb - sand) * smoothstep(0., ${SAND.polarFade}, vUV.z);
    // Only hollows expose damper sand. Raised banks keep their albedo.
    float packedSand = clamp(vPacking, 0., float(${SAND.saturation}));
    float visibility = 1. / (1. + ${SAND.occlusion} * max(0., vPacking - packedSand));
    vec3 n = normalize(vNormal);
    float variation = (sand - .5) * (1. - .48*packedSand);
    if (vSand.w > 0.) {
      float stirred = smoothstep(0., ${SAND.fullMix}, vSand.w);
      // Retain the surrounding colour at the rim without copying map detail.
      float background = texture2D(uAtlas, uv, bias + 5.5).g;
      float tint = clamp((background - ${SAND.tintFloor})*${SAND.tintGain}, 0., ${SAND.maxTint});
      float exposed = smoothstep(0., ${SAND.fullExposure}, vExposure);
      float clean = looseGrain(n) - .5 + tint*(1. - exposed);
      variation = mix(variation, clean, stirred);
      slope *= 1. - stirred;
    }
    vec3 pigment = vec3(${SAND.base}) + vec3(${SAND.grain}) * variation;

    // Broad diffuse key, warm bounced light below and a soft grazing edge.
    float light = smoothstep(-.79, 1.08, dot(n, vec3(${SAND.key})));
    float bounce = smoothstep(.20, 1., .62*n.x + .78*n.y);
    // The bank shields its outer slope from bounced light.
    float rim = (1. - clamp(n.z, 0., 1.)) * (1. - .75*smoothstep(.25, .85, -vPacking));
    vec3 fill = vec3(${SAND.bounce})*bounce*rim + vec3(${SAND.edge})*rim*rim*rim;
    fill += vec3(${SAND.sky})*max(0., -n.y);
    float sheen = smoothstep(.73, 1., dot(n, vec3(${SAND.softDirection})));
    fill += vec3(${SAND.softLight}) * sheen * sheen;
    vec3 color = pigment * mix(vec3(${SAND.shadow}), vec3(1.), light) + fill;
    color += vec3(${SAND.reliefTint}) * dot(slope, vLightUV) * (.56 + .19*light);
    color *= (1. - vec3(${SAND.damp}) * packedSand) * visibility;
    gl_FragColor = vec4(color, 1.);
  }
`;

// Keep the spacing of adjacent samples comparable in both directions,
// including at the polar caps where the parallels get shorter.
function surfaceMesh(columns, rows) {
  const samples = [], uv = [], indices = [];
  const step = .003, norm = Math.hypot(1, step);
  let previous = 0, previousCount = 0;
  for (let row = 0; row <= rows; row++) {
    const lat = (row / rows - .5) * Math.PI;
    const cy = row === 0 || row === rows ? 0 : Math.cos(lat);
    const sy = Math.sin(lat);
    const count = cy ? Math.max(16, Math.round(columns * cy)) : 0;
    const start = uv.length / 3;
    for (let column = 0; column <= count; column++) {
      const u = count ? column / count : .5;
      const lon = (u - .5) * 2 * Math.PI;
      const sl = Math.sin(lon), cl = Math.cos(lon);
      const unit = [cy*sl, sy, cy*cl];
      const tangent = [cl, 0, -sl], bitangent = [-sy*sl, cy, -sy*cl];
      // Tangent steps have the same physical length at every latitude.
      const neighbour = basis => surfacePoint(unit.map((value, i) => (value + step*basis[i]) / norm));
      samples.push(...surfacePoint(unit), ...neighbour(tangent), ...neighbour(bitangent));
      // Weight longitude by the radius of the parallel so neither pole
      // pulls the other texture coordinates towards its own meridian.
      uv.push(u * cy, row / rows, cy);
    }
    // Advance whichever edge has the earlier midpoint in longitude. At
    // either pole the whole ring connects to one shared, smoothly lit vertex.
    let i = 0, j = 0;
    while (i < previousCount || j < count) {
      const a = previous + i, b = start + j;
      if (i < previousCount && (2*i + 1)*count <= (2*j + 1)*previousCount) {
        indices.push(a, a + 1, b);
        i++;
      } else {
        indices.push(b, a, b + 1);
        j++;
      }
    }
    previous = start;
    previousCount = count;
  }
  return { points: new Float32Array(samples), uv: new Float32Array(uv), indices: new Uint16Array(indices) };
}

function createProgram(gl) {
  const program = gl.createProgram();
  if (!program) return null;
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX_SHADER], [gl.FRAGMENT_SHADER, FRAGMENT_SHADER]]) {
    const shader = gl.createShader(type);
    if (!shader) { gl.deleteProgram(program); return null; }
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return null;
  }
  return program;
}

function createGlobeGL(gl, canvas, image) {
  if (image.naturalWidth > gl.getParameter(gl.MAX_TEXTURE_SIZE)) return null;
  const program = createProgram(gl);
  if (!program) return null;
  gl.useProgram(program);
  // The shorter polar rings keep this mesh within WebGL 1's 16-bit indices.
  const { points, uv, indices } = surfaceMesh(384, 240);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, points, gl.STATIC_DRAW);
  for (const [i, name] of ['aPoint', 'aAlong', 'aAcross'].entries()) {
    const attr = gl.getAttribLocation(program, name);
    gl.vertexAttribPointer(attr, 3, gl.FLOAT, false, 36, i * 12);
    gl.enableVertexAttribArray(attr);
  }
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, uv, gl.STATIC_DRAW);
  const texCoord = gl.getAttribLocation(program, 'aUV');
  gl.vertexAttribPointer(texCoord, 3, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(texCoord);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
  // One packing value for the vertex and each neighbour used for its normal.
  const mixing = new Float32Array(2 * points.length / 9);
  const sample = createSandField(points);
  const field = gl.createBuffer();
  const packingAttr = gl.getAttribLocation(program, 'aPacking');
  gl.bindBuffer(gl.ARRAY_BUFFER, field);
  gl.vertexAttribPointer(packingAttr, 3, gl.FLOAT, false, 0, 0);
  const mixedField = gl.createBuffer();
  const mixingAttr = gl.getAttribLocation(program, 'aMixing');
  gl.bindBuffer(gl.ARRAY_BUFFER, mixedField);
  gl.vertexAttribPointer(mixingAttr, 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  // Longitudes converge towards the poles. Preserve detail across the
  // shorter footprint instead of blurring both directions equally.
  const filter = gl.getExtension('EXT_texture_filter_anisotropic');
  if (filter) {
    gl.texParameterf(gl.TEXTURE_2D, filter.TEXTURE_MAX_ANISOTROPY_EXT,
      Math.min(16, gl.getParameter(filter.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
  }
  gl.generateMipmap(gl.TEXTURE_2D);
  // Isolate the grain before mipmapping so distant views cannot sample
  // any of the map at the edges of the tile.
  const tile = document.createElement('canvas');
  const [x, y, side] = SAND.tile;
  tile.width = tile.height = side;
  const context = tile.getContext('2d');
  if (!context) return null;
  context.drawImage(image, x, y, side, side, 0, 0, side, side);
  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, tile);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.uniform1i(gl.getUniformLocation(program, 'uGrain'), 1);
  gl.enable(gl.DEPTH_TEST);
  gl.frontFace(gl.CW); // The projection points the Y axis down the page.
  gl.enable(gl.CULL_FACE);
  const matrix = gl.getUniformLocation(program, 'uOrientation');
  const basis = new Float32Array(9);
  return (rotate, imprints, size) => {
    if (gl.isContextLost()) return false;
    if (canvas.width !== size || canvas.height !== size) {
      canvas.width = canvas.height = size;
      gl.viewport(0, 0, size, size);
    }
    basis.set(rotate([1, 0, 0]), 0);
    basis.set(rotate([0, 1, 0]), 3);
    basis.set(rotate([0, 0, 1]), 6);
    gl.uniformMatrix3fv(matrix, false, basis);
    const packing = sample(imprints, mixing);
    if (packing) {
      gl.bindBuffer(gl.ARRAY_BUFFER, field);
      gl.bufferData(gl.ARRAY_BUFFER, packing, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(packingAttr);
      gl.bindBuffer(gl.ARRAY_BUFFER, mixedField);
      gl.bufferData(gl.ARRAY_BUFFER, mixing, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(mixingAttr);
    } else {
      // The disabled attribute defaults to zero once the last print heals.
      gl.disableVertexAttribArray(packingAttr);
      gl.disableVertexAttribArray(mixingAttr);
    }
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
    return true;
  };
}

export function initGlobeMaterial(planet, schedule) {
  let canvas = planet.querySelector('[data-globe-material]');
  if (!canvas) return null;
  canvas.addEventListener('webglcontextlost', schedule, { once: true });
  const image = new Image();
  let renderer;
  let usingGL = false;
  let pixelLimit = GL_LIMIT;
  let slowFrames = 0;
  image.addEventListener('load', schedule, { once: true });
  image.src = canvas.dataset.globeAtlas;

  // Once a canvas owns a GL context it cannot acquire a 2D context, including
  // after context loss. Preserve the interactive material on a fresh canvas.
  function useFallback() {
    pixelLimit = Math.min(pixelLimit, CPU_LIMIT);
    if (usingGL) {
      const replacement = canvas.cloneNode(false);
      canvas.replaceWith(replacement);
      canvas = replacement;
      usingGL = false;
    }
    const { points, uv, indices } = surfaceMesh(160, 96);
    renderer = createGlobeFallback(canvas, image, { uv, indices, project: createProjection(points) }, SAND);
  }
  return (rotate, imprints, cssSize, frameMs = 0) => {
    if (!image.complete || !image.naturalWidth) return false;
    if (renderer === undefined) {
      // Software WebGL can stall input while compositing. The scanline renderer
      // keeps the globe interactive when the browser flags that performance cost.
      const gl = canvas.getContext('webgl', {
        alpha: true, antialias: true, premultipliedAlpha: true, failIfMajorPerformanceCaveat: true,
      });
      usingGL = Boolean(gl);
      if (gl) {
        // Some browsers accept the caveat flag even on a software rasterizer.
        const info = gl.getExtension('WEBGL_debug_renderer_info');
        const software = info && /SwiftShader|llvmpipe|softpipe|Software Rasterizer|Microsoft Basic Render Driver/i
          .test(gl.getParameter(info.UNMASKED_RENDERER_WEBGL));
        if (!software) renderer = createGlobeGL(gl, canvas, image);
      }
      if (!renderer) useFallback();
    }
    // Keep native detail on both renderers until several slow frames in a row.
    const nativeSize = Math.max(1, Math.round(cssSize * window.devicePixelRatio));
    if (!frameMs) pixelLimit = usingGL ? GL_LIMIT : CPU_LIMIT;
    const atMinimum = Math.min(nativeSize, pixelLimit) <= MIN_LIMIT;
    slowFrames = frameMs > (atMinimum ? 40 : 25) ? slowFrames + 1 : 0;
    if (slowFrames >= 8) {
      if (atMinimum && usingGL) useFallback();
      pixelLimit = Math.max(MIN_LIMIT, Math.round(Math.min(pixelLimit, nativeSize) * .75));
      slowFrames = 0;
    }
    if (renderer?.(rotate, imprints, Math.min(pixelLimit, nativeSize))) return true;
    if (!usingGL) return false;
    useFallback();
    return renderer?.(rotate, imprints, Math.min(pixelLimit, nativeSize)) ?? false;
  };
}

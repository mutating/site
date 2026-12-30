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

// Each affected point stores its index, bed weight, bank weight and height,
// followed by the offset from the crest and the undisturbed rim height.
const SAMPLE_STRIDE = 6;
function imprintProfile(points, { center, trail }) {
  const samples = [];
  // The pushed bank can spread beyond the normal rim.
  const extent = trail[3] ? 2 : 1;
  for (let i = 0; i < points.length; i += 3) {
    const x = points[i], y = points[i + 1], z = points[i + 2];
    let dx = x - center[0], dy = y - center[1], dz = z - center[2];
    // Distance to the closest point along the short drag groove.
    const t = Math.max(0, Math.min(1, (dx*trail[0] + dy*trail[1] + dz*trail[2]) * trail[3]));
    dx -= t * trail[0];
    dy -= t * trail[1];
    dz -= t * trail[2];
    let q = (1.16*dx*dx + .88*dy*dy + dz*dz) / (PRINT_RADIUS * PRINT_RADIUS);
    if (q >= 1.1 * extent) continue;
    const clumps = Math.sin(16*x - 13*z) * Math.sin(19*y + 7*z);
    q *= 1 + .07 * clumps;
    if (q >= extent) continue;
    // Both the height and the slope ease into the untouched sand. Broader
    // clumps keep the narrow highlight on the bank from breaking into facets.
    const bed = Math.max(0, 1 - q / .8);
    samples.push(i / 3, bed**4 * (4 - 3*bed), 0, 0, q - .5, .21 + .035*clumps);
  }
  // Measure the sweep from the middle of the whole groove so the bank
  // changes height smoothly even where the straight sides join the ends.
  const middle = center.map((v, i) => v + .5 * trail[i]);
  const radius = PRINT_RADIUS + .5 * Math.hypot(trail[0], trail[1], trail[2]);
  return { samples: new Float32Array(samples), middle, radius };
}

// Reuse the groove samples on direction changes. Pressure and healing
// only scale the weights, so a resting bank needs no further shaping.
function updateBank(points, profile, push) {
  const { samples, middle, radius } = profile;
  const [px, py, pz] = push;
  for (let j = 0; j < samples.length; j += SAMPLE_STRIDE) {
    const i = samples[j];
    // Leave a low trailing edge and pile up a crescent ahead of the finger.
    const forward = ((points[3*i] - middle[0])*px + (points[3*i + 1] - middle[1])*py
      + (points[3*i + 2] - middle[2])*pz) / radius;
    const sweep = Math.max(0, forward)**2;
    const lift = sweep / (.7 + sweep);
    // The inner wall stays steep while the loose sand spreads out
    // on the far side of the crest. A stationary print stays symmetric.
    const offset = samples[j + 4];
    const slope = offset / (offset > 0 ? .5 + lift : .5);
    const lip = Math.max(0, 1 - slope*slope);
    samples[j + 2] = lip**4;
    samples[j + 3] = samples[j + 5] * (1 + .7*forward + 10*lift);
  }
  // A quick swipe can sweep up a full bank before the bed settles.
  profile.rimGain = 1 + .6 * Math.hypot(px, py, pz);
  profile.push = push;
}

function pinchProfile(points, center) {
  const samples = [];
  for (let i = 0; i < points.length; i += 3) {
    const dx = points[i] - center[0], dy = points[i + 1] - center[1], dz = points[i + 2] - center[2];
    const q = (dx*dx + dy*dy + dz*dz) / (PINCH_RADIUS * PINCH_RADIUS);
    if (q >= 1) continue;
    // This radial profile integrates to zero over the cap. The central
    // peak draws its sand from a shallow ring with a smooth outer edge.
    samples.push(i / 3, (1 - q)**3 * (1 - 5*q));
  }
  return new Float32Array(samples);
}

function applyPinches(points, imprints, profiles, packing, lift) {
  lift.fill(0);
  for (const mark of imprints) {
    if (!mark.pinch) continue;
    let samples = profiles.get(mark.center);
    if (!samples) {
      samples = pinchProfile(points, mark.center);
      profiles.set(mark.center, samples);
    }
    for (let j = 0; j < samples.length; j += 2) lift[samples[j]] += mark.amount * samples[j + 1];
  }
  // Sum neighbouring pinches before limiting the relief. A hollow has
  // more room to rise, and the surrounding ring cannot dig indefinitely.
  for (let i = 0; i < lift.length; i++) {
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
  return imprints => {
    if (!imprints.length) return null;
    packing.fill(0);
    banks.fill(0);
    let hasPinches = false;
    for (const mark of imprints) {
      if (mark.pinch) {
        hasPinches = true;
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
      const rim = Math.min(1, mark.amount * profile.rimGain);
      for (let j = 0; j < samples.length; j += SAMPLE_STRIDE) {
        const i = samples[j];
        // Compact only the remaining loose sand, blending intersecting
        // prints without a sharp crease where their heights match.
        packing[i] += (MAX_COMPACTION - packing[i]) * pressure * samples[j + 1];
        banks[i] += (samples[j + 3] - banks[i]) * rim * samples[j + 2];
      }
    }
    for (let i = 0; i < packing.length; i++) packing[i] -= banks[i] * Math.max(0, 1 - packing[i]);
    // Reuse the bank buffer once the ordinary prints are complete.
    if (hasPinches) applyPinches(points, imprints, profiles, packing, banks);
    return packing;
  };
}

export function createGlobeProjection(units) {
  return createProjection(new Float32Array(units.flatMap(surfacePoint)));
}

function createProjection(points) {
  const sample = createSandField(points);
  return (rotate, imprints) => {
    const packing = sample(imprints);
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
  polarFade: .042,
  loose: -.3,
  saturation: 2,
  occlusion: .3,
  key: [-.405, -.828, .388],
  base: [.857, .713, .580],
  grain: [.47, .69, .79],
  damp: [.165, .19, .21],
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
  uniform mat3 uOrientation;
  varying vec3 vUV;
  varying vec3 vNormal;
  varying vec2 vLightUV;
  varying float vPacking;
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
    vUV = aUV;
    gl_Position = vec4(point.x*.84, -point.y*.84, -point.z*.65, 1.);
  }
`;

const FRAGMENT_SHADER = `
  precision highp float;
  uniform sampler2D uAtlas;
  varying vec3 vUV;
  varying vec2 vLightUV;
  varying vec3 vNormal;
  varying float vPacking;

  void main() {
    vec2 uv = vec2(vUV.x / max(vUV.z, .00001), vUV.y);
    // The atlas already stretches each grain across more texels at high latitudes.
    float bias = log2(clamp(2. * vUV.z, .005, 1.));
    vec3 texel = texture2D(uAtlas, uv, bias).rgb;
    float sand = dot(texel, vec3(.299, .587, .114));
    // The atlas has no unique tangent direction at a pole. Keep the grain
    // and the imprint normal there, fading only the atlas relief.
    vec2 slope = (texel.rb - sand) * smoothstep(0., ${SAND.polarFade}, vUV.z);
    // Keep the same grain and pigment on high banks. Only deeper hollows
    // keep getting darker as their walls block more light.
    float packedSand = clamp(vPacking, ${SAND.loose}, float(${SAND.saturation}));
    float visibility = 1. / (1. + ${SAND.occlusion} * max(0., vPacking - packedSand));
    vec3 pigment = vec3(${SAND.base}) + vec3(${SAND.grain}) * (sand - .5) * (1. - .48*packedSand);

    // Broad diffuse key, warm bounced light below and a soft grazing edge.
    vec3 n = normalize(vNormal);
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
  const sample = createSandField(points);
  const field = gl.createBuffer();
  const packingAttr = gl.getAttribLocation(program, 'aPacking');
  gl.bindBuffer(gl.ARRAY_BUFFER, field);
  gl.vertexAttribPointer(packingAttr, 3, gl.FLOAT, false, 0, 0);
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
    const packing = sample(imprints);
    if (packing) {
      gl.bindBuffer(gl.ARRAY_BUFFER, field);
      gl.bufferData(gl.ARRAY_BUFFER, packing, gl.DYNAMIC_DRAW);
      gl.enableVertexAttribArray(packingAttr);
    } else {
      // The disabled attribute defaults to zero once the last print heals.
      gl.disableVertexAttribArray(packingAttr);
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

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
const PRINT_DEPTH = .068;

// A print stays in the same place on the turning mesh. Only store the
// affected samples and their hollow and bank weights at full pressure.
function imprintProfile(points, { center, trail }) {
  const samples = [];
  for (let i = 0; i < points.length; i++) {
    const [x, y, z] = points[i];
    let dx = x - center[0], dy = y - center[1], dz = z - center[2];
    // Distance to the closest point along the short drag groove.
    const t = Math.max(0, Math.min(1, (dx*trail[0] + dy*trail[1] + dz*trail[2]) * trail[3]));
    dx -= t * trail[0];
    dy -= t * trail[1];
    dz -= t * trail[2];
    let q = (1.16*dx*dx + .88*dy*dy + dz*dz) / (PRINT_RADIUS * PRINT_RADIUS);
    if (q >= 1.1) continue;
    const clumps = Math.sin(39*x - 31*z) * Math.sin(45*y + 17*z);
    q *= 1 + .11 * clumps;
    const bed = Math.max(0, 1 - q / .54);
    const lip = Math.max(0, 1 - 7.2 * (q - .52) ** 2);
    samples.push(i, bed*bed * (2.4 - 1.4*bed), lip*lip * (.21 + .07*clumps));
  }
  return samples;
}

// Combine all live prints on the mesh so their count is independent of
// shader uniform limits. Overlapping prints cannot dig through the globe.
function createSandField(points) {
  const profiles = new WeakMap();
  const packing = new Float32Array(points.length);
  const banks = new Float32Array(points.length);
  return imprints => {
    if (!imprints.length) return null;
    packing.fill(0);
    banks.fill(0);
    for (const mark of imprints) {
      // Each print owns a unique trail, replaced only as its groove grows.
      let samples = profiles.get(mark.trail);
      if (!samples) {
        samples = imprintProfile(points, mark);
        profiles.set(mark.trail, samples);
      }
      for (let j = 0; j < samples.length; j += 3) {
        const i = samples[j];
        packing[i] = Math.max(packing[i], mark.amount * samples[j + 1]);
        banks[i] = Math.max(banks[i], mark.amount * samples[j + 2]);
      }
    }
    for (let i = 0; i < packing.length; i++) packing[i] -= banks[i] * (1 - packing[i]);
    return packing;
  };
}

export function createGlobeProjection(units) {
  const points = units.map(surfacePoint);
  const sample = createSandField(points);
  return (rotate, imprints) => {
    const packing = sample(imprints);
    return i => {
      const packed = packing?.[i] ?? 0;
      const scale = 1 - PRINT_DEPTH * packed;
      const [x, y, z] = rotate(points[i]);
      return [x * scale, y * scale, z * scale, packed];
    };
  };
}

// Luminance stores grain sampled from the computer cases and the relief shadows.
// R-Y and B-Y encode the local slopes so lighting follows the turning map.
const SAND = {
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
  attribute vec2 aUV;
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
    // Weight longitude by the radius of the parallel. A pole vertex has
    // no longitude and must not pull all the meridians to one side.
    float radius = length(aPoint.xz);
    vUV = vec3(aUV.x * radius, aUV.y, radius);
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
    vec2 slope = texel.rb - sand;
    // Packed sand is darker and smoother. Loose grains catch light on the bank.
    vec3 pigment = vec3(${SAND.base}) + vec3(${SAND.grain}) * (sand - .5) * (1. - .48*vPacking);

    // Broad diffuse key, warm bounced light below and a soft grazing edge.
    vec3 n = normalize(vNormal);
    float light = smoothstep(-.79, 1.08, dot(n, vec3(${SAND.key})));
    float bounce = smoothstep(.20, 1., .62*n.x + .78*n.y);
    float rim = 1. - clamp(n.z, 0., 1.);
    vec3 fill = vec3(${SAND.bounce})*bounce*rim + vec3(${SAND.edge})*rim*rim*rim;
    fill += vec3(${SAND.sky})*max(0., -n.y);
    float sheen = smoothstep(.73, 1., dot(n, vec3(${SAND.softDirection})));
    fill += vec3(${SAND.softLight}) * sheen * sheen;
    vec3 color = pigment * mix(vec3(${SAND.shadow}), vec3(1.), light) + fill;
    color += vec3(${SAND.reliefTint}) * dot(slope, vLightUV) * (.56 + .19*light);
    color *= 1. - vec3(${SAND.damp}) * vPacking;
    gl_FragColor = vec4(color, 1.);
  }
`;

function surfaceMesh() {
  const columns = 160, rows = 96;
  const vertices = [], indices = [], samples = [];
  for (let row = 0; row <= rows; row++) {
    const lat = (row / rows - .5) * Math.PI;
    for (let column = 0; column <= columns; column++) {
      const lon = (column / columns - .5) * 2 * Math.PI;
      const sl = Math.sin(lon), cl = Math.cos(lon);
      const cy = Math.cos(lat), sy = Math.sin(lat);
      const unit = [cy*sl, sy, cy*cl];
      const tangent = [cl, 0, -sl], bitangent = [-sy*sl, cy, -sy*cl];
      const neighbour = (basis) => {
        const v = unit.map((value, i) => value + .003*basis[i]);
        const len = Math.hypot(...v);
        return surfacePoint(v.map(value => value / len));
      };
      const point = surfacePoint(unit), along = neighbour(tangent), across = neighbour(bitangent);
      samples.push(point, along, across);
      vertices.push(...point, ...along, ...across, column / columns, row / rows);
      if (!row || !column) continue;
      const i = row * (columns + 1) + column;
      indices.push(i - columns - 2, i - columns - 1, i - 1, i - 1, i - columns - 1, i);
    }
  }
  return { vertices: new Float32Array(vertices), indices: new Uint16Array(indices), samples };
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
  const { vertices, indices, samples } = surfaceMesh();
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
  let offset = 0;
  for (const [name, components] of [['aPoint', 3], ['aAlong', 3], ['aAcross', 3], ['aUV', 2]]) {
    const attr = gl.getAttribLocation(program, name);
    gl.vertexAttribPointer(attr, components, gl.FLOAT, false, 44, offset);
    gl.enableVertexAttribArray(attr);
    offset += 4*components;
  }
  // One packing value for the vertex and each neighbour used for its normal.
  const sample = createSandField(samples);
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
    renderer = createGlobeFallback(canvas, image, createGlobeProjection, SAND);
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

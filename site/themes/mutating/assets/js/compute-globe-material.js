import { createGlobeFallback } from './compute-globe-fallback.js';

const GL_LIMIT = 1536;
const CPU_LIMIT = 768;
const MIN_LIMIT = 448;

// The mesh and the projected device locations share the same slight irregularities.
function surfacePoint([x, y, z]) {
  const radius = 1 + .0025 * Math.sin(7*x + 4*y + 5*z) * Math.cos(6*z - 3*x + 2*y);
  return [x * radius, y * radius, z * radius];
}

export const MAX_IMPRINTS = 8;
const PRINT_RADIUS = .245;
const PRINT_DEPTH = .068;

// A shallow rounded hollow surrounded by a low bank of displaced grains.
// The strongest impression wins at each point, so taps cannot dig through
// the globe. Keep this profile in sync with packedSand in the vertex shader.
function packedSand([x, y, z], imprints) {
  let hollow = 0, bank = 0;
  for (const { center, trail, amount } of imprints) {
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
    hollow = Math.max(hollow, amount * bed*bed * (2.4 - 1.4*bed));
    bank = Math.max(bank, amount * lip*lip * (.21 + .07*clumps));
  }
  return hollow - bank * (1 - hollow);
}

export function projectGlobePoint(unit, rotate, imprints) {
  const point = surfacePoint(unit);
  const packed = packedSand(point, imprints);
  const scale = 1 - PRINT_DEPTH * packed;
  const [x, y, z] = rotate(point);
  return [x * scale, y * scale, z * scale, packed];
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
  attribute vec3 aPoint, aAlong, aAcross;
  attribute vec2 aUV;
  uniform mat3 uOrientation;
  uniform vec4 uImprints[${MAX_IMPRINTS}];
  uniform vec4 uTrails[${MAX_IMPRINTS}];
  uniform int uCount;
  varying vec3 vUV;
  varying vec3 vNormal;
  varying vec2 vLightUV;
  varying float vPacking;
  const vec3 key = vec3(${SAND.key});

  float packedSand(vec3 p) {
    float hollow = 0., bank = 0.;
    for (int i = 0; i < ${MAX_IMPRINTS}; i++) {
      if (i >= uCount) break;
      vec4 mark = uImprints[i];
      vec4 trail = uTrails[i];
      vec3 delta = p - mark.xyz;
      delta -= trail.xyz * clamp(dot(delta, trail.xyz) * trail.w, 0., 1.);
      float q = dot(delta * delta, vec3(1.16, .88, 1.)) / ${PRINT_RADIUS * PRINT_RADIUS};
      if (q >= 1.1) continue;
      float clumps = sin(39.*p.x - 31.*p.z) * sin(45.*p.y + 17.*p.z);
      q *= 1. + .11 * clumps;
      float bed = max(0., 1. - q / .54);
      float lip = max(0., 1. - 7.2 * (q - .52) * (q - .52));
      hollow = max(hollow, mark.w * bed*bed * (2.4 - 1.4*bed));
      bank = max(bank, mark.w * lip*lip * (.21 + .07*clumps));
    }
    return hollow - bank * (1. - hollow);
  }

  vec3 deform(vec3 p, float packing) {
    return uOrientation * (p * (1. - ${PRINT_DEPTH} * packing));
  }

  void main() {
    float packing = packedSand(aPoint);
    vec3 point = deform(aPoint, packing);
    vec3 tangent = normalize(deform(aAlong, packedSand(aAlong)) - point);
    vec3 bitangent = normalize(deform(aAcross, packedSand(aAcross)) - point);
    vNormal = normalize(cross(tangent, bitangent));
    // Resolve the fixed light along the turning meridians and parallels.
    vLightUV = vec2(dot(key, tangent), dot(key, bitangent));
    vPacking = packing;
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
  const vertices = [], indices = [];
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
      vertices.push(...surfacePoint(unit), ...neighbour(tangent), ...neighbour(bitangent), column / columns, row / rows);
      if (!row || !column) continue;
      const i = row * (columns + 1) + column;
      indices.push(i - columns - 2, i - columns - 1, i - 1, i - 1, i - columns - 1, i);
    }
  }
  return { vertices: new Float32Array(vertices), indices: new Uint16Array(indices) };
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
  const { vertices, indices } = surfaceMesh();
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
  const marks = gl.getUniformLocation(program, 'uImprints[0]');
  const trails = gl.getUniformLocation(program, 'uTrails[0]');
  const count = gl.getUniformLocation(program, 'uCount');
  const data = new Float32Array(MAX_IMPRINTS * 4);
  const trailData = new Float32Array(MAX_IMPRINTS * 4);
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
    gl.uniform1i(count, imprints.length);
    if (imprints.length) {
      for (let i = 0; i < imprints.length; i++) {
        data.set(imprints[i].center, 4*i);
        data[4*i + 3] = imprints[i].amount;
        trailData.set(imprints[i].trail, 4*i);
      }
      gl.uniform4fv(marks, data);
      gl.uniform4fv(trails, trailData);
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
    renderer = createGlobeFallback(canvas, image, projectGlobePoint, SAND);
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

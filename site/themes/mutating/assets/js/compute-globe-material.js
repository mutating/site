import { createGlobeFallback } from './compute-globe-fallback.js';

const GL_LIMIT = 1536;
const CPU_LIMIT = 768;
const MIN_LIMIT = 448;

// The mesh and the projected device locations share the same slight irregularities.
function surfacePoint([x, y, z]) {
  const radius = 1 + .0025 * Math.sin(7*x + 4*y + 5*z) * Math.cos(6*z - 3*x + 2*y);
  return [x * radius, y * radius, z * radius];
}

// This view-space deformation is also evaluated for the material vertices below.
// Shear has opposite signs on the near and far sides. Pressure leaves a local
// depression under the fingertip and raises the surrounding surface.
export function projectGlobePoint(unit, rotate, shape) {
  const [x, y, z] = rotate(surfacePoint(unit));
  const [cx, cy, cz] = shape.contact;
  const facing = Math.max(0, x*cx + y*cy + z*cz);
  const dent = facing ** 12;
  const spread = 3.4 * shape.press * dent * (1 - dent);
  const lag = .80*z + .46*(y*y - x*x) + .18*x*y;
  const pressure = shape.press * dent;
  return [x + (x - cx*facing)*spread - cx*pressure + shape.x*lag,
    y + (y - cy*facing)*spread - cy*pressure + shape.y*lag,
    z + (z - cz*facing)*spread - (cz + .4)*pressure];
}

// Luminance stores grain sampled from the computer cases and the relief shadows.
// R-Y and B-Y encode the local slopes so lighting follows the turning map.
const SAND = {
  key: [-.405, -.828, .388],
  base: [.857, .713, .580],
  grain: [.47, .69, .79],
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
  uniform vec2 uShear;
  uniform vec3 uContact;
  uniform float uPress;
  varying vec3 vUV;
  varying vec3 vNormal;
  varying vec2 vLightUV;
  varying float vPressLight;
  const vec3 key = vec3(${SAND.key});

  float pressureWeight(float facing) {
    float cube = facing*facing*facing;
    float sixth = cube*cube;
    return sixth*sixth;
  }

  vec3 deform(vec3 p, float facing, float dent) {
    float spread = 3.4 * uPress * dent * (1.0 - dent);
    float lag = .80*p.z + .46*(p.y*p.y - p.x*p.x) + .18*p.x*p.y;
    return p + (p - uContact*facing) * spread
      - (uContact + vec3(0., 0., .4)) * (uPress * dent) + vec3(uShear * lag, 0.);
  }

  vec3 neighbour(vec3 source) {
    vec3 p = uOrientation * source;
    float facing = max(dot(p, uContact), 0.);
    return deform(p, facing, pressureWeight(facing));
  }

  void main() {
    vec3 rest = uOrientation * aPoint;
    float facing = max(dot(rest, uContact), 0.);
    float dent = pressureWeight(facing);
    vec3 point = deform(rest, facing, dent);
    vec3 tangent = normalize(neighbour(aAlong) - point);
    vec3 bitangent = normalize(neighbour(aAcross) - point);
    vNormal = normalize(cross(tangent, bitangent));
    // Resolve the fixed light along the turning meridians and parallels.
    vLightUV = vec2(dot(key, tangent), dot(key, bitangent));
    vec3 across = rest - facing * uContact;
    vPressLight = uPress * dent * (30. * (1. - dent) * dot(across, vec3(.71, .70, -.04)) - 2.8 * dent);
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
  varying float vPressLight;

  void main() {
    vec2 uv = vec2(vUV.x / max(vUV.z, .00001), vUV.y);
    // The atlas already stretches each grain across more texels at high latitudes.
    float bias = log2(clamp(2. * vUV.z, .005, 1.));
    vec3 texel = texture2D(uAtlas, uv, bias).rgb;
    float sand = dot(texel, vec3(.299, .587, .114));
    vec2 slope = texel.rb - sand;
    vec3 pigment = vec3(${SAND.base}) + vec3(${SAND.grain}) * (sand - .5);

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
    color *= 1. + min(vPressLight, 0.);
    color = mix(color, vec3(1., .89, .8), max(vPressLight, 0.));
    gl_FragColor = vec4(color, 1.);
  }
`;

function surfaceMesh() {
  const columns = 80, rows = 48;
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
  const shear = gl.getUniformLocation(program, 'uShear');
  const contact = gl.getUniformLocation(program, 'uContact');
  const press = gl.getUniformLocation(program, 'uPress');
  const basis = new Float32Array(9);
  return (rotate, shape, size) => {
    if (gl.isContextLost()) return false;
    if (canvas.width !== size || canvas.height !== size) {
      canvas.width = canvas.height = size;
      gl.viewport(0, 0, size, size);
    }
    basis.set(rotate([1, 0, 0]), 0);
    basis.set(rotate([0, 1, 0]), 3);
    basis.set(rotate([0, 0, 1]), 6);
    gl.uniformMatrix3fv(matrix, false, basis);
    gl.uniform2f(shear, shape.x, shape.y);
    gl.uniform3fv(contact, shape.contact);
    gl.uniform1f(press, shape.press);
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
  return (rotate, shape, cssSize, frameMs = 0) => {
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
    if (renderer?.(rotate, shape, Math.min(pixelLimit, nativeSize))) return true;
    if (!usingGL) return false;
    useFallback();
    return renderer?.(rotate, shape, Math.min(pixelLimit, nativeSize)) ?? false;
  };
}

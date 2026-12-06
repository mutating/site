import { createGelatinFallback } from './compute-gelatin-fallback.js';

// Keep the silhouette spherical. Shallow ripples catch the studio light when
// the globe turns; the folds and bubbles inside the gel come from the atlas.
function gelatinSurfacePoint([x, y, z]) {
  const radius = 1 + .0025 * Math.sin(7*x + 4*y + 5*z) * Math.cos(6*z - 3*x + 2*y);
  return [x * radius, y * radius, z * radius];
}

// This view-space deformation is also evaluated for the material vertices below.
// Shear has opposite signs on the near and far sides. Pressure leaves a local
// depression under the fingertip and swells the surrounding band of gel.
export function projectGelatinPoint(unit, rotate, shape) {
  const [x, y, z] = rotate(gelatinSurfacePoint(unit));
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

const VERTEX_SHADER = `
  attribute vec3 aPoint, aAlong, aAcross;
  attribute vec2 aUV;
  uniform mat3 uOrientation;
  uniform vec2 uShear;
  uniform vec3 uContact;
  uniform float uPress;
  varying vec2 vUV;
  varying vec3 vNormal, vViewPoint;
  varying vec2 vThrough;
  varying float vPressLight;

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
    vViewPoint = point;
    vThrough = vec2(tangent.z*.033, bitangent.z*.065);
    // The raised lip opposite the studio light catches a reflection. The
    // centre stays slightly darker while the surface is pushed inward.
    vec3 across = rest - facing * uContact;
    vPressLight = uPress * dent * (30. * (1. - dent) * dot(across, vec3(.71, .70, -.04)) - 2.8 * dent);
    vUV = aUV;
    gl_Position = vec4(point.x*.84, -point.y*.84, -point.z*.65, 1.);
  }
`;

const FRAGMENT_SHADER = `
  precision highp float;
  uniform sampler2D uAtlas;
  uniform float uDetail;
  varying vec2 vUV;
  varying vec3 vNormal, vViewPoint;
  varying vec2 vThrough;
  varying float vPressLight;

  // A rectangular studio light reflected in a wet, uneven surface.
  float softbox(vec3 ray, vec3 center, vec3 across, vec2 extent, float feather) {
    vec3 along = normalize(cross(center, across));
    vec2 uv = vec2(dot(ray, across), dot(ray, along));
    float edge = length(max(abs(uv) - extent, vec2(0.)));
    return (1. - smoothstep(0., feather, edge)) * smoothstep(.65, .9, dot(ray, center));
  }

  void main() {
    vec3 ink = texture2D(uAtlas, vUV).rgb;
    vec3 n = normalize(vNormal);
    #ifdef GEL_DERIVATIVES
    float ribbon = dot(ink, vec3(.28, .54, .18));
    vec2 slope = vec2(dFdx(ribbon), -dFdy(ribbon)) * uDetail * max(.18, n.z);
    n = normalize(n - vec3(slope, 0.));
    #endif
    float depth = clamp(n.z, 0., 1.);
    float rim = 1. - depth;
    vec3 key = normalize(vec3(-.71, -.70, .04));
    float keyLight = max(0., dot(n, key));
    float low = smoothstep(-.22, .92, vViewPoint.y + .40*vViewPoint.x);

    // Pigment darkens through the thick centre. Transmitted warm light collects
    // on the lower shoulder and just inside the curved edge.
    vec3 body = ink * (.80 + .16*keyLight) + vec3(.045, -.031, -.034)*depth;
    body += vec3(.12, .045, .050)*rim + vec3(.145, .035, .042)*low;
    // At a grazing angle a second, refracted glimpse of the buried ribbons
    // shows through the clear skin. Its offset follows the turning tangent frame.
    float glance = 1. - smoothstep(.11, .69, depth);
    vec2 through = vThrough * glance;
    vec3 under = texture2D(uAtlas, vUV + through).rgb;
    body += (under - ink) * glance * .48;
    float path = clamp(vViewPoint.z, 0., 1.);
    float edgeLight = (1. - smoothstep(.04, .48, path)) * (.45 + .40*low + .15*keyLight);
    float causticDepth = path - .25 - .06*n.x + .055*n.y;
    float caustic = exp(-390.*causticDepth*causticDepth);
    float returnShadow = exp(-25.*(path - .45)*(path - .45));
    float lowerLight = smoothstep(-.35, .95, .56*vViewPoint.x + vViewPoint.y);
    body -= vec3(.080,.092,.081)*returnShadow;
    body += vec3(.17,.14,.13)*pow(rim, 2.) + vec3(.11,.075,.064)*edgeLight;
    float sideLight = smoothstep(.35, .94, abs(dot(n.xy, vec2(.82, .57))));
    body += vec3(.19,.16,.17)*caustic*(.24 + .52*lowerLight + .40*sideLight);
    body += vec3(.10,.023,.026)*lowerLight*rim;
    vec3 reflection = reflect(vec3(0., 0., -1.), n);
    vec3 across = normalize(cross(key, vec3(.65, -.75, .1)));
    float mainLight = softbox(reflection, key, across, vec2(.070, .36), .13);
    vec3 strip = normalize(key - across*.22);
    float stripLight = softbox(reflection, strip, normalize(cross(strip, vec3(.65, -.75, .1))),
      vec2(.018,.29), .065);
    float fill = softbox(reflection, normalize(vec3(.74,.38,-.55)),
      normalize(cross(normalize(vec3(.74,.38,-.55)), vec3(.1,.95,.2))),
      vec2(.042, .38), .12);
    float fresnel = pow(rim, 4.);
    float glow = .12*pow(keyLight, 6.) + .28*fresnel;
    vec2 coordinates = vUV * vec2(12., 6.);
    vec2 distanceToLine = abs(fract(coordinates + .5) - .5);
    vec2 feather = vec2(.008);
    #ifdef GEL_DERIVATIVES
    feather = clamp(.7*fwidth(coordinates), vec2(.003), vec2(.024));
    #endif
    vec2 lines = 1. - smoothstep(vec2(.005), vec2(.005) + feather, distanceToLine);
    float equator = 1. - smoothstep(.009, .009 + feather.y, abs(coordinates.y - 3.));
    float grid = max(.29*max(lines.x, lines.y), .40*equator);
    body = mix(body, vec3(.40, .055, .18), grid * smoothstep(.06, .48, depth));
    body *= 1. + min(vPressLight, 0.);
    body = mix(body, vec3(1., .82, .89), max(vPressLight, 0.));
    vec3 color = mix(body, vec3(1., .91, .96), clamp(.90*mainLight + .57*stripLight + .48*fill + glow, 0., .95));
    float alpha = .987 - .045*rim;
    gl_FragColor = vec4(color*alpha, alpha);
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
        return gelatinSurfacePoint(v.map(value => value / len));
      };
      vertices.push(...gelatinSurfacePoint(unit), ...neighbour(tangent), ...neighbour(bitangent), column / columns, row / rows);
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
  const fragment = gl.getExtension('OES_standard_derivatives')
    ? '#extension GL_OES_standard_derivatives : enable\n#define GEL_DERIVATIVES\n' + FRAGMENT_SHADER
    : FRAGMENT_SHADER;
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX_SHADER], [gl.FRAGMENT_SHADER, fragment]]) {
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

function createGelatinGL(gl, canvas, image) {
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
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.enable(gl.DEPTH_TEST);
  gl.frontFace(gl.CW); // The projection points the Y axis down the page.
  gl.enable(gl.CULL_FACE);
  const matrix = gl.getUniformLocation(program, 'uOrientation');
  const shear = gl.getUniformLocation(program, 'uShear');
  const contact = gl.getUniformLocation(program, 'uContact');
  const press = gl.getUniformLocation(program, 'uPress');
  const detail = gl.getUniformLocation(program, 'uDetail');
  const basis = new Float32Array(9);
  let pixelLimit = 1200;
  let slowFrames = 0;
  return (rotate, shape, cssSize, frameMs) => {
    if (gl.isContextLost()) return false;
    const nativeSize = Math.round(cssSize * window.devicePixelRatio);
    // Keep Retina detail while the GPU keeps up. An isolated late frame or a
    // pause between gestures shouldn't trigger a canvas reallocation.
    if (!frameMs) pixelLimit = 1200;
    const atMinimum = canvas.width <= Math.min(448, nativeSize);
    slowFrames = frameMs > (atMinimum ? 40 : 25) ? slowFrames + 1 : 0;
    if (slowFrames >= 8) {
      if (atMinimum) return false;
      pixelLimit = Math.max(448, Math.round(Math.min(pixelLimit, nativeSize) * .75));
      slowFrames = 0;
    }
    const size = Math.max(1, Math.min(pixelLimit, nativeSize));
    if (canvas.width !== size || canvas.height !== size) {
      canvas.width = canvas.height = size;
      gl.viewport(0, 0, size, size);
    }
    basis.set(rotate([1, 0, 0]), 0);
    basis.set(rotate([0, 1, 0]), 3);
    basis.set(rotate([0, 0, 1]), 6);
    gl.uniformMatrix3fv(matrix, false, basis);
    gl.uniform2f(shear, shape.x, shape.y);
    gl.uniform1f(detail, size * .0055);
    gl.uniform3fv(contact, shape.contact);
    gl.uniform1f(press, shape.press);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
    return true;
  };
}

export function initGelatinMaterial(planet, schedule) {
  let canvas = planet.querySelector('[data-globe-material]');
  if (!canvas) return null;
  canvas.addEventListener('webglcontextlost', schedule, { once: true });
  const image = new Image();
  let renderer;
  let usingGL = false;
  image.addEventListener('load', schedule, { once: true });
  image.src = canvas.dataset.globeAtlas;

  // Once a canvas owns a GL context it cannot acquire a 2D context, including
  // after context loss. Preserve the interactive material on a fresh canvas.
  function useFallback() {
    if (usingGL) {
      const replacement = canvas.cloneNode(false);
      canvas.replaceWith(replacement);
      canvas = replacement;
      usingGL = false;
    }
    renderer = createGelatinFallback(canvas, image, projectGelatinPoint);
  }
  return (rotate, shape, size, frameMs = 0) => {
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
        if (!software) renderer = createGelatinGL(gl, canvas, image);
      }
      if (!renderer) useFallback();
    }
    if (renderer?.(rotate, shape, size, frameMs)) return true;
    if (!usingGL) return false;
    useFallback();
    return renderer?.(rotate, shape, size, frameMs) ?? false;
  };
}

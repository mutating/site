// Keep the surface, its artwork, and the pins on the same projection when
// WebGL is unavailable. The CPU renderer uses a smaller mesh and pixel buffer.
const ROWS = 24;
const COLUMNS = 40;
const STRIDE = COLUMNS + 1;

function sphereVertices(width, height) {
  const vertices = [];
  for (let row = 0; row <= ROWS; row++) {
    const lat = (row / ROWS - .5) * Math.PI;
    for (let column = 0; column <= COLUMNS; column++) {
      const lon = (column / COLUMNS - .5) * (2 * Math.PI);
      vertices.push({
        unit: [Math.cos(lat) * Math.sin(lon), Math.sin(lat), Math.cos(lat) * Math.cos(lon)],
        u: column / COLUMNS * (width - 1), v: row / ROWS * (height - 1),
      });
    }
  }
  return vertices;
}

function prepareAtlas(atlas) {
  const { width, height, data } = atlas;
  for (let y = 0; y < height; y++) {
    const v = y / (height - 1) * 6;
    const lat = Math.abs(v - Math.round(v));
    for (let x = 0; x < width; x++) {
      const u = x / (width - 1) * 12;
      const distance = Math.min(lat, Math.abs(u - Math.round(u)));
      const line = Math.min(1, Math.max(0, (.014 - distance) / .009));
      const equator = Math.min(1, Math.max(0, (.019 - Math.abs(v - 3)) / .010));
      const ink = Math.max(.29 * line, .40 * equator);
      const index = (y * width + x) * 4;
      // The atlas is opaque. Keep the ribbon luminance here before inking the grid.
      data[index + 3] = .28*data[index] + .54*data[index + 1] + .18*data[index + 2];
      if (!ink) continue;
      data[index] += (102 - data[index]) * ink;
      data[index + 1] += (14 - data[index + 1]) * ink;
      data[index + 2] += (46 - data[index + 2]) * ink;
    }
  }
}

function smooth(lo, hi, value) {
  const t = Math.min(1, Math.max(0, (value - lo) / (hi - lo)));
  return t*t*(3 - 2*t);
}

function softbox(x, y, z, center, across, along, width, height, feather) {
  const dot = v => x*v[0] + y*v[1] + z*v[2];
  const dx = Math.max(0, Math.abs(dot(across)) - width);
  const dy = Math.max(0, Math.abs(dot(along)) - height);
  return (1 - smooth(0, feather, Math.hypot(dx, dy))) * smooth(.65, .9, dot(center));
}

// Bake the shader's studio lights and transmitted color as a function of the
// view-space normal. Stereographic coordinates keep the thin grazing highlights
// well sampled even at the edge of the globe.
const HIGHLIGHT = [255, .91*255, .96*255];
const LIGHT_SIZE = 192;
const LIGHT_RADIUS = (LIGHT_SIZE - 1) / 2;
function createLightMap() {
  // Each entry holds an RGB offset, pigment gain, refraction, gloss, and alpha.
  const data = new Float32Array(LIGHT_SIZE * LIGHT_SIZE * 7);
  // Unit vectors for the key, strip and fill lights and their rectangular axes.
  const key = [-.7115, -.7015, .0401], strip = [-.6863, -.7061, -.1745], fill = [.742, .381, -.5515];
  const keyX = [-.0403, .0977, .9944], keyY = [-.7015, .7059, -.0978];
  const stripX = [-.2024, -.045, .9783], stripY = [-.6986, .7067, -.1121];
  const fillX = [.6524, -.2213, .7249], fillY = [.1542, -.8977, -.4128];
  for (let row = 0; row < LIGHT_SIZE; row++) {
    for (let col = 0; col < LIGHT_SIZE; col++) {
      const u = col/LIGHT_RADIUS - 1, v = row/LIGHT_RADIUS - 1;
      const r2 = u*u + v*v, inv = 1 / (1 + r2);
      const x = 2*u*inv, y = 2*v*inv, z = Math.max(0, (1 - r2)*inv);
      const rim = 1 - z, low = smooth(-.22, .92, y + .40*x);
      const keyLight = Math.max(0, x*key[0] + y*key[1] + z*key[2]);
      const lower = smooth(-.35, .95, .56*x + y);
      const caustic = Math.exp(-390*(z - .25 - .06*x + .055*y)**2)
        * (.24 + .52*lower + .40*smooth(.35, .94, Math.abs(.82*x + .57*y)));
      const edge = (1 - smooth(.04, .48, z)) * (.45 + .40*low + .15*keyLight);
      const shadow = Math.exp(-25*(z - .45)**2);
      const rx = 2*z*x, ry = 2*z*y, rz = 2*z*z - 1;
      const gloss = Math.min(.95,
        .90*softbox(rx, ry, rz, key, keyX, keyY, .07, .36, .13)
        + .57*softbox(rx, ry, rz, strip, stripX, stripY, .018, .29, .065)
        + .48*softbox(rx, ry, rz, fill, fillX, fillY, .042, .38, .12)
        + .12*keyLight**6 + .28*rim**4);
      const i = (row * LIGHT_SIZE + col) * 7;
      data[i] = 255 * (.045*z + .12*rim + .145*low - .080*shadow + .17*rim*rim + .11*edge + .19*caustic + .10*lower*rim);
      data[i+1] = 255 * (-.031*z + .045*rim + .035*low - .092*shadow + .14*rim*rim + .075*edge + .16*caustic + .023*lower*rim);
      data[i+2] = 255 * (-.034*z + .050*rim + .042*low - .081*shadow + .13*rim*rim + .064*edge + .17*caustic + .026*lower*rim);
      data[i+3] = .80 + .16*keyLight;
      const glance = 1 - smooth(.11, .69, z);
      data[i+4] = glance;
      data[i+5] = gloss;
      data[i+6] = 255 * (.987 - .045*rim);
    }
  }
  return data;
}

function lightVertex(vertex, left, right, above, below, shape) {
  const ax = right.x - left.x, ay = right.y - left.y, az = right.z - left.z;
  const bx = below.x - above.x, by = below.y - above.y, bz = below.z - above.z;
  let x = ay * bz - az * by, y = az * bx - ax * bz, z = ax * by - ay * bx;
  const length = Math.hypot(x, y, z);
  if (length < 1e-8) {
    [x, y, z] = vertex.normal;
  } else {
    x /= length;
    y /= length;
    z /= length;
  }
  const radius = LIGHT_RADIUS / (1 + Math.max(0, z));
  vertex.lightX = LIGHT_RADIUS + radius*x;
  vertex.lightY = LIGHT_RADIUS + radius*y;
  vertex.throughU = .033*az / (Math.hypot(ax, ay, az) || 1);
  vertex.throughV = .065*bz / (Math.hypot(bx, by, bz) || 1);
  vertex.relief = 0;
  if (Math.abs(shape.press) > .0001) {
    const [nx, ny, nz] = vertex.normal;
    const [cx, cy, cz] = shape.contact;
    const facing = Math.max(0, nx*cx + ny*cy + nz*cz);
    const dent = facing ** 12;
    const across = .71*(nx - facing*cx) + .70*(ny - facing*cy) - .04*(nz - facing*cz);
    vertex.relief = shape.press * dent * (30 * (1 - dent) * across - 2.8 * dent);
  }
}

function paintTriangle(a, b, c, pixels, size, atlas, lights) {
  const bx = b.x - a.x, by = b.y - a.y, cx = c.x - a.x, cy = c.y - a.y;
  const area = bx * cy - cx * by;
  if (area <= .0001) return;
  // Intersect each scanline with the long edge and one of the two short edges.
  let top = a, middle = b, bottom = c;
  if (top.y > middle.y) [top, middle] = [middle, top];
  if (middle.y > bottom.y) [middle, bottom] = [bottom, middle];
  if (top.y > middle.y) [top, middle] = [middle, top];

  const y1 = Math.max(0, Math.ceil(top.y - .5));
  const y2 = Math.min(size - 1, Math.floor(bottom.y - .5));
  const longSlope = (bottom.x - top.x) / (bottom.y - top.y);
  const upperSlope = (middle.x - top.x) / (middle.y - top.y || 1);
  const lowerSlope = (bottom.x - middle.x) / (bottom.y - middle.y || 1);
  const { data, width, height } = atlas;
  // Texture coordinates, lighting coordinates, and contact pressure vary linearly within a triangle.
  const bStep = cy / area, cStep = -by / area;
  const uStep = (b.u - a.u) * bStep + (c.u - a.u) * cStep;
  const vStep = (b.v - a.v) * bStep + (c.v - a.v) * cStep;
  const lightXStep = (b.lightX - a.lightX) * bStep + (c.lightX - a.lightX) * cStep;
  const lightYStep = (b.lightY - a.lightY) * bStep + (c.lightY - a.lightY) * cStep;
  const reliefStep = (b.relief - a.relief) * bStep + (c.relief - a.relief) * cStep;
  const throughU = (a.throughU + b.throughU + c.throughU) * width / 3;
  const throughV = (a.throughV + b.throughV + c.throughV) * height / 3;
  const uDown = ((c.u - a.u)*bx - (b.u - a.u)*cx) / area;
  const vDown = ((c.v - a.v)*bx - (b.v - a.v)*cx) / area;
  const nz = Math.max(.18, (a.normal[2] + b.normal[2] + c.normal[2])/3);
  const bumpScale = .0055*size * LIGHT_RADIUS*nz / ((1 + nz)*255);
  for (let y = y1; y <= y2; y++) {
    const py = y + .5;
    const edgeA = top.x + (py - top.y) * longSlope;
    const edgeB = py < middle.y ? top.x + (py - top.y) * upperSlope
      : middle.x + (py - middle.y) * lowerSlope;
    const x1 = Math.max(0, Math.ceil(Math.min(edgeA, edgeB) - .5));
    const x2 = Math.min(size - 1, Math.floor(Math.max(edgeA, edgeB) - .5));
    const dx = x1 + .5 - a.x, dy = py - a.y;
    const wB = (dx * cy - dy * cx) / area, wC = (dy * bx - dx * by) / area;
    let u = a.u + (b.u - a.u) * wB + (c.u - a.u) * wC;
    let v = a.v + (b.v - a.v) * wB + (c.v - a.v) * wC;
    let lightY = a.lightY + (b.lightY - a.lightY) * wB + (c.lightY - a.lightY) * wC;
    let lightX = a.lightX + (b.lightX - a.lightX) * wB + (c.lightX - a.lightX) * wC;
    let relief = a.relief + (b.relief - a.relief) * wB + (c.relief - a.relief) * wC;
    for (let x = x1; x <= x2; x++, u += uStep, v += vStep,
      lightY += lightYStep, lightX += lightXStep, relief += reliefStep) {
      const ix = Math.min(width - 2, Math.max(0, Math.floor(u)));
      const iy = Math.min(height - 2, Math.max(0, Math.floor(v)));
      const s = u - ix, t = v - iy;
      const src = (iy * width + ix) * 4;
      const dst = (y * size + x) * 4;
      let sx = lightX, sy = lightY;
      // Fine ribbon relief is visible in the main and fill reflections.
      if ((sx < LIGHT_RADIUS && sy < LIGHT_RADIUS) || (sx > 1.25*LIGHT_RADIUS && sy > LIGHT_RADIUS)) {
        const offsetX = 4*Math.min(3, ix, width - 1 - ix);
        const offsetY = 4*width*Math.min(3, iy, height - 1 - iy);
        const du = (data[src + 3 + offsetX] - data[src + 3 - offsetX]) / 6;
        const dv = (data[src + 3 + offsetY] - data[src + 3 - offsetY]) / 6;
        sx -= Math.max(-8, Math.min(8, bumpScale*(du*uStep + dv*vStep)));
        sy -= Math.max(-8, Math.min(8, bumpScale*(du*uDown + dv*vDown)));
      }
      const lx = Math.min(LIGHT_SIZE - 2, Math.max(0, sx | 0));
      const ly = Math.min(LIGHT_SIZE - 2, Math.max(0, sy | 0));
      const l = (ly * LIGHT_SIZE + lx) * 7;
      const fx = Math.max(0, Math.min(1, sx - lx)), fy = Math.max(0, Math.min(1, sy - ly));
      const upper = lights[l + 5] + fx*(lights[l + 12] - lights[l + 5]);
      const lower = l + LIGHT_SIZE*7;
      const lowerGlow = lights[lower + 5] + fx*(lights[lower + 12] - lights[lower + 5]);
      const gloss = upper + fy*(lowerGlow - upper);
      const glance = lights[l + 4];
      let under = src;
      if (glance > 0) {
        const ru = Math.round(u + glance*throughU + width) % width;
        const rv = Math.min(height - 1, Math.max(0, Math.round(v + glance*throughV)));
        under = (rv*width + ru) * 4;
      }
      const mix = glance*.48, scale = lights[l + 3] - mix;
      const contactShade = 1 - Math.abs(relief), contactShine = 255 * Math.max(0, relief);
      for (let k = 0; k < 3; k++) {
        const i = src + k, j = i + width * 4;
        const top = data[i] + s * (data[i + 4] - data[i]);
        const bottom = data[j] + s * (data[j + 4] - data[j]);
        const body = (top + t * (bottom - top))*scale + data[under + k]*mix + lights[l + k];
        pixels[dst + k] = (1 - gloss)*(body*contactShade + contactShine) + gloss*HIGHLIGHT[k];
      }
      pixels[dst + 3] = lights[l + 6];
    }
  }
}

export function createGelatinFallback(canvas, image, project) {
  const ctx = canvas.getContext('2d');
  const sample = document.createElement('canvas');
  sample.width = image.naturalWidth;
  sample.height = image.naturalHeight;
  const sampler = sample.getContext('2d', { willReadFrequently: true });
  if (!ctx || !sampler) return null;
  sampler.drawImage(image, 0, 0);
  const atlas = sampler.getImageData(0, 0, sample.width, sample.height);
  prepareAtlas(atlas);
  const lights = createLightMap();
  const vertices = sphereVertices(atlas.width, atlas.height);
  let frame;

  return (rotate, shape, cssSize) => {
    const size = Math.max(1, Math.min(448, Math.round(cssSize * window.devicePixelRatio)));
    if (!frame || frame.width !== size) {
      canvas.width = canvas.height = size;
      frame = ctx.createImageData(size, size);
    }
    frame.data.fill(0);
    for (const vertex of vertices) {
      const [x, y, z] = project(vertex.unit, rotate, shape);
      vertex.x = size * (.5 + .42 * x);
      vertex.y = size * (.5 + .42 * y);
      vertex.z = size * .42 * z;
      vertex.normal = rotate(vertex.unit);
    }
    for (let row = 0; row <= ROWS; row++) {
      for (let col = 0; col <= COLUMNS; col++) {
        const i = row * STRIDE + col;
        const left = row * STRIDE + (col + COLUMNS - 1) % COLUMNS;
        const right = row * STRIDE + (col + 1) % COLUMNS;
        lightVertex(vertices[i], vertices[left], vertices[right],
          vertices[row ? i - STRIDE : i], vertices[row < ROWS ? i + STRIDE : i], shape);
      }
    }
    for (let row = 0; row < ROWS; row++) {
      for (let col = 0; col < COLUMNS; col++) {
        const i = row * STRIDE + col, j = i + STRIDE;
        paintTriangle(vertices[i], vertices[i + 1], vertices[j], frame.data, size, atlas, lights);
        paintTriangle(vertices[j], vertices[i + 1], vertices[j + 1], frame.data, size, atlas, lights);
      }
    }
    ctx.putImageData(frame, 0, 0);
    return true;
  };
}

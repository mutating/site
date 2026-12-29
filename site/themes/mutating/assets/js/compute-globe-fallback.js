// Keep the surface, its artwork, and the pins on the same projection when
// WebGL is unavailable. The CPU renderer uses a smaller mesh and pixel buffer.
const ROWS = 24;
const COLUMNS = 40;
const STRIDE = COLUMNS + 1;

function sphereVertices() {
  const vertices = [];
  for (let row = 0; row <= ROWS; row++) {
    const lat = (row / ROWS - .5) * Math.PI;
    const radius = Math.cos(lat);
    for (let column = 0; column <= COLUMNS; column++) {
      const lon = (column / COLUMNS - .5) * (2 * Math.PI);
      vertices.push({
        unit: [radius * Math.sin(lon), Math.sin(lat), radius * Math.cos(lon)],
        radius, u: radius * column / COLUMNS, v: row / ROWS,
      });
    }
  }
  return vertices;
}

function smooth(lo, hi, value) {
  const t = Math.min(1, Math.max(0, (value - lo) / (hi - lo)));
  return t*t*(3 - 2*t);
}

function dot(light, x, y, z) {
  return light[0]*x + light[1]*y + light[2]*z;
}

function lightVertex(vertex, left, right, above, below, shape, material) {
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
  const { key, bounce, edge, sky, softDirection, softLight } = material;
  vertex.light = smooth(-.79, 1.08, dot(key, x, y, z));
  const rim = 1 - Math.max(0, z);
  const lower = smooth(.20, 1, .62*x + .78*y) * rim;
  const grazing = rim*rim*rim;
  const upper = Math.max(0, -y);
  const sheen = smooth(.73, 1, dot(softDirection, x, y, z)) ** 2;
  vertex.red = bounce[0]*lower + edge[0]*grazing + sky[0]*upper + softLight[0]*sheen;
  vertex.green = bounce[1]*lower + edge[1]*grazing + sky[1]*upper + softLight[1]*sheen;
  vertex.blue = bounce[2]*lower + edge[2]*grazing + sky[2]*upper + softLight[2]*sheen;
  // The tangent frame turns with the mesh, so the relief is lit from the same
  // direction even when the user turns the globe upside down.
  const strength = .56 + .19*vertex.light;
  vertex.lightU = strength * dot(key, ax, ay, az) / (Math.hypot(ax, ay, az) || 1);
  vertex.lightV = strength * dot(key, bx, by, bz) / (Math.hypot(bx, by, bz) || 1);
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

function sampleChannel(data, i, stride, u, v) {
  const j = i + stride;
  const top = data[i] + u * (data[i + 4] - data[i]);
  const bottom = data[j] + u * (data[j + 4] - data[j]);
  return (top + v * (bottom - top)) / 255;
}

function paintTriangle(a, b, c, pixels, size, levels, material) {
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
  // Allow for the convergence of meridians before choosing a mip level.
  // Only foreshortening at the horizon should blur the surface.
  const footprint = levels[0].width * levels[0].height * Math.max(a.radius, b.radius, c.radius)
    / (COLUMNS * ROWS * area);
  const level = Math.max(0, Math.min(levels.length - 1, Math.round(.5 * Math.log2(footprint))));
  const { data, width, height } = levels[level];
  const { base, grain, reliefTint, shadow } = material;
  // Texture coordinates, lighting coordinates, and contact pressure vary linearly within a triangle.
  const bStep = cy / area, cStep = -by / area;
  const radiusStep = (b.radius - a.radius) * bStep + (c.radius - a.radius) * cStep;
  const uStep = ((b.u - a.u) * bStep + (c.u - a.u) * cStep) * (width - 1);
  const vStep = ((b.v - a.v) * bStep + (c.v - a.v) * cStep) * (height - 1);
  const lightStep = (b.light - a.light) * bStep + (c.light - a.light) * cStep;
  const lightUStep = (b.lightU - a.lightU) * bStep + (c.lightU - a.lightU) * cStep;
  const lightVStep = (b.lightV - a.lightV) * bStep + (c.lightV - a.lightV) * cStep;
  const redStep = (b.red - a.red) * bStep + (c.red - a.red) * cStep;
  const greenStep = (b.green - a.green) * bStep + (c.green - a.green) * cStep;
  const blueStep = (b.blue - a.blue) * bStep + (c.blue - a.blue) * cStep;
  const reliefStep = (b.relief - a.relief) * bStep + (c.relief - a.relief) * cStep;
  for (let y = y1; y <= y2; y++) {
    const py = y + .5;
    const edgeA = top.x + (py - top.y) * longSlope;
    const edgeB = py < middle.y ? top.x + (py - top.y) * upperSlope
      : middle.x + (py - middle.y) * lowerSlope;
    const x1 = Math.max(0, Math.ceil(Math.min(edgeA, edgeB) - .5));
    const x2 = Math.min(size - 1, Math.floor(Math.max(edgeA, edgeB) - .5));
    const dx = x1 + .5 - a.x, dy = py - a.y;
    const wB = (dx * cy - dy * cx) / area, wC = (dy * bx - dx * by) / area;
    let radius = a.radius + (b.radius - a.radius) * wB + (c.radius - a.radius) * wC;
    let u = (a.u + (b.u - a.u) * wB + (c.u - a.u) * wC) * (width - 1);
    let v = (a.v + (b.v - a.v) * wB + (c.v - a.v) * wC) * (height - 1);
    let light = a.light + (b.light - a.light) * wB + (c.light - a.light) * wC;
    let lightU = a.lightU + (b.lightU - a.lightU) * wB + (c.lightU - a.lightU) * wC;
    let lightV = a.lightV + (b.lightV - a.lightV) * wB + (c.lightV - a.lightV) * wC;
    let red = a.red + (b.red - a.red) * wB + (c.red - a.red) * wC;
    let green = a.green + (b.green - a.green) * wB + (c.green - a.green) * wC;
    let blue = a.blue + (b.blue - a.blue) * wB + (c.blue - a.blue) * wC;
    let relief = a.relief + (b.relief - a.relief) * wB + (c.relief - a.relief) * wC;
    for (let x = x1; x <= x2; x++, u += uStep, v += vStep, radius += radiusStep, light += lightStep,
      lightU += lightUStep, lightV += lightVStep, relief += reliefStep,
      red += redStep, green += greenStep, blue += blueStep) {
      const longitude = u / Math.max(.00001, radius);
      const ix = Math.min(width - 2, Math.max(0, Math.floor(longitude)));
      const iy = Math.min(height - 2, Math.max(0, Math.floor(v)));
      const s = longitude - ix, t = v - iy;
      const src = (iy * width + ix) * 4;
      const dst = (y * size + x) * 4;
      const texR = sampleChannel(data, src, width*4, s, t);
      const texG = sampleChannel(data, src + 1, width*4, s, t);
      const texB = sampleChannel(data, src + 2, width*4, s, t);
      const sand = .299*texR + .587*texG + .114*texB;
      const variation = sand - .5;
      const slope = (texR - sand)*lightU + (texB - sand)*lightV;
      const pigmentR = (base[0] + grain[0]*variation) * (light + shadow[0]*(1 - light));
      const pigmentG = (base[1] + grain[1]*variation) * (light + shadow[1]*(1 - light));
      const pigmentB = (base[2] + grain[2]*variation) * (light + shadow[2]*(1 - light));
      const shade = 255 * (1 - Math.abs(relief)), highlight = 255 * Math.max(0, relief);
      pixels[dst] = shade * (pigmentR + red + reliefTint[0]*slope) + highlight;
      pixels[dst + 1] = shade * (pigmentG + green + reliefTint[1]*slope) + .89*highlight;
      pixels[dst + 2] = shade * (pigmentB + blue + reliefTint[2]*slope) + .80*highlight;
      pixels[dst + 3] = 255;
    }
  }
}

export function createGlobeFallback(canvas, image, project, material) {
  const ctx = canvas.getContext('2d');
  const sample = document.createElement('canvas');
  // Prefilter the fine grains once for the smaller software canvas.
  sample.width = image.naturalWidth / 2;
  sample.height = image.naturalHeight / 2;
  const sampler = sample.getContext('2d', { willReadFrequently: true });
  if (!ctx || !sampler) return null;
  sampler.drawImage(image, 0, 0, sample.width, sample.height);
  const levels = [sampler.getImageData(0, 0, sample.width, sample.height)];
  for (let w = sample.width / 2, h = sample.height / 2; w >= 128; w /= 2, h /= 2) {
    sampler.drawImage(sample, 0, 0, w*2, h*2, 0, 0, w, h);
    levels.push(sampler.getImageData(0, 0, w, h));
  }
  const vertices = sphereVertices();
  let frame;

  return (rotate, shape, size) => {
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
          vertices[row ? i - STRIDE : i], vertices[row < ROWS ? i + STRIDE : i], shape, material);
      }
    }
    for (let row = 0; row < ROWS; row++) {
      for (let col = 0; col < COLUMNS; col++) {
        const i = row * STRIDE + col, j = i + STRIDE;
        paintTriangle(vertices[i], vertices[i + 1], vertices[j], frame.data, size, levels, material);
        paintTriangle(vertices[j], vertices[i + 1], vertices[j + 1], frame.data, size, levels, material);
      }
    }
    ctx.putImageData(frame, 0, 0);
    return true;
  };
}

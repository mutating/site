// Keep the surface, its artwork, and the pins on the same projection when
// WebGL is unavailable. The CPU renderer uses a smaller mesh and pixel buffer.

function smooth(lo, hi, value) {
  const t = Math.min(1, Math.max(0, (value - lo) / (hi - lo)));
  return t*t*(3 - 2*t);
}

function dot(light, x, y, z) {
  return light[0]*x + light[1]*y + light[2]*z;
}

function lightVertex(vertex, point, along, across, material, basis) {
  const ax = along[0] - point[0], ay = along[1] - point[1], az = along[2] - point[2];
  const bx = across[0] - point[0], by = across[1] - point[1], bz = across[2] - point[2];
  let x = ay * bz - az * by, y = az * bx - ax * bz, z = ax * by - ay * bx;
  const length = Math.hypot(x, y, z);
  x /= length;
  y /= length;
  z /= length;
  // Express the deformed point and its normal in the globe's frame for
  // the same three grain projections used by the fragment shader.
  if (basis) {
    const { grainScale, grainShift } = material;
    vertex.gx = grainScale * dot(basis[0], point[0], point[1], point[2]) + vertex.mixing*grainShift[0];
    vertex.gy = grainScale * dot(basis[1], point[0], point[1], point[2]) + vertex.mixing*grainShift[1];
    vertex.gz = grainScale * dot(basis[2], point[0], point[1], point[2]) + vertex.mixing*grainShift[2];
    vertex.wx = dot(basis[0], x, y, z)**2;
    vertex.wy = dot(basis[1], x, y, z)**2;
  }
  const { key, bounce, edge, sky, softDirection, softLight } = material;
  vertex.light = smooth(-.79, 1.08, dot(key, x, y, z));
  const rim = (1 - Math.max(0, z)) * (1 - .75*smooth(.25, .85, -vertex.packing));
  const lower = smooth(.20, 1, .62*x + .78*y) * rim;
  const grazing = rim*rim*rim;
  const upper = Math.max(0, -y);
  const sheen = smooth(.73, 1, dot(softDirection, x, y, z)) ** 2;
  vertex.red = bounce[0]*lower + edge[0]*grazing + sky[0]*upper + softLight[0]*sheen;
  vertex.green = bounce[1]*lower + edge[1]*grazing + sky[1]*upper + softLight[1]*sheen;
  vertex.blue = bounce[2]*lower + edge[2]*grazing + sky[2]*upper + softLight[2]*sheen;
  // The tangent frame turns with the mesh, so the relief is lit from the same
  // direction even when the user turns the globe upside down.
  const strength = (.56 + .19*vertex.light) * smooth(0, material.polarFade, vertex.radius);
  vertex.lightU = strength * dot(key, ax, ay, az) / (Math.hypot(ax, ay, az) || 1);
  vertex.lightV = strength * dot(key, bx, by, bz) / (Math.hypot(bx, by, bz) || 1);
}

function sampleChannel(data, i, stride, u, v) {
  const j = i + stride;
  const top = data[i] + u * (data[i + 4] - data[i]);
  const bottom = data[j] + u * (data[j + 4] - data[j]);
  return (top + v * (bottom - top)) / 255;
}

function sampleGrain(tile, u, v) {
  const side = tile.width - 1;
  const x = u*side - .5, y = v*side - .5;
  const ix = Math.floor(x), iy = Math.floor(y);
  const i = ((iy & (side - 1)) * tile.width + (ix & (side - 1))) * 4;
  return sampleChannel(tile.data, i + 1, tile.width*4, x - ix, y - iy);
}

function sampleTint(level, u, v) {
  const { data, width, height } = level;
  const x = Math.min(width - 1, Math.max(0, u*width - .5));
  const y = Math.min(height - 1, Math.max(0, v*height - .5));
  const ix = Math.min(width - 2, Math.floor(x)), iy = Math.min(height - 2, Math.floor(y));
  return sampleChannel(data, (iy*width + ix)*4 + 1, width*4, x - ix, y - iy);
}

function paintTriangle(a, b, c, pixels, depth, size, levels, material, tile) {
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
  // Use the triangle's actual area in the radius-weighted texture coordinates.
  // The number of segments varies from one parallel to the next.
  const uvArea = (b.u - a.u)*(c.v - a.v) - (c.u - a.u)*(b.v - a.v);
  const footprint = levels[0].width * levels[0].height * uvArea / area;
  const level = Math.max(0, Math.min(levels.length - 1, Math.round(.5 * Math.log2(footprint))));
  const { data, width, height } = levels[level];
  const { base, grain, reliefTint, shadow, damp, saturation, occlusion } = material;
  const disturbed = a.mixing || b.mixing || c.mixing;
  // Texture coordinates, lighting coordinates, and compaction vary linearly within a triangle.
  const bStep = cy / area, cStep = -by / area;
  const zStep = (b.z - a.z) * bStep + (c.z - a.z) * cStep;
  const radiusStep = (b.radius - a.radius) * bStep + (c.radius - a.radius) * cStep;
  const uStep = ((b.u - a.u) * bStep + (c.u - a.u) * cStep) * (width - 1);
  const vStep = ((b.v - a.v) * bStep + (c.v - a.v) * cStep) * (height - 1);
  const lightStep = (b.light - a.light) * bStep + (c.light - a.light) * cStep;
  const lightUStep = (b.lightU - a.lightU) * bStep + (c.lightU - a.lightU) * cStep;
  const lightVStep = (b.lightV - a.lightV) * bStep + (c.lightV - a.lightV) * cStep;
  const redStep = (b.red - a.red) * bStep + (c.red - a.red) * cStep;
  const greenStep = (b.green - a.green) * bStep + (c.green - a.green) * cStep;
  const blueStep = (b.blue - a.blue) * bStep + (c.blue - a.blue) * cStep;
  const packingStep = (b.packing - a.packing) * bStep + (c.packing - a.packing) * cStep;
  for (let y = y1; y <= y2; y++) {
    const py = y + .5;
    const edgeA = top.x + (py - top.y) * longSlope;
    const edgeB = py < middle.y ? top.x + (py - top.y) * upperSlope
      : middle.x + (py - middle.y) * lowerSlope;
    const x1 = Math.max(0, Math.ceil(Math.min(edgeA, edgeB) - .5));
    const x2 = Math.min(size - 1, Math.floor(Math.max(edgeA, edgeB) - .5));
    const dx = x1 + .5 - a.x, dy = py - a.y;
    const wB = (dx * cy - dy * cx) / area, wC = (dy * bx - dx * by) / area;
    let z = a.z + (b.z - a.z) * wB + (c.z - a.z) * wC;
    let radius = a.radius + (b.radius - a.radius) * wB + (c.radius - a.radius) * wC;
    let u = (a.u + (b.u - a.u) * wB + (c.u - a.u) * wC) * (width - 1);
    let v = (a.v + (b.v - a.v) * wB + (c.v - a.v) * wC) * (height - 1);
    let light = a.light + (b.light - a.light) * wB + (c.light - a.light) * wC;
    let lightU = a.lightU + (b.lightU - a.lightU) * wB + (c.lightU - a.lightU) * wC;
    let lightV = a.lightV + (b.lightV - a.lightV) * wB + (c.lightV - a.lightV) * wC;
    let red = a.red + (b.red - a.red) * wB + (c.red - a.red) * wC;
    let green = a.green + (b.green - a.green) * wB + (c.green - a.green) * wC;
    let blue = a.blue + (b.blue - a.blue) * wB + (c.blue - a.blue) * wC;
    let packing = a.packing + (b.packing - a.packing) * wB + (c.packing - a.packing) * wC;
    for (let x = x1; x <= x2; x++, z += zStep, u += uStep, v += vStep, radius += radiusStep, light += lightStep,
      lightU += lightUStep, lightV += lightVStep, packing += packingStep,
      red += redStep, green += greenStep, blue += blueStep) {
      // The near wall can hide the floor of a deep print as the globe turns.
      const pixel = y * size + x;
      if (z <= depth[pixel]) continue;
      depth[pixel] = z;
      const longitude = u / Math.max(.00001, radius);
      const ix = Math.min(width - 2, Math.max(0, Math.floor(longitude)));
      const iy = Math.min(height - 2, Math.max(0, Math.floor(v)));
      const s = longitude - ix, t = v - iy;
      const src = (iy * width + ix) * 4;
      const dst = pixel * 4;
      const texR = sampleChannel(data, src, width*4, s, t);
      const texG = sampleChannel(data, src + 1, width*4, s, t);
      const texB = sampleChannel(data, src + 2, width*4, s, t);
      const sand = .299*texR + .587*texG + .114*texB;
      const packedSand = Math.max(0, Math.min(packing, saturation));
      const brightness = 255 / (1 + occlusion * Math.max(0, packing - packedSand));
      let variation = (sand - .5) * (1 - .48*packedSand);
      let slope = (texR - sand)*lightU + (texB - sand)*lightV;
      if (disturbed) {
        const wb = wB + (x - x1)*bStep, wc = wC + (x - x1)*cStep, wa = 1 - wb - wc;
        const stirred = smooth(0, material.fullMix, wa*a.mixing + wb*b.mixing + wc*c.mixing);
        const gx = wa*a.gx + wb*b.gx + wc*c.gx;
        const gy = wa*a.gy + wb*b.gy + wc*c.gy;
        const gz = wa*a.gz + wb*b.gz + wc*c.gz;
        const wx = wa*a.wx + wb*b.wx + wc*c.wx;
        const wy = wa*a.wy + wb*b.wy + wc*c.wy;
        const wz = 1 - wx - wy;
        const blended = wx*sampleGrain(tile, gy, gz) + wy*sampleGrain(tile, gz, gx) + wz*sampleGrain(tile, gx, gy);
        const background = sampleTint(levels[levels.length - 1], longitude / (width - 1), v / (height - 1));
        const tint = Math.min(material.maxTint, Math.max(0, (background - material.tintFloor)*material.tintGain));
        const exposed = smooth(0, material.fullExposure, wa*a.exposure + wb*b.exposure + wc*c.exposure);
        const clean = (blended - material.grainMean) / Math.sqrt(wx*wx + wy*wy + wz*wz)
          + material.grainMean + tint*(1 - exposed);
        variation = variation*(1 - stirred) + (clean - .5)*stirred;
        slope *= 1 - stirred;
      }
      const pigmentR = (base[0] + grain[0]*variation) * (light + shadow[0]*(1 - light));
      const pigmentG = (base[1] + grain[1]*variation) * (light + shadow[1]*(1 - light));
      const pigmentB = (base[2] + grain[2]*variation) * (light + shadow[2]*(1 - light));
      pixels[dst] = brightness * (1 - damp[0]*packedSand) * (pigmentR + red + reliefTint[0]*slope);
      pixels[dst + 1] = brightness * (1 - damp[1]*packedSand) * (pigmentG + green + reliefTint[1]*slope);
      pixels[dst + 2] = brightness * (1 - damp[2]*packedSand) * (pigmentB + blue + reliefTint[2]*slope);
      pixels[dst + 3] = 255;
    }
  }
}

export function createGlobeFallback(canvas, image, { uv, indices, project }, material) {
  const ctx = canvas.getContext('2d');
  const sample = document.createElement('canvas');
  // Prefilter the fine grains once for the smaller software canvas.
  sample.width = image.naturalWidth / 2;
  sample.height = image.naturalHeight / 2;
  const sampler = sample.getContext('2d', { willReadFrequently: true });
  if (!ctx || !sampler) return null;
  sampler.drawImage(image, 0, 0, sample.width, sample.height);
  // Include a one-pixel border for bilinear reads at the far edges.
  const [tx, ty, side] = material.tile;
  const tile = sampler.getImageData(tx/2, ty/2, side/2 + 1, side/2 + 1);
  const levels = [sampler.getImageData(0, 0, sample.width, sample.height)];
  for (let w = sample.width / 2, h = sample.height / 2; w >= 128; w /= 2, h /= 2) {
    sampler.drawImage(sample, 0, 0, w*2, h*2, 0, 0, w, h);
    levels.push(sampler.getImageData(0, 0, w, h));
  }
  const vertices = [];
  for (let i = 0; i < uv.length; i += 3) {
    vertices.push({ u: uv[i], v: uv[i + 1], radius: uv[i + 2] });
  }
  const mixing = new Float32Array(2 * vertices.length);
  let frame, depth;

  return (rotate, imprints, size) => {
    if (!frame || frame.width !== size) {
      canvas.width = canvas.height = size;
      frame = ctx.createImageData(size, size);
      depth = new Float32Array(size * size);
    }
    frame.data.fill(0);
    depth.fill(-Infinity);
    const pointAt = project(rotate, imprints, mixing);
    const basis = imprints.length ? [rotate([1, 0, 0]), rotate([0, 1, 0]), rotate([0, 0, 1])] : null;
    for (let i = 0; i < vertices.length; i++) {
      const vertex = vertices[i];
      const point = pointAt(3*i);
      vertex.packing = point[3];
      vertex.mixing = mixing[2*i];
      vertex.exposure = mixing[2*i + 1];
      vertex.x = size * (.5 + .42 * point[0]);
      vertex.y = size * (.5 + .42 * point[1]);
      vertex.z = point[2];
      lightVertex(vertex, point, pointAt(3*i + 1), pointAt(3*i + 2), material, basis);
    }
    for (let i = 0; i < indices.length; i += 3) {
      paintTriangle(vertices[indices[i]], vertices[indices[i + 1]], vertices[indices[i + 2]],
        frame.data, depth, size, levels, material, tile);
    }
    ctx.putImageData(frame, 0, 0);
    return true;
  };
}

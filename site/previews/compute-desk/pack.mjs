// Pack the transparent Cycles passes without resampling or changing their pivots.
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { chromium } from 'playwright';

const source = resolve(process.argv[2]);
const out = join(import.meta.dirname, '../../themes/mutating/static/compute-studio');
mkdirSync(out, { recursive: true });
function encode(name, quality) {
  execFileSync('cwebp', [
    '-quiet',
    '-q',
    String(quality),
    '-alpha_q',
    '98',
    '-m',
    '5',
    join(source, name + '.png'),
    '-o',
    join(out, name + '.webp'),
  ]);
}
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  const mark = readFileSync(join(import.meta.dirname, '../compute-actions/mark.svg'), 'utf8');
  const manifest = { mark: mark.match(/<path d="([^"]+)"/)[1] };
  for (const [name, count, top] of [
    ['head', 250, 159],
    ['walk', 55, 291],
    ['pose', 92, 271],
  ]) {
    const files = Array.from({ length: count }, (_, i) =>
      join(source, name + '-' + String(i).padStart(3, '0') + '.png'),
    );
    const { url, rects } = await page.evaluate(
      async (urls) => {
        const canvas = document.createElement('canvas');
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        const crops = [];
        for (const [index, src] of urls.entries()) {
          const img = new Image();
          img.src = src;
          await img.decode();
          const w = (canvas.width = img.width),
            h = (canvas.height = img.height);
          ctx.drawImage(img, 0, 0);
          const rgba = ctx.getImageData(0, 0, w, h).data;
          let x0 = w,
            y0 = h,
            x1 = 0,
            y1 = 0;
          for (let y = 0; y < h; y++)
            for (let x = 0; x < w; x++) {
              if (rgba[(y * w + x) * 4 + 3] < 4) continue;
              x0 = Math.min(x0, x);
              x1 = Math.max(x1, x);
              y0 = Math.min(y0, y);
              y1 = Math.max(y1, y);
            }
          if (Math.min(x0, y0, w - 1 - x1, h - 1 - y1) < 2) throw Error('Clipped tile ' + index);
          crops.push({ index, img, x0: x0 - 2, y0: y0 - 2, w: x1 - x0 + 5, h: y1 - y0 + 5 });
        }
        crops.sort((a, b) => b.h - a.h);
        let x = 0,
          y = 0,
          height = 0,
          maxWidth = 0;
        for (const c of crops) {
          if (x + c.w > 2048) {
            x = 0;
            y = height + 2;
          }
          c.x = x;
          c.y = y;
          height = Math.max(height, y + c.h);
          x += c.w + 2;
          maxWidth = Math.max(maxWidth, x);
        }
        canvas.width = maxWidth;
        canvas.height = height;
        const rects = [];
        for (const c of crops) {
          ctx.drawImage(c.img, c.x0, c.y0, c.w, c.h, c.x, c.y, c.w, c.h);
          rects[c.index] = [c.x, c.y, c.w, c.h, c.x0 - c.img.width / 2, c.y0];
        }
        return { rects, url: canvas.toDataURL() };
      },
      files.map((file) => 'data:image/png;base64,' + readFileSync(file).toString('base64')),
    );
    writeFileSync(join(source, name + '.png'), Buffer.from(url.split(',')[1], 'base64'));
    encode(name, name === 'head' ? 90 : 87);
    const points = JSON.parse(readFileSync(join(source, name + '.json'), 'utf8'));
    manifest[name] = rects.map(([x, y, w, h, l, t], i) => ({ rect: [x, y, w, h, l, t - top], ...points[i] }));
    console.log(name, rects.length);
  }
  encode('room', 91);
  // Use the actual renderer for the static fallback. Its first pose, lights
  // and the aspect ratio of the brand mark must match the live canvas.
  const images = Object.fromEntries(
    ['pose', 'walk', 'head', 'room'].map((name) => [
      name,
      'data:image/webp;base64,' + readFileSync(join(out, name + '.webp')).toString('base64'),
    ]),
  );
  const code = readFileSync(
    join(import.meta.dirname, '../../themes/mutating/assets/js/compute-studio-render.js'),
    'utf8',
  );
  await page.addScriptTag({ content: code.replaceAll('export ', '') });
  const poster = await page.evaluate(
    async ({ images, frames }) => {
      const assets = { frames };
      await Promise.all(
        Object.entries(images).map(async ([name, src]) => {
          const img = new Image();
          img.src = src;
          await img.decode();
          assets[name] = img;
        }),
      );
      const canvas = document.createElement('canvas');
      canvas.width = assets.room.width;
      canvas.height = assets.room.height;
      createRenderer(
        canvas,
        assets,
      )({
        side: 0,
        time: [stroke * 1.5, 0],
        elapsed: null,
        levels: [0, 1],
        look: { yaw: 0, pitch: 0 },
        nod: 0,
      });
      return canvas.toDataURL();
    },
    { images, frames: manifest },
  );
  writeFileSync(join(source, 'poster.png'), Buffer.from(poster.split(',')[1], 'base64'));
  encode('poster', 90);
  writeFileSync(
    join(import.meta.dirname, '../../themes/mutating/assets/js/compute-studio-frames.json'),
    JSON.stringify(manifest) + '\n',
  );
} finally {
  await browser.close();
}

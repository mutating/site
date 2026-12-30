// Use the fonts, styles and Russian copy of a local Hugo build in both previews.
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

export const root = import.meta.dirname;
export const site = resolve(process.argv[2] || join(root, '../../public'));
export const read = (name, dir = root) => readFileSync(join(dir, name), 'utf8');
export const uri = (name, dir = site, type = 'image/webp') =>
  `data:${type};base64,${readFileSync(join(dir, name)).toString('base64')}`;

const html = read('ru/products/compute/index.html', site);
export const css = html
  .match(/<link\b[^>]*rel="?stylesheet"?[^>]*>/gi)
  .filter((tag) => tag.includes('/css/'))
  .map((tag) => read(tag.match(/href="?([^" >]+)/)[1], site))
  .join('\n')
  .replace(/url\(["']?(\/fonts\/[^"')]+)["']?\)/g, (_, name) => `url(${uri(name, site, 'font/woff2')})`);
export const section = html.match(/<section [^>]*id="?resources\b[^>]*>[\s\S]*?<\/section>/)[0];

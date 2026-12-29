// Package the interactive comparisons, styles, local fonts and real thumbnails for file://.
import { join, parse } from 'node:path';
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
const [root, out] = process.argv.slice(2);
const get = (file) => readFileSync(join(root, file), 'utf8');
const embed = (file, mime) => 'data:' + mime + ';base64,' + readFileSync(join(root, file)).toString('base64');
const pictures = {};
for (const folder of ['art', 'thumbs']) {
  for (const file of readdirSync(join(root, 'idle', folder))) {
    if (file.endsWith('.webp'))
      pictures[folder + '/' + parse(file).name] = embed('idle/' + folder + '/' + file, 'image/webp');
  }
}
if (Object.keys(pictures).filter((k) => k.startsWith('thumbs/')).length !== 120)
  throw Error('Run thumbs.mjs before packaging.');
const html = get('idle/index.html')
  .replace(/<link rel="stylesheet" href="([^"]+)"[^>]*>/g, (_, file) => {
    const css = get(file).replace(
      /url\((\/fonts\/[^)]+\.woff2)\)/g,
      (_, font) => 'url(' + embed(font, 'font/woff2') + ')',
    );
    return '<style>' + css + '</style>';
  })
  .replace('</main>', () => '</main><script>window.bundledIdle=' + JSON.stringify(pictures) + '</script>')
  .replace(/<script defer src="([^"]+)"><\/script>/g, (_, file) => '<script>' + get(file) + '</script>');
writeFileSync(out, html);

// Build a standalone copy of the live section without hosting images or modules.
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { root, read, css, section, uri } from './landing.mjs';

const out = resolve(process.argv[3] || join(root, 'dist/interactive'));
const source = (file) => read('../../themes/mutating/assets/js/compute-' + file);
const data = Object.fromEntries(
  ['pose', 'head', 'walk', 'room'].map((name) => [name, uri('compute-studio/' + name + '.webp')]),
);
const render = source('studio-render.js').replaceAll('export ', '');
const controls = source('studio.js')
  .replace(/^import .*;/gm, '')
  .replace('export function initStudio', 'function initStudio')
  .replace("path + name + '.webp'", 'embedded[name]');
const examples = source('examples.js');
const init = examples.slice(
  examples.indexOf('function initResources'),
  examples.indexOf('function initOffice'),
);
const live = section.replace(
  /src="?\/compute-studio\/poster\.webp"?/,
  'src="' + uri('compute-studio/poster.webp') + '"',
);
const page = `<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Нагрузка и простой · Mutating Compute</title>
<style>${css}
body.compute-page { display: grid; align-items: center; min-height: 100svh; }
main.compute { width: 100%; min-width: 0; }
#resources { margin-block: clamp(24px, 4vw, 72px); }
</style></head>
<body class="compute-page">
<main class="compute">${live}</main>
<script>
const embedded = ${JSON.stringify(data)};
const frames = ${source('studio-frames.json')};
const {createRenderer, displays, duration, stroke} = (() => {
  ${render}
  return {createRenderer, displays, duration, stroke};
})();
${controls}
${init}
document.querySelector('.compute-step').textContent = '03';
initResources(document.querySelector('#resources'), matchMedia('(prefers-reduced-motion: reduce)'));
</script></body></html>`;
mkdirSync(out, { recursive: true });
writeFileSync(join(out, 'index.html'), page);
console.log(join(out, 'index.html'));

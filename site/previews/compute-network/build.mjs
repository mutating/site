// Run after npm run build:site. The output also works offline via file://.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { build } from 'vite';

const here = import.meta.dirname;
const site = resolve(process.argv[2] || join(here, '../../public'));
const out = resolve(process.argv[3] || join(here, 'dist'));
const read = (path, root = here) => readFileSync(join(root, path), 'utf8');
const inline = (path, type, root = site) =>
  `data:${type};base64,${readFileSync(join(root, path)).toString('base64')}`;

const html = read('ru/products/compute/index.html', site);
const css = html.match(/<link\b[^>]*rel="?stylesheet"?[^>]*>/gi)
  .filter(tag => tag.includes('/css/'))
  .map(tag => read(tag.match(/href="?([^" >]+)/)[1], site))
  .join('\n')
  .replace(/url\(["']?(\/fonts\/[^"')]+)["']?\)/g, (_, path) => `url(${inline(path, 'font/woff2')})`);

const section = html.match(/<section [^>]*id="?network\b[^>]*>[\s\S]*?<\/section>/)[0]
  .replace(/src="?(\/compute-network-[\w-]+\.webp)"?/g, (_, path) =>
    path.endsWith('-python.webp') ? 'data-python' : `src="${inline(path, 'image/webp')}"`)
  .replace(/href="?#download"?/, 'href="https://mutating.tech/ru/products/compute/#download" target="_blank" rel="noopener"')
  .replaceAll(/loading="?lazy"?/g, 'loading="eager"');
const dialog = html.match(/<dialog class="?compute-actions-dialog\b[\s\S]*?<\/dialog>/)[0];
const images = Array.from({length: 10}, (_, i) =>
  inline(`art/python-${String(i + 1).padStart(2, '0')}.webp`, 'image/webp', here));
const bundle = await build({
  configFile: false,
  build: { write: false, lib: { entry: join(here, 'gallery.js'), name: 'NetworkGallery', formats: ['iife'] } }
});
const code = bundle[0].output[0].code;
const page = `<!doctype html>
<html lang="ru" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Как это работает · Mutating Compute</title>
<style>${css}
${read('gallery.css')}
${read('indicators.css')}</style>
</head>
<body class="compute-page">
<header class="tools">
  <div class="tools-bar">
    <strong><span aria-hidden="true">✳</span> Mutating Compute</strong>
    <nav aria-label="Варианты">
      <button data-view="cues">Индикация <b></b></button>
      <button data-view="icons">Python <b></b></button>
      <button data-view="live">Вся секция</button>
    </nav>
    <button id="theme" aria-label="Сменить тему" title="Сменить тему">◐</button>
    <button id="copy">Скопировать выбор</button>
  </div>
  <div class="settings" hidden>
    <select aria-label="Индикация" id="cue"></select>
    <select aria-label="Значок Python" id="icon"></select>
    <button id="phone" aria-pressed="false">Телефон</button>
  </div>
</header>
<main>
  <div id="cues" class="sheet">
    <h1>Как показать, что пункт открывает карточку?</h1>
    <p>Нажмите на вариант, чтобы увидеть его в секции. Значок Python меняется отдельно.</p>
    <div class="options"></div>
  </div>
  <div id="icons" class="sheet" hidden>
    <h1>Значок для «Команд из Python»</h1>
    <p>Нажмите на значок, чтобы увидеть его в секции рядом с GitHub Actions и pytest.</p>
    <div class="options"></div>
  </div>
  <div id="live" class="compute" hidden>${section}</div>
</main>
${dialog}
<script id="images" type="application/json">${JSON.stringify(images)}</script>
<script>${code}</script>
</body></html>`;
mkdirSync(out, {recursive:true});
writeFileSync(join(out, 'index.html'), page);
console.log(join(out, 'index.html'));

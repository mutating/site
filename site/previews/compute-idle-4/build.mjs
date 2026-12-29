// Run only against an isolated Hugo development build. No production template changes.
import { mkdirSync, cpSync, writeFileSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const output = resolve(process.argv[2]);
const here = fileURLToPath(new URL('.', import.meta.url));
const dir = join(output, 'idle');
mkdirSync(dir, { recursive: true });
const copy = ['art', 'copy.js', 'section.js', 'section.css', 'gallery.css', 'gallery.js'];
for (const f of copy) cpSync(join(here, f), join(dir, f), { recursive: true });
const styles = copy
  .filter((f) => f.endsWith('.css'))
  .map((f) => `<link rel="stylesheet" href="/idle/${f}">`)
  .join('');
const scripts = copy
  .filter((f) => f.endsWith('.js'))
  .map((f) => `<script defer src="/idle/${f}"></script>`)
  .join('');
for (const language of ['ru', 'en']) {
  const dest = join(output, language === 'ru' ? 'ru' : '', 'products/compute/index.html');
  let html = readFileSync(dest, 'utf8');
  if (!html.includes('/idle/gallery.js')) {
    html = html
      .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, (s) =>
        /tmc-language-choice|yandex|ym\(\d+|gtag\(/i.test(s) ? '' : s,
      )
      .replace('</head>', `<meta name="robots" content="noindex">${styles}</head>`)
      .replace('</body>', scripts + '</body>');
    writeFileSync(dest, html);
  }
  if (language === 'ru') {
    const base = html.match(/<link\b[^>]*href="\/css\/[^"]+\.css"[^>]*>/g).join('');
    writeFileSync(
      join(dir, 'index.html'),
      `<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
   <title>Mutating Compute · Нагрузка при работе</title>${base}${styles}</head>
   <body class="compute-page id-gallery"><div id="id-nav"></div><main class="compute"><div id="id-list"></div>
   <section class="section-shell" id="resources" aria-labelledby="control-title"></section></main>${scripts}</body></html>`,
    );
  }
}

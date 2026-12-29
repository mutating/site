// Run after Hugo. Use a separate destination so no demo can be deployed by mistake.
import { readFileSync, writeFileSync, cpSync, mkdirSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(process.argv[2]);
const path = fileURLToPath(new URL('.', import.meta.url));
const out = join(root, 'idle');
mkdirSync(out, { recursive: true });
for (const file of ['art', 'ideas.js', 'demo.js', 'demo.css', 'gallery.js', 'gallery.css']) {
  cpSync(join(path, file), join(out, file), { recursive: true });
}
const inject = `<meta name="robots" content="noindex"><link rel="stylesheet" href="/idle/demo.css">
<link rel="stylesheet" href="/idle/gallery.css">
<script defer src="/idle/ideas.js"></script><script defer src="/idle/demo.js"></script><script defer src="/idle/gallery.js"></script>`;
for (const prefix of ['ru/', '']) {
  const page = join(root, prefix + 'products/compute/index.html');
  let html = readFileSync(page, 'utf8');
  if (!html.includes('/idle/gallery.js')) {
    html = html
      .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, (t) =>
        /tmc-language-choice|yandex|ym\(\d+|gtag\(/i.test(t) ? '' : t,
      )
      .replace('</body>', inject + '</body>');
    writeFileSync(page, html);
  }
  if (prefix) {
    const skin = html.match(/<link\b[^>]*href="\/css\/[^"]+.css"[^>]*>/g).join('\n');
    writeFileSync(
      join(out, 'index.html'),
      `<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mutating Compute · Режим простоя</title>${skin}${inject}</head>
<body class="compute-page id-gallery"><div id="id-nav"></div><main class="compute"><div id="id-list"></div>
<section class="section-shell" id="resources" aria-labelledby="control-title"></section></main></body></html>`,
    );
  }
}

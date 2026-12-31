// Assemble the original comparison gallery with the current landing page styles.
import { mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { root, read, css, section, uri } from './landing.mjs';

const out = resolve(process.argv[3] || join(root, 'dist'));
const comparison = section.replace(
  /(<button class="?compute-control__help\b[\s\S]*?<\/button>)[\s\S]*?(?=<dialog\b)/,
  (_, help) => read('comparison.html') + help + '</div>',
);
const art = Array.from({ length: 41 }, (_, i) => Object.fromEntries(['work', 'idle'].map(state => [
  state, i === 0 ? uri(`compute-desk-${state}.webp`) : uri(`art/${String(i).padStart(2,'0')}-${state}.webp`, root),
])));
const page = read('index.html')
  .replace('/* LANDING */', () => css)
  .replace('/* GALLERY */', () => read('gallery.css'))
  .replace('<!-- MARK -->', () => read('../compute-actions/mark.svg').replace('fill="black"', 'fill="currentColor"'))
  .replace('<!-- SECTION -->', () => comparison)
  .replace('/* ART */', () => JSON.stringify(art))
  .replace('/* CONTROLS */', () => read('gallery.js'))
  .replaceAll(/data-ref="([\w-]+)"/g, (_, name) => `src="${uri('compute-' + name + '.webp')}"`);
mkdirSync(out, { recursive:true });
writeFileSync(join(out, 'index.html'), page);
console.log(join(out, 'index.html'));

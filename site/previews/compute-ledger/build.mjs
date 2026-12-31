// One offline page. Reuse the published styles, calculator markup, and pricing logic.
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { site, read, css, uri } from '../compute-desk/landing.mjs';

const dir = import.meta.dirname;
const dest = resolve(process.argv[3] || join(dir, 'dist'));
const file = name => read(name, dir);
const devices = [];
const section = read('ru/products/compute/index.html', site)
  .match(/<section [^>]*id="?calculator\b[^>]*>[\s\S]*?<\/section>/)[0]
  .replace(/ hidden(?=>)/, '')
  .replace(/<img\b[^>]*\/compute-ledger\/([\w-]+)\.webp[^>]*>/g, (_, name) => {
    devices.push(name);
    return '';
  })
  .replace(/(<span class="?compute-step"?>)<\/span>/, (_, open) => open + '05</span>');
const source = file('../../themes/mutating/assets/js/compute-examples.js');
const calculator = source.slice(source.indexOf('function initEstimate'), source.indexOf('export function initComputeExamples'));
const art = ['lamp','server','mark','chip','key','branch-2','branch-7','branch-12'];
const media = [
  ...[...new Set(devices)].map(name => '--'+name+':url("'+uri('compute-ledger/'+name+'.webp')+'")'),
  ...art.map(name => '--'+name+':url("'+uri('art/'+name+'.webp',dir)+'")'),
].join(';');
const globe = uri('compute-globe-fine-sand.webp');
const ticket = uri('ticket.svg',dir,'image/svg+xml');
const sign = file('../compute-actions/mark.svg').replace('fill="black"','fill="currentColor"');
const html = file('index.html')
  .replace('<!-- LOGO -->', () => sign)
  .replace('/* STYLES */', () => [css,':root{'+media+';--globe:url("'+globe+'");--ticket:url("'+ticket+'")}', file('variants.css'), file('gallery.css')].join('\n'))
  .replace('<!-- CALCULATOR -->', () => section)
  .replace('/* SCRIPT */', () => calculator + 'const devices = ' + JSON.stringify(devices) + ';\n' + file('gallery.js'));
mkdirSync(dest,{recursive:true});
writeFileSync(join(dest,'index.html'),html);
console.log(join(dest,'index.html'));

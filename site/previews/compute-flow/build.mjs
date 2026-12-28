// node build.mjs <Hugo site output> <preview directory>
import {readFileSync as read, writeFileSync as write, cpSync, mkdirSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {designs,icon,section,num} from './designs.mjs';
const here=dirname(fileURLToPath(import.meta.url));
const site=resolve(process.argv[2]||'../../public');
const out=resolve(process.argv[3]||'dist');
mkdirSync(out,{recursive:true});
for(const name of ['art','review.css','review.js'])cpSync(join(here,name),join(out,name),{recursive:true});
for(const ext of ['css','js']){
  write(join(out,'flow.'+ext),['flow','more','study','mix','interiors','workrooms'].map(name=>read(join(here,name+'.'+ext),'utf8')).join('\n'));
}
cpSync(join(site,'fonts'),join(out,'fonts'),{recursive:true});
const tokens=read(join(here,'../../themes/mutating/assets/css/site.css'),'utf8').split('\n* {')[0].split('\n*,')[0].split('\nhtml {')[0].replaceAll('url("/fonts/','url("fonts/');
write(join(out,'tokens.css'),tokens);
// The comparison is a Russian snapshot. Leave the visitor's actual site language
// alone, and prevent the site's language bootstrap from navigating the iframe.
const landing=read(join(site,'ru/products/compute/index.html'),'utf8')
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,tag=>
    tag.includes('tmc-language-choice') && tag.includes('location.replace(')
      ? '<script>document.documentElement.dataset.language=document.documentElement.lang</script>'
      : tag);
if(landing.includes('window.location.replace(target.href)'))throw Error('Unexpected language redirect in preview');
// A browser with the previous ten designs in cache must never apply their
// stylesheet or script to a new section. Use the same revision inside the frame.
const hash=createHash('sha256').update(landing);
for(const file of ['review.js','review.css','flow.js','flow.css','tokens.css'])hash.update(read(join(out,file)));
for(const file of ['build.mjs','designs.mjs','more.mjs','study.mjs','mix.mjs','interiors.mjs','workrooms.mjs'])hash.update(read(join(here,file)));
const revision=hash.digest('hex').slice(0,16);
const put=(file,html)=>write(join(out,file),html.replace(
  /((?:href|src)="(?:review|flow|tokens)\.(?:css|js))"/g, '$1?v='+revision+'"'
));
const theme=`<script>document.documentElement.dataset.theme=new URLSearchParams(location.search).get("theme")==="light"?"light":"dark"</script>`;
const head=title=>`<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title} · Mutating Compute</title><link rel="stylesheet" href="tokens.css"><link rel="stylesheet" href="review.css">${theme}`;
const js=`<script src="flow.js"></script><script>window.addEventListener("keydown",e=>{if(parent===window||e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||e.target.closest('input,textarea,[contenteditable],select'))return;if(e.key==='ArrowLeft'||e.key==='ArrowRight'||e.key==='Escape'){parent.postMessage({flowAxis:e.key},'*');e.preventDefault()}});</script>`;
const target=/<section [^>]*id="network"[^>]*>[\s\S]*?<\/section>/;
if(!target.test(landing))throw Error('Missing #network in the local Hugo build');
const title='Как это работает';
for(let i=1;i<=designs.length;i++){
 const n=num(i);
 put(n+'.html',head(n+' · '+designs[i-1])+`<link rel="stylesheet" href="flow.css"></head><body class="compute-page isolated"><main>${section(i)}</main>${js}</body></html>`);
 const context=landing.replace(target,()=>section(i,true)).replace('</head>',`<link rel="stylesheet" href="flow.css">${theme}</head>`).replace('</body>',js+'</body>');
 put(n+'-page.html',context);
}
put('index.html',head(designs.length+' вариантов · '+title)+`</head>
<body class="compute-page review">
  <header class="r-nav">
    <div class="r-label">${icon('star')}<b data-label>Пульт</b></div>
    <nav aria-label="Варианты"><select aria-label="Десятка вариантов" data-series><option value="0">01–10</option><option value="1">11–20</option><option value="2">21–30</option><option value="3">31–40</option><option value="4">41–50</option><option value="5" selected>51–60</option></select>${designs.map((name,i)=>`<a href="#${num(i+1)}" data-n="${num(i+1)}" data-title="${name}" title="${num(i+1)} · ${name}">${num(i+1)}</a>`).join('')}</nav>
    <div class="r-tools">
      <button data-reference title="Сравнить с оригиналом">${icon('swap')}<b>№18</b></button>
      <button data-compare="21">№21</button>
      <button data-compare="25">№25</button>
      <button data-compare="49">№49</button>
      <button data-all title="Обзор всех вариантов" aria-label="Показать все варианты">${icon('grid')}<span>Обзор</span></button>
      <button data-context title="Посмотреть между другими секциями" aria-label="На лендинге">${icon('site')}<span>На лендинге</span></button>
      <button data-theme-switch aria-label="Сменить тему" title="Сменить тему">${icon('theme')}</button>
    </div>
  </header>
  <main>
    <div class="r-overview" hidden><div class="r-overview-heading"><h1>Как это работает<span>.</span></h1><p><span data-count></span> · Mutating Compute</p>
      <div class="r-filter" role="group" aria-label="Серия"><a href="#works">51–60</a><a href="#lofts">41–50</a><a href="#mix">31–40</a><a href="#refine">21–30</a><a href="#new">11–20</a><a href="#old">01–10</a><a href="#all">Все ${designs.length}</a></div></div>
      <div class="r-tiles">${designs.map((name,i)=>`<a href="#${num(i+1)}"><div><img data-thumb="${num(i+1)}" alt=""></div><b><small>${num(i+1)}</small>${name}${icon('arrow')}</b></a>`).join('')}</div>
    </div>
    <iframe title="Предпросмотр секции" allow="fullscreen"></iframe>
  </main>
  <script src="review.js"></script>
</body></html>`);
console.log(`${designs.length} variants, isolated and in context · ${out}`);

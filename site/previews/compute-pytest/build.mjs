// node build.mjs <Hugo public directory> <gallery output directory>
import {readFileSync as read,writeFileSync as write,copyFileSync,mkdirSync} from 'node:fs';
import {resolve,join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {svg} from '../compute-python/cards.mjs';
import {designs,card,images} from './cards.mjs';

const here=dirname(fileURLToPath(import.meta.url));
const site=resolve(process.argv[2]||'../../public'),out=resolve(process.argv[3]||'dist');
const file=f=>read(join(here,f),'utf8');
const num=n=>String(n).padStart(2,'0');
const scriptModule=name=>file('../../themes/mutating/assets/js/'+name+'.js').replace(/^import .*$/gm,'').replace(/^export /gm,'');
const controller=['clipboard','compute-network','compute-python'].map(scriptModule).join('\n');
const styles=html=>html.match(/<link\b[^>]*rel="?stylesheet"?[^>]*>/gi).filter(tag=>tag.includes('/css/')).join('');
const landing=lang=>read(join(site,lang==='ru'?'ru':'','products/compute/index.html'),'utf8')
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,tag=>
    tag.includes('tmc-language-choice') && tag.includes('location.replace(')
      ? '<script>document.documentElement.dataset.language=document.documentElement.lang</script>'
      : /yandex|ym\(\d+|gtag\(/i.test(tag)?'':tag);
const pages={en:landing('en'),ru:landing('ru')};
mkdirSync(join(out,'art'),{recursive:true});
for(const a of images)copyFileSync(join(here,'../compute-flow/art',a+'.webp'),join(out,'art',a+'.webp'));
const files={
  'network.js':controller+'\nfor (const init of [initComputeNetwork,initComputePython]) init(document,matchMedia("(prefers-reduced-motion: reduce)"));',
  'test_total.py':file('example.py'),
  'cards.js':file('cards.js'),'cards.css':file('cards.css'),'gallery.js':file('gallery.js'),
  'gallery.css':file('../compute-details/gallery.css')+file('../compute-python/gallery.css')+file('gallery.css')
};
const version=createHash('sha256').update(pages.en+pages.ru+file('build.mjs')+file('cards.mjs')+Object.values(files).join('')).digest('hex').slice(0,12);
for(const [f,content] of Object.entries(files))write(join(out,f),content);
const put=(name,html)=>write(join(out,name),html.replaceAll('VERSION',version));
const theme=`<script>document.documentElement.dataset.theme=new URLSearchParams(location.search).get("theme")==="light"?"light":"dark"</script>`;
const header=(lang,name)=>`<!doctype html><html lang="${lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>${name} · Mutating Compute</title>${styles(pages[lang])}${theme}`;
const css='<link rel="stylesheet" href="cards.css?v=VERSION"><script>document.documentElement.classList.add("pt-boot")</script>';
const script='<script src="cards.js?v=VERSION"></script>';
for(const [lang,html] of Object.entries(pages)){
  const original=html.match(/<section [^>]*id=["']?network\b[^>]*>[\s\S]*?<\/section>/)?.[0];
  const old=original?.match(/<div class="?compute-network__detail"? id="?network-pytest\b[\s\S]*?<\/div>\s*(?=<\/div>\s*<div class="?compute-network__guide)/)?.[0];
  const close=old?.match(/<button class="?compute-network__close\b[^>]*>[\s\S]*?<\/button>/)?.[0];
  if(!close||!original.includes('compute-sdk__heading'))throw Error('Build the current Compute landing first.');
  for(const [i,[name]] of designs.entries()){
    const id=lang+'-'+num(i+1);
    const label=lang==='ru'?'Тесты из pytest':'Tests with pytest';
    const detail=original.replace(old,()=>`<div id="network-pytest" class="pt-face" role="region" aria-label="${label}" inert>${card(i+1,lang,close)}</div>`);
    const short=lang==='ru'
      ? 'Плагин throngtest распределит тесты между свободными устройствами и вернёт один отчёт pytest.'
      : 'The throngtest plugin splits tests across idle devices and returns one pytest report.';
    const section=detail.replace(/(aria-controls="?network-pytest"?[^>]*>[^<]*<\/button><\/h3><p>)[^<]*/,(_,start)=>start+short);
    const single=section.replace(/href="?#[Dd]ownload"?/,`href="/${lang==='ru'?'ru/':''}products/compute/#download" target="_top"`).replaceAll(/loading="?lazy"?/g,'loading="eager"');
    put(id+'.html',header(lang,name)+css+`</head><body class="compute-page p-isolated"><main class="compute">${single}</main><script src="network.js?v=VERSION"></script>${script}</body></html>`);
    put(id+'-page.html',html.replace(original,()=>section).replace('</head>',theme+css+'</head>').replace('</body>',script+'</body>'));
  }
}
put('index.html',header('ru','pytest × throngtest')+`<link rel="stylesheet" href="gallery.css?v=VERSION"></head>
<body class="compute-page g-gallery">
 <header class="g-bar">
  <strong>${svg('star')}<span id="g-name">Mutating Compute</span></strong>
  <nav aria-label="Варианты">${designs.map(([label],i)=>`<a data-variant="${num(i+1)}" href="#${num(i+1)}" title="${label}" aria-label="${i+1}. ${label}">${num(i+1)}</a>`).join('')}</nav>
  <div class="g-tools">
   <button data-grid title="Обзор" aria-label="Обзор">${svg('list')}<span>Обзор</span></button>
   <button data-page aria-label="На лендинге" title="На лендинге">${svg('page')}<span>На лендинге</span></button>
   <button data-lang aria-label="Сменить язык примеров" title="Сменить язык примеров">RU</button>
   <button data-theme-btn title="Сменить тему" aria-label="Сменить тему">${svg('sun')}</button>
  </div>
 </header>
 <main class="g-main">
 <div class="g-overview">
  <div class="g-intro">
   <div><span>Mutating Compute &nbsp; / &nbsp; <span id="g-round">01–10</span></span><h1><span id="g-title">Тесты из pytest</span><span>.</span></h1>
    <p id="g-description">Один пример из 12 тестов, десять способов показать работу throngtest. Переключите место запуска или откройте макет на лендинге.</p></div>
   <div class="g-settings">
     <div class="g-topics" data-modes><b>Место запуска</b><div><button data-where="local">Локально</button><button data-where="cluster">Кластер</button></div></div>
     <div class="g-topics"><b>Язык примеров</b><div><button data-preview="en">English</button><button data-preview="ru">Русский</button></div></div>
   </div>
  </div>
  <div class="g-resources"><a href="test_total.py" download>↓ &nbsp; Скачать test_total.py</a><a href="https://github.com/mutating/throngtest" target="_blank" rel="noopener noreferrer">throngtest на GitHub ↗</a><span>Листать &nbsp; ← &nbsp; →</span></div>
  <div class="g-cards">${designs.map(([name,caption],i)=>`<a href="#${num(i+1)}" class="g-card"><div class="g-picture"><img alt="" data-shot="${num(i+1)}"></div><div class="g-info"><span>${num(i+1)}</span><div><h2>${name}</h2><p>${caption}</p></div>${svg('arrow')}</div></a>`).join('')}</div>
 </div>
 <iframe title="Секция «Как это работает»" hidden></iframe>
 </main>
 <script src="gallery.js?v=VERSION"></script>
</body></html>`);
console.log('10 variants × 2 languages × 2 contexts in '+out+' · '+version);

// node build.mjs <Hugo public directory> <gallery output directory>
import {readFileSync as read,writeFileSync as write,copyFileSync,mkdirSync} from 'node:fs';
import {resolve,join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {designs as originals,card,svg} from './cards.mjs';
import {sdkDesigns,sdkCard,sdkArt} from './sdk.mjs';
const designs=[...originals,...sdkDesigns];

const here=dirname(fileURLToPath(import.meta.url));
const site=resolve(process.argv[2]||'../../public'),out=resolve(process.argv[3]||'dist');
const file=f=>read(join(here,f),'utf8');
const num=n=>String(n).padStart(2,'0');
const controller=file('../../themes/mutating/assets/js/compute-network.js').replace('export function','function');
const styles=html=>html.match(/<link\b[^>]*rel="?stylesheet"?[^>]*>/gi).filter(tag=>tag.includes('/css/')).join('');
const landing=lang=>read(join(site,lang==='ru'?'ru':'','products/compute/index.html'),'utf8')
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,tag=>
    tag.includes('tmc-language-choice') && tag.includes('location.replace(')
      ? '<script>document.documentElement.dataset.language=document.documentElement.lang</script>'
      : /yandex|ym\(\d+|gtag\(/i.test(tag)?'':tag);
const pages={en:landing('en'),ru:landing('ru')};
const assets=['writer','baybook','baymini','mesh','results','feedunit','starlet','archpc'];
mkdirSync(join(out,'art'),{recursive:true});
for(const a of new Set([...assets,...sdkArt]))copyFileSync(join(here,'../compute-flow/art',a+'.webp'),join(out,'art',a+'.webp'));
const files={'network.js':controller+'\ninitComputeNetwork(document, matchMedia("(prefers-reduced-motion: reduce)"));',
  'cards.js':file('cards.js')+'\n'+file('sdk.js'),'cards.css':file('cards.css')+'\n'+file('sdk.css'),'gallery.js':file('gallery.js'),
  'gallery.css':file('../compute-details/gallery.css')+'\n'+file('gallery.css')};
const version=createHash('sha256').update(pages.en+pages.ru+file('build.mjs')+file('cards.mjs')+file('sdk.mjs')+Object.values(files).join('')).digest('hex').slice(0,12);
for(const [f,content] of Object.entries(files))write(join(out,f),content);
const put=(name,html)=>write(join(out,name),html.replaceAll('VERSION',version));
const theme=`<script>document.documentElement.dataset.theme=new URLSearchParams(location.search).get("theme")==="light"?"light":"dark"</script>`;
const header=(lang,name)=>`<!doctype html><html lang="${lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>${name} · Mutating Compute</title>${styles(pages[lang])}${theme}`;
const css='<link rel="stylesheet" href="cards.css?v=VERSION"><script>document.documentElement.classList.add("py-boot")</script>';
const script='<script src="cards.js?v=VERSION"></script>';
for(const [lang,html] of Object.entries(pages)){
  const original=html.match(/<section [^>]*id=["']?network\b[^>]*>[\s\S]*?<\/section>/)?.[0];
  const old=original?.match(/<div class="?compute-network__detail"? id="?network-python\b[\s\S]*?<\/div>\s*(?=<div class="?compute-network__detail"? id="?network-pytest)/)?.[0];
  const close=old?.match(/<button class="?compute-network__close\b[^>]*>[\s\S]*?<\/button>/)?.[0];
  if(!close||html.includes('location.replace(target.href)'))throw Error('Expected the Compute landing with Python commands and device setup.');
  for(const [i,[name]] of designs.entries()){
    const id=lang+'-'+num(i+1);
    const label=lang==='ru'?'Команды из Python':'Python commands';
    const sdk=i>=originals.length;
    const render=sdk?sdkCard:card;
    const detail=original.replace(old,()=>`<div id="network-python" class="py-demo" role="region" aria-label="${label}" inert>${render(i+1,lang,close)}</div>`);
    const short=lang==='ru'
      ? 'С Python SDK можно отладить команду локально, отправить её в свой кластер и получить ответ.'
      : 'Use the Python SDK to test commands locally, send them to your own cluster and get results back.';
    const section=sdk?detail.replace(/(aria-controls="?network-python"?[^>]*>[^<]*<\/button><\/h3><p>)[^<]*/,(_,start)=>start+short):detail;
    const single=section.replace(/href="?#[Dd]ownload"?/,`href="/${lang==='ru'?'ru/':''}products/compute/#download" target="_top"`).replaceAll(/loading="?lazy"?/g,'loading="eager"');
    put(id+'.html',header(lang,name)+css+`</head><body class="compute-page p-isolated"><main class="compute">${single}</main><script src="network.js?v=VERSION"></script>${script}</body></html>`);
    put(id+'-page.html',html.replace(original,()=>section).replace('</head>',theme+css+'</head>').replace('</body>',script+'</body>'));
  }
}
put('index.html',header('ru','Python SDK')+`<link rel="stylesheet" href="gallery.css?v=VERSION"></head>
<body class="compute-page g-gallery">
 <header class="g-bar">
  <strong>${svg('star')}<span id="g-name">Mutating Compute</span></strong>
  <nav aria-label="Варианты">${designs.map(([label],i)=>`<a data-variant="${num(i+1)}" href="#${num(i+1)}" title="${label}" aria-label="${i+1}. ${label}">${num(i+1)}</a>`).join('')}</nav>
  <div class="g-tools">
   <button data-grid title="Обзор" aria-label="Обзор">${svg('list')}<span>Обзор</span></button>
   <button data-page aria-label="На лендинге" title="На лендинге">${svg('page')}<span>На лендинге</span></button>
   <button data-lang aria-label="Сменить язык примеров" title="Сменить язык примеров">EN</button>
   <button data-theme-btn title="Сменить тему" aria-label="Сменить тему">${svg('sun')}</button>
  </div>
 </header>
 <main class="g-main">
 <div class="g-overview">
  <div class="g-intro">
   <div><span>Mutating Compute &nbsp; / &nbsp; <span id="g-round">11–20</span></span><h1><span id="g-title">Python SDK</span><span>.</span></h1>
    <p id="g-description">Откройте вариант и переключите место запуска. Стрелками ← и → можно листать варианты, сохраняя выбор.</p></div>
   <div class="g-settings">
     <div class="g-topics" data-modes><b>Место запуска</b><div><button data-where="local">Локально</button><button data-where="cluster">Кластер</button></div></div>
     <div class="g-topics"><b>Язык примеров</b><div><button data-preview="en">English</button><button data-preview="ru">Русский</button></div></div>
   </div>
  </div>
  <div class="g-switch-set"><a href="#sdk" data-set="sdk">11–20 &nbsp; Python SDK</a><a href="#all" data-set="first">01–10 &nbsp; Первые варианты</a><a href="#04" data-original>Открыть № 4</a></div>
  <div class="g-cards">${designs.map(([name,caption],i)=>`<a href="#${num(i+1)}" class="g-card"><div class="g-picture"><img alt="" data-shot="${num(i+1)}"></div><div class="g-info"><span>${num(i+1)}</span><div><h2>${name}</h2><p>${caption}</p></div>${svg('arrow')}</div></a>`).join('')}</div>
 </div>
 <iframe title="Секция «Как это работает»" hidden></iframe>
 </main>
 <script src="gallery.js?v=VERSION"></script>
</body></html>`);
console.log('20 variants × 2 languages × 2 contexts in '+out+' · '+version);

// node build.mjs <Hugo public directory> <output directory>
import {readFileSync as read, writeFileSync as write, mkdirSync, copyFileSync} from 'node:fs';
import {resolve, join, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';

const src=dirname(fileURLToPath(import.meta.url));
const site=resolve(process.argv[2]||'../../public'), out=resolve(process.argv[3]||'dist');
const file=f=>read(join(src,f),'utf8');
const landing=read(join(site,'ru/products/compute/index.html'),'utf8')
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,tag=>
    tag.includes('tmc-language-choice') && tag.includes('location.replace(')
      ? '<script>document.documentElement.dataset.language="ru"</script>'
      : /yandex|ym\(\d+|gtag\(/i.test(tag)?'':tag);
const original=landing.match(/<section [^>]*id=["']?network\b[^>]*>[\s\S]*?<\/section>/)?.[0];
if(!original?.includes('compute-network__methods')||landing.includes('location.replace(target.href)'))throw Error('Expected the local Russian Compute landing with design 21');
const labels=[
  ['Внутри строки','Три коротких шага под выбранным пунктом.'],
  ['На обороте','Левая половина переворачивается, список остаётся на месте.'],
  ['По проводам','Под секцией раскрывается анимированный маршрут задачи.'],
  ['Вместо списка','Справа открывается страница с примерами и навигацией.'],
  ['Терминал','Команда и её вывод появляются под секцией.'],
  ['Диафильм','Вся секция превращается в историю из трёх кадров.'],
  ['Сноска','У строки всплывает пояснение поверх иллюстрации.'],
  ['Свободные машины','Можно изменить состав пула и увидеть, кто возьмёт задачу.'],
  ['Распечатка','Из принтера выходит квитанция с деталями запуска.'],
  ['Вопросы и ответы','Клавиши меняют тему, а вопросы раскрывают детали.']
];
const assets=['gitbox','codebook','flasks','worker','workstation','mesh','results','workingbook','pair3',
 'nightshift','writer','archpair','push','studybay','programchip','working','archpc','ribbonpool',
 'complete','study','livenode','baymini','baybook','baypc','feedunit','keyci','keypy','keytests','anemone','starlet'];
mkdirSync(join(out,'art'),{recursive:true});
for(const a of assets)copyFileSync(join(src,'../compute-flow/art',a+'.webp'),join(out,'art',a+'.webp'));
const scripts=['stories.js','details.js'].map(file).join('\n');
const files={'details.js':scripts,'details.css':file('details.css'),'gallery.css':file('gallery.css'),'gallery.js':file('gallery.js')};
const version=createHash('sha256').update(landing+file('build.mjs')+Object.values(files).join('')).digest('hex').slice(0,12);
for(const [f,content] of Object.entries(files))write(join(out,f),content);
const put=(name,html)=>write(join(out,name),html.replaceAll('VERSION',version));
const styles=landing.match(/<link\b[^>]*rel="?stylesheet"?[^>]*>/gi).filter(tag=>tag.includes('/css/')).join('');
const theme=`<script>document.documentElement.dataset.theme=new URLSearchParams(location.search).get("theme")==="light"?"light":"dark"</script>`;
const head=title=>`<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title} · Mutating Compute</title>${styles}${theme}`;
const css='<link rel="stylesheet" href="details.css?v=VERSION">';
const script='<script src="details.js?v=VERSION"></script>';
const number=n=>String(n).padStart(2,'0');
for(const [i,[name]] of labels.entries()){
  const n=number(i+1);
  const section=original.replace('<section ',`<section data-design="${n}" `)
    .replace(/<article>([\s\S]*?)<h3>([^<]+)<\/h3>([\s\S]*?)<\/article>/g,(_,a,title,b)=>
      `<div class="e-row"><article>${a}<h3><button class="e-hit" type="button" aria-expanded="false">${title}</button></h3>${b}<span class="e-mark" aria-hidden="true"></span></article></div>`)
    .replaceAll(/loading="?lazy"?/g,'loading="eager"');
  if(section.match(/e-hit/g)?.length!==3)throw Error('Unexpected structure in #network');
  const single=section.replace('href=#download','href="/ru/products/compute/#download" target="_top"')
    .replace('href="#download"','href="/ru/products/compute/#download" target="_top"');
  put(n+'.html',head(n+' · '+name)+css+`</head><body class="compute-page e-single"><main class="compute">${single}</main>${script}</body></html>`);
  put(n+'-page.html',landing.replace(original,()=>section).replace('</head>',css+theme+'</head>').replace('</body>',script+'</body>'));
}
const icon=key=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" aria-hidden="true">${{
  star:'<path fill="currentColor" stroke="none" d="M12 0C14.4 8.7 15.3 9.6 24 12 15.3 14.4 14.4 15.3 12 24 9.6 15.3 8.7 14.4 0 12 8.7 9.6 9.6 8.7 12 0Z"/>',
  blocks:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  page:'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M4 9h16m-16 6h16"/><path fill="currentColor" d="M4 9h16v6H4z"/>',
  theme:'<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/>',
  arrow:'<path d="M5 19 19 5M6 5h13v13"/>',
  fold:'<path d="m6 4 6 6 6-6m-12 16 6-6 6 6"/>'
}[key]}</svg>`;
put('index.html',head('10 способов раскрыть пункт')+`<link rel="stylesheet" href="gallery.css?v=VERSION"></head>
<body class="compute-page g-gallery">
 <header class="g-bar">
  <strong>${icon('star')}<span id="g-name">Mutating Compute</span></strong>
  <nav aria-label="Варианты">${labels.map(([label],i)=>`<a data-variant="${number(i+1)}" href="#${number(i+1)}" title="${label}" aria-label="${i+1}. ${label}">${number(i+1)}</a>`).join('')}</nav>
  <div class="g-tools">
   <button data-reset aria-label="Свернуть" title="Свернуть · Esc" hidden>${icon('fold')}<span>Свернуть</span></button>
   <button data-grid title="Обзор" aria-label="Обзор">${icon('blocks')}<span>Обзор</span></button>
   <button data-page aria-label="На лендинге" title="На лендинге">${icon('page')}<span>На лендинге</span></button>
   <button data-theme-btn title="Сменить тему" aria-label="Сменить тему">${icon('theme')}</button>
  </div>
 </header>
 <main class="g-main">
 <div class="g-overview">
  <div class="g-intro">
   <div><span>Mutating Compute &nbsp; / &nbsp; Вариант 21</span><h1>Как это работает<span>.</span></h1>
   <p>Откройте вариант и нажмите на любой из трёх пунктов. Стрелки ← и → меняют вариант, Esc сворачивает подробности.</p></div>
   <div class="g-topics"><b>Пример на превью</b><div>${['GitHub Actions','Python','pytest'].map((t,id)=>`<button data-preview="${id}">${t}</button>`).join('')}</div></div>
  </div>
  <div class="g-cards">${labels.map(([label,caption],i)=>`<a href="#${number(i+1)}" class="g-card"><div class="g-picture"><img alt="" data-shot="${number(i+1)}"></div><div class="g-info"><span>${number(i+1)}</span><div><h2>${label}</h2><p>${caption}</p></div>${icon('arrow')}</div></a>`).join('')}</div>
 </div>
 <iframe title="Секция «Как это работает»" hidden></iframe>
 </main>
 <script src="gallery.js?v=VERSION"></script>
</body></html>`);
console.log('10 designs in '+out+' · '+version);

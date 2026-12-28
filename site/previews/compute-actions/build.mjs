// node build.mjs <directory containing the built site> <preview output> [next|focus]
import {readFileSync,writeFileSync,mkdirSync,copyFileSync,cpSync} from 'node:fs';
import {join,dirname,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
const focus=process.argv[4]==='focus';
const next=focus||process.argv[4]==='next';
const first=focus?31:next?11:1;
const edition=focus?'focus':'next';
const {designs,render}=await import(next?'./'+edition+'/designs.mjs':'./designs.mjs');
import {svg} from '../compute-python/cards.mjs';
const here=dirname(fileURLToPath(import.meta.url)),site=resolve(process.argv[2]),out=resolve(process.argv[3]);
const read=(name,dir=here)=>readFileSync(join(dir,name),'utf8');
const pad=n=>String(n).padStart(2,'0');
mkdirSync(out,{recursive:true});
if(!next)copyFileSync(join(here,'prompts.md'),join(out,'prompts.md'));
if(next&&!focus)copyFileSync(join(here,'next/illustrations.md'),join(out,'illustrations.md'));
if(!focus)cpSync(join(here,next?'next/scenes':'art'),join(out,'art'),{recursive:true});
function copyAsset(url){
  const asset=url.replace(/^\//,'');
  const dst=join(out,'assets',asset);
  mkdirSync(dirname(dst),{recursive:true});
  copyFileSync(join(site,asset),dst);
  return 'assets/'+asset;
}
const pages=['ru','en'].map(lang=>[lang,read((lang==='ru'?'ru/':'')+'products/compute/index.html',site)
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,t=>/tmc-language-choice|yandex|ym\(\d+|gtag\(/i.test(t)?'':t)]);
const skin=pages[0][1].match(/<link\b[^>]*rel="?stylesheet"?[^>]*>/gi).filter(t=>t.includes('/css/')).map(t=>
  read(t.match(/href="?([^" >]+)/)[1],site).replace(/url\((['"]?)(\/fonts\/[^\s"')]+)\1\)/g,(_,q,url)=>'url('+copyAsset(url)+')')
).join('\n');
const scripts=['clipboard','compute-network','compute-python'].map(name=>read('../../themes/mutating/assets/js/'+name+'.js')
   .replace(/^import .*$/gm,'').replace(/^export /gm,'')).join('\n');
const files={'skin.css':skin,'cards.css':read('cards.css'),'cards.js':read('cards.js'),
  'gallery.js':read('gallery.js'),'gallery.css':read('../compute-details/gallery.css')+'\n'+read('gallery.css'),
  'network.js':scripts+'\nfor (const setup of [initComputeNetwork,initComputePython]) setup(document,matchMedia("(prefers-reduced-motion: reduce)"));'};
if(next){
  files['cards.css']+='\n'+read(edition+'/slides.css');
  files['cards.js']+='\n;(()=>{\n'+(focus?"const reference="+JSON.stringify((await import('./next/price.js')).reference)+";\n"+read('focus/price.mjs').replace(/^import .*$/m,'').replace(/^export /gm,''):read('next/price.js').replace(/^export /gm,''))+'\n'+read(edition+'/events.js')+'\n})();';
  files['gallery.css']+='\n'+read('next/gallery.css');
  if(focus)files['gallery.css']+='\n'+read('focus/gallery.css');
  files['gallery.js']+='\n'+read('next/favorites.js');
}
const version=createHash('sha256').update(read('designs.mjs')+(next?read(edition+'/designs.mjs')+read(edition+'/compare.mjs'):read('devices.mjs'))+read('build.mjs')+JSON.stringify(files)+pages[0][1]+pages[1][1]).digest('hex').slice(0,10);
const write=(name,data)=>writeFileSync(join(out,name),data.replaceAll('@VERSION',version));
for(const [name,data] of Object.entries(files))write(name,data);
const init=`<meta name="robots" content="noindex"><script>document.documentElement.dataset.theme=new URLSearchParams(location.search).get('theme')==='light'?'light':'dark'</script>`;
const head=(lang,title)=>`<!doctype html><html lang="${lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">${init}<title>${title} · Mutating Compute</title><link rel="stylesheet" href="skin.css?v=@VERSION">`;
const styles='<link rel="stylesheet" href="cards.css?v=@VERSION"><script>document.documentElement.classList.add("ci-boot")</script>';
const script='<script src="cards.js?v=@VERSION"></script>';
// Keep the surrounding page consistent with these prototypes without
// editing the production template or changing the first gallery.
function ciContext(html,lang){
  const copy=lang==='ru'?[
    ['Сборки из GitHub Actions','CI с GitHub Actions'],
    ['Подключите репозиторий. При отправке кода сборку подхватит свободный компьютер.','Подключите репозиторий. Свободные устройства подхватят тесты, сборки и релизы.'],
    ['сборки и тесты из GitHub Actions','задания из GitHub Actions'],
    ['Запускайте сборки и тесты на своих устройствах','Запускайте задания GitHub Actions на своих устройствах'],
    ['тем больше сборок и тестов','тем больше заданий CI'],
    ['запустить большую сборку?','запустить долгий workflow?'],
    ['большой партии сборок','параллельных тестов'],
    ['MacBook Pro','Ноутбук'],['Mac mini','Мини-ПК'],['Mac Studio','Рабочая станция']
  ]:[
    ['GitHub Actions builds','CI with GitHub Actions'],
    ['Connect your repository. When you push code, an idle computer picks up the build.','Connect your repository. Idle devices pick up tests, builds and releases.'],
    ['builds and tests from GitHub Actions','GitHub Actions jobs'],
    ['Run builds and tests on your own devices','Run CI jobs on your own devices'],
    ['the more builds and tests you can','the more CI jobs you can'],
    ['start a big build?','run a long workflow?'],
    ['a large batch of builds','parallel tests'],
    ['MacBook Pro','Laptop'],['Mac mini','Mini PC'],['Mac Studio','Workstation']
  ];
  return copy.reduce((page,[a,b])=>page.replaceAll(a,b),html);
}
for(const [lang,source] of pages){
  const html=next?ciContext(source,lang):source;
  const original=html.match(/<section [^>]*id=["']?network\b[^>]*>[\s\S]*?<\/section>/)[0];
  const old=original.match(/<div class="?compute-network__detail"? id="?network-github\b[\s\S]*?(?=<div class="?compute-network__detail"? id="?network-python\b)/)[0];
  const close=old.match(/<button class="?compute-network__close\b[^>]*>[\s\S]*?<\/button>/)[0];
  for(const [i,[label]] of designs.entries()){
    const id=lang+'-'+pad(i+first);
    const section=original
      .replace('При отправке кода сборку подхватит свободный компьютер.', 'После пуша сборку подхватит свободное устройство из кластера.')
      .replace('When you push code, an idle computer picks up the build.', 'When you push code, an idle device in your cluster picks up the build.')
      .replace('на каждый компьютер и войдите', 'на каждое устройство и войдите')
      .replace('on each computer and sign in', 'on each device and sign in')
      .replace(old,()=>`<div id="network-github" class="ac-face" role="region" aria-label="GitHub Actions" inert>${render(i+first,lang,close)}</div>`);
    const single=section.replaceAll(/loading="?lazy"?/g,'loading=eager')
     .replace(/src="?((?:\/compute-network-)[^ "'>]+\.webp)"?/g,(_,uri)=>'src="'+copyAsset(uri)+'"')
     .replace('href=#download',`target="_top" href="/${lang==='ru'?'ru/':''}products/compute/#download"`);
    write(id+'.html',head(lang,label)+styles+`</head><body class="compute-page ci-solo"><main class="compute">${single}</main><script src="network.js?v=@VERSION"></script>${script}</body></html>`);
    write(id+'-page.html',html.replace(original,()=>section).replace('</head>',init+styles+'</head>').replace('</body>',script+'</body>'));
  }
}
function heart(){return '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"><path d="M12 21S2 15 2 8.5a5.5 5.5 0 0 1 10-3 5.5 5.5 0 0 1 10 3C22 15 12 21 12 21Z"/></svg>'}
const logo=read('mark.svg').replace(/^<svg[^>]*>/,'<svg viewBox="0 0 18 18" aria-hidden="true">').replace('fill="black"','fill="currentColor"');
write('index.html',head('ru','GitHub Actions')+`<link rel="stylesheet" href="gallery.css?v=@VERSION"></head>
<body class="compute-page g-gallery${next?' g-next':''}" data-first="${first}">
<header class="g-bar">
  <strong>${logo}<span id="g-name">Mutating Compute</span></strong>
  <nav aria-label="Варианты">${designs.map(([name],i)=>`<a data-variant href="#${pad(i+first)}" aria-label="${i+first}. ${name}" title="${name}">${pad(i+first)}</a>`).join('')}</nav>
  <div class="g-tools">${next?`<button data-star aria-pressed="false" title="В избранное" aria-label="В избранное">${heart()}</button>`:''}<button data-grid title="Обзор" aria-label="Обзор">${svg('list')}<span>Обзор</span></button>
    <button data-page title="На лендинге" aria-label="На лендинге">${svg('page')}<span>На лендинге</span></button>
    <button data-lang title="Язык примеров" aria-label="Язык примеров">RU</button>
    <button data-theme title="Сменить тему" aria-label="Сменить тему">${svg('sun')}</button>
  </div>
</header>
<main class="g-main">
  <div class="g-overview">
    <div class="g-intro">
      <div><span>01 / Как это работает &nbsp; · &nbsp; ${designs.length} вариантов</span>
      <h1>GitHub Actions<span>.</span></h1>
      <p>${focus?'Варианты 31–40. Укажите минуты CI и время простоя. Нажмите на число машин или цену, чтобы увидеть расчёт.':next?'Варианты 11–30. Листайте стрелками ← и →, отмечайте понравившиеся сердцем.':'Откройте слайд, чтобы попробовать его в секции. Для сравнения листайте стрелками ← и →.'}</p></div>
      ${next?'<div class="g-options"><div class="g-topics"><b>Пул для расчётов</b><div><button data-pool-preview="personal">Личный</button><button data-pool-preview="org">Организация</button></div></div>':''}
      <div class="g-topics"><b>Язык слайдов</b><div><button data-preview="ru">Русский</button><button data-preview="en">English</button></div></div>
      ${next?'</div>':''}
    </div>
    ${next?`<div class="g-sets"><button data-scope="all" aria-pressed="true">Все ${designs.length}</button>${(focus?[['table','Таблицы'],['routes','Маршруты'],['budget','Бюджет']]:[['art','Иллюстрации'],['cost','Расчёты'],['demo','Механика']]).map(([scope,label])=>`<button data-scope="${scope}">${label}</button>`).join('')}<button data-scope="liked">${heart()} Избранное <b>0</b></button></div><div class="g-empty" hidden>Нажмите на сердце рядом с вариантом, чтобы добавить его в избранное.</div>`:''}
    <div class="g-cards">${designs.map(([name,caption,category],i)=>`${next?`<div class="g-item" data-kind="${category}">`:''}<a class="g-card" href="#${pad(i+first)}">
     <div class="g-picture"><img src="thumb/ru-${pad(i+first)}.webp?v=@VERSION" data-shot="${pad(i+first)}" alt=""></div>
     <div class="g-info"><span>${pad(i+first)}</span><div><h2>${name}</h2><p>${caption}</p></div>${svg('arrow')}</div></a>${next?`<button data-like="${first+i}" aria-label="В избранное — ${name}" aria-pressed="false">${heart()}</button></div>`:''}`).join('')}</div>
  </div>
  <iframe title="Как это работает" hidden></iframe>
</main><script src="gallery.js?v=@VERSION"></script>
</body></html>`);
console.log('Wrote '+designs.length+' Actions slides in two languages, version',version);

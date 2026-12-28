// Create the portable design review. No generated landing pages are included.
import {cpSync,writeFileSync,readFileSync,mkdtempSync,rmSync,mkdirSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFileSync} from 'node:child_process';
import {designs} from '../designs.mjs';
const out=resolve(process.argv[2]);
const staging=mkdtempSync(join(tmpdir(),'mc-flows-'));
const folder=join(staging,'Mutating Compute');
const source=resolve(dirname(fileURLToPath(import.meta.url)),'..');
mkdirSync(folder);
try {
  const files=['art','mini','fonts','tokens.css','flow.js','flow.css','review.js','review.css'];
  for(const f of files)cpSync(join(out,f),join(folder,f),{recursive:true});
  const copy=(f,change)=>writeFileSync(join(folder,f),change(readFileSync(join(out,f),'utf8')));
  copy('index.html',s=>s.replace('<body class="compute-page review">','<body class="compute-page review" data-standalone>'));
  for(let i=1;i<=designs.length;i++)copy(String(i).padStart(2,'0')+'.html',s=>s.replaceAll('href="/ru/products/compute/#download"','href="https://mutating.tech/ru/products/compute/#download"'));
  for(const f of ['build.mjs','studio','designs.mjs','workrooms.mjs','workrooms.css','workrooms.js','interiors.mjs','interiors.css','interiors.js','mix.mjs','mix.css','mix.js','study.mjs','study.css','study.js','more.mjs','more.css','more.js','flow.css','flow.js','review.css','review.js'])cpSync(join(source,f),join(folder,'source',f),{recursive:true});
  writeFileSync(join(folder,'README.txt'),[
    'Mutating Compute — 60 вариантов секции «Как это работает»',
    '',
    'Распакуйте архив целиком и откройте index.html в браузере.',
    'Варианты переключаются по номерам или стрелками ← →. Кнопка «Обзор» и Esc открывают обзор.',
    'При открытии показаны варианты 51–60. Кнопки №21, №25 и №49 открывают исходные варианты для сравнения. Обратный переход сохраняет выбранную тему.',
    'Круг на панели переключает светлую и тёмную темы.',
    '',
    'Это автономная копия секций. Все примеры выполняются внутри страницы.',
    'Для перехода на сайт за агентом понадобится интернет.',
    'Режим «На лендинге» есть в локальном веб-превью проекта.',
    '',
    'В каталоге source находятся шаблоны и файлы сцен для Blender. Готовые иллюстрации лежат в art.',
  ].join('\n'));
  const file=join(staging,'compute-flow-60.zip');
  execFileSync('zip',['-q','-r',file,'Mutating Compute'],{cwd:staging});
  cpSync(file,join(dirname(out),'compute-flow-60.zip'));
}finally{rmSync(staging,{recursive:true,force:true})}

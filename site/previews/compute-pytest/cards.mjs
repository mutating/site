import {readFileSync} from 'node:fs';
import {svg,mark} from '../compute-python/cards.mjs';

export const designs = [
  ['Разбор команды','Как в Python SDK № 15. Выберите параметр запуска, чтобы увидеть пояснение.'],
  ['Две дорожки','Запустите анимацию и проследите путь 12 тестов до общего отчёта.'],
  ['Регулятор','Настройте число изолятов. Изменятся разбиение тестов и команда.'],
  ['Живой пример','Скачайте файл с тестами и повторите запуск в своём проекте.'],
  ['Настроить один раз','Сохраните настройки в pyproject.toml и запускайте обычный pytest.'],
  ['Размер группы','Попробуйте группы по два, три или шесть тестов на двух изолятах.'],
  ['Один тест упал','Сравните вывод pytest до исправления ошибки и после.'],
  ['Кнопка запуска','Выберите, где запустить тесты, и нажмите клавишу на пульте.'],
  ['За кулисами','Пройдите три этапа от сбора тестов до отчёта с подсказками на иллюстрациях.'],
  ['Чек с результатами','Напечатайте общий отчёт с разбивкой по четырём группам.'],
];
export const images=['baybook','baypc','mesh','rotary','flasks','feedunit','results','chassis','keytests','serverbaylit','studybay','study','programchip'];
const file=readFileSync(new URL('example.py',import.meta.url),'utf8').trimEnd();
const img=(name,cls='')=>`<img class="pt-art ${cls}" src="art/${name}.webp" alt="" draggable="false" decoding="async">`;
const repeat=(n,fn)=>Array.from({length:n},(_,i)=>fn(i)).join('');
const modes=(l,r)=>`<span data-show="local">${l}</span><span data-show="cluster">${r}</span>`;
const play=svg('play');
const shells={
  setup:`<span data-code="install"></span>`,
  run:`<span data-code="run"></span>`,
  config:`<span data-code="config"></span>`,
  file:file.replace(/(.*parametrize\()(.*)(\))/, '$1<span class="pt-args">$2</span>$3').replace(/\b(import|def|assert)\b/g,'<b>$1</b>').replace(/("(?:qty)")/g,'<s>$1</s>').replace(/\b(test_total|sum|range)\b/g,'<i>$1</i>'),
};
const dots=(n,start=0)=>repeat(n,i=>`<i style="--i:${i+start}"></i>`);
const gh=`<a class="pt-git" href="https://github.com/mutating/throngtest" target="_blank" rel="noopener noreferrer" aria-label="throngtest · GitHub">${mark}throngtest${svg('arrow')}</a>`;
const mc=`<a class="pt-mc" href="https://github.com/mutating/mutacomp" target="_blank" rel="noopener noreferrer">mutacomp${svg('arrow')}</a>`;

export function card(n,lang,close){
  const t=(ru,en)=>lang==='ru'?ru:en;
  const copy=t('Копировать','Copy');
  const setup=t('Установка','Install'),run=t('Запуск','Run');
  const heading=(title,cls='')=>`<div class="pt-title ${cls}"><h3>${title}</h3>${close}</div>`;
  const kicker=(label)=>`<div class="pt-top"><span>${label}</span>${close}</div>`;
  const text=(str,cls='')=>`<p class="pt-text ${cls}">${str}</p>`;
  const target=t('Где запустить тесты?','Where should the tests run?');
  const here=t('Локально','Local'),pool=t('Кластер Compute','Compute cluster');
  const choose=(labels=[here,pool],icons=[],cls='')=>`<div class="pt-modes ${cls}" role="group" aria-label="${target}">
    ${labels.map((str,i)=>`<button type="button" data-place="${i?'cluster':'local'}" aria-pressed="${Boolean(i)}">${icons[i]||''}<span>${str}</span></button>`).join('')}</div>`;
  const code=(kind,body='',title='')=>{
    const name=title||({setup,run,config:'pyproject.toml',file:'test_total.py'})[kind];
    const labels={setup:t('команды установки','install commands'),run:t('команду запуска','run command'),config:name,file:name};
    const desc=kind==='setup'?modes(t('Без токена','No token needed'),t('init запросит токен','init asks for a token')):'';
    const download=kind==='file'?`<a href="test_total.py" class="pt-save" download>${svg('down')}${t('Скачать','Save')}</a>`:'';
    return `<div class="pt-code pt-${kind}">
      <div class="pt-bar">${svg(['setup','run'].includes(kind)?'shell':'code')}<strong>${name}</strong>${desc?`<small>${desc}</small>`:''}${download}
        <button class="pt-copy" type="button" data-copy="${kind}" aria-label="${copy} ${labels[kind]}" data-tip="${copy}">${svg('copy')}${svg('check')}</button>
      </div>
      <pre><code>${shells[kind]}</code></pre>
      ${kind==='setup'?`<div class="pt-local-note" data-show="local">${t('pytest подключит плагин сам.','pytest loads the plugin automatically.')}</div>`:''}
      ${body}
      </div>`;
  };
  const stack=(...boxes)=>`<div class="pt-stack">${boxes.join('')}</div>`;
  const localInfo=t('На этом ПК тесты идут в отдельных копиях проекта.','Tests run in separate copies of the project on this computer.');
  const remoteInfo=t('Через '+mc+' тесты идут на устройствах вашего пула.','Use '+mc+' to run tests on devices in your pool.');
  const foot=(extra='')=>`<div class="pt-footer">${gh}<div>${extra||modes(localInfo,remoteInfo)}</div></div>`;
  const report=t('Один отчёт pytest','One pytest report');
  const demo=t('Пример','Example');
  const controls=(options,prop,label,current)=>`<div role="group" class="pt-pills" aria-label="${label}">${options.map(([val,txt])=>`<button type="button" data-${prop}="${val}" aria-pressed="${val===current}">${txt}</button>`).join('')}</div>`;
  const walkthrough=()=>{
    const items=[
      ['target',t('Где запускать','Where'),modes(
        t('pytest сам подключает throngtest. Локально плагин запускает тесты в копиях рабочей папки.','pytest loads throngtest automatically. Locally, it runs tests in copies of the working directory.'),
        t('mutacomp отправляет группы тестов на свободные устройства. python3 запускает их внутри изолятов.','mutacomp sends groups of tests to idle devices. Each isolate runs the tests with python3.'))],
      ['size',t('Изоляты','Concurrency'),t('Одновременно работают до двух изолятов. Для 12 независимых тестов получится две группы по шесть.','Up to two isolates run at once. A suite of 12 independent tests splits into two groups of six.')],
      ['output',t('Отчёт','Report'),t('Все проверки прошли. Если одна из них упадёт, pytest укажет имя теста и причину.','All checks passed. If one fails, pytest shows which test failed and why.')]
    ];
    return `<div class="pt-guide">${controls(items,'step',t('Разбор команды','Command guide'),'target')}
      <div class="pt-notes" aria-live="polite">${items.map(([step,,body])=>`<div data-note="${step}" aria-hidden="${step!=='target'}">${step==='output'?'<samp>12 passed</samp> ':''}${body}</div>`).join('')}</div></div>`;
  };
  const lanes=()=>`<div class="pt-lanes">
      <div class="pt-line"><b>${t('12 тестов','12 tests')}</b><button type="button" data-play>${play}${t('Показать','Replay')}</button></div>
      ${repeat(2,i=>`<div class="pt-lane"><div>${modes(svg('folder'),img(i?'baypc':'baybook'))}<small>${modes(t('Копия','Copy'),t('ПК','PC'))} ${i+1}</small></div>
        <div class="pt-track" aria-hidden="true">${repeat(6,j=>`<i style="--i:${j}">${2*j+1+i}</i>`)}</div><b>6</b></div>`)}
      <div class="pt-merge"><svg viewBox="0 0 300 28" preserveAspectRatio="none" aria-hidden="true"><path d="M10 0Q10 13 28 13H130Q150 13 150 28Q150 13 170 13H272Q290 13 290 0"/></svg></div>
      <div class="pt-final">${svg('check')}<samp>12 passed</samp><span>${report}</span></div>
    </div>`;
  const counter=()=>`<div class="pt-tune">
    <div class="pt-knob"><button type="button" class="pt-dial" aria-label="${t('Изменить число изолятов','Change isolate count')}">${img('rotary')}<span aria-hidden="true"></span></button>
      <div class="pt-tune-body"><div class="pt-line"><b>${t('Изолятов','Isolates')}</b><output data-count>2</output></div>
        ${controls([1,2,3,4].map(i=>[i,i]),'count-option',t('Лимит изолятов','Isolate limit'),2)}
        <div class="pt-packs" aria-hidden="true"></div></div></div>
    <div class="pt-equation" aria-live="polite"></div></div>`;
  const files=()=>stack(code('file'),code('run',`<div class="pt-trace"><span>test_total.py</span><samp>............</samp><b>12 passed</b></div>`));
  const sizes=()=>`<div class="pt-queue">
      <div class="pt-line"><b>${t('Тестов в группе','Tests per group')}</b>${controls([2,3,6].map(i=>[i,i]),'batch',t('Размер группы','Group size'),3)}</div>
      <div class="pt-chunks"></div><div class="pt-summary" aria-live="polite"></div>
    </div>`;
  const failure=()=>`<div class="pt-case">
      <div class="pt-monitor">${img('chassis')}<div class="pt-screen">${svg('check')}<span>×</span></div></div>
      <div class="pt-diagnose"><b>${demo} · test_total.py</b>
        <samp class="pt-error">1 failed, 11 passed</samp><samp class="pt-pass">12 passed</samp>
        <div class="pt-testdots" aria-hidden="true">${dots(12)}</div>
        <code>test_total[7]</code>
        <span class="pt-error">${t('Ожидалось 35, получили 34.','Expected 35, got 34.')}</span>
        <span class="pt-pass">${t('Получили 35. Тест прошёл.','Got 35. The test passed.')}</span>
      </div>
    </div>${controls([['broken',t('До исправления','Before the fix')],['fixed',t('После','After the fix')]],'case',t('Пример отчёта','Sample report'),'broken')}`;
  const tour=()=>{
    const items=[
      [t('Сбор','Collect'),'flasks',t('pytest находит 12 тестов в проекте. Плагин throngtest получает их список.','pytest collects 12 tests in the project. The throngtest plugin receives the list.')],
      [t('Запуск','Run'),'mesh',modes(t('Две копии проекта на вашем ПК. В каждой параллельно с другой идут шесть тестов.','Two local copies of your project each run six tests in parallel.'),t('mutacomp отправляет две группы по шесть тестов на свободные устройства кластера.','mutacomp sends two groups of six tests to idle devices in your cluster.'))],
      [t('Отчёт','Report'),'results',t('throngtest объединяет результаты. Если все проверки прошли, pytest напишет 12 passed.','throngtest combines the results. When every check passes, pytest prints 12 passed.')]
    ];
    return `<div class="pt-story">
      <div class="pt-journey">${items.map(([title,art],i)=>`<button type="button" data-scene="${i}" aria-pressed="${i===1}">
          ${i===1?modes(img('study'),img(art)):img(art)}<span>${title}</span></button>`).join('')}</div>
      <div class="pt-notes" aria-live="polite">${items.map(([,a,msg],i)=>`<div data-note="${i}" aria-hidden="${i!==1}">${msg}</div>`).join('')}</div>
    </div>`;
  };
  const receipt=()=>`<div class="pt-printer">
      ${img('feedunit')}<div class="pt-sheet"><div class="pt-tape">
        <div class="pt-line"><b>pytest · ${demo}</b><span>${modes('local','Compute')}</span></div>
        <div class="pt-bill">${repeat(4,i=>`<div><small>${t('Группа','Group')} 0${i+1}</small><span>3 / 3</span>${svg('check')}</div>`)}</div>
        <div class="pt-line"><samp>12 passed</samp><button data-play type="button" aria-label="${t('Напечатать снова','Print again')}">${svg('returns')}</button></div>
      </div></div></div>`;
  const render={
    1:()=>`${heading('throngtest')}${text(t(
      'Плагин для pytest. Разделите долгие тесты между свободными устройствами и получите один отчёт.',
      'A pytest plugin. Split slow tests across your idle devices and get one report back.'))}
      ${choose([t('На этом ПК','This computer'),pool])}${code('setup')}${code('run',walkthrough())}
      ${foot(modes(t('Локальный запуск без Compute.','Run locally without Compute.'),t(mc+' подключает ваш кластер.',mc+' connects your cluster.')))}`,
    2:()=>`${heading(t('12 тестов. <em>Один отчёт.</em>','12 tests. <em>One report.</em>'))}
      ${text(t('Плагин throngtest делит тесты на две группы по шесть. Они идут параллельно, а результаты возвращаются в pytest.','The throngtest plugin splits this suite into two groups of six. Both run in parallel and report back to pytest.'))}
      ${choose()}${lanes()}${stack(code('setup'),code('run'))}${foot()}`,
    3:()=>`${heading(t('Сколько сразу?','How many at once?'))}
      ${text(t('Выберите, сколько групп throngtest сможет запустить одновременно. Все результаты соберёт pytest.','Choose how many groups throngtest can run at once. pytest reports all results together.'))}
      ${choose([here,pool],[svg('local'),svg('cluster')])}${counter()}${code('run')}${code('setup')}${foot()}`,
    4:()=>`${heading(t('Тест в деле','A working test'))}
      ${text(t('Сохраните файл в пустой папке. throngtest запустит 12 проверок в параллельных группах. pytest покажет общий результат.','Save this file in an empty folder. The throngtest plugin runs 12 checks in parallel groups and returns one pytest report.'))}
      ${choose()}${code('setup')}${files()}${foot()}`,
    5:()=>`${kicker('pytest &nbsp; / &nbsp; throngtest')}<div class="pt-folderhead"><h3>${t('Настройте<br><em>один раз.</em>','Set it up<br><em>once.</em>')}</h3>${img('programchip')}</div>
      ${text(t('Добавьте секцию в pyproject.toml в корне проекта. При каждом запуске pytest плагин разделит тесты на группы и соберёт один отчёт.','Add this section to pyproject.toml in your project root. On each pytest run the plugin splits the tests into groups and combines their results.'))}
      ${choose()}${code('setup')}<div class="pt-folio">${code('config')}</div>
      ${code('run','',t('Теперь достаточно','Now just run'))}${foot()}`,
    6:()=>`${heading(t('Группы тестов','Test batches'))}
      ${text(t('throngtest делит 12 тестов на группы. Два изолята берут по группе и переходят к следующей, когда освободятся. В конце — один отчёт pytest.','throngtest splits 12 tests into groups. Two isolates each pick up a group, then take the next one when available. pytest returns one report.'))}
      ${choose()}${sizes()}${stack(code('run'),code('setup'))}${foot()}`,
    7:()=>`${kicker('throngtest &nbsp; / &nbsp; pytest -q')}<h3>${t('Тест <em>упал?</em>','A test <em>failed?</em>')}</h3>
      ${text(t('throngtest запускает группы тестов параллельно. В общем отчёте pytest видно, какой тест упал и почему.','throngtest runs groups of tests in parallel. One pytest report shows which test failed and why.'))}
      ${failure()}${choose()}${stack(code('setup'),code('run'))}${foot()}`,
    8:()=>`${heading('pytest<em> ▶</em>')}
      ${text(t('Выберите, где throngtest запустит тесты параллельно. Нажмите клавишу с галочкой, чтобы увидеть пример отчёта pytest.','Choose where throngtest should run your tests in parallel. Press the checkmark key to see a sample pytest report.'))}
      <div class="pt-machine">${choose([t('Этот ПК','This PC'),t('Мой кластер','My cluster')],[img('studybay'),img('serverbaylit')])}
        <div class="pt-readout"><div aria-live="polite"><small>${demo} · 12 ${t('тестов','tests')}</small><samp data-phase>12 passed</samp>
        <div aria-hidden="true" class="pt-lights">${dots(12)}</div></div><button type="button" data-play aria-label="${t('Показать запуск','Replay sample')}">${img('keytests')}</button></div>
      </div>${stack(code('setup'),code('run'))}${foot()}`,
    9:()=>`${heading(t('Путь теста','Follow a test'))}
      ${text(t('Обычные тесты pytest можно запускать параллельно с throngtest. Выберите этап, чтобы посмотреть, что происходит с тестами.','Use throngtest to run existing pytest tests in parallel. Select a step to follow the tests from start to finish.'))}
      ${tour()}${choose()}${code('setup')}${code('run')}${foot()}`,
    10:()=>`${kicker('pytest &nbsp; / &nbsp; throngtest')}<h3>${t('Итого <em>12 из 12.</em>','All <em>12 passed.</em>')}</h3>
      ${text(t('throngtest разделит тесты на четыре группы. Они выполнятся параллельно, а pytest покажет общий результат.','throngtest runs 12 tests in four parallel groups. pytest gives you one summary on your computer.'))}
      ${choose()}${receipt()}${stack(code('setup'),code('run'))}${foot()}`,
  };
  return `<div class="pt-card pt-v${n}${[2,6,7,10].includes(n)?" pt-night":""}" data-design="${n}" data-mode="cluster" data-status="broken">
      ${render[n]()}<span class="pt-sr" role="status"></span></div>`;
}

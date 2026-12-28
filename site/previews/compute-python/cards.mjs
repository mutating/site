import {readFileSync} from 'node:fs';

export const designs = [
  ['Два окна', 'Знакомая иллюстрация и два окна для копирования.'],
  ['Блокнот', 'От команды в терминале до результата в ячейках.'],
  ['Редактор', 'Код с нумерацией строк и встроенная консоль.'],
  ['Два режима', 'Сравните локальный запуск и Compute в одном скрипте.'],
  ['По строкам', 'Три подсказки объясняют выделенные строки.'],
  ['Распечатка', 'Пример на бумажной ленте, как в калькуляторе.'],
  ['Маршрут', 'Проследите за командой от ноутбука до ответа.'],
  ['В два шага', 'Крупные заголовки и два контрастных фрагмента кода.'],
  ['Монитор', 'Код на экране, установка и ссылки на корпусе.'],
  ['На выбор', 'Три команды для знакомства с удалённой машиной.']
];
export const mark = readFileSync(new URL('../../themes/mutating/layouts/partials/github-mark.html',import.meta.url),'utf8')
  .replace(/<svg.*?viewBox=/,'<svg viewBox=');
const paths = {
  local:'M4 4h16v12H4zM4 16l-2 4h20l-2-4M9 20h6',
  cluster:'M8 3h8v6H8zM12 9v3M5 15v-3h14v3M2 15h7v6H2zM15 15h7v6h-7z',
  returns:'M4 12h12a4 4 0 0 0 4-4V4M4 12l6-6M4 12l6 6',
  down:'M6 9l6 6 6-6',
  folder:'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18',
  copy:'M9 8h10a2 2 0 0 1 2 2v10a1 1 0 0 1-1 1H10a2 2 0 0 1-2-2V9a1 1 0 0 1 1-1ZM4 15H3V4a1 1 0 0 1 1-1h11v1',
  check:'m4 12 5 5L20 6', arrow:'M5 19 19 5M6 5h13v13', shell:'m4 6 6 6-6 6m9 0h7',
  play:'M7 4 20 12 7 20Z', code:'m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
  key:'M14 15a6 6 0 1 0-5-5l-7 7v5h5v-3h3v-3zM15 8h.1',
  star:'M12 2Q14 10 22 12 14 14 12 22 10 14 2 12 10 10 12 2Z',
  list:'M4 5H9V10H4zM15 5h5v5h-5zM4 15h5v5H4zM15 15h5v5h-5z',
  page:'M3 3h18v18H3zM3 9h18M3 15h18',
  sun:'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18zM12 3v18',
  next:'M5 12h14m-6-6 6 6-6 6'
};
export const svg = key => `<svg viewBox="0 0 24 24" fill="${key==='star'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
export const art = (name, cls='') => `<img class="py-art ${cls}" src="art/${name}.webp" alt="" draggable="false">`;
export const line=(html,index)=>`<span class="pl" data-ln="${index+1}">${html}</span>`;
const python = [
  '<b>from</b> throng <b>import</b> throng',
  '',
  'runner = <i>throng</i>()[<s data-backend>"mutacomp"</s>]',
  '<i>print</i>(runner.<i>run</i>(<s data-command>"uname -sm"</s>)<span class="py-tail"><span class="py-stdout">.stdout</span>)</span>'
].map(line).join('\n');
const shell = ['<i>pip</i> install throng mutacomp','<i>mutacomp</i> init'].map(line).join('\n');
const block=(lang)=>`<pre tabindex="0" data-lang="${lang}"><code>${lang==='python'?python:shell}</code></pre>`;
const small=t=>`<span class="py-label">${t}</span>`;
const title=(a,b)=>`<h3>${a}<br><em>${b}</em></h3>`;
const repo=(name,ico=true)=>`<a class="py-repo" href="https://github.com/mutating/${name}" target="_blank" rel="noopener noreferrer">${ico?mark:''}${name}${svg('arrow')}</a>`;
const repos=()=>`<div class="py-links">${repo('throng')}${repo('mutacomp')}</div>`;
const inline=(name)=>repo(name,false);

export function copyButton(t){
  const copyText=t('Копировать','Copy'),copied=t('Скопировано','Copied');
  return (type)=>`<button class="py-copy" type="button" data-copy="${type}" aria-label="${type==='python'?t('Скопировать Python-код','Copy Python code'):t('Скопировать команды установки','Copy install commands')}" data-hint="${copyText}" data-done="${copied}" title="${copyText}">${svg('copy')}${svg('check')}</button>`;
}

export function card(n,lang,close) {
  const ru=lang==='ru';
  const t=(ruText,enText)=>ru?ruText:enText;
  const tip=t('Запустите код из пустой папки, чтобы не отправлять файлы.','Run from an empty folder to avoid uploading files.');
  const pre=lang=>block(lang)+(lang==='python'?`<span class="py-folder">${svg('folder')}<span>${tip}</span></span>`:'');
  const install=t('Установка','Install'), output=t('Пример вывода','Example output');
  const keyHint=t('При первом запуске mutacomp init введите токен Compute.','Enter your Compute token when mutacomp init prompts you.');
  const copy=copyButton(t);
  const head=(name='Python')=>`<div class="py-top">${small(name)}${close}</div>`;
  const bar=(name,type,leading='')=>`<div class="py-bar">${leading}<span>${name}</span>${copy(type)}</div>`;
  const pip=(name=install,compact=false)=>`<div class="py-shell py-box">${compact?copy('shell'):bar(name,'shell',svg('shell'))}${pre('shell')}</div>`;
  const script=(name='machine.py',leading=svg('code'))=>`<div class="py-script py-box">${bar(name,'python',leading)}${pre('python')}</div>`;
  const answer=(text=output)=>`<div class="py-answer">${small(text)}<samp>Linux aarch64</samp></div>`;
  const note=(html=keyHint)=>`<p class="py-note">${html}</p>`;
  const segmented=(kind,labels,pick=0)=>`<div class="py-segments" role="group" aria-label="${t('Настройки примера','Example options')}">${labels.map((name,i)=>`<button type="button" data-${kind}="${i}" aria-pressed="${i===pick}">${name}</button>`).join('')}</div>`;
  const panels=[
    () => `${head()}<div class="py-lead"><div>${title(...t(['Команда','из Python.'],['A command','from Python.']))}</div>${art('writer')}</div>
      ${note(t('Узнайте ОС и архитектуру свободной машины. Для настройки понадобится токен Compute.','Check an idle machine’s OS and architecture. Have your Compute token ready for setup.'))}
      ${pip(t('Установка и вход','Install & sign in'))}${script('machine.py','<span class="py-dots"><i></i><i></i><i></i></span>')}${repos()}`,
    () => `<div class="py-paper">
      ${head('Python  /  01')}<h3>${t('Где я запускаю код?','Where does it run?')}</h3>
      ${note(t('Установите пакеты и введите токен Compute.','Install both packages and enter your Compute token.'))}
      ${pip(t('Терминал','Terminal'))}${script(t('Ячейка Python','Python cell'),'<b class="py-cell">[1]</b>')}
      ${answer('Out [1]')}${repos()}</div>`,
    () => `<div class="py-workbench">
      <div class="py-top"><div class="py-file">${svg('code')}machine.py</div>${small('Python')}${close}</div>
      <div class="py-editor-body">${bar(t('Запуск в Compute','Run on Compute'),'python')}${pre('python')}${answer('stdout')}</div>
      <div class="py-terminal">${bar(t('Установка · терминал','Install · terminal'),'shell',svg('shell'))}${pre('shell')}${note()}</div>
      ${repos()}</div>`,
    () => `${head('Python / throng')}<div class="py-mode-head">
      <div>${title(...t(['Один скрипт,','два режима.'],['One script,','two targets.']))}</div>
      <div class="py-target">${art('baybook','local-machine')}${art('mesh','remote-machine')}</div></div>
      ${pip(t('Настройка Compute','Compute setup'))}
      <div class="py-mode-box">
        ${segmented('runner',[t('Локально','Local'),'Compute'],1)}
        ${copy('python')}${pre('python')}
      </div>
      <p class="py-hint" aria-live="polite" data-local="${t('directories запустит команду локально. Для этого достаточно throng.','The directories backend runs locally. You only need throng for this mode.')}">${t('Введите токен при настройке. Команда запустится в изоляте на свободном устройстве.','Enter your token during setup. The command runs in an isolate on an idle device.')}</p>${repos()}`,
    () => `${head('Python')}<h3>${t('Как это работает?','How does it work?')}</h3>
      ${pip(t('Установка · токен Compute','Setup · Compute token'))}
      <div class="py-tour">
        ${bar('machine.py','python',svg('code'))}${pre('python')}
        ${segmented('explain',t(['Плагин','Команда','Ответ'],['Plugin','Command','Result']))}
        <div class="py-notes" aria-live="polite">
        <p>${t('throng() находит плагины. В runner сохраняем mutacomp для запуска команд в Compute.','throng() finds installed plugins. Here, runner holds the mutacomp plugin for Compute.')}</p>
        <p hidden>${t('Метод run() запускает uname -sm в изоляте на свободном устройстве. После выполнения изолят удаляется.','The run() method creates an isolate on an idle device, runs uname -sm and releases the isolate.')}</p>
        <p hidden>${t('print() выводит ответ из stdout. Например, на Linux с процессором ARM64 вы увидите Linux aarch64.','print() shows the command’s stdout. On a Linux ARM64 device you’ll see Linux aarch64.')}</p>
        </div>
      </div>${repos()}`,
    () => `${head('Mutating Compute / Python')}<div class="py-printer">${art('feedunit')}
      <div class="py-slip">
        ${bar(t('01 / Установка','01 / Install'),'shell')}${pre('shell')}${note(t('init запросит токен Compute.','init prompts for a Compute token.'))}
        <div class="py-tear"></div>
        ${bar('02 / machine.py','python')}${pre('python')}
        ${answer('stdout')}<div class="py-barcode"></div>
      </div></div>${repos()}`,
    () => `${head('Python')}<div class="py-route" aria-hidden="true">${['baybook','baymini','results'].map((img,i)=>`<div style="--i:${i}">${art(img)}${i<2?'<span></span>':''}</div>`).join('')}</div>
      <div class="py-route-text"><div><h3>${t('Путь команды','The command’s path')}</h3>
      <p data-status aria-live="polite">${t('Из скрипта в изолят и обратно в stdout.','From your script to an isolate and back to stdout.')}</p></div>
      <button class="py-demo-play" type="button" aria-label="${t('Показать анимацию','Play animation')}">${svg('play')}${t('Демо','Demo')}</button></div>
      ${pip(t('Установка · токен Compute','Setup · Compute token'))}${script()}${repos()}`,
    () => `${head('Python')}<div class="py-step"><b>01</b><h3>${t('Установите','Install')}</h3>${art('starlet')}</div>
      ${pip(install,true)}
      ${note(t(`Установите ${inline('throng')} и плагин ${inline('mutacomp')}. При первом входе введите токен Compute.`,`Install ${inline('throng')} and its ${inline('mutacomp')} plugin. Enter your Compute token when prompted.`))}
      <div class="py-step"><b>02</b><h3>${t('Запустите','Run')}</h3></div>
      ${script('machine.py')}${answer()}`,
    () => `<div class="py-device">${head('Mutating Compute')}
      <div class="py-crt">${bar('machine.py','python',svg('code'))}${pre('python')}${answer('stdout')}</div>
      <div class="py-bezel"><span></span>${svg('star')}<i></i></div>
      ${pip(t('Установка и вход','Install & sign in'))}${note()}${repos()}</div>`,
    () => `${head('Python')}<div class="py-chooser-title">${title(...t(['Спросите','у машины.'],['Ask the','machine.']))}${art('archpc')}</div>
      ${pip(t('Установка · токен Compute','Setup · Compute token'))}
      <div class="py-probes">${segmented('probe',t(['Система','Архитектура','Python'],['System','Architecture','Python']))}
      ${copy('python')}${pre('python')}${answer()}</div>${repos()}`,
  ];
  return `<div class="py-layout py-${n}" data-kind="${n}">${panels[n-1]()}<span class="py-feedback" role="status"></span></div>`;
}

import {art,copyButton,line,mark,svg} from './cards.mjs';

export const sdkDesigns = [
  ['Из Python в кластер', 'Ближе всего к № 4. Переключатель меняет иллюстрацию, установку и код.'],
  ['Маршрут команды', 'Как команда попадает на устройство, а вывод возвращается в Python.'],
  ['Сначала отладка', 'Выберите цель и посмотрите, что нужно для запуска.'],
  ['Две сцены', 'Выбор места запуска прямо на иллюстрациях.'],
  ['Код с пояснениями', 'Нажмите на плагин, команду или результат в примере.'],
  ['Вход и выход', 'Миниатюрный script.py и его ответ на одном экране.'],
  ['Пульт', 'Нажмите клавишу, чтобы выбрать, где запустится скрипт.'],
  ['Строка выбора', 'Выберите плагин прямо в редакторе Python.'],
  ['Диспетчер', 'Посмотрите, как кластер выбирает свободное устройство.'],
  ['Файлы проекта', 'Загляните в run.py и script.py и проследите за выводом.']
];
export const sdkArt = ['baybook','mesh','results','programchip','studybay','serverbaylit',
  'baypc','baymini','mac','pyjob','study'];

const code=lines=>lines.map(line).join('\n');
const py=code([
  '<b>from</b> throng <b>import</b> throng',
  '',
  'runner = <i>throng</i>()[<s data-backend>"mutacomp"</s>]',
  '<i data-print>print</i>(runner.<i data-run>run</i>(<span class="s-arg"><s data-command>"python3 script.py"</s></span>)<span class="py-stdout">.stdout</span>)'
]);
const setup={
  cluster:code(['<i>pip</i> install throng mutacomp','<i>mutacomp</i> init']),
  local:code(['<i>pip</i> install throng'])
};
const sample=code(['<i>print</i>(<b>6</b> * <b>7</b>)']);
const text=(html,cls='')=>`<p class="${cls}">${html}</p>`;
const label=html=>`<span class="py-label">${html}</span>`;
const modes=(local,cluster)=>`<span data-for="local">${local}</span><span data-for="cluster">${cluster}</span>`;
const illustration=(a,b)=>`<div class="s-illustration" aria-hidden="true">${modes(art(a),art(b))}</div>`;
const github=(lib,body=lib)=>`<a href="https://github.com/mutating/${lib}" target="_blank" rel="noopener noreferrer" aria-label="${lib} · GitHub">${body}${svg('arrow')}</a>`;
const pre=(kind,html)=>`<pre tabindex="0" data-lang="${kind}"><code>${html}</code></pre>`;

export function sdkCard(n,lang,close) {
  const t=(ru,en)=>lang==='ru'?ru:en;
  const copy=copyButton(t);
  const local=t('Локально','Local'),cluster=t('Кластер','Cluster');
  const where=t('Где выполнить команду?', 'Where should the command run?');
  const result=t('Результат','Result');
  const initHint=modes(t('Без токена','No token needed'),t('init запросит токен','init asks for a token'));
  const sub=(l,r,cls='')=>`<div class="s-note ${cls}" aria-live="polite">${modes(l,r)}</div>`;
  const intro=html=>text(html,'s-intro');
  const head=(title='Python SDK')=>`<div class="s-head"><h3>${title}</h3>${close}</div>`;
  const eyebrow=(title='Mutating Compute')=>`<div class="py-top">${label(title)}${close}</div>`;
  const explainLinks=()=>text(t(
    `${github('throng')} запускает команды из Python. Плагин ${github('mutacomp')} подключает ваш кластер.`,
    `${github('throng')} runs commands from Python. Its ${github('mutacomp')} plugin connects to your cluster.`
  ),'s-link-text');
  function links(cls='') {
    const link=(name,role)=>github(name,`${mark}<span><strong>${name}</strong><small>${role}</small></span>`);
    return `<div class="s-links ${cls}">${link('throng',t('Запуск команд','Run commands'))}${link('mutacomp',t('Плагин Compute','Compute plugin'))}</div>`;
  }
  function switcher(names=[local,cluster],notes=[],images=[],prompt=where) {
    const buttons=names.map((name,i)=>{
      const key=i?'cluster':'local';
      return `<button data-place="${key}" type="button" aria-pressed="${Boolean(i)}">
        ${images[i]?art(images[i]):svg(key)}
        <span><strong>${name}</strong>${notes[i]?`<small>${notes[i]}</small>`:''}</span></button>`;
    });
    return `<div class="s-choice">${prompt?`<div class="s-question">${prompt}</div>`:''}
      <div class="s-switch" role="group" aria-label="${prompt||where}">${buttons.join('')}</div></div>`;
  }
  const commandLocation=()=>sub(
    t('directories запускает команду в локальной копии рабочей папки. Удобно для отладки.','Use directories to debug in a local copy of your working folder.'),
    t('mutacomp передаёт команду и рабочую папку свободному устройству кластера.','mutacomp sends the command and working folder to an idle device in your cluster.')
  );
  const header=(kind,title,ico='',extra='')=>`<div class="s-bar">${ico?svg(ico):''}<strong>${title}</strong>${extra}${copy(kind)}</div>`;
  function install(name=t('Установка','Install')) {
    return `<div class="s-box s-setup">${header('shell',name,'shell',`<small>${initHint}</small>`)}
      ${pre('shell',setup.cluster)}
      <template data-setup="local">${setup.local}</template><template data-setup="cluster">${setup.cluster}</template>
      <div class="s-offline" data-for="local">${t('Для отладки достаточно throng.','You only need throng for local runs.')}</div></div>`;
  }
  function python(name='run.py',bottom='') {
    return `<div class="s-box s-python">${header('python',name,'code')}${pre('python',py)}${bottom}</div>`;
  }
  const stack=(...parts)=>`<div class="s-stack">${parts.join('')}</div>`;
  const modeArt=(a,b)=>`<div class="s-title-art"><h3>Python <em>SDK</em></h3>${illustration(a,b)}</div>`;
  const status=()=>`<div class="s-terminal-result">${label(t('Пример вывода','Example output'))}<samp>42</samp></div>`;
  const sampleHint=t('В папке проекта есть script.py. Он печатает результат.','The project folder contains script.py. It prints the result.');
  const bundle=t('Для пробы создайте папку с run.py и script.py.','Try it in a folder containing run.py and script.py.');
  const caption=t('Объедините свои устройства в кластер. Отправляйте команды из Python и читайте их вывод в .stdout.','Use your devices as one cluster. Send a command from Python and read the output in .stdout.');
  const modePair=()=>switcher([t('На этом ПК','This computer'),t('В кластере','Your cluster')],[],[],'');
  const exampleSource=`<div class="s-example-code"><strong>script.py</strong>${pre('sample',sample)}</div>`;
  const variants={
    11:()=>`${eyebrow()}${modeArt('baybook','mesh')}
      ${intro(t('Работайте со всеми устройствами как с одним кластером. Метод run() отправляет команду, а .stdout содержит её вывод.','Use your devices as one cluster. Call run() from Python and read the command’s output in .stdout.'))}
      ${switcher([t('На этом ПК','This computer'),t('В кластере','Your cluster')])}${commandLocation()}
      ${install()}${python('run.py',`<div class="s-folder">${svg('folder')}${bundle}</div>`)}
      ${links()}`,
    12:()=>`${head()}
      ${intro(t('Отправьте команду в свой кластер. Compute выберет свободное устройство, а SDK вернёт результат в ваш код.','Send a command to your cluster of devices. Compute picks an idle one and the SDK returns the result to your code.'))}
      ${modePair()}
      <div class="s-route">
        <div>${art('baybook')}<strong>run()</strong></div><i>${svg('next')}</i>
        <div>${illustration('study','mesh')}<strong>${modes(t('Копия папки','Local copy'),t('Ваш кластер','Your cluster'))}</strong></div><i>${svg('next')}</i>
        <div>${art('results')}<strong>.stdout</strong></div>
      </div>
      ${sub(t('Для отладки directories копирует проект на этом ПК. Файлы остаются здесь.','For debugging, directories copies your project on this computer. Files stay here.'),t('mutacomp передаст в кластер команду и рабочую папку со script.py.','mutacomp sends the command and the folder containing script.py to your cluster.'))}
      ${stack(install(),python())}
      ${explainLinks()}`,
    13:()=>`<div class="s-guide-title">${head()}${art('programchip')}</div>
      ${intro(t('Проверьте команду локально. Когда она готова, отправьте её в кластер своих устройств и получите ответ прямо в Python.','Test a command locally. When it’s ready, send it to your own cluster and get the result back in Python.'))}
      ${switcher([t('Отладить','Debug'),t('Выполнить','Run on Compute')],[t('На этом ПК','Local copy'),t('В кластере','Your cluster')],[],'')}
      ${sub(t('Выберите directories, чтобы запустить script.py в копии текущей папки без Compute.','Select directories to run script.py in a copy of the working folder without Compute.'),t('Через mutacomp на свободное устройство попадут команда и папка со script.py.','mutacomp sends your command and the folder containing script.py to an idle device.'))}
      ${stack(python('run.py',`<div class="s-return">${svg('returns')}${t('В .stdout вернётся вывод script.py.','Read what script.py printed in .stdout.')}</div>`),install(t('Терминал','Terminal')))}
      ${links('s-flat')}`,
    14:()=>`${head()}${intro(t('Ваши устройства работают как один кластер. Отправляйте команды из кода и читайте результат через .stdout.','Your devices work as a single cluster. Send commands from your code and read the output in .stdout.'))}
      ${switcher([t('Этот компьютер','This computer'),t('Мой кластер','My cluster')],[],['studybay','serverbaylit'],t('Где запустить script.py?','Where should script.py run?'))}
      ${sub(t('На этом ПК throng создаёт копию папки со script.py для отладки. Токен Compute не нужен.','throng makes a local copy of the folder containing script.py for debugging. No Compute token is needed.'),t('Агент на свободном устройстве выполнит команду в изоляте с копией вашей рабочей папки.','An idle device runs your command in an isolate with a copy of your working folder.'))}
      ${stack(install(),python())}${links('s-light')}`,
    15:()=>`${head()}${intro(caption)}
      ${switcher([t('Локальная отладка','Debug locally'),t('Кластер Compute','Compute cluster')],[],[],'')}
      ${install()}
      ${python('run.py',`<div class="s-inspect">
        <div role="group" aria-label="${t('Пояснения к коду','Code walkthrough')}">${[t('Плагин','Plugin'),t('Команда','Command'),result].map((name,i)=>`<button type="button" aria-pressed="${i===0}" data-step="${i}">${name}</button>`).join('')}</div>
        <div class="s-explanations" aria-live="polite">
          <div data-help="0">${modes(t('directories создаёт локальную копию рабочей папки. Так можно проверить команду без Compute.','directories makes a local copy of the working folder so you can debug without Compute.'),t('mutacomp отправляет команду и файлы из текущей папки на свободное устройство кластера.','mutacomp sends your command and the files in the current folder to an idle device in your cluster.'))}</div>
          <div data-help="1" hidden>${modes(t('run() запускает python3 script.py на этом компьютере. Положите script.py в рабочую папку.','run() executes python3 script.py on this computer. Put script.py in the working folder.'),t('run() запускает python3 script.py в одноразовом изоляте. Положите script.py в рабочую папку.','run() executes python3 script.py in a disposable isolate. Put script.py in your working folder.'))}</div>
          <div data-help="2" hidden>${t('Если script.py печатает 42, в .stdout вернётся строка с числом 42. print() покажет её у вас.','If script.py prints 42, .stdout holds the text 42. The outer print() displays it on your machine.')}</div>
        </div></div>`)}
      ${explainLinks()}`,

    16:()=>`${head()}${intro(t('Отправьте команду в кластер своих устройств. Всё, что напечатает script.py, вернётся в Python через .stdout.','Run script.py on your cluster of devices. Everything the script prints comes back to Python in .stdout.'))}
      <div class="s-math">
        <div class="s-math-caption">${label(t('Пример','Example'))}
          <button type="button" data-trace>${svg('play')}${t('Показать путь','Trace example')}</button>
        </div>
        <div class="s-calc">
          ${exampleSource}${svg('next')}
          <div class="s-hop">${illustration('mac','mesh')}<span>${modes(t('Этот ПК','This PC'),t('Кластер','Cluster'))}</span></div>
          ${svg('next')}<div class="s-number"><strong>.stdout</strong><samp>42</samp></div>
        </div>
        ${modePair()}
      </div>
      ${sub(t('Для проверки на этом ПК SDK создаст копию папки со script.py.','Test on this computer in a copy of the folder containing script.py.'),t('Свободное устройство получит копию рабочей папки и запустит script.py.','An idle device gets a copy of the working folder and runs script.py.'))}
      ${stack(install(),python())}${links('s-flat')}`,
    17:()=>`<div class="s-computer">
        ${head('Python <em>SDK</em>')}
        ${intro(t('Отправляйте команды из Python в кластер своих устройств и получайте вывод обратно через .stdout.','Send commands from Python to your own cluster of devices and read their output in .stdout.'))}
        <div class="s-keys">
          ${switcher([t('Локально','Debug here'),t('В кластер','Use cluster')],[],['baybook','mesh'],'')}
        </div>
        ${sub(t('Для отладки directories запустит script.py в копии папки на этом компьютере.','Debug with directories in a local copy of the folder containing script.py.'),t('Compute выберет свободное устройство и передаст ему команду вместе с рабочей папкой.','Compute chooses an idle device and sends it your command and working folder.'))}
        ${stack(install(),python())}
        <div class="s-grille"><span></span>${svg('star')}<i></i></div>
        ${links('s-buttons')}</div>`,
    18:()=>`${eyebrow('Mutating Compute / Python SDK')}
      <h3>${t('Где запустить<br><em>команду?</em>','Where should<br><em>it run?</em>')}</h3>
      ${intro(t('С Python SDK ваши устройства доступны как один кластер. Выберите плагин для run(), а результат читайте в .stdout.','The Python SDK lets you use your devices as one cluster. Pick a plugin for run() and read the result in .stdout.'))}
      <div class="s-editor">
        ${switcher(['directories','mutacomp'],[t('Отладка здесь','Debug locally'),t('Кластер Compute','Compute cluster')],[],'')}
        ${python('run.py',sub(t('directories запускает script.py во временной копии рабочей папки на этом ПК.','directories runs script.py in a temporary copy of the working folder on this computer.'),t('mutacomp передаст рабочую папку и команду свободному устройству в кластере.','mutacomp sends the working folder and the command to an idle device in the cluster.')))}
        ${install(t('Зависимости','Dependencies'))}
      </div>${explainLinks()}`,
    19:()=>`${head()}${intro(t('Объедините устройства в кластер. Compute выберет свободное устройство для каждой команды и вернёт вывод в .stdout.','Send commands to your devices as one cluster. Compute picks an idle device for each job and returns the output in .stdout.'))}
      ${modePair()}
      <div class="s-dispatch">
        <div class="s-demo-title">${label(t('Пример · 3 устройства','Example · 3 devices'))}<button type="button" data-assign>${svg('next')}${t('Ещё команда','Next command')}</button></div>
        <div class="s-hosts" aria-hidden="true">
          ${['baybook','baymini','baypc'].map((name,i)=>`<div data-host="${i}">${art(name)}<span>${i===0?t('Этот ПК','This PC'):t('Устройство ','Device ')+(i+1)}</span></div>`).join('')}
        </div>
        <div class="s-dispatch-status" aria-live="polite"></div>
      </div>
      ${sub(t('Отладка через directories использует локальную копию проекта. Кластер не нужен.','Debug with directories in a local project copy. No cluster is required.'),t('Через mutacomp команда и папка со script.py попадут на выбранное устройство.','mutacomp sends the command and the folder containing script.py to the selected device.'))}
      ${stack(install(),python())}${links('s-flat')}`,
    20:()=>`${head()}${intro(t('Вызовите run() в своём коде. Python SDK передаст команду в кластер ваших устройств и вернёт вывод в .stdout.','Call run() in your code. The Python SDK sends a command to your cluster of devices and returns the output in .stdout.'))}
      <div class="s-project">
        <div class="s-project-top">${art('pyjob')}<div><strong>${t('Папка проекта','Project folder')}</strong>${text(t('run.py запускает script.py и читает его вывод.','run.py launches script.py and reads its output.'))}</div></div>
        ${switcher([t('На этом ПК','This computer'),t('Кластер Compute','Compute cluster')],[],[],'')}
        ${sub(t('directories проверяет команду на локальной копии папки.','directories tests your command in a local copy of the folder.'),t('mutacomp отправляет файлы этой папки на свободное устройство.','mutacomp sends this folder’s files to an idle device.'))}
      </div>
      <div class="s-files">
        ${install()}
        <div class="s-box s-python">
          <div class="s-bar s-tabs"><div role="group" aria-label="${t('Открыть файл','Open file')}">
            <button type="button" data-file="python" aria-pressed="true">run.py</button>
            <button type="button" data-file="sample" aria-pressed="false">script.py</button></div>${copy('python')}</div>
          ${pre('python',py)}<div class="s-sample-pane" hidden>${pre('sample',sample)}${text(sampleHint)}</div>
          ${status()}
        </div>
      </div>${explainLinks()}`
  };
  return `<div class="py-layout sdk s-${n}" data-sdk="${n}" data-mode="cluster">
      ${variants[n]()}<span class="py-feedback" role="status"></span></div>`;
}

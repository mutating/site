// Setup once, choose a real tool, watch an idle host take the job.
// All examples are local and deterministic. Layouts share a small simulation.
export const mixNames=['Домашний автомат','Из чертежа в объём','После работы','Коммутатор','Хватай задачу','Три шага','Под поверхностью','Свободные руки','Селектор','Путь команды'];
const toolNames=['GitHub Actions','Python','pytest'];
const jobNames=['Собрать проект','Обработать данные','Запустить тесты'];
const headings=['Сборка в GitHub Actions','Команда из Python','Тесты в pytest'];
const glyphs=['git','code','test'];
const pictures=['sprout','brackets','verify'];
const things=['gitbox','programchip','flasks'];
const machines=['Ноутбук','Домашний ПК','Mac mini'];
const cards=[
  'Настройте сборку в репозитории. После push её подхватит свободный компьютер.',
  'Опишите задачу в throng. Плагин mutacomp отправит её в пул.',
  'Подключите throngtest, чтобы разделить долгие тесты между свободными машинами.'
];
const labels=['Сборка после push в репозиторий','Команда через throng и mutacomp','Параллельные тесты с throngtest'];
const actions=['Через GitHub Actions после push','Из Python с throng и mutacomp','Из pytest с плагином throngtest'];

function drawnRail(){
  return `<svg class="m-guides" viewBox="0 0 1000 257" fill="none" aria-hidden="true">
    <defs>
      <pattern id="m-dots" width="17" height="17" patternUnits="userSpaceOnUse"><circle cx="9" cy="9" r="1.2" fill="currentColor" opacity=".26"/></pattern>
      <pattern id="m-line" width="9" height="9" patternUnits="userSpaceOnUse"><path d="M0 0v9" stroke="currentColor" stroke-width="3"/></pattern>
      <g id="m-screw"><circle r="15" fill="var(--bg)"/><circle r="8" stroke="none" fill="var(--hot)"/><path d="m-4-4 8 8" stroke-width="2"/></g>
    </defs>
    <rect width="1000" height="257" fill="url(#m-dots)"/>
    <g stroke="currentColor" stroke-linejoin="round" stroke-width="3">
      <rect x="25" y="20" width="950" height="32" rx="16"/><path d="M85 36h830" stroke-dasharray="4 8"/>
      <use href="#m-screw" x="43" y="36"/><use href="#m-screw" x="957" y="36"/>
      <path d="M175 54v184M500 54v184M825 54v184" stroke-width="2" opacity=".4" stroke-dasharray="6 9"/>
    </g></svg>`;
}
function drawnHead(){
  return `<svg class="m-outline" viewBox="-100 0 200 250" fill="var(--bg)" aria-hidden="true" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="3">
    <rect x="-83" y="3" width="166" height="67" rx="17"/><path d="M-36 4v64M36 4v64M-55 71v23H55V71"/>
    <use href="#m-screw" x="-59" y="36"/><use href="#m-screw" x="59" y="36"/>
    <path d="M0 13Q4 33 23 36Q4 40 0 59Q-5 40-23 36Q-4 33 0 13" stroke="none" fill="var(--hot)"/>
    <rect x="-32" y="94" width="64" height="45" rx="7"/><rect x="-20" y="94" width="40" height="44" fill="url(#m-line)"/>
    <path d="M-16 139v32h32v-32M-71 222l-4-31 41-32h68l41 32-4 31-13 13 2-33-32-22h-56l-32 22 2 33Z"/>
    <use href="#m-screw" x="-67" y="194"/><use href="#m-screw" x="67" y="194"/>
  </svg>`;
}

export function mixSection(i,{index,agentLink,img,icon,light,download,target}){
  const setup=`Установите ${agentLink} на каждый компьютер и войдите в один аккаунт. Агент объединит устройства в ваш пул.`;
  const choices=(titles=headings,copy=cards,art=pictures,arrow='next')=>`<div class="m-tools" role="group" aria-label="Выберите пример запуска">${titles.map((title,j)=>`<button type="button" data-action="${j}" aria-pressed="${j===0}">
      ${art?img(art[j]):icon(glyphs[j])}<span><strong>${title}</strong>${copy?`<small>${copy[j]}</small>`:''}</span>${arrow?icon(arrow):''}</button>`).join('')}</div>`;
  const status=(key='Пример')=>`<div class="m-status" role="status"><span class="f-mono">${key}</span><span data-outcome></span></div>`;
  const legend=()=>`<div class="m-legend">${machines.map((name,j)=>`<div data-host-id="${j}"><b>${name}</b><small data-busy></small></div>`).join('')}</div>`;
  const spark=()=>`<span class="m-spark">${icon('star')}</span>`;
  const marker=()=>`<div class="m-display" data-indicator="1">${spark()}<i></i></div><div class="m-pilot" data-indicator="2"></div>`;
  const tray=(image='dock')=>`<div class="m-dock">${img(image)}${marker()}</div>`;
  const pod=(j)=>`<div class="m-pod" data-indicator="${j}">${img(['baybook','baypc','baymini'][j])}${j===1?spark():''}</div>`;
  const crane=(line=false)=>`<div class="m-crane ${line?'is-ink':'is-enamel'}">
    ${line?drawnRail():img('track','m-rail')}
    <div class="m-car">${line?drawnHead():`${img('shuttle','m-slider')}<div class="m-arm">${img('picker','m-jaw')}</div>`}
      <div class="m-payload">${line?icon('star'):img('starlet')}</div>
    </div>
  </div>`;
  const rig=(draft=false)=>`<div class="m-rig ${draft?'m-draft':''}" aria-hidden="true">${crane(draft)}
    ${draft?`<div class="m-bays">${machines.map((_,j)=>pod(j)).join('')}</div>`:tray()}
  </div>`;
  const mast=(title,copy)=>`<div class="m-mast"><div>${index}<h2>${title}</h2></div><p>${copy}</p></div>`;
  const caption=(a,b)=>`<div class="m-cap"><b>${icon('star')}${a}</b><span class="f-mono">${b}</span></div>`;
  const deviceList=()=>`<div class="m-hosts">${machines.map((name,j)=>`<div data-host-id="${j}">${img(['codebook','station','mini'][j])}<div><b>${name}</b><small data-busy></small></div></div>`).join('')}</div>`;

  if(i===31)return `<div class="m-mix m-duet">
    <div class="m-sun">${index}<h2>Подключите<br>устройства.</h2><p>${setup}</p>
      ${rig()}${legend()}
    </div>
    <div class="m-launch"><h2>Запускайте задачи<br><em>как привыкли.</em></h2>
      ${choices()}${status()}
    </div>
  </div>`;
  if(i===32)return `<div class="m-mix m-blueprint">
    <div>${index}<h2>Один агент.<br><em>Общий пул.</em></h2>
      <p>Поставьте ${agentLink} на свои устройства. Они подключатся к одной сети, а Compute будет выбирать для ваших задач свободные машины.</p>
      ${choices(jobNames,actions,things)}
    </div>
    <div class="m-plan">${caption('Mutating Compute','Пример работы')}${rig(true)}${legend()}${status('Результат')}</div>
  </div>`;
  if(i===33)return `<div class="m-mix m-evening">
    <div class="m-banner m-sun">
      <div>${index}<h2>Вы пишете код.<br>Пул работает.</h2>
      <p>${setup} Пока вы работаете за ноутбуком, Compute передаёт задачи свободным компьютерам.</p></div>
      <div class="m-city" aria-hidden="true">${tray('twilight')}<div class="m-speech">${light}<span data-report></span></div></div>
    </div>
    ${choices(toolNames,labels,pictures,'arrow')}${status()}
  </div>`;
  if(i===34)return `<div class="m-mix m-switchboard">
    ${mast('Куда уходит<br><em>ваша команда?</em>',`${setup} Выберите задачу и проследите её путь до свободной машины.`)}
    <div class="m-patch">
      <div class="m-send">${choices(toolNames,labels,pictures,null)}</div>
      <div class="m-receive m-sun">${deviceList()}</div>
      <svg aria-hidden="true" class="m-cables"></svg>
    </div>${status()}
  </div>`;
  if(i===35)return `<div class="m-mix m-arcade">
    <div class="m-play">${index}<h2>Вы даёте<br>команду.<br><em>Кто возьмёт?</em></h2>
      <p>${setup} Compute сам найдёт свободную машину.</p>
      ${choices(toolNames,null,['keyci','keypy','keytests'],null)}
      <p data-explanation></p>
    </div>
    <div class="m-game"><div class="m-case" aria-hidden="true">${img('cabinet')}${rig()}</div>${legend()}${status()}</div>
  </div>`;

  if(i===36)return `<div class="m-mix m-fold">
    ${index}
    <div class="m-three">
      <div class="m-sun"><h2>Соберите<br>свой пул.</h2><p>${setup}</p>${img('homebase')}</div>
      <div class="m-choose"><h2>Дайте<br><em>команду.</em></h2>${choices(jobNames,actions,pictures)}</div>
      <div class="m-deliver">
        <h2>Пул выберет<br>машину.</h2>
        <div aria-hidden="true" class="m-delivery">${crane(true)}<div class="m-pair">${pod(1)}${pod(2)}</div></div>
        ${status('Пример')}
      </div>
    </div>
  </div>`;
  if(i===37)return `<div class="m-mix m-cutaway">
    <div class="m-xray">
      <div class="m-lens" style="--seam:39%">
        <div class="m-technical" aria-hidden="true">${img('inkbase')}</div>
        <div class="m-material m-sun" aria-hidden="true">${img('homebase')}</div>
        <div class="m-scan" aria-hidden="true"><span>${icon('swap')}</span></div>
        <input type="range" min="0" max="100" value="39" data-seam aria-label="Показать чертёж комнаты" aria-valuetext="39% чертежа">
      </div>
      ${legend()}${status()}
    </div>
    <div class="m-text">${index}<h2>Ваша комната.<br><em>Ваша сеть.</em></h2>
      <p>${setup} Двигайте ползунок, чтобы увидеть схему сети. Выберите задачу, и Compute направит её на свободную машину.</p>
      ${choices(toolNames,labels,pictures)}
    </div>
  </div>`;
  if(i===38)return `<div class="m-mix m-priority">
    <div class="m-question">${index}<h2>Какие машины<br><em>сейчас свободны?</em></h2><p>Установите ${agentLink} на каждое устройство. Они войдут в один пул. Задачи получают только те компьютеры, за которыми сейчас никто не работает.</p></div>
    <div class="m-desk">
      <div class="m-controls m-sun">
        <h3>Выберите задачу</h3>${choices(toolNames,labels,null)}
        <button type="button" role="switch" aria-checked="false" data-occupied><span>Я за домашним ПК</span><i aria-hidden="true"></i></button>
      </div>
      <div class="m-tables">${rig(true)}${legend()}${status()}</div>
    </div>
  </div>`;
  if(i===39)return `<div class="m-mix m-selector">
    <div class="m-text">${index}<h2>Соберите пул.<br><em>Выберите задачу.</em></h2>
      <p>${setup} Запускайте задачи через привычные инструменты. Compute подберёт свободные устройства.</p>
      <div class="m-console">
        <button type="button" class="m-turn" aria-label="Перейти к следующему примеру запуска">${img('rotary')}</button>
        ${choices(toolNames,labels,null,null)}
      </div>
    </div>
    <div class="m-reel">
      <div class="m-dial-view">
        ${things.map((thing,j)=>`<div class="m-scene" data-card="${j}">${img(thing)}</div>`).join('')}
        <div class="m-readout"><span class="f-mono">Пример запуска</span><h3 data-job-name></h3></div>
        <svg aria-hidden="true" class="m-tracklines" viewBox="0 0 600 106" fill="none" stroke-linecap="round" stroke-width="2">
        <path d="M300 4V55H106Q94 55 94 68V101" stroke-dasharray="3 7" opacity=".5"/>
        <path data-indicator="1" d="M300 4V101"/><path data-indicator="2" d="M300 4V43Q300 55 312 55H494Q506 55 506 68V101"/>
        <circle cx="300" cy="4" r="4"/><circle cx="94" cy="101" r="4"/><circle cx="300" cy="101" r="4"/><circle cx="506" cy="101" r="4"/>
        </svg>
        <div class="m-bays">${machines.map((_,j)=>pod(j)).join('')}</div>
      </div>${legend()}${status()}
    </div>
  </div>`;
  if(i===40)return `<div class="m-mix m-story">
    ${mast('От команды<br><em>до результата.</em>',setup)}
    <div class="m-storyboard">
      <div class="m-steps">
        <h3>Что запустим?</h3>
        ${choices(toolNames,null,null,null)}
        <div class="m-timeline" role="group" aria-label="Этапы запуска">
          ${['Отправка','Выполнение','Результат'].map((s,j)=>`<button data-phase="${j}" type="button" aria-pressed="${j===0}"><b>${s}</b><small data-story-copy></small></button>`).join('')}
        </div>
      </div>
      <div class="m-projector m-sun">
        ${caption('Mutating Compute','Демонстрация')}
        <div class="m-sequence" aria-hidden="true">
          <div class="m-frame">${tray('twilight')}</div>
          <div class="m-frame">${rig()}</div>
          <div class="m-frame">${img('results')}</div>
        </div>
        <button class="m-replay" type="button" data-replay>${icon('play')}<strong>Показать запуск</strong></button>
      </div>
    </div>
  </div>`;
  throw new RangeError('Unknown design '+i);
}

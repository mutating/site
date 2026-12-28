// A room can be the background, a live diagram, or a destination.
// The phase of every illustration is driven by the same three sample launches.
export const interiorNames=['Три комнаты','Рабочий уголок','По схеме','Подключение','Через центр','Из кафе домой','По этажам','На подхвате','В фокусе','На экране'];
const hosts=['Ноутбук','Домашний ПК','Mac mini'];
const tools=['GitHub Actions','Python','pytest'];
const intents=['Собрать проект','Обработать данные','Прогнать тесты'];
const verbs=['Сборка в GitHub Actions','Команда из Python','Тесты в pytest'];
const intro=[
 'Настройте сборку после push в репозиторий.',
 'Опишите задачу в throng и отправьте её через mutacomp.',
 'Подключите throngtest для параллельного запуска.'
];
const sources=['Через GitHub Actions после push','Из Python через throng и mutacomp','Через pytest с плагином throngtest'];
const terse=['Сборка после push','throng + mutacomp','Плагин throngtest'];
const symbols=['git','code','test'];
const tokens=['sprout','brackets','verify'];
const inkStar='<path fill="currentColor" stroke="none" d="M0-15Q2-3 15 0Q2 3 0 15Q-3 3-15 0Q-3-3 0-15"/>';
export function lineHost(j){
 const shapes=[
  '<rect x="17" y="12" width="96" height="60" rx="6"/><rect x="21" y="16" width="88" height="52" rx="3"/><path d="M7 72H123l-5 6H12ZM50 73h30M31 27h12m5 0h21M34 35h8m5 0h12m4 0h20M37 43h23m6 0h11M34 51h10m4 0h18M31 59h22"/><circle cx="95" cy="54" r="8"/><path d="m90 59 10-10"/>',
  `<rect x="29" y="4" width="72" height="71" rx="11"/><rect x="34" y="10" width="62" height="46" rx="9"/><rect x="38" y="14" width="54" height="38" rx="7"/><circle cx="41" cy="65" r="3"/><path d="M74 65h17M35 78h60M51 63v4m4-4v4m4-4v4"/><g transform="translate(65 33)" class="q-led">${inkStar}</g>`,
  [0,1,2].map(n=>`<g transform="translate(0,${9+n*23})"><rect x="19" width="92" height="22" rx="6"/><path d="M29 11h12m4 0h7"/><circle cx="90" cy="11" r="2.7"/><circle class="q-led" cx="102" cy="11" r="2.7" fill="currentColor"/></g>`).join('')
 ];
 return `<svg aria-hidden="true" viewBox="0 0 130 84" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.72" class="q-host">${shapes[j]}</svg>`;
}
const signal=(d,k=1)=>`<path class="q-idle" d="${d}"/><g data-channel="${k}"><path d="${d}"/><path pathLength="100" d="${d}" class="q-sweep"/></g>`;
const pulse=(k)=>`<i class="q-pulse" data-channel="${k}"></i>`;
const slice=(j,img)=>`<div class="q-box" data-channel="${j}" aria-hidden="true">
    ${img(['studybay','homebay','serverbay'][j])}${j?img(j===1?'homebaylit':'serverbaylit','q-on'):''}
  </div>`;
const lineTable=()=>`<div class="q-schematic" aria-hidden="true">
  <svg preserveAspectRatio="none" class="q-branches" viewBox="0 0 600 88" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linejoin="round">
    <path d="M300 8V45H96V82" opacity=".35" stroke-dasharray="5 6"/>
    ${signal("M300 8V82",1)}${signal('M300 8V33Q300 45 312 45H492Q504 45 504 57V82',2)}
    ${[96,300,504].map(x=>`<circle cx="${x}" cy="81" r="4" class="q-terminal"/>`).join('')}
  </svg>
  <div class="q-drawn">${hosts.map((s,j)=>`<div data-channel="${j}">${lineHost(j)}</div>`).join('')}</div>
</div>`;
export function interiorSection(i,{index,agentLink,img,icon}){
 const room=j=>slice(j,img);
 const start=`Установите ${agentLink} на каждый компьютер и войдите в свой аккаунт. Устройства объединятся в один пул.`;
 const buttons=(heads=tools,copy=intro,art=tokens,arrow=true)=>`<div class="q-buttons" role="group" aria-label="Примеры запуска задач">
   ${heads.map((s,j)=>`<button type="button" data-intent="${j}" aria-pressed="${j===0}">
    ${art==='line'?icon(symbols[j]):art?img(art[j]):''}<span><strong>${s}</strong>${copy?`<small>${copy[j]}</small>`:''}</span>${arrow?icon('next'):''}
   </button>`).join('')}</div>`;
 const note=(prefix='Пример')=>`<div class="q-reply" role="status"><b class="f-mono">${prefix}</b><span data-update></span></div>`;
 const legend=()=>`<div class="q-tags">${hosts.map((h,j)=>`<div data-channel="${j}"><b>${h}</b><small data-state="${j}"></small></div>`).join('')}</div>`;
 const lead=(h,p)=>`<div class="q-lead"><div>${index}<h2>${h}</h2></div><p>${p}</p></div>`;
 const roomRoute=()=>`<svg preserveAspectRatio="none" class="q-crossing" viewBox="0 0 1200 89" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" aria-hidden="true">
    ${signal('M195 4V28Q195 42 214 42H581Q600 42 600 28V4',1)}
    ${signal('M195 4V46Q195 73 224 73H977Q1005 73 1005 46V4',2)}
    ${[195,600,1005].map(x=>`<circle class="q-terminal" cx="${x}" cy="5" r="4"/>`).join('')}
 </svg>`;
 const loft=()=>`<div class="q-flat" aria-hidden="true">${img('atrium')}
   <div class="q-pc-screen" data-channel="1">${icon('star')}</div>${pulse(2)}
   <svg viewBox="0 0 780 743" class="q-traces" stroke-width="3.7" fill="none" stroke-linecap="round">
     ${signal('M146 422C106 449 85 535 174 531S299 490 311 422Q319 395 364 387',1)}
     ${signal('M146 422C106 449 85 535 174 531S299 490 311 422Q319 395 364 387C452 367 461 469 553 459',2)}
   </svg>
 </div>`;
 if(i===41)return `<div class="q-study q-suite">
    ${lead('Три комнаты.<br><em>Один пул.</em>',start+' Дайте команду из привычного инструмента. Compute выберет свободный компьютер.')}
    <div class="q-homes"><div class="q-scenes">${[0,1,2].map(room).join('')}</div>${roomRoute()}${legend()}</div>
    ${buttons(tools,terse,'line',false)}
    ${note()}
 </div>`;
 if(i===42)return `<div class="q-study q-corner">
   <div class="q-side">${index}<h2>Соберите пул<br><em>из того, что есть.</em></h2>
    <p>${start} Для каждой задачи Compute найдёт свободную машину.</p>
    ${buttons(intents,sources,'line')}
   </div>
   <div class="q-map">${loft()}
     <div class="q-callout" data-channel="0"><b>Ноутбук</b><small data-state="0"></small></div>
     <div class="q-callout" data-channel="1"><b>ПК</b><small data-state="1"></small></div>
     <div class="q-callout" data-channel="2"><b>Mac mini</b><small data-state="2"></small></div>
     ${note()}
   </div>
 </div>`;
 if(i===43)return `<div class="q-study q-sheet">
    <div class="q-peach">${index}<h2>Один раз<br>подключите<br>устройства.</h2><p>${start} Compute направит каждую задачу на свободную машину.</p>${img('homebase')}</div>
    <div class="q-circuit">
     <h2>А дальше —<br><em>как привыкли.</em></h2>
     ${buttons(verbs,intro,'line')}${lineTable()}${legend()}
    </div>
 </div>`;
 if(i===44)return `<div class="q-study q-join">
    <div class="q-assemble">${index}<h2>Один агент<br><em>для всей сети.</em></h2>
      <p>${start} Подключите ещё один компьютер и посмотрите, как изменится распределение тестов.</p>
      ${buttons(tools,terse,tokens,false)}
    </div>
    <div class="q-sample q-peach">
      <div class="q-count"><h3 data-count-pcs></h3><span class="f-mono">Пример пула</span></div>
      <div class="q-pool">
        ${[0,1,2].map((j)=>`<div data-channel="${j}">${img(['codebook','station','mini'][j])}${pulse(j)}</div>`).join('')}
        <svg class="q-unite" viewBox="0 0 640 290" stroke-width="3.4" fill="none" aria-hidden="true">
          ${signal('M320 66V188Q320 206 299 206H134Q119 206 119 222V306',1)}
          ${signal('M320 66V188Q320 206 341 206H506Q521 206 521 222V318',2)}
        </svg>
        ${img('install','q-chip')}
      </div>
      <button type="button" data-expand aria-pressed="false">${icon('plus')}${icon('minus')}<span>Подключить Mac mini</span></button>
      ${note()}
    </div>
 </div>`;
 if(i===45)return `<div class="q-study q-relay">
    <header>${index}<h2>Выберите задачу.<br><em>Compute выберет компьютер.</em></h2><p>${start}</p></header>
    <div class="q-signal">${buttons(tools,terse,'line',false)}
      <div class="q-core">${img('lumina')}<span class="f-mono">Mutating Compute</span></div>
      <svg class="q-connect" aria-hidden="true"></svg>
      <div class="q-endpoints">${hosts.map((s,j)=>`<div data-channel="${j}">${lineHost(j)}<div><b>${s}</b><small data-state="${j}"></small></div></div>`).join('')}</div>
    </div>${note()}
 </div>`;
 if(i===46)return `<div class="q-study q-away">
    <div class="q-city"><div>${index}<h2>Запустите<br><em>из кафе.</em></h2></div><div><h2>Пусть считает<br><em>домашний ПК.</em></h2></div></div>
    <div class="q-flight">${img('coffeeshop')}
      <div class="q-wire">${img('install')}<span>Mutating Compute</span>
        <svg viewBox="0 0 400 156" fill="none" stroke-width="3" aria-hidden="true">${signal('M3 134Q196 -106 397 134',1)}<circle class="q-terminal" cx="4" cy="134" r="5"/><circle class="q-terminal" cx="396" cy="134" r="5"/></svg>
      </div>${img('cottage')}
    </div>
    <p>Установите ${agentLink} на ноутбук и домашний компьютер. Войдите в один аккаунт на обоих устройствах. Пока домашний ПК свободен, он может выполнять ваши задачи.</p>
    ${buttons(tools,null,'line',false)}${note('В этом примере')}
 </div>`;

 if(i===47)return `<div class="q-study q-tower">
   <div class="q-elevator">
    <div class="q-floors">${[0,1,2].map((j)=>`<div class="q-level" data-channel="${j}">${room(j)}<div><b>${hosts[j]}</b><small data-state="${j}"></small></div></div>`).join('')}</div>
    <div class="q-shaft" aria-hidden="true"><div>${icon('star')}</div></div>
   </div>
   <div class="q-side">${index}<h2>Сеть одна.<br><em>Задачи разные.</em></h2>
      <p>${start} Вы продолжаете работать за ноутбуком, а Compute передаёт команды свободным машинам.</p>
      ${buttons(verbs,intro,tokens)}${note()}
   </div>
 </div>`;
 if(i===48)return `<div class="q-study q-helper">
   <div class="q-poster q-peach">
     <div>${index}<h2>Ваши компьютеры<br>на подхвате.</h2><p>${start} Агент принимает задачи, только пока компьютер свободен.</p></div>
     <div class="q-octopus" aria-hidden="true">${img('anemone')}<div class="q-face">${symbols.map((s,j)=>`<div data-symbol="${j}">${icon(s)}</div>`).join('')}</div></div>
   </div>
   <div class="q-actions">${buttons(intents,sources,tokens,false)}
     <div class="q-meter">${legend()}${note()}</div>
   </div>
 </div>`;
 if(i===49)return `<div class="q-study q-gallery">
   ${lead('Чем занять<br><em>свободный ПК?</em>',start+' Выберите пример, чтобы увидеть, что произойдёт после запуска.')}
   <div class="q-strip" role="group" aria-label="Примеры распределения задач">
    ${[0,1,2].map(j=>`<button type="button" data-intent="${j}" aria-pressed="${j===0}">
      <span class="q-tabhead">${icon(symbols[j])}${tools[j]}${icon('arrow')}</span>
      <span class="q-window">
        ${j<2?room(j+1):`<span class="q-double">${room(1)}${room(2)}</span>`}
        <span class="q-print" aria-hidden="true"><span class="q-arch"></span><span class="q-arch"></span>${j===2?lineHost(1)+lineHost(2):lineHost(j+1)}<i></i></span>
      </span>
      <strong>${intents[j]}</strong><small>${intro[j]}</small>
     </button>`).join('')}
   </div>
   ${note('В вашем пуле')}
 </div>`;
 if(i===50)return `<div class="q-study q-console">
   <div class="q-side">${index}<h2>Дайте команду<br><em>всему пулу.</em></h2>
     <p>${start} Compute сам выберет свободный компьютер. Посмотрите, как это работает.</p>
     ${buttons(verbs,intro,tokens)}
   </div>
   <div class="q-terminal-box">${img('chassis')}
     <div class="q-tube">
      <div class="q-tubehead">${icon('star')} Mutating Compute <span data-program></span></div>
      <div class="q-source" data-line></div>
      ${lineTable()}${legend()}
     </div>
     <button type="button" class="q-rotate" data-next aria-label="Следующий пример" title="Следующий пример">${icon('next')}</button>
   </div>
   ${note('Пример')}
 </div>`;
 throw new RangeError('Unknown interior '+i);
}

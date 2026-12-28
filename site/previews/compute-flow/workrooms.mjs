// 51–60. The pictures, controls and examples all have a readable first frame.
import {lineHost} from './interiors.mjs';
export const roomNames=[
  'По соседству','Кран с задачами','Папки','Кто свободен?','В одном доме',
  'Отчёт на руки','От установки до запуска','Через агента','День и ночь','В луче света'
];
const via=['GitHub Actions','Python','pytest'];
const symbol=['git','code','test'];
const verbs=['Собрать проект','Обработать данные','Запустить тесты'];
const methods=['Сборка в GitHub Actions','Команда из Python','Тесты в pytest'];
const short=['Сборка после push','throng + mutacomp','pytest + throngtest'];
const how=['Настройте запуск сборки после push в репозиторий.','Опишите задачу в throng и отправьте её через mutacomp.','Подключите throngtest для параллельного запуска тестов.'];
const caption=['GitHub Actions запускает сборку после push.','Скрипт передаёт команду через throng и mutacomp.','Плагин throngtest распределяет тесты из pytest.'];
const example=['Собрать новую версию','Сжать фотографии','Запустить тесты'];
const labels=['Ноутбук','Домашний ПК','Mac mini'];
const arches=['pc','mini','pair'];
const signs=['sprout','brackets','verify'];
const objects=['gitbox','programchip','flasks'];
const devices=['baybook','baypc','baymini'];
const group='role="group" aria-label="Примеры запуска"';
const choose=j=>`type="button" data-launch="${j}" aria-pressed="${j===0}"`;
const attached=j=>`data-computer="${j}"`;
const stroke=(d,j)=>`<g ${attached(j)}><path d="${d}"/><path d="${d}" pathLength="100" class="w-ray"/></g>`;
const split=()=>`<svg aria-hidden="true" class="w-divider" viewBox="0 0 600 76" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round">
  ${stroke('M300 0v19q0 18-18 18H162q-18 0-18 18v21',1)}
  ${stroke('M300 0v19q0 18 18 18h120q18 0 18 18v21',2)}
</svg>`;
const rail=()=>`<svg class="w-rail" aria-hidden="true" viewBox="0 0 1200 115" stroke="currentColor" fill="none" stroke-linejoin="round" stroke-width="2">
  <rect x="12" y="17" width="1176" height="14" rx="7"/><path stroke-dasharray="3 5" d="M36 24H1164" opacity=".6"/>
  <circle cx="21" cy="24" r="3"/><circle cx="1179" cy="24" r="3"/>
  <g class="w-car">
    <g fill="var(--bg)"><rect x="-52" y="4" width="104" height="40" rx="12"/><rect x="-19" y="44" width="38" height="18" rx="4"/>
    <path d="M-23 4v40M23 4v40M-9 44v18M9 44v18M-6 62v8h12v-8"/>
    <path d="M-12 70h24l28 15-3 24-9-18-20-11H-8l-20 11-9 18-3-24Z"/></g>
    <g fill="var(--hot)" stroke="none"><circle cx="-37" cy="24" r="7"/><circle cx="37" cy="24" r="7"/>
    <path d="M0 8Q2 22 16 24Q2 26 0 40Q-2 26-16 24Q-2 22 0 8"/></g>
    <circle cx="-33" cy="87" r="5" fill="var(--bg)"/><circle cx="33" cy="87" r="5" fill="var(--bg)"/>
    <path d="M0 82Q2 99 19 101Q2 103 0 120Q-2 103-19 101Q-2 99 0 82" class="w-drop" fill="var(--hot)" stroke="none"/>
  </g></svg>`;

export function roomSection(i,{index,agentLink,img,icon}){
 const intro=`Установите ${agentLink} на каждый компьютер и войдите в один аккаунт. Агент объединит устройства в ваш пул.`;
 const automatic='Свободную машину для каждой задачи выберет Compute.';
 const top=(title,text)=>`<div class="w-head"><div>${index}<h2>${title}</h2></div><p>${text}</p></div>`;
 const print=(art,ink='pen'+art)=>`<span class="w-print" aria-hidden="true">${img(ink,'w-ink')}${img(art,'w-paint')}</span>`;
 const arch=j=>print('arch'+arches[j],'pen'+arches[j]);
 const feedback=(label='Пример')=>`<div class="w-note" role="status"><b class="f-mono">${label}</b><span data-message></span></div>`;
 const methodsList=(titles=methods,detail=how,pics=null)=>`<div class="w-methods" ${group}>${via.map((name,j)=>`<button ${choose(j)}>
   ${pics?print(pics[j]):icon(symbol[j])}<span><strong>${titles[j]}</strong>${detail?`<small>${detail[j]}</small>`:''}</span>${icon('next')}
 </button>`).join('')}</div>`;
 const pills=()=>`<div class="w-pills" ${group}>${via.map((v,j)=>`<button ${choose(j)}>${icon(symbol[j])}${v}</button>`).join('')}</div>`;
 const state=j=>`<span class="w-state"><strong>${labels[j]}</strong><small data-load="${j}"></small></span>`;
 const cable=()=>`<svg class="w-bridges" aria-hidden="true" viewBox="0 0 900 72" stroke="currentColor" fill="none" stroke-width="2.42" stroke-linecap="round">
   ${stroke('M162 3v13q0 14 14 14h260q14 0 14-14V3',1)}
   ${stroke('M162 3v37q0 14 14 14h548q14 0 14-14V3',2)}
   ${[162,450,738].map(x=>`<circle cx="${x}" cy="4" r="4.3" fill="var(--accent)" stroke="none"/>`).join('')}
 </svg>`;
 const hostnames=()=>`<div class="w-hostnames">${labels.map((l,j)=>`<div ${attached(j)}>${state(j)}</div>`).join('')}</div>`;
 const inkHosts=()=>`<div class="w-sketch" aria-hidden="true">${labels.map((l,j)=>`<span ${attached(j)}>${lineHost(j)}</span>`).join('')}${cable()}</div>`;
 if(i===51)return `<div class="w-work w-adjacent">
    <div class="w-front w-peach">${index}<h2>Подключите<br>устройства.</h2><p>${intro}</p>
       <div class="w-layers" aria-hidden="true">${arches.map((name,j)=>`<div data-case-art="${j}">${arch(j)}</div>`).join('')}</div>
    </div>
    <div class="w-back">
      <h2>Выберите,<br><em>что запустить.</em></h2>
      <p>Дайте команду из привычного инструмента. Compute найдёт свободный компьютер.</p>
      ${methodsList(methods,how,signs)}
      ${feedback('В вашем пуле')}
    </div>
 </div>`;
 if(i===52)return `<div class="w-work w-cradle">
    ${top('Один пул.<br><em>Три способа запуска.</em>',intro+' Выберите задачу и посмотрите, как её подхватят свободные компьютеры.')}
    <div class="w-stage">${rail()}<div class="w-portals" ${group}>${via.map((name,j)=>`<button ${choose(j)}>
      ${arch(j)}<span class="w-portlabel">${icon(symbol[j])}${name}${icon('arrow')}</span><small>${how[j]}</small>
    </button>`).join('')}</div></div>${feedback()}
 </div>`;
 if(i===53)return `<div class="w-work w-files">
    <header>${index}<h2>Дайте работу <em>своим компьютерам.</em></h2>
    <p>${intro} ${automatic}</p></header>
    <div class="w-folders" ${group}>${via.map((name,j)=>`<button ${choose(j)}>
     <span class="w-tab">${icon(symbol[j])} ${name}</span>
     <span class="w-sheet"><span class="w-folder-picture">${print(objects[j])}</span>
      <span class="w-details"><strong>${example[j]}</strong><small>${how[j]}</small></span>
      <span class="w-stamp">${icon('next')}<span>${['Домашний ПК','Mac mini','ПК и Mac mini'][j]}</span></span>
     </span></button>`).join('')}</div>
    <div class="w-counter">${inkHosts()}${feedback('На свободных машинах')}</div>
 </div>`;
 if(i===54)return `<div class="w-work w-busy">
   <div class="w-copy">${index}<h2>Кто возьмёт<br><em>вашу задачу?</em></h2>
     <p>${intro} Когда вы за компьютером, агент оставляет его вам. Задачи получают только свободные машины.</p>
     ${methodsList(methods,how)}
   </div>
   <div class="w-playground">
     <div class="w-sender"><span>${img('codebook')}<b>Ваш ноутбук</b></span><span class="w-dash"></span><span>${img('install')}<b>Mutating Compute</b></span></div>${split()}
     <div class="w-pair">${[1,2].map(j=>`<div ${attached(j)}>
       ${print(devices[j])}${state(j)}
       <button type="button" data-user="${j}" aria-pressed="false" aria-label="Я работаю за ${labels[j]}"><i></i>Я за ${j===1?'ПК':'Mac mini'}</button>
     </div>`).join('')}</div>
     ${feedback('Пример')}
   </div>
 </div>`;
 if(i===55)return `<div class="w-work w-building">
    <div class="w-windows">
      <div class="w-facade" aria-hidden="true">${img('penhouse','w-ink')}${[0,1,2].map(j=>`<div ${attached(j)}>${img('blockhouse3d')}</div>`).join('')}</div>
      ${cable()}${hostnames()}
    </div>
    <div class="w-ground">
      <div>${index}<h2>Ноутбук — вам.<br><em>Сборку — пулу.</em></h2>
        <p>${intro} Пока вы пишете код, свободные компьютеры выполняют ваши команды.</p></div>
      <div>${methodsList(verbs,caption)}${feedback()}</div>
    </div>
 </div>`;
 if(i===56)return `<div class="w-work w-output">
   <div class="w-copy">${index}<h2>Где запустили,<br><em>там и результат.</em></h2>
     <p>${intro} Задачу выполнит свободный компьютер, а ответ вернётся туда, откуда вы её отправили.</p>
     ${methodsList(methods,how,objects)}
   </div>
   <div class="w-exhibit">
     <div class="w-feeder">${img('feedunit')}
       <div class="w-throat"><div class="w-ticket" role="status">
         <span class="w-tickethead">${icon('star')} Mutating Compute <b>Пример</b></span>
         <strong data-print-title></strong>${inkHosts()}
         <div class="w-docket"><small>Запуск</small><b data-delivery></b><small>Устройства</small><b data-recipient></b><small>Результат</small><b data-report></b></div>
         <div class="w-upshot">${icon('check')}<span data-return></span></div>
       </div></div>
     </div>
   </div>
 </div>`;
 if(i===57){
   const steps=['Установите агент','Соберите пул','Дайте команду'];
   const hints=['Поставьте Mutating Compute Agent на каждый компьютер, который хотите подключить.',
     'Войдите в один аккаунт на всех устройствах. Они появятся в общем пуле.',
     'Запустите сборку, скрипт или тесты. Compute выберет свободную машину.'];
   const drawings=[print('install'),print('homebase','inkbase'),print('dock','inkdock')];
   return `<div class="w-work w-sequence">
    <div class="w-prelude"><div>${index}<h2>От установки <em>до запуска.</em></h2></div><span>Скачать ${agentLink} ${icon('download')}</span></div>
    <div class="w-steps" role="group" aria-label="Этапы подключения">
      ${steps.map((s,j)=>`<button type="button" data-step-key="${j}" aria-pressed="${!j}">
       <span class="w-progress"><b>${j+1}</b><i></i>${icon('next')}</span>
       <span class="w-figure">${drawings[j]}</span>
       <strong>${s}</strong><small>${hints[j]}</small>
      </button>`).join('')}
    </div>
    <div class="w-showcase"><div>${pills()}<p data-sample></p></div>
      ${inkHosts()}${feedback('Пример запуска')}</div>
   </div>`;
 }
 if(i===58)return `<div class="w-work w-route">
   <header>${index}<h2>Вы даёте команду.<br><em>Compute находит свободный ПК.</em></h2>
     <p>${intro} Выберите пример и проследите путь задания.</p></header>
   <div class="w-map">${methodsList(via,short)}
     <div class="w-pivot">${img('oddstar')}<b>Mutating Compute</b></div>
     <div class="w-destinations">${[1,2].map(j=>`<div ${attached(j)}>${print(devices[j])}${state(j)}</div>`).join('')}</div>
     <svg class="w-cables" aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="2.5"></svg>
   </div>${feedback()}
 </div>`;
 if(i===59)return `<div class="w-work w-shift">
   <div class="w-dayboard">
     <div class="w-time">
       <svg viewBox="0 0 560 146" class="w-sky" aria-hidden="true" fill="none" stroke="currentColor">
         <path d="M20 135Q280 -105 540 135" stroke-dasharray="4 6" stroke-width="2"/>
         ${Array.from({length:13},(_,j)=>`<circle cx="${20+520*j/12}" cy="${135-480*(j/12)*(1-j/12)}" r="${j%3?2:3.6}" fill="currentColor"/>`).join('')}
         <g class="w-sun"><circle r="14" fill="currentColor"/><path d="M0 -27v6M0 27v-6M27 0h-6M-27 0h6M-19-19l4 4M19-19l-4 4M-19 19l4-4M19 19l-4-4" stroke-width="3.4" stroke-linecap="round"/></g>
         <path class="w-moon" d="M9-22A23 23 0 1 0 23 10A22 22 0 0 1 9-22Z" fill="currentColor"/>
       </svg>
       <output for="w-clock" data-moment></output>
     </div>
     <div class="w-roompair">${[1,2].map(j=>`<div ${attached(j)}>${arch(j-1)}${state(j)}</div>`).join('')}</div>
     <div class="w-timebox"><label for="w-clock">Время в примере</label><input id="w-clock" type="range" min="9" max="21" value="15" step="1" aria-label="Время в примере"><span><b>9:00</b><b>21:00</b></span></div>
   </div>
   <div class="w-copy">${index}<h2>Вы за работой.<br><em>А второй ПК?</em></h2>
    <p>${intro} Если вы заняты на одном компьютере, задачи возьмёт другой. Передвиньте ползунок, чтобы посмотреть, как меняется ваш пул за день.</p>
    ${methodsList(via,caption)}${feedback('В это время')}
   </div>
 </div>`;
 if(i===60)return `<div class="w-work w-spot">
    <div class="w-banner">
       <div class="w-copy w-peach">${index}<h2>Подключите<br>один раз.</h2><p>${intro} Для каждой новой задачи Compute найдёт свободную машину.</p></div>
       <div class="w-theatre">
         <div class="w-lamps" aria-hidden="true">${[1,2].map(j=>`<div ${attached(j)}>
           <svg viewBox="0 0 100 90" fill="var(--paper)" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round"><path d="M50 0V38"/><rect x="42" y="26" width="16" height="22" rx="4"/><ellipse cx="50" cy="75" rx="17" ry="10"/><path d="M15 75C17 27 83 27 85 75Z"/><path d="M25 68H75"/></svg><i></i>
         </div>`).join('')}</div>
         <div class="w-shells">${[0,1,2].map(j=>`<div ${attached(j)}>${print(devices[j])}</div>`).join('')}</div>
         ${cable()}${hostnames()}
       </div>
    </div>
    <div class="w-run"><h2>Запускайте <em>как привыкли.</em></h2>${feedback()}</div>
    <div class="w-buttons" ${group}>${via.map((v,j)=>`<button ${choose(j)}>
      ${print(signs[j])}<span><strong>${v}</strong><small>${how[j]}</small></span>${icon('arrow')}</button>`).join('')}</div>
 </div>`;
 throw new RangeError('Unknown design '+i);
}

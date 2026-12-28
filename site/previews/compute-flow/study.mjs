// Ten variations on 18. Keep setup and work distinct, even without interaction.
export const studyNames=['За одним столом','Общая линия','Помощник','Связи','Механика','Три клавиши','Один и три','Мой набор','Под стеклом','На практике'];

const sources=['GitHub Actions','Python','pytest'];
const objects=['sprout','brackets','verify'];
const symbols=['git','code','test'];
const tasks=['Сборки','Команды','Тесты'];
const fullTitles=['Сборки из GitHub Actions','Команды из Python','Тесты из pytest'];
const descriptions=[
  'Подключите репозиторий. При отправке кода сборку подхватит свободный компьютер.',
  'Опишите задачу с помощью throng. Плагин mutacomp передаст её свободной машине.',
  'Подключите throngtest. Плагин распределит долгие тесты между свободными компьютерами.'
];
function instruments(){
  return `<svg viewBox="0 0 660 394" class="z-machine" aria-hidden="true" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="2.25">
  <defs>
    <pattern id="z-dots" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="8" cy="8" r=".85" fill="currentColor" opacity=".32" stroke="none"/></pattern>
    <pattern id="z-vents" width="6" height="8" patternUnits="userSpaceOnUse"><path d="M2 0v8" opacity=".6"/></pattern>
    <g id="z-pin"><circle r="11" class="z-fill"/><circle r="5" class="z-hot"/><path d="m-3-3 6 6" stroke-width="1.4"/></g>
    <g id="z-asterisk" class="z-hot"><path d="M0-23C4-6 7-5 23 0 6 5 4 7 0 22-4 6-5 5-23 0-5-5-4-6 0-23Z"/></g>
    <g id="z-pad"><rect x="-89" y="0" width="178" height="18" rx="6" class="z-fill"/><rect x="-82" y="4" width="28" height="10" rx="3" fill="url(#z-vents)"/><use href="#z-pin" transform="translate(72 9) scale(.54)"/></g>
  </defs>
  <rect width="660" height="394" fill="url(#z-dots)" stroke="none"/>
  <g opacity=".72"><rect x="24" y="39" width="612" height="18" rx="9"/><path d="M62 48h536" stroke-dasharray="3 6"/><use href="#z-pin" x="36" y="48"/><use href="#z-pin" x="624" y="48"/></g>
  <g transform="translate(0,0)" class="z-claw">
    <rect x="-48" y="27" width="96" height="41" rx="9" class="z-fill"/><path d="M-20 28v40m40-40v40M-33 69v16h66V69"/>
    <rect x="-23" y="68" width="46" height="36" rx="5" class="z-fill"/><rect x="-9" y="70" width="18" height="33" fill="url(#z-vents)"/>
    <path d="M-14 104v18m27-18v18M-54 168l-4-28 30-18h56l30 18-4 28M-46 168l7-23 17-10h44l17 10 7 23" class="z-fill"/>
    <use href="#z-pin" x="-33" y="48"/><use href="#z-pin" x="33" y="48"/>
    <use href="#z-pin" x="-48" y="141"/><use href="#z-pin" x="48" y="141"/>
    <use href="#z-asterisk" transform="translate(0 170) scale(.77)" class="z-dispatch"/>
  </g>
  <g transform="translate(119 320)">
    <rect x="-79" y="-97" width="158" height="88" rx="9" class="z-fill"/>
    <rect x="-73" y="-91" width="146" height="76" rx="5"/>
    <path d="M-96-9H96L90 0H-90Z" class="z-fill"/><path d="M-13-8h26M-59-75h33m5 0h22m-54 11h19m6 0h40m-66 11h64m-59 11h19m6 0h26m-61 11h40" stroke-width="3"/>
    <use href="#z-pad"/><circle cx="50" cy="-51" r="12"/><path d="M44-46l12-11"/>
  </g>
  <g transform="translate(330 320)" data-terminal="0">
    <rect x="-69" y="-120" width="138" height="117" rx="19" class="z-fill"/>
    <rect x="-59" y="-110" width="118" height="77" rx="13"/><rect x="-53" y="-103" width="106" height="63" rx="12"/>
    <rect x="-46" y="-24" width="34" height="12" fill="url(#z-vents)"/><circle cx="42" cy="-17" r="4"/>
    <use href="#z-asterisk" transform="translate(0 -71) scale(.84)" class="z-mark"/><use href="#z-pad"/>
  </g>
  <g transform="translate(541 320)" data-terminal="1">
    ${[0,1,2].map(j=>`<g transform="translate(0 ${-j*34})"><rect x="-67" y="-35" width="134" height="33" rx="8" class="z-fill"/><path d="M-55-21h22m-22 5h22"/><circle cx="52" cy="-19" r="4" class="z-mark z-hot"/><circle cx="40" cy="-19" r="3"/></g>`).join('')}
    <use href="#z-pad"/>
  </g>
  <path d="M119 339v10q0 10 12 10h398q12 0 12-10v-10M330 359v-20" stroke-width="3" stroke="var(--accent)"/>
  <circle cx="330" cy="359" r="5" class="z-hot"/>
  </svg>`;
}
export function studySection(i,{index,agentLink,img,icon,light,download,target}){
  const list=(art=objects,heads=fullTitles,copy=descriptions)=>`<div class="z-list">${heads.map((title,j)=>`<article>${art?img(art[j]):icon(symbols[j])}<div><h3>${title}</h3><p>${copy[j]}</p></div></article>`).join('')}</div>`;
  const steps=(prompt,cap)=>`<span class="f-mono z-kicker">${prompt} / ${cap}</span>`;
  const get=(label='Скачать агент')=>`<a class="z-dl" href="${download}"${target}>${label}${icon('download')}</a>`;
  const pool=(a)=>`<div class="z-note">${light}${a}</div>`;
  const run=(labels=fullTitles,copy=descriptions)=>`<div class="z-pick" role="group" aria-label="Способ запуска">${labels.map((label,j)=>`<button data-jobtype="${j}" aria-pressed="${j===0}">${icon(symbols[j])}<span><strong>${label}</strong><small>${copy[j]}</small></span>${icon('next')}</button>`).join('')}</div>`;
  const example=()=>`<div class="z-status" role="status"><b class="f-mono">Пример</b><span data-feedback></span></div>`;
  const short=[
    'При отправке кода свободный ПК берёт сборку из GitHub Actions.',
    'Скрипт с throng и mutacomp отправляет команду свободной машине.',
    'Плагин throngtest делит тесты между свободными устройствами.'
  ];
  if(i===21)return `<div class="z-studio">
    <div class="z-cozy">${index}
      <h2>Один раз<br>подключите<br>устройства.</h2>
      <p>Установите ${agentLink} на каждый компьютер и войдите в один аккаунт. Агент объединит их в вашу вычислительную сеть.</p>
      ${img('homebase')}
    </div>
    <div class="z-guide"><h2>Запускайте задачи<br><em>как привыкли.</em></h2>${list()}</div>
  </div>`;
  if(i===22)return `<div class="z-wide">
    <div class="z-intro"><div>${index}<h2>Один раз соберите<br><em>свою сеть.</em></h2></div>
    <p>Установите ${agentLink} на свои компьютеры и войдите в один аккаунт. Теперь можно дать команду всей сети. Compute сам найдёт свободное устройство.</p></div>
    <div class="z-strip">${img('ribbonpool')}</div>
    <div class="z-runs"><h3>Запускайте задачи как привыкли.</h3>${list(null,sources,short)}</div>
  </div>`;
  if(i===23)return `<div class="z-helper">
    <div class="z-helper-side">${index}
      <h2>Один агент.<br><em>Вся ваша сеть.</em></h2>
      <p>Поставьте ${agentLink} на каждый компьютер. Войдите в свой аккаунт, и устройства окажутся в одном пуле.</p>
      <div class="z-beast">${img('connector')}<span aria-hidden="true"></span></div>
    </div>
    <div class="z-requests">
      <h2>Чем займёмся?</h2>
      ${run(['Собрать проект','Обработать данные','Прогнать тесты'],['Запустите сборку через GitHub Actions.','Передайте команду из Python через throng и mutacomp.','Запустите pytest с плагином throngtest.'])}
      ${example()}
    </div>
  </div>`;
  if(i===24)return `<div class="z-paths">
    ${index}
    <div class="z-topline">
      <div><h2>Подключите <br>один раз.</h2><p>Установите ${agentLink} на устройства. Агент объединит их в один пул.</p></div>
      <div><h2>Запускайте<br><em>когда нужно.</em></h2><p>Выберите пример. Compute направит задачу свободным компьютерам в вашем пуле.</p></div>
    </div>
    <div class="z-dispatcher">
      <div class="z-computers">${['Рабочий ноутбук','Домашний ПК','Mac mini'].map((name,j)=>`<div data-device="${j}">${img(['codebook','station','mini'][j])}<div><b>${name}</b><small data-work></small></div></div>`).join('')}</div>
      <svg class="z-fibres" aria-hidden="true"></svg>
      <div class="z-hub">${img('install')}<span>Compute</span></div>
      ${run(sources,['Собрать новую версию приложения','Обработать данные с throng и mutacomp','Разделить тесты через throngtest'])}
    </div>
    ${example()}
  </div>`;
  if(i===25)return `<div class="z-factory">
    <div class="z-print">${index}<h2>Один раз<br>соберите <em>пул.</em></h2>
      <p>Установите ${agentLink} на свои компьютеры. Они появятся в одной сети. Для каждой команды Compute выберет свободную машину.</p>
      ${run(['Сборка в GitHub Actions','Команда из Python','Тесты в pytest'],['Подключите репозиторий и настройте запуск при каждом push.','Опишите задачу в throng и отправьте её через mutacomp.','Подключите throngtest для параллельного запуска.'])}
    </div>
    <div class="z-mech"><div class="z-mech-top"><span>${icon('star')} Mutating Compute</span><span class="f-mono">Демонстрация</span></div>
      ${instruments()}
      <div class="z-signs"><b>Ноутбук<small>Вы работаете</small></b><b>ПК<small data-runstate></small></b><b>Mac mini<small data-runstate></small></b></div>
      ${example()}
    </div>
  </div>`;
  if(i===26)return `<div class="z-keys">
    <div class="z-rack"><div>${index}<h2>Одна сеть.<br><em>Три способа запуска.</em></h2><p>Установите ${agentLink} на свои устройства. Один аккаунт объединит их в пул. Теперь задачи из ваших инструментов будут получать свободные компьютеры.</p></div>
    <div class="z-keyboard">${img('cabletray')}${pool('Три устройства в одном пуле')}</div></div>
    <div class="z-deck">
      <div class="z-keyset" role="group" aria-label="Примеры запуска">${sources.map((s,j)=>`<button data-jobtype="${j}" aria-pressed="${j===0}">${img(['keyci','keypy','keytests'][j])}<span><strong>${s}</strong><small>${['Соберите проект после push.','Запустите команду через throng и mutacomp.','Распределите тесты через throngtest.'][j]}</small></span></button>`).join('')}</div>
      ${example()}
    </div>
  </div>`;
  if(i===27)return `<div class="z-figures">${index}
    <div class="z-columns">
      <div class="z-one">
        <div class="z-giant">${img('single')}<h2>Один раз<br>настройте<br>сеть.</h2></div>
        <p>Установите ${agentLink} на каждый компьютер. Войдите в один аккаунт. Теперь любой свободный компьютер в вашем пуле может взять задачу.</p>
        ${get()}
      </div>
      <div class="z-three">
        <div class="z-giant">${img('triple')}<h2>Три способа<br>дать ей<br>работу.</h2></div>
        ${list(null,sources,['Запускайте сборки при отправке кода.','Передавайте команды через throng и mutacomp.','Распределяйте тесты через throngtest.'])}
      </div>
    </div>
  </div>`;
  if(i===28)return `<div class="z-mine">
    <div class="z-shelf">
      ${index}<h2>Разные устройства.<br><em>Одна сеть.</em></h2>
      <p>Установите ${agentLink} на каждое устройство и войдите в один аккаунт. Выберите пример, чтобы увидеть, как может выглядеть ваш пул.</p>
      <div class="z-samples" role="group" aria-label="Пример пула">${['Компьютеры','С телефоном','Все вместе'].map((title,j)=>`<button data-kit="${j}" aria-pressed="${j===0}">${title}</button>`).join('')}</div>
      <div class="z-arrange">${['cabletray','workstation','homeset'].map(n=>img(n)).join('')}</div>
      <div class="z-tag" role="status" data-kitlabel>Ноутбук, ПК и Mac mini</div>
    </div>
    <div class="z-agenda">
      <h2>Запускайте задачи<br>как привыкли.</h2>
      ${list(['gitbox','programchip','flasks'],['Собрать проект','Запустить команду','Проверить код'],['Настройте GitHub Actions. Когда вы отправите изменения, свободный компьютер соберёт проект.','Напишите скрипт с throng. Плагин mutacomp передаст команду в ваш пул.','Подключите throngtest к pytest. Свободные устройства разделят работу между собой.'])}
    </div>
  </div>`;
  if(i===29)return `<div class="z-specimen">
    <div class="z-setup">${index}
      <h2>Соберите<br><em>свою сеть.</em></h2>
      <p>Установите ${agentLink} на компьютеры и войдите в свой аккаунт. Агент подключит их к одному пулу.</p>
      ${get()}
    </div>
    <div class="z-bell"><svg viewBox="0 0 500 500" aria-hidden="true">${Array.from({length:38},(_,j)=>`<ellipse cx="250" cy="250" rx="229" ry="${98+j*1.8}" transform="rotate(${j*9} 250 250)" opacity="${.11+.17*Math.sin(j*.6)**2}"/>`).join('')}</svg>${img('terrarium')}</div>
    <div class="z-track"><h2>Дайте ей <br>работу.</h2>${list(null,sources,short)}</div>
  </div>`;
  if(i===30)return `<div class="z-showcase">
    <div class="z-mount">
      <div>${index}<h2>Подключите<br>устройства <em>один раз.</em></h2>
        <p>Установите ${agentLink} и войдите в свой аккаунт на каждом устройстве. Агент объединит их в сеть. Дальше Compute сам найдёт свободную машину для каждой задачи.</p>
      </div>
      ${img('workstation')}
    </div>
    <div class="z-context">
      <h2>Работайте <em>как привыкли.</em></h2>
      ${list(['gitbox','programchip','flasks'],['Сборки','Команды','Тесты'],['Отправьте код в GitHub. Сборку из GitHub Actions выполнит свободный ПК.','Опишите задачу на Python с throng. Плагин mutacomp отправит её в ваш пул.','Запустите pytest с throngtest. Тесты пройдут параллельно на свободных устройствах.'])}
    </div>
  </div>`;
  throw Error('Unknown design '+i);
}

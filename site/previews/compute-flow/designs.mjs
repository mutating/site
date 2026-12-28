// Each composition is independent. The little monospace index belongs to the site.
import { roomNames, roomSection } from './workrooms.mjs';
import { interiorNames, interiorSection } from './interiors.mjs';
import { mixNames, mixSection } from './mix.mjs';
import { studyNames, studySection } from './study.mjs';
import { moreNames, moreSection } from './more.mjs';
export const designs = ['Пульт', 'Сигнал', 'Распаковка', 'Рабочий стол', 'Живой текст', 'Орбита', 'В разрезе', 'Фотолента', 'Частота', 'Ночная смена', ...moreNames, ...studyNames, ...mixNames, ...interiorNames, ...roomNames];
export const num = i => String(i).padStart(2, '0');
const icons = {
  star:'<path fill="currentColor" stroke="none" d="M12 0c2 0 1.3 6.2 4.3 8.3C19 10 24 10.1 24 12s-5.8 1.6-8.2 4.3C14 18.2 14 24 12 24s-2-5.4-4.3-7.9C5.3 13.8 0 14 0 12s5.5-1.8 7.9-4.3C10.2 5.2 10 0 12 0"/>',
  git:'<circle cx="6" cy="5" r="2.5"/><circle cx="18" cy="5" r="2.5"/><circle cx="6" cy="19" r="2.5"/><path d="M6 8v8m12-8c0 7-7 2-12 8"/>',
  code:'<path d="m6 6-5 6 5 6M18 6l5 6-5 6M14.5 3l-5 18"/>',
  test:'<path d="m6 12 4 4 8-8M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"/>',
  next:'<path d="M3 12h17M13 5l7 7-7 7"/>',
  back:'<path d="M21 12H4m7-7-7 7 7 7"/>',
  arrow:'<path d="m6 18 12-12M6 6h12v12"/>',
  download:'<path d="M12 2v13m-5-5 5 5 5-5M3 16v4h18v-4"/>',
  play:'<path d="M6 3 21 12 6 21Z" fill="currentColor" stroke="none"/>',
  grid:'<rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><rect x="14" y="14" width="7" height="7" rx="1.4"/>',
  site:'<rect x="2" y="4" width="20" height="16" rx="3"/><path d="M2 9h20M6 6.5h.1m2.4 0h.1"/>',
  theme:'<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18Z" fill="currentColor" />',
  plus:'<path d="M12 4v16M4 12h16"/>',
  minus:'<path d="M4 12h16"/>',
  swap:'<path d="m6 8 6-5 6 5m-12 8 6 5 6-5"/>',
  check:'<path d="m4 12 5 5L20 6"/>',
  reset:'<path d="M3 5v6h6M3 11a9 9 0 1 1 2 7"/>',
  net:'<circle cx="12" cy="5" r="3"/><circle cx="5" cy="18" r="3"/><circle cx="19" cy="18" r="3"/><path d="M12 8v4M5 15v-3h14v3"/>',
};
export const icon = k => `<svg class="f-symbol" width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">${icons[k]}</svg>`;
const sources = ['GitHub Actions','Python','pytest'];
const tabs = (type='') => `<div class="f-sources ${type}" role="group" aria-label="Способ запуска">${sources.map((x,i)=>`<button type="button" data-source="${i}" aria-pressed="${!i}">${icon(['git','code','test'][i])}<span>${x}</span></button>`).join('')}</div>`;
const img = (key,cl='') => `<img class="f-art ${cl}" alt="" draggable="false" src="art/${key}.webp">`;
const light = '<i class="f-led" aria-hidden="true"></i>';
const cover = () => `<a class="section-index f-index" href="#network"><span class="compute-step">01</span> / Как это работает</a>`;
const button = (key,label,sym='next')=>`<button type="button" class="f-btn" data-${key}>${label}${icon(sym)}</button>`;

export function section(i,ctx = false) {
  const index=cover();
  const download=ctx?'#download':'/ru/products/compute/#download';
  const target = ctx ? '' : ' target="_blank" rel="noopener"';
  const agentLink=`<a class="f-agent-link" href="${download}"${target}>Mutating Compute Agent</a>`;
  const extra=()=>(i>50?roomSection:i>40?interiorSection:i>30?mixSection:i>20?studySection:moreSection)(i,{index,download,target,agentLink,img,icon,light,button,num});
  const inside = [
  ()=>`<div class="f-pilot">
    <div class="f-pilot-copy">${index}
      <h2>Ваши устройства.<br><em>Одна сеть.</em></h2>
      <p>Установите ${agentLink} на каждый компьютер и войдите в свой аккаунт. Агент объединит устройства в пул. Когда вы отправите команду, её подхватит свободная машина.</p>
      <div class="f-pilot-sources"><h3 class="f-mono">Как отправить команду</h3>${tabs()}
        <p class="f-detail" data-explain aria-live="polite"></p>
      </div>
    </div>
    <div class="f-model">
      <div class="f-halo"></div>${img('switchboard')}
      <div class="f-receipt" aria-hidden="true">${light}<b data-job></b><span class="f-transit"></span>Mac mini</div>
    </div>
  </div>`,
  ()=>`<div class="f-signal">
    <header>${index}<h2>Куда попадает <em>команда?</em></h2>
    <p>Установите ${agentLink} на свои устройства. Они подключатся к вашей сети и смогут принимать задания.</p></header>
    <div class="f-path">
      <div class="f-endpoint f-origin"><h3 class="f-mono">Выберите источник</h3>${tabs()}</div>
      <div class="f-field"><canvas data-filaments aria-hidden="true"></canvas><div class="f-orb">${img('pearlcore')}</div>
        <span class="f-mono">Mutating Compute</span></div>
      <div class="f-endpoint f-hosts"><h3 class="f-mono">Устройства в сети</h3>
        ${['MacBook Pro','Mac mini','Mac Studio'].map((title,j)=>`<div class="f-host" data-host="${j}">${img(['notebook','mini','mac'][j])}<span>${title}<small>${['Вы работаете','Выполняет задачу','Свободен'][j]}</small></span></div>`).join('')}
      </div>
    </div>
    <div class="f-signal-caption" aria-live="polite"><span class="f-mono">Пример</span><p data-result></p></div>
  </div>`,
  ()=>`<div class="f-unbox">
    <div class="f-unbox-visual" aria-hidden="true">
      <div class="f-unbox-floor"></div>
      ${['box','mesh','capsule'].map((n,j)=>img(n,`f-kit f-kit-${j}`)).join('')}
      <div class="f-barcode"></div><span class="f-mono">MC — STARTER KIT</span>
    </div>
    <div class="f-unbox-text">${index}
      <div class="f-chapters" role="group" aria-label="Шаг подключения">${['Агент','Сеть','Команда'].map((t,j)=>`<button data-chapter="${j}" aria-pressed="${!j}">${t}</button>`).join('')}</div>
      <div class="f-kits" aria-live="polite">
        <div><h2>Начните<br>с <em>агента.</em></h2><p>Установите Mutating Compute Agent на компьютеры. Соберите их в сеть, чтобы запускать команды из GitHub Actions или Python.</p></div>
        <div hidden><h2>Соберите<br><em>свой пул.</em></h2><p>Войдите в аккаунт на каждом компьютере. Они появятся в одном пуле. Задайте лимиты или разрешите работу только в простое.</p></div>
        <div hidden><h2>Пора дать<br><em>команду.</em></h2><p>Запустите сборку из GitHub Actions или отправьте задачу из Python через throng и mutacomp. Сеть найдёт свободную машину.</p></div>
      </div>
      <div class="f-unbox-actions">${button('advance','К сети')}<a href="${download}"${target}>Скачать агент ${icon('download')}</a></div>
    </div>
  </div>`,
  ()=>`<div class="f-desktop">
    <header>${index}<h2>Дайте компьютерам <em>работу.</em></h2><p>Установите ${agentLink} и войдите в один аккаунт на каждом устройстве. Теперь можно отправлять команды всей сети.</p></header>
    <div class="f-os">
      <svg class="f-wall" viewBox="0 0 1400 560" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <defs><linearGradient id="f-shine" x1="0" y1=".38" x2="1" y2=".68"><stop stop-color="#fec8b9"/><stop offset=".39" stop-color="#ff247f"/><stop offset=".7" stop-color="#ff95d0"/><stop offset="1" stop-color="#a582ff"/></linearGradient></defs>
        <g fill="none" stroke="url(#f-shine)" data-ribbon></g>
      </svg>
      <div class="f-osbar">${icon('star')} Mutating Compute <small>Демонстрация</small><span>${icon('net')} 14:32</span></div>
      <div class="f-windows">
        <div class="f-window f-w-network"><div class="f-titlebar"><i></i>Моя сеть</div>
          <div class="f-w-heading">${img('agent')}<strong>Mutating Compute Agent</strong></div>
          ${['MacBook Pro','Mac mini','Mac Studio'].map((n,j)=>`<div class="f-mac">${img(['notebook','mini','mac'][j])}<b>${n}</b><small data-mac="${j}">${['Занят','Свободен','Свободен'][j]}</small></div>`).join('')}
        </div>
        <div class="f-window f-w-terminal">
          <div class="f-titlebar"><i></i>Новое задание</div>
          ${tabs()}
          <div class="f-process" role="status"><span data-prompt></span><div data-output>Выберите источник и запустите пример.</div></div>
          ${button('execute','Запустить пример','play')}
        </div>
      </div>
    </div>
  </div>`,
  ()=>`<div class="f-manifest">${index}
    <h2>
      <span>Ставите <a class="f-sticker" href="${download}"${target} aria-label="Скачать Mutating Compute Agent">${img('agent')}</a> агент на&nbsp;свои</span>
      <span>устройства ${img('notebook')}${img('mac')} и&nbsp;собираете</span>
      <span>их в&nbsp;сеть${img('cluster')}. Даёте <em>команду</em></span>
      <span>через <button data-cycle aria-label="Сменить способ запуска" title="Сменить способ запуска">GitHub Actions ${icon('swap')}</button>.</span>
      <span>Её выполнит ${img('mini')} свободная машина<em>.</em></span>
    </h2>
    <div class="f-manifest-note">${icon('star')}<p data-note aria-live="polite"></p></div>
  </div>`,
  ()=>`<div class="f-galaxy">${index}
    <div class="f-starmap">
      <div class="f-ellipses" aria-hidden="true"><i></i><i></i><i></i></div>
      <div class="f-satellites" aria-hidden="true">${['notebook','mac','mini','notebook','mini','mac'].map((key,j)=>`<div data-sat="${j}">${img(key)}${light}</div>`).join('')}</div>
      <div class="f-center">
        <h2>Соберите<br><em>свою сеть.</em></h2>
        <p>Установите ${agentLink} на свои компьютеры. Агент объединит их в пул для ваших команд.</p>
        <div class="f-count"><button data-less aria-label="Убрать устройство">${icon('minus')}</button>
          <output aria-live="polite">4 устройства</output><button data-more aria-label="Добавить устройство">${icon('plus')}</button></div>
        <small class="f-mono">Модель личного пула</small>
      </div>
    </div>
    <p class="f-galaxy-footer"><span>GitHub Actions</span><b>или</b><span>Python</span>${icon('next')}<strong>Пул</strong>${icon('next')}<span>Свободный компьютер</span></p>
  </div>`,
  ()=>`<div class="f-cutaway">
    <header>${index}<h2>Как устроен <em>Compute.</em></h2></header>
    <div class="f-diagram">
      <div class="f-blueprint" aria-hidden="true"></div>
      ${img('layers','f-chip')}
      <svg class="f-trace" viewBox="0 0 1000 500" fill="none" aria-hidden="true" preserveAspectRatio="none">
        <path d="M310 89H384L456 123"/><path d="M692 232H635L578 260"/><path d="M310 391H365L428 383"/>
        <circle cx="456" cy="123" r="5"/><circle cx="578" cy="260" r="5"/><circle cx="428" cy="383" r="5"/>
      </svg>
      <div class="f-call top"><h3>Команда</h3><p>Запускайте сборки через GitHub Actions или отправляйте команды из Python с помощью throng и mutacomp.</p></div>
      <div class="f-call mid"><h3>Ваша сеть</h3><p>Устройства с агентом объединяются в пул. Compute выбирает для задания свободную машину.</p></div>
      <div class="f-call base"><h3>Агент</h3><p>Установите ${agentLink} на свои компьютеры и задайте, когда им можно работать.</p></div>
    </div>
  </div>`,
  ()=>`<div class="f-snaps">
    <header>${index}<h2>От установки <em>до результата.</em></h2></header>
    <div class="f-printline">
    ${[['study','Агент на месте','Установите Mutating Compute Agent на компьютеры, которые хотите подключить.'],['servers','Все в одной сети','Войдите в свой аккаунт на каждом устройстве. Компьютеры появятся в общем пуле.'],['results','Тесты прошли','Запустите тесты из GitHub Actions или Python. Свободное устройство выполнит задание и вернёт результат.']].map(([key,title,body],j)=>`
      <article class="f-snap"><div class="f-photo">${img(key)}</div><h3>${title}</h3><p>${body}</p></article>`).join('')}
      <svg class="f-doodle f-doodle-a" viewBox="0 0 160 80" aria-hidden="true"><path d="M7 67Q49 3 96 20C145 38 44 88 71 40Q94 0 150 43M126 45l27 1-10-23"/></svg>
      <svg class="f-doodle f-doodle-b" viewBox="0 0 160 80" aria-hidden="true"><path d="M3 18C33 46 74 85 151 12M123 18l30-8-4 26"/></svg>
    </div>
  </div>`,
  ()=>`<div class="f-tuner">
    <header><div>${index}<h2>Три способа<br><em>дать команду.</em></h2></div>
      <p>Установите ${agentLink} на каждый компьютер. Агент подключит их к вашей сети. Выберите, откуда запустить задание, — свободную машину найдёт Compute.</p></header>
    <div class="f-radio">
      <div class="f-brand">${icon('star')} Mutating <b>Compute</b><span class="f-mono">MC–03 &nbsp; / &nbsp; INPUT SELECTOR</span></div>
      <div class="f-instrument">
        <div class="f-selector"><span class="f-mono">Источник</span>${tabs()}</div>
        <div class="f-knob">
          <div class="f-marks"></div><button data-knob aria-label="Следующий источник команд">${img('dial')}</button>
          <b>CI</b><b>PY</b><b>TEST</b>
        </div>
        <div class="f-display"><div class="f-mono">${light} <span data-channel></span><small>OUT / MAC MINI</small></div><div class="f-spectrum" aria-hidden="true"></div><p data-screen aria-live="polite"></p></div>
      </div>
      <i></i><i></i><i></i><i></i>
    </div>
  </div>`,
  ()=>`<div class="f-afterhours">
    <div class="f-night-sky" aria-hidden="true"></div>
    <div class="f-after-visual">${['nightshift','push','working','complete'].map(n=>img(n)).join('')}</div>
    <div class="f-story">${index}
      <div class="f-time"><span data-clock>21:00</span><i></i><span class="f-mono" data-status>Дома</span></div>
      <div aria-live="polite" class="f-story-lines">
        <div><h2>Вы отдыхаете.<br><em>Сборка идёт.</em></h2><p>Установите Mutating Compute Agent на рабочий компьютер и Mac mini. Теперь оба в вашей сети и готовы принимать команды из GitHub Actions или Python.</p></div>
        <div hidden><h2>Вечерний<br><em>push в GitHub.</em></h2><p>Вы отправляете последние изменения в репозиторий. GitHub Actions запускает сборку, и задание поступает в ваш пул.</p></div>
        <div hidden><h2>Mac mini<br><em>берёт задачу.</em></h2><p>Рабочий компьютер уже спит. Compute передаёт сборку свободному Mac mini. Агент запускает её в отдельной виртуальной машине.</p></div>
        <div hidden><h2>Сборка готова.<br><em>Код в порядке.</em></h2><p>Результат и журнал выполнения уже в GitHub Actions. Виртуальная машина удалена, Mac mini снова свободен.</p></div>
      </div>
      <div class="f-film-controls">${button('story','Показать пример','play')}<div role="group" aria-label="Момент примера">${['Устройства','Отправка','Сборка','Результат'].map((s,n)=>`<button data-time="${n}" aria-label="${s}" aria-pressed="${n===0}"></button>`).join('')}</div></div>
    </div>
  </div>`,
  ];
  return `<section id="network" class="section-shell f-flow f-v${i}" aria-label="Как это работает" data-design="${i}">${i>10?extra():inside[i-1]()}</section>`;
}

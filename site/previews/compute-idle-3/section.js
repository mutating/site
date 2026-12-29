// Demos use illustrative limits, never metrics from the device viewing the page.
window.idleImage = (name) => window.bundledIdle?.[name] || '/idle/' + name + '.webp';

window.idleSection = function (root, brief, lang) {
  const n = brief.num,
    ru = lang === 'ru',
    t = (a, b) => (ru ? a : b);
  const [headline, highlight, lead] = brief[lang];
  const icons = {
    pause: '<path d="M8 6v12m8-12v12" stroke-width="4"/>',
    exchange: '<path d="M4 8h16m-5-5 5 5-5 5m5 3H4m5 5-5-5 5-5"/>',
    person: '<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 6 0 0 1 16 0v2Z"/>',
    cursor: '<path d="M6 5 21 12l-6 2 4 5-2 2-4-5-4 5zM10 3V1M4 3 2 1M4 9H1"/>',
    sun: '<circle cx="12" cy="12" r="5"/><path d="M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/>',
    up: '<path d="M12 21V3M5 10l7-7 7 7"/>',
    down: '<path d="M12 3v18m7-7-7 7-7-7"/>',
    check: '<path d="m4 12 5 5 11-11"/>',
    close: '<path d="M5 5l14 14M5 19 19 5"/>',
    info: '<circle cx="12" cy="12" r="9.5"/><path d="M12 11v5m0-9v.3"/>',
    cpu: '<rect x="5" y="5" height="14" width="14" rx="3"/><rect x="9" y="9" width="6" height="6" rx=".5"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/>',
    lock: '<path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v1.5"/><rect x="4.5" y="10" width="15" height="11" rx="3"/>',
    input:
      '<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M6 9h.3m3.7 0h.3m3.7 0h.3m3.7 0h.3M6 12h.3m3.7 0h.3m3.7 0h.3m3.7 0h.3M9 15h6"/>',
    idle: '<path d="M21 13a9 9 0 1 1-10-10 8.8 8.8 0 0 0 10 10Z"/>',
    mouse: '<rect x="5" y="2" width="14" height="20" rx="7"/><path d="M12 6v4"/>',
    wait: '<circle cx="12" cy="12" r="9.5"/><path d="M12 6v6l4 2"/>',
    reset: '<path d="M4 11a8 8 0 1 1 2 6m-2-6V5m0 6h6"/>',
    run: '<path d="M7 4 20 12 7 20Z" fill="currentColor"/>',
    activity: '<path d="M2 12h4l3-8 5 16 3-8h5"/>',
    device: '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M12 17v3m-5 0h10"/>',
  };
  const svg = (id) =>
    `<svg class="nd-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[id]}</svg>`;
  const why = t(
    [
      [
        'Как агент замечает простой?',
        'По умолчанию агент ждёт 5 минут без клавиатуры и мыши или 5 минут после блокировки экрана. Можно изменить время ожидания, учитывать только ввод, только блокировку или низкую загрузку процессора.',
      ],
      [
        'Сколько ресурсов получают задачи?',
        'При работе стандартный лимит на все задачи вместе — одно ядро и 1 ГиБ памяти. В простое задачам доступно до половины ядер и памяти. Фактический расход зависит от задач. Для работы агента и Linux нужны дополнительные ресурсы.',
      ],
      [
        'Как запретить задачи во время работы?',
        'Задайте нулевой лимит процессора при работе. Агент будет принимать новые задачи только в простое. Лимиты можно установить отдельно на каждом устройстве.',
      ],
      [
        'Что происходит при возвращении?',
        'Как только агент замечает активность, лимит снижается. По умолчанию задачи сверх нового лимита останавливаются сразу. Можно дать им время или дождаться завершения.',
      ],
    ],
    [
      [
        'How does the agent detect idle time?',
        'By default, it waits for 5 minutes without keyboard or mouse activity or 5 minutes after screen lock. Adjust the delay or use input, screen lock or low CPU usage on its own.',
      ],
      [
        'What resources can jobs use?',
        'The default active limit for all jobs combined is one core and 1 GiB. During idle time, jobs can use up to half the cores and memory. Actual use depends on the jobs. The agent and Linux need additional resources.',
      ],
      [
        'How do I block new jobs while working?',
        'Set the active CPU limit to zero. The agent will only accept new jobs while idle. You can choose the limits separately on each device.',
      ],
      [
        'What happens when I return?',
        'The limit drops as soon as the agent detects activity. By default, jobs above the new limit stop immediately. You can allow a grace period or wait for them to finish.',
      ],
    ],
  );
  root.classList.add('nd', 'nd-' + n);
  const note = [43, 48, 50, 55, 58].includes(n)
    ? t('Пример настройки «Только в простое»', 'Example with idle-only mode')
    : [51, 52, 56, 57].includes(n)
      ? t('В примере меняются только лимиты задач на странице.', 'This demo only changes the limits shown here.')
      : t('Пример для компьютера с 8 ядрами и 16 ГиБ памяти', 'Example computer with 8 cores and 16 GiB of memory');
  root.innerHTML = `<a class="section-index" href="#resources"><span class="compute-step">03</span> / ${t('НАГРУЗКА И ПРОСТОЙ', 'RESOURCE LIMITS')}</a>
   <div class="nd-live"></div>
   <div class="nd-foot"><span>${note}</span><button type="button" class="nd-help" aria-haspopup="dialog">${svg('info')}${t('Как настроить агент', 'Agent settings')}</button></div>
   <dialog class="nd-modal" aria-labelledby="nd-guide-title"><form method="dialog"><button aria-label="${t('Закрыть', 'Close')}">${svg('close')}</button></form>
     <span class='nd-label'>Mutating Compute Agent</span><h3 id="nd-guide-title">${t('Как меняется нагрузка', 'How limits change')}</h3>
     ${why.map(([q, a]) => `<h4>${q}</h4><p>${a}</p>`).join('')}
     <p class='nd-note'>${t('Эти иллюстрации показывают логику работы. Настройки и экран вашего устройства не меняются.', 'These diagrams illustrate the behavior. Your device settings and screen stay unchanged.')}</p></dialog>`;
  const dialog = root.querySelector('dialog');
  root.querySelector('.nd-help').onclick = () => dialog.showModal();
  dialog.onclick = (e) => {
    if (e.target !== dialog) return;
    const r = dialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
  };
  const host = root.querySelector('.nd-live');
  const m = {
    strict: [43, 47, 48, 50, 55, 58].includes(n) ? 1 : 0,
    reverse: 0,
    seat: 1,
    metric: 0,
    count: 1,
    typed: 0,
    preset: 1,
    away: 5,
    detect: 0,
    phase: 1,
    grace: 0,
  };
  const many = (num, fn) => Array.from({ length: num }, (_, k) => fn(k)).join('');
  const art = (name, away = false) =>
    `<img class="nd-pic" alt="" src="${window.idleImage('art/' + name + (typeof away === 'string' ? '-' + away : away ? '-away' : '-work'))}" draggable="false">`;
  const scene = (w, h, shapes, cls = '') =>
    `<svg class="${cls}" viewBox="0 0 ${w} ${h}" fill="none" aria-hidden="true" focusable="false">${shapes}</svg>`;
  const active = t('Вы работаете', 'In use'),
    idle = t('После 5 минут простоя', 'After 5 idle minutes'),
    back = t('Вы вернулись', 'You return');
  const cores = (c) =>
    c === 0
      ? t('Новые задачи отключены', 'No new jobs')
      : c + ' ' + t(c === 1 ? 'ядро' : c <= 4 ? 'ядра' : 'ядер', c === 1 ? 'core' : 'cores');
  const noteBar = (a, b) => `<div class="ds-caption ds-copy"><span>${a}</span><b>${b}</b></div>`;
  const button = (prop, val, body, cls = '', name = '', pressed = false) =>
    `<button type="button" class="${cls}" data-do="${prop}" data-val="${val}" ${name ? 'aria-label="' + name + '"' : ''} ${pressed ? 'aria-pressed="' + (m[prop] === val) + '"' : ''}>${body}</button>`;
  const options = (key, items) =>
    `<div class="ds-options">${items.map((s, k) => button(key, k, s, '', '', true)).join('')}</div>`;
  const shift = () =>
    button(
      'reverse',
      1 - m.reverse,
      svg('exchange') +
        (m.reverse ? t('Показать уход', 'Show departure') : t('Показать возвращение', 'Show return')),
      'ds-btn',
    );
  const policy = () =>
    `<button type="button" class="ds-toggle" role="switch" aria-checked="${!!m.strict}" data-do="strict" data-val="${1 - m.strict}"><i></i>${t('Запускать только в простое', 'Run only when idle')}</button>`;
  const slider = (id, title, max, val = (v) => cores(v), min = 0) =>
    `<label class="ds-slider"><span>${title}<b>${val(m[id])}</b></span><input type="range" min="${min}" max="${max}" step="1" value="${m[id]}" aria-label="${title}" aria-valuetext="${val(m[id])}" data-which="${id}" style="--fill:${(100 * (m[id] - min)) / (max - min)}%"></label>`;
  function descriptionForMode() {
    if (m.strict && [41, 44, 49].includes(n))
      return t(
        'Пока вы работаете, агент не принимает задачи. Через пять минут простоя он снова разрешает запуск. При возвращении лимит падает до нуля.',
        'While you work, the agent accepts no new jobs. After five idle minutes it allows jobs again. The limit drops back to zero as soon as you return.',
      );
    if (!m.strict && n === 47)
      return t(
        'Пока вы работаете, задачам доступно одно ядро. В простое лимит вырастает до четырёх ядер в любое время суток.',
        'Jobs share one core while you work. They can use up to four when your computer is idle, day or night.',
      );
    return lead;
  }
  const layout = (type, inner, control = '', description = descriptionForMode()) => `<div class="ds-body ${type}">
  <header class="ds-head ds-copy"><h2 id="control-title" class="section-heading">${headline} <em>${highlight}</em></h2><div class="ds-summary"><p ${n === 60 ? 'aria-live="polite"' : ''}>${description}</p>${control ? '<div class="ds-action">' + control + '</div>' : ''}</div></header>
  <div class="ds-art">${inner}</div></div>`;
  const connector = (hint = '') =>
    `<div class="ds-flow" aria-hidden="true">${hint ? svg(hint) : ''}${scene(100, 30, '<path d="M4 15H94m-13-13 14 13-14 13" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>')}</div>`;
  const pair = (fn, link = connector(m.reverse ? 'mouse' : 'wait'), cls = '') =>
    `<div class="ds-pair ${cls}">${fn(!!m.reverse, 0)}${link}${fn(!m.reverse, 1)}</div>`;
  const led = (value, total = 8) =>
    `<div aria-hidden="true" class="ds-led" style="--segments:${total}">${svg('cpu')}<div>${many(total, (j) => `<i class="${j < value ? 'on' : ''}"></i>`)}</div></div>`;
  const gear = (on = true) =>
    scene(
      100,
      100,
      `<g class="ds-wheel">${many(10, (j) => `<rect x="42" y="3" width="16" height="27" rx="3" transform="rotate(${j * 36} 50 50)" fill="currentColor"/>`)}<circle cx="50" cy="50" r="29" stroke="currentColor" stroke-width="16"/></g>${on ? '<path fill="currentColor" d="M44 36 64 50 44 64Z"/>' : '<path stroke="currentColor" stroke-width="7" d="M43 38V62m14-24V62"/>'}`,
      'ds-gear ' + (on ? 'on' : 'off'),
    );
  const burst = (on) => `<div class="ds-burst ${on ? 'on' : ''}">${svg('cpu')}${svg(on ? 'run' : 'pause')}</div>`;
  // Adjacent bars show the same limit for each time slice. No random usage samples.
  const graph = (data, kind = '') =>
    `<div class="ds-chart ${kind}" aria-hidden="true">${svg('cpu')}<div>${data.map((level) => `<div class="ds-part" style="--h:${level * 22 + 3}%">${many(16, (k) => `<i style="--slot:${k}"></i>`)}</div>`).join('')}</div></div>`;
  const gauge = (v) => {
    const point = (k, r) => [100 + r * Math.cos(Math.PI * (k / 8 - 1)), 101 + r * Math.sin(Math.PI * (k / 8 - 1))];
    return scene(
      200,
      125,
      `<path d="M18 101a82 82 0 0 1 164 0" stroke="var(--ds-dim)" stroke-width="20" stroke-linecap="round"/>
       <path d="M18 101a82 82 0 0 1 164 0" stroke="var(--hot)" pathLength="8" stroke-dasharray="${v} 8" opacity="${v ? 1 : 0}" stroke-width="20" stroke-linecap="round"/>
       ${many(9, (i) => `<path d="M${point(i, 55)} L${point(i, 64)}" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/>`)}
       <g class="ds-hand" style="transform:rotate(${v * 22.5}deg)"><path fill="currentColor" d="M28 101 100 94 101 108Z"/><circle fill="currentColor" cx="100" cy="101" r="11"/></g>`,
      'ds-gauge',
    );
  };
  const pipeline = (slot) =>
    scene(
      900,
      105,
      `${[0, 1, 2].map((i) => `<g class="${slot === i ? 'active' : ''}"><path d="M450 0 V22 Q450 50 ${slot === i && i === 1 ? 450 : 450 + 28 * (i - 1)} 50H${150 + 300 * i - 28 * (i - 1)}Q${150 + 300 * i} 50 ${150 + 300 * i} 78 V102" stroke="currentColor" stroke-width="4" stroke-linejoin="round"/><path d="M${150 + 300 * i - 10} 90 l10 11 10-11" stroke-width="4" stroke-linecap="round" stroke="currentColor"/></g>`).join('')}`,
      'ds-pipes',
    );
  function visual() {
    const low = m.strict ? 0 : 1,
      val = (a) => (a ? 4 : low),
      status = (a) => (a ? idle : m.reverse ? back : active);
    switch (n) {
      case 41: {
        const frames = [0, 1, 0],
          names = [active, idle, back];
        return layout(
          'ds-across',
          `<div class="ds-film ds-night">
       <div class="ds-shots">${frames.map((j, k) => `<div>${art('desk', j)}${k < 2 ? connector(k ? 'mouse' : 'wait') : ''}</div>`).join('')}</div>
       ${graph([low, 4, low])}
       <div class="ds-names ds-copy">${names.map((s, k) => noteBar(s, cores(val(frames[k])))).join('')}</div>
       </div>`,
          policy(),
        );
      }
      case 42:
        return layout(
          'ds-left',
          pair((a) => `<div class="ds-station">${art('deck', a)}${noteBar(status(a), cores(val(a)))}</div>`),
          shift(),
        );
      case 43:
        return layout(
          'ds-center',
          pair(
            (a) =>
              `<div class="ds-monitor ${a ? 'idle' : 'busy'}"><div>${art('near', a)}${burst(a)}</div>${noteBar(status(a), a ? t('Можно запускать', 'Ready for jobs') : t('Без новых задач', 'No new jobs'))}</div>`,
            connector(m.reverse ? 'mouse' : 'wait'),
          ),
          shift(),
        );
      case 44:
        return layout(
          'ds-across',
          pair(
            (a) =>
              `<div class="ds-book">${art('break', a)}<div>${led(val(a))}${noteBar(status(a), cores(val(a)))}</div></div>`,
            connector(),
          ),
          policy(),
        );
      case 45: {
        const count = (a) => (m.metric ? (a ? 8 : 1) : val(a)),
          max = m.metric ? 16 : 8;
        return layout(
          'ds-left',
          pair(
            (a) =>
              `<div class="ds-pov"><div>${art('pov', a)}</div>${led(count(a), max)}${noteBar(status(a), m.metric ? count(a) + t(' ГиБ', ' GiB') : cores(count(a)))}</div>`,
            connector(),
          ),
          options('metric', t(['Ядра', 'Память'], ['Cores', 'Memory'])),
        );
      }
      case 46: {
        const sets = m.reverse ? [0, 1] : [1, 0];
        return layout(
          'ds-left',
          `<div class="ds-moves ds-night">
        <div>${sets.map((j, i) => `<div class="ds-hand-photo">${art('mouse', j)}${j ? '' : '<i></i>'}</div>${i ? '' : connector(m.reverse ? 'wait' : 'cursor')}`).join('')}</div>
        ${graph(sets.map(val))}<div class="ds-copy">${sets.map((j) => noteBar(j ? idle : back, cores(val(j)))).join('')}</div>
     </div>`,
          button(
            'reverse',
            1 - m.reverse,
            svg(m.reverse ? 'mouse' : 'wait') +
              (m.reverse
                ? t('Сдвинуть мышь', 'Move mouse')
                : t('Оставить мышь на 5 минут', 'Leave it for 5 minutes')),
            'ds-btn',
          ),
        );
      }
      case 47: {
        return layout(
          'ds-wide',
          `<div class="ds-day">${[0, 1].map((a) => `<div>${art('loft', a)}<div>${svg(a ? 'idle' : 'sun')}${m.strict ? burst(a) : led(val(a))}${noteBar(a ? t('Ночью ПК свободен', 'Idle at night') : t('Днём вы работаете', 'In use by day'), a ? (low ? cores(4) : t('Задачи разрешены', 'Ready for jobs')) : low ? cores(1) : t('Без новых задач', 'No new jobs'))}</div></div>`).join('')}</div>`,
          policy(),
        );
      }
      case 48: {
        const stations = ['lamp', 'desk', 'retro'];
        return layout(
          'ds-left',
          `<div class="ds-routing ds-night">
       <div class="ds-inbox">${svg('cpu')}${gear()}<strong class="ds-copy">${t('Задача Compute', 'Compute job')}</strong></div>
       ${pipeline(m.seat)}
       <div class="ds-office">${stations
         .map((type, k) => {
           const free = k === m.seat;
           return button(
             'seat',
             k,
             art(type, free) +
               `<i>${svg(free ? 'check' : 'close')}</i><b class="ds-copy">${free ? t('Принял задачу', 'Job accepted') : t('За ПК работают', 'In use')}</b>`,
             'ds-home',
             t('Освободить ПК ', 'Free up PC ') + (k + 1),
             true,
           );
         })
         .join('')}</div></div>`,
          `<span class="ds-hint">${svg('cursor')}${t('Выберите, какой компьютер свободен', 'Select the idle computer')}</span>`,
        );
      }
      case 49: {
        return layout(
          'ds-center',
          `<div class="ds-comic">${[1, 0, 0].map((j, k) => `<div class="ds-cell">${k === 1 ? art('key', false) : art('retro', j)}${k === 1 ? '<i>' + svg('cursor') + '</i>' : led(val(j))}${noteBar([t('Компьютер свободен', 'The PC is idle'), t('Вы нажали клавишу', 'You press a key'), t('Агент снизил лимит', 'Agent lowers the limit')][k], k === 1 ? '' : cores(val(j)))}</div>`).join('')}</div>`,
          policy(),
        );
      }
      case 50: {
        return layout(
          'ds-left',
          pair(
            (a) =>
              `<div class="ds-locked"><div>${art('lock', a)}</div><aside>${burst(a)}${noteBar(a ? t('5 минут блокировки', 'Locked for 5 min') : t('Экран разблокирован', 'Screen unlocked'), a ? t('Приём включён', 'Jobs allowed') : t('Без новых задач', 'No new jobs'))}</aside></div>`,
            connector(m.reverse ? 'input' : 'lock'),
          ),
          shift(),
        );
      }
      case 51: {
        return layout(
          'ds-left',
          `<div class="ds-screen-box">${[0, 1].map((a) => `<div class="ds-laptop">${art('laptop', a)}<div>${led(a ? 4 : m.count)}${noteBar(a ? idle : active, cores(a ? 4 : m.count))}</div></div>`).join('')}</div>`,
          slider('count', t('Ядра во время работы', 'Cores while working'), 4),
        );
      }
      case 52: {
        return layout(
          'ds-across',
          `<div class="ds-type" data-writing="${m.typed}">${[1, 0]
            .map(
              (a, k) => `<div class="ds-type-card" data-active="${m.typed === k}">
       <div>${art('plum', a)}${a ? '' : '<span></span>'}</div>
       <div class="ds-type-side">${spark(val(a))}${noteBar(a ? idle : t('Вы печатаете', 'You type'), cores(val(a)))}</div>
       </div>${a ? connector() : ''}`,
            )
            .join('')}</div>`,
          `<div class="ds-type-test">${svg('input')}<input type="text" maxlength="50" autocomplete="off" spellcheck="false" placeholder="${t('Напечатайте слово…', 'Try typing…')}" aria-label="${t('Попробуйте напечатать слово', 'Try typing a word')}">${button('typed', 0, svg('reset'), 'ds-clear', t('Очистить и показать простой', 'Clear and show idle mode'))}</div>`,
        );
      }
      case 53: {
        return layout(
          'ds-wide',
          pair(
            (a) =>
              `<div class="ds-driver"><div class="ds-driver-photo">${art('lamp', a)}</div><div>${gauge(a ? 4 : m.count)}${svg('cpu')}${noteBar(status(a), cores(a ? 4 : m.count))}</div></div>`,
            connector(),
            'ds-night',
          ),
          slider('count', t('Лимит ядер при работе', 'Active core limit'), 4),
        );
      }
      case 54: {
        const names = t(['Домашний ПК', 'Офисный ПК'], ['Home PC', 'Office PC']);
        return layout(
          'ds-left',
          `<div class="ds-offices">${['desk', 'wide'].map((name, k) => button('seat', k, `<div>${art(name, m.seat !== k)}${svg(m.seat === k ? 'person' : 'cpu')}</div>${led(m.seat === k ? 1 : 4)}${noteBar(names[k], cores(m.seat === k ? 1 : 4))}`, 'ds-where', names[k], true)).join('')}${button('seat', 1 - m.seat, svg('exchange'), 'ds-hop', t('Перейти за другой компьютер', 'Switch desks'))}</div>`,
          `<div class="ds-at"><span>${t('Где вы работаете?', 'Which are you using?')}</span>${options('seat', names)}</div>`,
        );
      }
      case 55: {
        return layout(
          'ds-center',
          pair(
            (a) =>
              `<div class="ds-comic-side">${portrait(a)}<div class="ds-symbol">${burst(a)}</div>${noteBar(status(a), a ? t('Может принять задачу', 'Accepts jobs') : t('Без новых задач', 'No new jobs'))}</div>`,
            connector(m.reverse ? 'mouse' : 'wait'),
          ),
          shift(),
        );
      }
      case 56: {
        const total = [4, 8, 16][m.preset];
        return layout(
          'ds-left',
          `<div class="ds-processor-list">${[0, 1]
            .map(
              (a) => `<div class="ds-processor">
       ${art('wide', a)}${connector()}<div>${board(a ? total / 2 : 1, total)}${noteBar(a ? idle : active, cores(a ? total / 2 : 1))}</div>
       </div>`,
            )
            .join('')}</div>`,
          options('preset', [4, 8, 16].map(cores)),
        );
      }
      case 57: {
        const ready = m.away >= 5,
          limit = ready ? 4 : 1;
        return layout(
          'ds-across',
          `<div class="ds-delay">${[0, 1, 2].map((k) => `<div>${k === 1 ? clock(m.away, ready) : art('near', k === 0 ? false : ready ? true : 'break')}${noteBar([active, t('Нет ввода', 'No input'), ready ? idle : t('Короткая пауза', 'Short break')][k], k === 1 ? m.away + t(' мин', ' min') : cores(k === 2 ? limit : 1))}</div>`).join('')}<div class="ds-delay-band">${led(1)}${connector('wait')}${led(limit)}</div></div>`,
          slider('away', t('Время без ввода', 'Time away'), 10, (x) => x + t(' мин', ' min'), 1),
        );
      }
      case 58: {
        return layout(
          'ds-left',
          `<div class="ds-stop-case ds-night"><div class="ds-stop-faces">${art('retro', true)}${connector('cursor')}${art('retro', false)}</div><div class="ds-job-row">
     ${[1, 0].map((a) => `<div class="ds-task" data-powered="${a || m.grace ? 1 : 0}">${gear(a || m.grace)}${m.grace && !a ? svg('wait') : ''}${noteBar(a ? idle : back, a ? t('Задача работает', 'Job running') : m.grace ? t('Ещё до 5 минут', 'Up to 5 min left') : t('Задача остановлена', 'Job stopped'))}</div>`).join('')}
     </div></div>`,
          options('grace', t(['Остановить сразу', 'Дать 5 минут'], ['Stop immediately', 'Allow 5 minutes'])),
        );
      }
      case 59: {
        const types = ['plum', 'lock'],
          methods = t(
            ['Клавиатура и мышь', 'Блокировка экрана', 'Загрузка CPU'],
            ['Keyboard and mouse', 'Screen lock', 'CPU usage'],
          );
        const prompts = t(
          [
            ['Вы печатаете', '5 минут без ввода'],
            ['Вы работаете', '5 минут блокировки'],
            ['Загрузка от 20%', '5 минут ниже 20%'],
          ],
          [
            ['Typing', 'No input for 5 min'],
            ['Working', 'Locked for 5 min'],
            ['Usage ≥ 20%', 'Below 20% for 5 min'],
          ],
        );
        return layout(
          'ds-left',
          `<div class="ds-sensors">
     ${[0, 1].map((a) => `<div class="ds-signal"><div class="ds-input">${m.detect === 2 ? cpuApp(a) : art(types[m.detect], a)}</div>${connector(['input', 'lock', 'activity'][m.detect])}<div class="ds-result">${led(val(a))}${noteBar(prompts[m.detect][a], cores(val(a)))}</div></div>`).join('')}</div>`,
          `<div class="ds-methods">${methods.map((caption, i) => button('detect', i, svg(['input', 'lock', 'activity'][i]) + caption, 'ds-method', '', true)).join('')}</div>`,
        );
      }
      case 60: {
        const list = [active, idle, back];
        const focusText = t(
          [
            'Пока вы печатаете, все задачи Compute вместе могут использовать не больше одного ядра. Лимит можно изменить на каждом устройстве.',
            lead,
            'Стоит сдвинуть мышь, и лимит снова снижается до одного ядра. Агент сам остановит задачи, которые не укладываются в лимит.',
          ],
          [
            'While you type, Compute jobs together can use at most one core. You can adjust that limit on each device.',
            lead,
            'A mouse movement lowers the limit to one core again. By default, the agent stops jobs that exceed the new limit.',
          ],
        )[m.phase];
        return layout(
          'ds-center',
          `<div class="ds-end">
      ${list.map((text, k) => button('phase', k, `<div>${art('pov', [false, true, 'return'][k])}</div><div class="ds-end-rate">${led(k === 1 ? 4 : 1)}${noteBar(text, cores(k === 1 ? 4 : 1))}</div>`, 'ds-phase', text, true)).join('')}
      </div>`,
          '',
          focusText,
        );
      }
    }
  }
  function clock(v, ready) {
    return scene(
      200,
      200,
      `<circle cx="100" cy="100" r="96" fill="#2a1520"/><circle cx="100" cy="100" r="83" stroke="#6b404e" stroke-width="8"/>
     <circle cx="100" cy="100" r="83" pathLength="10" stroke="#ff368d" stroke-width="8" stroke-dasharray="${v} 10" transform="rotate(-90 100 100)"/>
     ${many(10, (k) => `<path d="M100 32V42" stroke="${k === 5 ? '#ff378c' : '#ffdacf'}" stroke-width="5" transform="rotate(${k * 36} 100 100)"/>`)}
     <g class="ds-hand" style="transform:rotate(${36 * v}deg);transform-origin:100px 100px"><path stroke="white" stroke-width="8" stroke-linecap="round" d="M100 100V43"/></g><circle cx="100" cy="100" r="12" fill="#ff3e8d"/><circle cx="100" cy="183" r="10" fill="${ready ? '#ffaea4' : '#ff2982'}"/>`,
      'ds-clock',
    );
  }
  function board(value, size) {
    return `<div class="ds-silicon" style="--row:${size === 16 ? 8 : size / 2}">${many(size, (k) => `<i class="${value > k ? 'on' : ''}">${svg('cpu')}</i>`)}</div>`;
  }
  function spark(level) {
    return `<div class="ds-spark">${svg('cpu')}<div aria-hidden="true">${many(19, (k) => `<i style="height:${((32 + 51 * Math.abs(Math.cos(k * 8.6))) * level) / 4}%;--slot:${k}"></i>`)}</div></div>`;
  }
  function cpuApp(a) {
    return `<div class="ds-cpu-app">${svg('device')}<div>${many(13, (k) => `<i style="height:${(a ? 6 : 50) + (a ? 11 : 46) * Math.abs(Math.cos(k * 1.6))}%"></i>`)}</div></div>`;
  }
  // A graphic side view keeps the action readable even on a small screen.
  function portrait(away) {
    return scene(
      400,
      260,
      `<g stroke="#311020" stroke-linecap="round" stroke-linejoin="round" stroke-width="6">
     <rect x="4" y="4" width="392" height="252" rx="30" fill="${away ? '#351521' : '#ffcab9'}" stroke="none"/>
     <rect x="169" y="149" width="189" height="14" rx="6" fill="#ffe8c8"/>
     <path d="M185 163v65m154-65v65M39 229H363" stroke="${away ? '#ff966d' : '#311020'}"/>
     <path d="M75 211h62m-28-39v39m-33 1-6 12m67-12 8 12" stroke="${away ? '#ffcbb0' : '#311020'}"/>
     <path d="M66 94Q54 94 54 107L68 169Q71 184 86 184H145C164 184 164 163 145 163H93L81 107Q79 94 66 94Z" fill="#ff417f"/>
     <path d="M266 143h56m-28 0v-34" stroke="#ff749d" stroke-width="10"/>
     <rect x="229" y="32" width="126" height="96" rx="12" fill="#fff2df"/>
     <rect x="238" y="42" width="108" height="75" rx="7" fill="#311020"/>
     ${away ? '<g stroke="#ff549a"><rect x="271" y="59" width="42" height="42" rx="6"/><path d="M281 52v6m21-6v6m-21 44v6m21-6v6m-38-38h6m-6 20h6m45-20h6m-6 20h6"/></g><rect x="284" y="72" width="16" height="16" rx="2" stroke="none" fill="#fff4db"/>' : '<path d="M252 59h32m8 0h22M261 73h28m9 0h30m-67 14h46m-55 13h36" stroke="#ffe8ce"/>'}
     <path d="M196 144H247" stroke="#fb6199" stroke-width="9"/>
     ${
       away
         ? '<path d="M218 49l-14-14m10 40h-17m24-54-7-10M363 70h17m-21-24 13-13" stroke="#ff5e90"/>'
         : `
       <path d="M108 149H160Q179 149 180 169v41" stroke-width="29"/>
       <path d="M168 224v-15h25l15 15Z" fill="#fff3dc"/>
       <path d="M113 91Q91 90 91 116v40h55v-35q0-30-33-30Z" fill="#ff2e7f"/>
       <path d="M121 113l26 24h54" stroke-width="26"/><path d="M121 113l26 24h52" stroke-width="15" stroke="#ff3687"/>
       <ellipse cx="201" cy="137" rx="14" ry="8" fill="#ffbb92"/>
       <circle cx="123" cy="66" r="35" fill="#ffba8b"/>
       <path d="M147 40q-13-23-44-10Q63 53 99 88l15-8V57q18 4 33-17Z" fill="#361526"/>
       <circle cx="83" cy="34" r="19" fill="#361526"/>
       <circle cx="146" cy="64" r="13" stroke-width="4"/><path d="M113 63h20m15 0v2" stroke-width="4"/>`
     }
    </g>`,
      'ds-portrait',
    );
  }
  // Keep controls and focus intact as the diagram changes. Never replace typed text with markup.
  function patch(current, fresh) {
    while (current.childNodes.length > fresh.childNodes.length) current.lastChild.remove();
    Array.from(fresh.childNodes).forEach((child, i) => {
      const old = current.childNodes[i];
      if (!old) {
        current.append(child);
        return;
      }
      if (old.nodeName !== child.nodeName) {
        old.replaceWith(child);
        return;
      }
      if (child.nodeType === 3) {
        if (child.data !== old.data) old.data = child.data;
        return;
      }
      for (const { name } of Array.from(old.attributes)) if (!child.hasAttribute(name)) old.removeAttribute(name);
      for (const { name, value } of child.attributes)
        if (old.getAttribute(name) !== value) old.setAttribute(name, value);
      patch(old, child);
    });
  }
  function render() {
    const tree = document.createElement('template');
    tree.innerHTML = visual();
    patch(host, tree.content);
    host.querySelectorAll('input[type=range]').forEach((el) => {
      el.value = m[el.dataset.which];
    });
  }
  host.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-do]');
    if (!btn) return;
    const key = btn.dataset.do;
    m[key] = Number(btn.dataset.val);
    if (key === 'typed') host.querySelector('input').value = '';
    render();
  });
  host.addEventListener('input', (event) => {
    const key = event.target.dataset.which;
    if (key) m[key] = Number(event.target.value);
    else if (n === 52) m.typed = 1;
    else return;
    render();
  });
  render();
};

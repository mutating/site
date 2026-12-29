// Demos use illustrative limits, never metrics from the device viewing the page.
window.idleImage = (name) => window.bundledIdle?.[name] || '/idle/' + name + '.webp';

window.idleSection = function (root, brief, lang) {
  const n = brief.num,
    ru = lang === 'ru',
    t = (a, b) => (ru ? a : b);
  const [headline, highlight, lead] = brief[lang];
  const icons = {
    exchange: '<path d="M4 8h16m-5-5 5 5-5 5m5 3H4m5 5-5-5 5-5"/>',
    person: '<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 6 0 0 1 16 0v2Z"/>',
    close: '<path d="M5 5l14 14M5 19 19 5"/>',
    info: '<circle cx="12" cy="12" r="9.5"/><path d="M12 11v5m0-9v.3"/>',
    lock: '<path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v1.5"/><rect x="4.5" y="10" width="15" height="11" rx="3"/>',
    input:
      '<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M6 9h.3m3.7 0h.3m3.7 0h.3m3.7 0h.3M6 12h.3m3.7 0h.3m3.7 0h.3m3.7 0h.3M9 15h6"/>',
    mouse: '<rect x="5" y="2" width="14" height="20" rx="7"/><path d="M12 6v4"/>',
    wait: '<circle cx="12" cy="12" r="9.5"/><path d="M12 6v6l4 2"/>',
    reset: '<path d="M4 11a8 8 0 1 1 2 6m-2-6V5m0 6h6"/>',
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
  const strict = [64, 68, 72, 74, 79].includes(n);
  const note = strict
    ? t('Пример настройки «Только в простое»', 'Example with idle-only mode')
    : n === 77
      ? t(
          'У каждого компьютера 8 ядер. Подсвечен лимит задач Compute.',
          'Each PC has 8 cores. Lights show the limit for Compute jobs.',
        )
      : n === 76
        ? t('Пример для компьютера с 8 ядрами и 16 ГиБ памяти', 'Example with 8 cores and 16 GiB of memory')
        : t(
            'Шкала показывает лимит задач Compute на компьютере с 8 ядрами.',
            'Eight-core example. The lights show the limit for Compute jobs.',
          );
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
  // Both moments are visible on first paint. Each demo changes only the scene on this page.
  const recipes = {
    61: 'side apricot turn',
    62: 'back midnight segments',
    63: 'wide horizon turn',
    64: 'side porcelain turn',
    65: 'side sunrise turn',
    66: 'wide lounge turn',
    67: 'back satin segments',
    68: 'side gallery turn',
    69: 'side studio turn',
    70: 'back neon segments',
    71: 'wide keyboard type',
    72: 'side garden turn',
    73: 'back die units',
    74: 'side library turn',
    75: 'side orbital turn',
    76: 'side duet metric',
    77: 'wide team team',
    78: 'side timer time',
    79: 'back canopy turn',
    80: 'wide skyline turn',
  };
  const [layout, skin, action] = recipes[n].split(' ');
  let reverse = [65, 70, 71, 79].includes(n);
  let choice = action === 'segments' ? Number(reverse) : 0;
  let minutes = 5;

  const labels = {
    segments: t(['Вы отошли', 'Вы вернулись'], ['You leave', 'You return']),
    metric: t(['Процессор', 'Память'], ['CPU', 'Memory']),
    units: t(['В ядрах', 'В процентах'], ['Cores', 'Percent']),
    team: t(['Отошёл один', 'Отошли оба'], ['One steps away', 'Both step away']),
  };
  const forward = t('Показать уход', 'Show departure'),
    back = t('Показать возвращение', 'Show return');
  const actions = {
    63: t(['Вернуться за компьютер', 'Оставить компьютер'], ['Get back to work', 'Step away']),
    64: t(['Снова начать работу', 'Отойти от ноутбука'], ['Resume work', 'Step away']),
    65: t(['Сдвинуть мышь', 'Отойти на 5 минут'], ['Move the mouse', 'Step away for 5 minutes']),
    66: t(['Закончить перерыв', 'Сделать перерыв'], ['End the break', 'Take a break']),
    68: t(['Показать остановку', 'Показать запуск'], ['Show jobs stopping', 'Show jobs starting']),
    72: t(['Вернуться за компьютер', 'Отойти на 5 минут'], ['Get back to work', 'Step away for 5 minutes']),
    74: t(['Разблокировать экран', 'Заблокировать экран'], ['Unlock the screen', 'Lock the screen']),
    75: t(['Продолжить работу', 'Сделать перерыв'], ['Resume work', 'Take a break']),
    79: t(['Показать остановку', 'Показать запуск'], ['Show jobs stopping', 'Show jobs starting']),
    80: t(['Вернуться к работе', 'Оставить компьютер'], ['Resume work', 'Step away']),
  };
  const controls = () => {
    if (labels[action])
      return `<div class="dc-switch" role="group" aria-label="${t('Варианты примера', 'Example options')}">${labels[action].map((name, i) => `<button type="button" data-select="${i}">${name}</button>`).join('')}</div>`;
    if (action === 'time')
      return `<label class="dc-clock"><span>${t('Время без ввода', 'Time without input')}<output></output></span><input min="1" max="9" type="range" step="1" value="5" aria-label="${t('Минуты без ввода', 'Minutes without input')}"></label>`;
    if (action === 'type')
      return `<div class="dc-type">${svg('input')}<input type="text" aria-label="${t('Введите слово', 'Type a word')}" placeholder="${t('Напечатайте слово', 'Type a word')}" maxlength="50" autocomplete="off" spellcheck="false"><button type="button" data-clear aria-label="${t('Очистить и показать простой', 'Clear and show idle mode')}">${svg('reset')}</button></div>`;
    return `<button type="button" class="dc-reverse">${svg('exchange')}<span></span></button>`;
  };
  const line = `<svg class="dc-arrow" viewBox="0 0 66 26" aria-hidden="true" fill="none"><path d="M3 13H62M50 2L62 13 50 24" stroke="currentColor" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  const joint = `<div class="dc-middle" aria-hidden="true"><i></i>${line}</div>`;
  function tile() {
    return `<figure class="dc-tile"><div class="dc-viewport"><img alt="" class="nd-pic" draggable="false"></div><figcaption class="dc-info ds-copy"><span></span><b></b></figcaption></figure>`;
  }
  host.innerHTML = `<div class="ds-body dc-${layout} dc-${skin}">
    <header class="ds-head ds-copy">
    <h2 class="section-heading" id="control-title">${headline} <em>${highlight}</em></h2>
    <div class="dc-sidecopy"><p>${lead}</p><div class="dc-actions">${controls()}</div></div></header>
    <div class="ds-art" aria-live="polite" aria-atomic="true">${tile()}${joint}${tile()}</div>
    </div>`;
  const frame = host.querySelector('.ds-art');
  const tiles = [...frame.querySelectorAll('.dc-tile')];
  const input = host.querySelector('input');
  const switchers = [...host.querySelectorAll('[data-select]')];
  const swap = host.querySelector('.dc-reverse');
  const pause = t('После 5 минут простоя', 'After 5 idle minutes');
  const atWork = t('Вы работаете', 'You’re working');
  const returned = t('Вы вернулись', 'You return');
  const cores = (i) => (ru ? i + ' ' + (i === 1 ? 'ядро' : 'ядра') : i + (i === 1 ? ' core' : ' cores'));
  const legend = (idle) => {
    const text = idle ? pause : reverse ? returned : atWork;
    const val = idle ? 4 : 1;
    const value = cores(val);
    const ready = t('Запуск разрешён', 'Jobs allowed');
    const blocked = t('Без новых задач', 'No new jobs');
    const state = idle ? ready : blocked;
    switch (n) {
      case 62:
        return [text, t(val + ' из 8 ядер', val + ' of 8 cores')];
      case 63:
        return [
          idle
            ? t('Ночью компьютер свободен', 'Idle overnight')
            : reverse
              ? t('Вы сдвинули мышь', 'You move the mouse')
              : t('Вы работаете днём', 'In use by day'),
          value,
        ];
      case 64:
        return [
          idle ? t('Ноутбук свободен', 'Laptop idle') : text,
          idle ? t('Запуск разрешён', 'Jobs allowed') : blocked,
        ];
      case 65:
        return [
          idle
            ? t('5 минут без ввода', 'No input for 5 min')
            : reverse
              ? t('Вы сдвинули мышь', 'You move the mouse')
              : atWork,
          value,
        ];
      case 66:
        return [idle ? t('Перерыв 5 минут', 'Five-minute break') : text, value];
      case 67:
        return [idle ? t('Лимит в простое', 'Idle limit') : t('Лимит при работе', 'Active limit'), value];
      case 68:
        return [text, idle ? t('Задачи запущены', 'Jobs running') : t('Задачи остановлены', 'Jobs stopped')];
      case 69:
        return [idle ? t('Пока вы отошли', 'While you’re away') : text, value];
      case 70:
        return [idle ? t('Компьютер свободен', 'Computer idle') : text, value];
      case 71:
        return [idle ? t('5 минут без ввода', '5 minutes without input') : t('Вы печатаете', 'You type'), value];
      case 72:
        return [text, state];
      case 73:
        return [text, choice ? (idle ? '50%' : t('12,5%', '12.5%')) : value];
      case 74:
        return [idle ? t('5 минут блокировки', 'Locked for 5 minutes') : t('Вы читаете', 'You’re reading'), state];
      case 75:
        return [idle ? t('Ноутбук простаивает', 'Laptop idle') : text, value];
      case 76:
        return [text, choice ? (idle ? 8 : 1) + t(' ГиБ', ' GiB') : value];
      case 77:
        return [
          idle
            ? choice
              ? t('Оба компьютера свободны', 'Both computers are idle')
              : t('Второй компьютер свободен', 'Second computer is idle')
            : t('Оба за компьютерами', 'Both at work'),
          idle
            ? choice
              ? t('По 4 ядра', '4 cores each')
              : t('1 ядро и 4 ядра', '1 core and 4 cores')
            : t('По 1 ядру', '1 core each'),
        ];
      case 78:
        return [
          idle
            ? minutes < 5
              ? t('Короткая пауза', 'Short break')
              : t('Компьютер простаивает', 'Computer idle')
            : atWork,
          cores(idle && minutes >= 5 ? 4 : 1),
        ];
      case 79:
        return [text, idle ? t('Задачи выполняются', 'Jobs running') : t('Задачи остановлены', 'Jobs stopped')];
      case 80:
        return [idle ? t('Компьютер свободен', 'Computer idle') : text, value];
      default:
        return [text, value];
    }
  };
  function paint() {
    frame.dataset.return = String(reverse);
    frame.dataset.typed = String(n === 71 && choice === 1);
    frame.dataset.resource = choice ? 'memory' : 'cpu';
    for (const option of switchers) option.setAttribute('aria-pressed', Number(option.dataset.select) === choice);
    if (swap) swap.querySelector('span').textContent = (actions[n] || [back, forward])[Number(reverse)];
    if (n === 78) {
      const value = minutes + t(' мин', ' min');
      host.querySelector('output').textContent = value;
      input.setAttribute('aria-valuetext', value);
      input.style.setProperty('--fill', (minutes - 1) * 12.5 + '%');
    }
    const symbol = n === 74 ? 'lock' : n === 77 ? 'person' : n === 71 ? 'input' : reverse ? 'mouse' : 'wait';
    frame.querySelector('.dc-middle i').innerHTML = svg(symbol);
    tiles.forEach((fig, j) => {
      const idle = reverse ? j === 0 : j === 1;
      const mode = !idle ? 'work' : n === 78 && minutes < 5 ? 'wait' : n === 77 && !choice ? 'mixed' : 'idle';
      const changed = fig.dataset.mode !== mode;
      if (changed) {
        fig.dataset.mode = mode;
        const photo = fig.querySelector('img');
        photo.src = window.idleImage('art/' + n + '-' + mode);
        photo.alt =
          mode === 'work'
            ? t('За компьютером работают', 'Computer in use')
            : mode === 'wait'
              ? t('Короткая пауза, лимит ещё не изменился', 'Brief pause, limit unchanged')
              : mode === 'mixed'
                ? t(
                    'Первый сотрудник продолжает работать, второй отошёл',
                    'One person is working, the other is away',
                  )
                : t('Свободное рабочее место', 'Idle workstation');
      }
      const [label, value] = legend(idle);
      const info = fig.querySelector('figcaption');
      info.querySelector('span').textContent = label;
      info.querySelector('b').textContent = value;
    });
  }
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function update(next) {
    const swapped = reverse !== next;
    reverse = next;
    paint();
    if (motion.matches) return;
    const blocks = swapped
      ? tiles
      : action === 'type'
        ? [tiles[choice]]
        : action === 'team'
          ? [tiles[1]]
          : tiles.map((t) => t.querySelector('b'));
    blocks.forEach((node, i) => {
      node.getAnimations().forEach((anim) => anim.cancel());
      node.animate(
        [
          { opacity: 0.65, transform: 'translateY(5px) scale(.984)' },
          { opacity: 1, transform: 'none' },
        ],
        { duration: 310, delay: i * 40, easing: 'cubic-bezier(.24,.72,.23,1)', fill: 'backwards' },
      );
    });
  }
  swap?.addEventListener('click', () => update(!reverse));
  switchers.forEach((option) =>
    option.addEventListener('click', () => {
      choice = Number(option.dataset.select);
      update(action === 'segments' ? !!choice : reverse);
    }),
  );
  if (n === 78)
    input.addEventListener('input', () => {
      const before = minutes < 5;
      minutes = Number(input.value);
      if (before === minutes < 5) paint();
      else update(false);
    });
  if (n === 71) {
    const type = (writing) => {
      if (choice === Number(writing)) return;
      choice = Number(writing);
      update(true);
    };
    input.addEventListener('input', () => type(!!input.value));
    host.querySelector('[data-clear]').addEventListener('click', () => {
      input.value = '';
      type(false);
      input.focus();
    });
  }
  paint();
};

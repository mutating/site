// Demos use illustrative limits, never metrics from the device viewing the page.
window.idleImage = (name) => window.bundledIdle?.[name] || '/idle/' + name + '.webp';

window.idleSection = function (root, brief, lang) {
  const n = brief.num,
    ru = lang === 'ru',
    t = (a, b) => (ru ? a : b);
  const [headline, highlight, lead] = brief[lang];
  const model = {
    idleOnly: n === 23 ? 1 : 0,
    here: 0,
    profile: 1,
    metric: 0,
    typed: 0,
    need: 2,
    lock: 0,
    elapsed: 1,
    activeCPU: 1,
    idleCPU: 4,
    activeRAM: 1,
    idleRAM: 8,
    place: 0,
    seat: 1,
    sent: 0,
    example: 1,
    load: 64,
    signal: 1,
    finish: 0,
    submit: 0,
    memory: 0,
    method: 0,
    faq: 0,
  };
  const icons = {
    arrow: '<path d="M3 12h17m-6-6 6 6-6 6"/>',
    check: '<path d="m4 12 5 5 11-11"/>',
    next: '<path d="m8 5 7 7-7 7"/>',
    close: '<path d="M5 5l14 14M5 19 19 5"/>',
    info: '<circle cx="12" cy="12" r="9.5"/><path d="M12 11v5m0-9v.3"/>',
    cpu: '<rect x="5" y="5" height="14" width="14" rx="3"/><rect x="9" y="9" width="6" height="6" rx=".5"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/>',
    lock: '<path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v1.5"/><rect x="4.5" y="10" width="15" height="11" rx="3"/>',
    write: '<path d="m3 21 5-1L21 7l-4-4L4 16Zm11-15 4 4m-6 11h8"/>',
    input:
      '<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M6 9h.3m3.7 0h.3m3.7 0h.3m3.7 0h.3M6 12h.3m3.7 0h.3m3.7 0h.3m3.7 0h.3M9 15h6"/>',
    idle: '<path d="M21 13a9 9 0 1 1-10-10 8.8 8.8 0 0 0 10 10Z"/>',
    mouse: '<rect x="5" y="2" width="14" height="20" rx="7"/><path d="M12 6v4"/>',
    wait: '<circle cx="12" cy="12" r="9.5"/><path d="M12 6v6l4 2"/>',
    reset: '<path d="M4 11a8 8 0 1 1 2 6m-2-6V5m0 6h6"/>',
    run: '<path d="M7 4 20 12 7 20Z" fill="currentColor"/>',
    stop: '<rect x="5" y="5" width="14" height="14" rx="2.5" fill="currentColor"/>',
    activity: '<path d="M2 12h4l3-8 5 16 3-8h5"/>',
    device: '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M12 17v3m-5 0h10"/>',
    minus: '<path d="M4 12h16"/>',
    plus: '<path d="M4 12h16M12 4v16"/>',
  };
  const svg = (id) =>
    `<svg class="nd-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[id]}</svg>`;
  const pic = (id, cls = '') =>
    `<img class="nd-pic ${cls}" src="${window.idleImage('art/' + id)}" alt="" draggable="false">`;
  const many = (len, f) => Array.from({ length: len }, (_, k) => f(k)).join('');
  const cores = (x) =>
    x + ' ' + t(x === 1 ? 'ядро' : x >= 2 && x <= 4 ? 'ядра' : 'ядер', x === 1 ? 'core' : 'cores');
  const up = (x) =>
    x === 0
      ? t('Без новых задач', 'No new jobs')
      : t('До ' + x + ' ' + (x === 1 ? 'ядра' : 'ядер'), 'Up to ' + cores(x));
  const ram = (x) => x + t(' ГиБ', ' GiB'),
    min = (x) => x + t(' мин', ' min');
  const atWork = t('Вы работаете', 'At work'),
    after5 = t('После 5 минут простоя', 'After 5 idle minutes');
  const work = t('При работе', 'While active'),
    idle = t('В простое', 'While idle'),
    fore = t('Лимит для задач Compute', 'Compute job limit');
  const zero = t('Новые задачи не запускаются', 'No new jobs start');
  const title = `<h2 id="control-title" class="section-heading">${headline} <em>${highlight}</em></h2>`;
  const intro = `<p class="nd-intro">${lead}</p>`;
  const line = (text, icon = '') => `<div class="nd-line">${icon ? svg(icon) : ''}${text}</div>`;
  const top = (type = '', right = intro) => `<div class="nd-lead ${type}">${title}${right}</div>`;
  const label = (x) => `<span class="nd-label">${x}</span>`;
  const aside = (x, cls = '') => `<p class="nd-note ${cls}">${x}</p>`;
  const btn = (key, val, inner, cls = 'nd-btn', pressed = false, alt = '') =>
    `<button type="button" class="${cls}" data-prop="${key}" data-val="${val}" ${pressed ? `aria-pressed="${model[key] === val}"` : ''} ${alt ? `aria-label="${alt}"` : ''}>${inner}</button>`;
  const tabs = (key, opts, cls = '') =>
    `<div class="nd-tabs ${cls}">${opts.map((x, k) => btn(key, k, x, 'nd-tab', true)).join('')}</div>`;
  const sw = (message = t('Запускать задачи только в простое', 'Run jobs only when idle')) =>
    `<button type="button" class="nd-switch" data-prop="idleOnly" data-val="${1 - model.idleOnly}" role="switch" aria-checked="${!!model.idleOnly}"><i></i>${message}</button>`;
  const range = (key, txt, lo, hi, format, step = 1) =>
    `<label class="nd-range"><span>${txt}<b>${format(model[key])}</b></span><input type="range" min="${lo}" max="${hi}" value="${model[key]}" aria-label="${txt}" aria-valuetext="${format(model[key])}" step="${step}" style="--pct:${(100 * (model[key] - lo)) / (hi - lo)}%" data-range="${key}"></label>`;
  const bars = (x, max = 8, cls = '') =>
    `<div class="nd-bars ${cls}" style="--amount:${max}" aria-hidden="true">${many(max, (i) => `<i class="${i < x ? 'nd-on' : ''}" style="--k:${i}"></i>`)}</div>`;
  const keyValue = (a, b, selected) =>
    `<div class="nd-kv" ${selected === undefined ? '' : `data-selected="${selected}"`}><span>${a}</span><b>${b}</b></div>`;
  const metric = (a, b, extra = '') =>
    `<div class="nd-metric" aria-live="polite">${label(a)}<strong>${b}</strong>${extra}</div>`;
  const split = (a, b, cls = '') => `<div class="nd-split ${cls}"><div class="nd-text">${a}</div>${b}</div>`;
  const linkText = t('Как агент определяет простой', 'How idle detection works');
  const example = t(
    'Пример для ПК с 8 ядрами и 16 ГиБ памяти',
    'Example computer with 8 cores and 16 GiB of memory',
  );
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
  const note = [24, 28, 30, 31, 32, 37, 39, 40].includes(n)
    ? t('Настройки задаются отдельно на каждом устройстве.', 'Set limits separately on each device.')
    : example;
  root.innerHTML = `<a class="section-index" href="#resources"><span class="compute-step">03</span> / ${t('НАГРУЗКА И ПРОСТОЙ', 'RESOURCE LIMITS')}</a>
   <div class="nd-live"></div>
   <div class="nd-foot"><span>${note}</span><button type="button" class="nd-help" aria-haspopup="dialog">${svg('info')}${n === 40 ? t('Все настройки', 'All settings') : linkText}</button></div>
   <dialog class="nd-modal" aria-labelledby="nd-guide-title"><form method="dialog"><button aria-label="${t('Закрыть', 'Close')}">${svg('close')}</button></form>
     ${label('Mutating Compute Agent')}<h3 id="nd-guide-title">${t('Как меняется нагрузка', 'How limits change')}</h3>
     ${why.map(([q, a]) => `<h4>${q}</h4><p>${a}</p>`).join('')}
     ${aside(t('В примерах меняются только значения на странице.', 'These demos change only the examples on this page.'))}</dialog>`;
  const dialog = root.querySelector('dialog');
  root.querySelector('.nd-help').onclick = () => dialog.showModal();
  dialog.onclick = (e) => {
    if (e.target !== dialog) return;
    const r = dialog.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
  };
  const host = root.querySelector('.nd-live');
  const m = model;
  function scene() {
    const busy = m.idleOnly ? 0 : 1;
    switch (n) {
      case 21: {
        const exampleDevice = (
          k,
          value,
        ) => `<div class="nd-die">${pic('processor-' + value)}<div>${line(k ? after5 : atWork, k ? 'wait' : 'input')}<strong>${value ? up(value) : cores(0)}</strong>
     <span>${value ? t('Память до ', 'Memory up to ') + ram(k ? 8 : 1) : t('Без новых задач', 'No new jobs')}</span></div></div>`;
        return (
          top('nd-duo') +
          `<div class="nd-processors" aria-live="polite">${exampleDevice(0, busy)}${exampleDevice(1, 4)}</div>
    <div class="nd-return">${line(t('Вернётесь — лимит сразу снизится.', 'The limit drops as soon as you return.'), 'mouse')}${sw()}</div>`
        );
      }
      case 22:
        return (
          top('nd-center') +
          `<div class="nd-motion" data-here="${m.here}">
     ${metric(idle, up(4), bars(4))}<div class="nd-mouse">${pic('pointer')}${svg('arrow')}</div>${metric(t('Вы вернулись', 'You return'), up(1), bars(1))}
   </div><div class="nd-click">${btn('here', +!m.here, svg(m.here ? 'reset' : 'mouse') + (m.here ? t('Показать простой', 'Show idle state') : t('Сдвинуть мышь в примере', 'Move the mouse in the demo')))}
   <span aria-live="polite">${m.here ? t('Лимит снижен до 1 ядра', 'Limit lowered to 1 core') : t('Сейчас в примере 5 минут простоя', 'The example starts after 5 idle minutes')}</span></div>`
        );
      case 23: {
        const state = (idleMode, img, caption) =>
          `<div>${pic(img)}<span>${idleMode ? after5 : atWork}</span><b>${caption}</b></div>`;
        return split(
          title +
            intro +
            sw(t('Только в простое', 'Idle only')) +
            aside(
              m.idleOnly
                ? t('Рабочий лимит установлен в ноль.', 'The active limit is set to zero.')
                : t(
                    'По умолчанию при работе доступно одно ядро.',
                    'By default, jobs can use one core during work.',
                  ),
            ),
          `<div class="nd-computers" aria-live="polite">${state(false, 'laptop-busy', busy ? up(1) : zero)}${state(true, 'laptop-idle', t('Задачи запускаются', 'Jobs can start'))}</div>`,
        );
      }
      case 24: {
        const count = [4, 8, 16, 32][m.profile];
        const row = (name, cpu, memory) =>
          `<div>${label(name)}<strong>${cores(cpu)}</strong>${bars(cpu, count)}<b>${ram(memory)} ${t('памяти', 'of memory')}</b></div>`;
        return (
          top('nd-duo') +
          `<div class="nd-specs"><div>${line(t('Пример компьютера', 'Example computer'), 'device')}
      ${tabs(
        'profile',
        [4, 8, 16, 32].map((v) => cores(v) + ' · ' + ram(2 * v)),
      )}</div><div class="nd-spec-compare" aria-live="polite">${row(work, 1, 1)}${row(idle, count / 2, count)}</div></div>`
        );
      }
      case 25: {
        const max = m.metric ? 16 : 8;
        const band = (
          caption,
          num,
        ) => `<div class="nd-band">${keyValue(caption, t('До ', 'Up to ') + (m.metric ? ram(num) : num + ' ' + t(num === 1 ? 'ядра' : 'ядер', num === 1 ? 'core' : 'cores')))}
      <div style="--fill:${(100 * num) / max}%"></div></div>`;
        return split(
          title + intro,
          `<div class="nd-strips">${tabs('metric', t(['Процессор', 'Память'], ['CPU', 'Memory']))}
      ${band(work, 1)}${band(after5, max / 2)}
      <div class="nd-legend"><span>${t('Лимит Compute', 'Compute limit')}</span><span>${t('Остальные ресурсы', 'Other resources')}</span></div></div>`,
        );
      }
      case 26: {
        return split(
          title + intro + `<div class="nd-limits">${keyValue(idle, up(4))}${keyValue(work, up(1))}</div>`,
          `<div class="nd-editor" data-writing="${m.typed}"><div class="nd-paper">
      <div>${svg('write')}${t('Заметки', 'Notes')}<i></i></div>
      <textarea maxlength="180" spellcheck="false" aria-label="${t('Напишите слово', 'Type a word')}" placeholder="${t('Попробуйте напечатать пару слов…', 'Try typing a few words…')}"></textarea>
      <div class="nd-edit-foot">${btn('typed', +!m.typed, m.typed ? t('Очистить и показать простой', 'Clear and show idle') : t('Напечатать пример', 'Type an example'), 'nd-link')}</div>
      </div><div class="nd-editor-budget" aria-live="polite">${label(fore)}${bars(m.typed ? 1 : 4)}<b>${up(m.typed ? 1 : 4)}</b></div></div>`,
        );
      }
      case 27: {
        const gate = (
          k,
          limit,
        ) => `<div class="nd-gate ${m.need <= limit ? 'nd-fits' : ''}">${line(k ? idle : work, k ? 'wait' : 'input')}${bars(limit)}<p>${t('Лимит', 'Limit')} · ${cores(limit)}</p>
       <b>${svg(m.need <= limit ? 'check' : 'wait')}${m.need <= limit ? t('Можно запустить', 'Can start') : t('Ядер не хватает', 'Over the limit')}</b></div>`;
        return (
          top('nd-duo') +
          `<div class="nd-jobsize"><div>${label(t('Задаче нужно', 'Job needs'))}<div class="nd-need" aria-live="polite">${btn('need', Math.max(m.need - 1, 1), svg('minus'), 'nd-small', false, t('Меньше ядер', 'Fewer cores'))}<strong>${cores(m.need)}</strong>${btn('need', Math.min(m.need + 1, 8), svg('plus'), 'nd-small', false, t('Больше ядер', 'More cores'))}</div>${aside(t('Памяти нужно 512 МиБ', 'Requires 512 MiB of memory'))}</div>${gate(0, 1)}${gate(1, 4)}</div>`
        );
      }
      case 28:
        return split(
          title +
            intro +
            `<div class="nd-rule">${keyValue(t('Экран разблокирован', 'Screen unlocked'), t('Нет новых задач', 'No new jobs'))}${keyValue(t('5 минут блокировки', '5 minutes locked'), t('Задачи разрешены', 'Jobs allowed'))}</div>`,
          `<div class="nd-padlock" data-locked="${m.lock}">${pic('unlocked')}${pic('locked')}<b aria-live="polite">${m.lock ? t('Задачи разрешены', 'Jobs allowed') : zero}</b>
     ${btn('lock', +!m.lock, svg('lock') + (m.lock ? t('Разблокировать', 'Unlock screen') : t('Заблокировать на 5 минут', 'Lock for five minutes')))}</div>`,
        );
      case 29: {
        const minutes = [1, 3, 5, 10],
          high = minutes[m.elapsed] >= 5;
        return `<div class="nd-time">${pic('delay')}<div>${title}${intro}</div></div>
   <div class="nd-exampletime"><div>${line(t('Время без клавиатуры и мыши', 'Time since last input'), 'wait')}
   ${tabs('elapsed', minutes.map(min))}</div>${svg('arrow')}${metric(high ? after5 : t('Рабочий лимит', 'Active limit'), up(high ? 4 : 1))}
   <div class="nd-explain">${bars(high ? 4 : 1)}${aside(t('Через 5 минут лимит растёт с одного ядра до четырёх.', 'The limit rises from 1 to 4 cores only after 5 idle minutes.'))}</div></div>`;
      }
      case 30: {
        const stepper = (key, max, format, title) =>
          `<div class="nd-adjust">${btn(key, Math.max(0, m[key] - 1), svg('minus'), 'nd-small', false, title + ' −')}<b>${format(m[key])}</b>${btn(key, Math.min(max, m[key] + 1), svg('plus'), 'nd-small', false, title + ' +')}</div>`;
        const rows = (key, what, max, format) =>
          `<div class="nd-counter"><b>${what}</b>${stepper('active' + key, max, format, work + ' · ' + what)}${stepper('idle' + key, max, format, idle + ' · ' + what)}</div>`;
        const missing = !m.activeCPU || !m.activeRAM,
          disabled = !m.idleCPU || !m.idleRAM;
        return split(
          title +
            intro +
            btn('default', 1, svg('reset') + t('Вернуть стандартные лимиты', 'Restore default limits'), 'nd-link'),
          `<div class="nd-tuner"><div class="nd-counter"><span></span><b>${work}</b><b>${idle}</b></div>${rows('CPU', t('Ядра', 'Cores'), 8, String)}${rows('RAM', t('Память', 'Memory'), 16, ram)}
      ${aside(missing || disabled ? t('Нулевой лимит запрещает новые задачи в этом режиме.', 'A zero limit blocks new jobs in that mode.') : t('Пример для 8 ядер и 16 ГиБ. Оба лимита действуют на все задачи вместе.', 'An 8-core, 16 GiB example. Limits cover all jobs combined.'))}</div>`,
        );
      }
      case 31: {
        const desks = many(6, (j) =>
          btn(
            'place',
            j,
            `${pic(j === m.place ? 'desk-busy' : 'desk-idle')}<span>${t('ПК', 'PC')} ${j + 1}</span><b>${up(j === m.place ? 1 : 4)}</b>`,
            'nd-desk',
            true,
          ),
        );
        return split(
          title + intro + `<div class="nd-mini-details">${keyValue(work, up(1))}${keyValue(after5, up(4))}</div>`,
          `<div class="nd-office">${line(t('Выберите компьютер для работы', 'Choose a computer to work on'), 'mouse')}<div>${desks}</div>
    ${aside(t('У каждого ПК 8 ядер. Остальные простаивают не менее 5 минут.', 'Each PC has 8 cores. The other PCs have been idle for 5 minutes or more.'))}</div>`,
        );
      }
      case 32: {
        const pcs = t(['Ноутбук', 'Домашний ПК', 'Рабочий ПК'], ['Laptop', 'Home PC', 'Work PC']);
        const results = pcs
          .map((name, j) => {
            const selected = j === m.seat;
            return btn(
              'seat',
              j,
              `${svg(selected ? 'idle' : 'input')}<span>${name}<small>${selected ? t('В простое 5 минут', 'Idle for 5 minutes') : t('За ним работают', 'In use')}</small></span><b>${selected ? (m.sent ? t('Тесты запущены', 'Running tests') : t('Готов принять', 'Available')) : t('Пропустить', 'Skip')}</b>`,
              'nd-candidate',
              true,
            );
          })
          .join('');
        return (
          top('nd-duo') +
          `<div class="nd-route" data-sent="${m.sent}"><div class="nd-delivery">${label(t('Пример задачи', 'Sample job'))}<strong>${t('Запуск тестов', 'Test suite')}</strong>${btn('sent', +!m.sent, svg(m.sent ? 'reset' : 'run') + (m.sent ? t('Начать заново', 'Start over') : t('Отправить задачу', 'Send job')))}</div>
      <div class="nd-route-lines" aria-hidden="true">${many(3, (i) => `<i class="${m.seat === i ? 'nd-chosen' : ''}"></i>`)}</div>
      <div>${results}</div></div>${aside(t('В примере можно выбрать, какой компьютер свободен. Все три принимают задачи только в простое.', 'Select the idle computer in this example. All three are set to idle-only mode.'))}`
        );
      }
      case 33: {
        const active = m.example === 1;
        return split(
          title + intro + tabs('example', [idle, atWork]),
          `<div class="nd-majority">
      <div class="nd-tiles" aria-hidden="true">${many(8, (i) => `<i class="${i < (active ? 1 : 4) ? 'nd-has' : ''}">${svg(i < (active ? 1 : 4) ? 'cpu' : 'device')}</i>`)}</div>
      <div class="nd-key" aria-live="polite"><div><b>${cores(active ? 1 : 4)}</b>${label(t('Лимит Compute', 'Compute limit'))}</div><div><b>${cores(active ? 7 : 4)}</b>${label(t('Для ваших приложений', 'For your apps'))}</div></div></div>`,
        );
      }
      case 34: {
        const quiet = m.load < 20;
        // Each column is a CPU sample. Keep the peak equal to the selected value.
        const samples = [
          0.57, 0.63, 0.65, 0.8, 0.71, 0.64, 0.8, 1, 0.95, 0.97, 0.84, 0.64, 0.63, 0.59, 0.48, 0.53, 0.57, 0.73,
          0.75, 0.87, 0.9, 0.82, 0.71, 0.54, 0.45, 0.42, 0.59, 0.64, 0.77, 0.75, 0.68, 0.81,
        ];
        return split(
          title +
            intro +
            `<div class="nd-mini-details">${keyValue(t('Процессор занят на 20% или больше', 'CPU usage at or above 20%'), up(1))}${keyValue(t('Ниже 20% в течение 5 минут', 'Below 20% for 5 minutes'), up(4))}</div>`,
          `<div class="nd-load">${line(t('Пример с порогом 20%', 'Example threshold of 20%'), 'activity')}
     <div class="nd-histogram"><div class="nd-samples">${many(samples.length, (i) => `<i style="height:${m.load * samples[i]}%"></i>`)}</div><span>20%</span></div>
     ${range('load', t('Пик загрузки CPU за 5 минут', 'Peak CPU load over 5 minutes'), 0, 100, (v) => v + '%')}
     ${keyValue(fore, up(quiet ? 4 : 1))}</div>`,
        );
      }
      case 35: {
        const cases = t(['По клавиатуре и мыши', 'По блокировке'], ['Input', 'Screen lock']);
        return `<div class="nd-reading">${pic('reading')}<div>${title}${intro}
      <div class="nd-readtest" aria-live="polite">${line(t('Вы читаете уже 10 минут. Экран не заблокирован.', 'You’ve been reading for 10 minutes with the screen unlocked.'), 'device')}
       <div>${tabs('signal', cases)}<strong>${m.signal ? t('Лимит остаётся низким', 'Limit stays low') : t('Лимит повышается', 'Limit increases')}</strong></div>
       ${aside(m.signal ? t('До 1 ядра. Через 5 минут после блокировки задачам будут доступны 4 ядра.', 'Up to 1 core. Five minutes after locking, jobs can use up to 4.') : t('До 4 ядер. Пять минут без клавиатуры и мыши агент считает простоем.', 'Up to 4 cores. The agent detected no keyboard or mouse input.'))}</div></div></div>`;
      }
      case 36: {
        const labels = t(
          ['Остановить сразу', 'Дать 5 минут', 'Дождаться конца'],
          ['Stop now', 'Allow 5 minutes', 'Wait for completion'],
        );
        const results = t(
          ['Остановлена', 'Ещё до 5 минут', 'До завершения'],
          ['Stopped', 'Up to 5 more min', 'Until done'],
        );
        const reasons = t(
          [
            'Освобождает ресурсы сразу.',
            'Если задача не успеет завершиться за пять минут, агент остановит её.',
            'Текущая задача может временно превышать лимит.',
          ],
          [
            'Frees resources immediately.',
            'The agent stops the job if it cannot finish in five minutes.',
            'This job can temporarily exceed the limit.',
          ],
        );
        return (
          top('nd-duo') +
          `<div class="nd-completion"><div>${label(t('Пример · Задача занимает 3 ядра', 'Example · Job uses 3 cores'))}
      <div class="nd-outcomes" aria-live="polite">${metric(idle, up(4), line(t('Задача выполняется', 'Job running'), 'run'))}${svg('arrow')}${metric(t('Вы вернулись', 'You return'), up(1), line(results[m.finish], m.finish === 0 ? 'stop' : 'wait'))}</div></div>
      <div>${label(t('Если задача превышает лимит', 'When a job exceeds the limit'))}${tabs('finish', labels)}${aside(reasons[m.finish])}</div></div>`
        );
      }
      case 37: {
        const accept = m.submit === 0;
        const option = (k, caption, detail) =>
          btn('submit', k, `<i></i><span>${caption}<small>${detail}</small></span>`, 'nd-radio', true);
        return split(
          title +
            intro +
            `<div class="nd-policies">${option(0, t('Ограничить нагрузку', 'Limit the load'), t('По умолчанию · 1 ядро и 1 ГиБ', 'Default · 1 core and 1 GiB'))}${option(1, t('Принимать только в простое', 'Only accept jobs when idle'), t('Рабочий лимит · 0 ядер', 'Active limit · 0 cores'))}</div>`,
          `<div class="nd-notice" aria-live="polite"><div>${line(t('Новая задача', 'Incoming job'), 'cpu')}<b>${t('Обработка файла', 'Process a file')}</b>${aside(t('Нужно одно ядро и 512 МиБ', 'Needs one core and 512 MiB'))}</div>
      ${keyValue(atWork, accept ? t('Можно начать', 'Can start') : t('Нужно подождать', 'Must wait'))}${keyValue(after5, t('Можно начать', 'Can start'))}</div>`,
        );
      }
      case 38: {
        const capacity = m.memory ? 8 : 1;
        return `<div class="nd-memory"><div>${title}${intro}${tabs('memory', [work, idle])}</div>
      <div class="nd-stick" aria-live="polite">${pic('memory-' + capacity)}<strong>${ram(capacity)} <small>${t('из 16', 'of 16')}</small></strong>
      <div>${keyValue(work, ram(1), !m.memory)}${keyValue(idle, ram(8), !!m.memory)}</div></div></div>`;
      }
      case 39: {
        const signals = t(
          ['Нет ввода', 'Экран заблокирован', 'Низкая загрузка CPU'],
          ['No input', 'Screen locked', 'Low CPU usage'],
        );
        const back = t(
          ['Вы печатаете или двигаете мышью', 'Вы разблокировали экран', 'Загрузка CPU достигла 20%'],
          ['You type or move the mouse', 'You unlock the screen', 'CPU usage reaches 20%'],
        );
        const wait = t(
          ['5 минут без ввода', '5 минут блокировки', '5 минут ниже 20%'],
          ['5 minutes without input', '5 minutes locked', '5 minutes below 20%'],
        );
        return (
          top('nd-center') +
          `<div class="nd-detectors">${signals.map((x, i) => btn('method', i, svg(['input', 'lock', 'activity'][i]) + x, '', true)).join('')}</div>
     <div class="nd-transfer" aria-live="polite">${metric(back[m.method], t('До 1 ядра', 'Up to 1 core'), bars(1))}${svg('arrow')}${metric(wait[m.method], up(4), bars(4))}</div>
     ${aside(t('По умолчанию агент учитывает и ввод, и блокировку. Пример для восьмиядерного компьютера.', 'By default the agent monitors both input and screen lock. Example on an eight-core computer.'))}`
        );
      }
      case 40: {
        const details = t(
          [
            [
              'Пока вы пользуетесь компьютером',
              'По умолчанию все задачи вместе могут занимать до одного ядра и 1 ГиБ памяти. Если нужен весь компьютер, задайте ноль ядер.',
            ],
            [
              'Если вы отошли',
              'Через пять минут без ввода или пять минут с заблокированным экраном агент даёт задачам до половины ядер и памяти.',
            ],
            [
              'Как только вы вернулись',
              'При движении мыши или нажатии клавиши агент сразу возвращает низкий лимит.',
            ],
          ],
          [
            [
              'While you use the computer',
              'Jobs share a default limit of one core and 1 GiB. Set it to zero cores to block new jobs.',
            ],
            [
              'When you step away',
              'After five minutes without input or with a locked screen, jobs can use up to half the cores and memory.',
            ],
            ['As soon as you return', 'A mouse movement or keystroke restores the lower limit immediately.'],
          ],
        );
        return (
          top('nd-duo') +
          `<div class="nd-auto"><div class="nd-scenarios">${details.map(([q, a], i) => `<div>${btn('faq', i, svg(['input', 'wait', 'mouse'][i]) + q + svg('next'), '', true)}<p ${i !== m.faq ? 'hidden' : ''}>${a}</p></div>`).join('')}</div>
     <div class="nd-visual">${pic('screen-' + (m.faq === 1 ? 'idle' : 'busy'))}<div>${keyValue(work, up(1))}${keyValue(idle, up(4))}</div>${aside(t('Пример для 8 ядер', 'Example with 8 cores'))}</div></div>`
        );
      }
    }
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
      if (old.tagName === 'INPUT' && old.value !== child.value) old.value = child.value;
    });
  }
  function render() {
    const out = document.createElement('template');
    out.innerHTML = scene();
    patch(host, out.content);
    for (const button of host.querySelectorAll('.nd-small'))
      button.disabled = m[button.dataset.prop] === Number(button.dataset.val);
  }
  host.addEventListener('click', (event) => {
    const button = event.target.closest('[data-prop]');
    if (!button) return;
    const key = button.dataset.prop,
      value = +button.dataset.val;
    if (key === 'default') Object.assign(m, { activeCPU: 1, idleCPU: 4, activeRAM: 1, idleRAM: 8 });
    else m[key] = value;
    if (key === 'seat') m.sent = 0;
    if (key === 'typed') {
      host.querySelector('textarea').value = value
        ? t('Завтра в 10:00 — встреча с командой.', 'Meet with the team at 10 tomorrow.')
        : '';
    }
    render();
  });
  host.addEventListener('input', (event) => {
    const key = event.target.dataset.range;
    if (key) m[key] = Number(event.target.value);
    else if (event.target.matches('textarea')) m.typed = 1;
    else return;
    render();
  });
  render();
};

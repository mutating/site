// Private prototypes. All interactions are local simulations, never system input monitoring.
window.mountIdle = (root, variant, t) => {
  const s = {
    busy: 1,
    idle: 4,
    wait: 5,
    mode: 1,
    stage: 1,
    away: 1,
    device: 0,
    pause: 15,
    method: 1,
    compared: 0,
    scene: 0,
    time: 13,
    finish: 0,
    protect: 1,
    card: 0,
    room: 0,
  };
  const pad = (n) => String(n).padStart(2, '0');
  const unit = (n, one, few, many) => (n === 1 ? one : n >= 2 && n <= 4 ? few : many);
  const cores = (n) => n + ' ' + t(unit(n, 'ядро', 'ядра', 'ядер'), n === 1 ? 'core' : 'cores');
  const cap = (n) =>
    n
      ? t('До ', 'Up to ') + n + ' ' + t(n === 1 ? 'ядра' : 'ядер', n === 1 ? 'core' : 'cores')
      : t('Без новых задач', 'No new jobs');
  const gib = (n) => n + t(' ГиБ', ' GiB');
  const mins = (n) => n + t(' мин', ' min');
  const times = t(['Работаю', 'Перерыв', 'Вернулся'], ['At work', 'On a break', 'Back again']);
  const methods = t(
    ['Ввод и блокировка', 'Клавиатура и мышь', 'Блокировка экрана', 'Нагрузка CPU'],
    ['Input and lock', 'Keyboard and mouse', 'Screen lock', 'CPU load'],
  );
  const art = (name, cl = '') => `<img class="ix-art ${cl}" src="/idle/art/${name}.webp" alt="" draggable="false">`;
  const icon = (type) => {
    const shapes = {
      lock: '<rect x="5" y="10" width="14" height="11" rx="2.5"/><path d="M8 10V6a4 4 0 0 1 8 0v4m-4 5v2"/>',
      mouse: '<rect x="5" y="2" width="14" height="20" rx="7"/><path d="M12 6v4"/>',
      clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
      activity: '<path d="M1 12h6l3-9 4 17 3-8h6"/>',
      cpu: '<rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 9h6v6H9Z"/>',
      coffee: '<path d="M4 9h14v3a7 7 0 0 1-14 0Zm14 0h1a3 3 0 0 1 0 6h-1M3 21h16M8 3v2m5-2v2"/>',
      pointer: '<path d="M4 3l5 17 3-7 8-3Z" fill="currentColor"/>',
      keys: '<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 12h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M9 15h6"/>',
      down: '<path d="m5 9 7 7 7-7"/>',
      next: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
      info: '<circle cx="12" cy="12" r="9.5"/><path d="M12 11v6m0-10v.2"/>',
      close: '<path d="m5 5 14 14M5 19 19 5"/>',
    };
    return `<svg class="ix-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${shapes[type]}</svg>`;
  };
  const repeat = (n, fn) => Array.from({ length: n }, (_, i) => fn(i)).join('');
  const head = (first, last, lead = '') =>
    `<h2 class="section-heading" id="control-title">${first} <em>${last}</em></h2>${lead ? `<p class="ix-lead">${lead}</p>` : ''}`;
  const tag = (x) => `<div class="ix-tag">${x}</div>`;
  const action = (key, value, text, cl = 'ix-action', pressed = false) =>
    `<button type="button" class="${cl}" data-set="${key}" data-n="${value}" ${pressed ? `aria-pressed="${s[key] === value}"` : ''}>${text}</button>`;
  const toggle = (key, text) => action(key, +!s[key], text + icon('next'));
  const tabs = (key, items, cl = '') =>
    `<div class="ix-tabs ${cl}">${items.map((item, i) => action(key, i, item, 'ix-tab', true)).join('')}</div>`;
  const range = (key, title, min, max, format = cores) =>
    `<label class="ix-range"><span>${title}<b>${format(s[key])}</b></span><input type="range" data-range="${key}" aria-label="${title}" aria-valuetext="${format(s[key])}" min="${min}" max="${max}" value="${s[key]}" style="--value:${(100 * (s[key] - min)) / (max - min)}%"></label>`;
  const select = (key, label, options, format) =>
    `<span class="ix-select">${format(s[key])}${icon('down')}<select aria-label="${label}" data-range="${key}">${options.map((n) => `<option value="${n}" ${s[key] === n ? 'selected' : ''}>${format(n)}</option>`).join('')}</select></span>`;
  const waiting = () => select('wait', t('Время ожидания', 'Delay'), [1, 2, 5, 10, 15], mins);
  const only = () =>
    `<button type="button" data-set="busy" data-n="${s.busy ? 0 : 1}" class="ix-switch" role="switch" aria-checked="${!s.busy}"><i></i>${t('Только в простое', 'Idle only')}</button>`;
  const bars = (n, cl = '') =>
    `<div class="ix-bars ${cl}" aria-hidden="true">${repeat(8, (i) => `<i class="${i < n ? 'is-lit' : ''}" style="--k:${i}"></i>`)}</div>`;
  const auto = t(
    'Подключите свои устройства один раз. На каждом агент сам переключает лимиты задач, когда вы уходите и возвращаетесь.',
    'Connect each device once. Its agent switches job limits automatically when you step away and when you return.',
  );
  const modes = t(
    'Лимиты CPU и памяти для работы и простоя можно настроить отдельно.',
    'Set separate CPU and memory limits for active and idle time.',
  );
  const active = t('За работой', 'At work'),
    idle = t('В простое', 'Idle'),
    example = t('Пример для ПК с 8 ядрами и 16 ГиБ памяти', 'Example PC with 8 cores and 16 GiB of memory');
  const limits = t('Лимит CPU для задач', 'Job CPU limit');
  const number = (n, text = limits) =>
    `<div class="ix-figure">${tag(text)}<strong>${cap(n)}</strong>${bars(n)}</div>`;
  const titleFor = (n) => t(['Работа', 'Простой', 'Возвращение'][n], ['Work', 'Break', 'Return'][n]);

  // A compact, accessible explanation stays available even on very visual designs.
  root.classList.add('ix', 'ix-' + variant);
  root.innerHTML = `<a class="section-index" href="#resources"><span class="compute-step">03</span> / ${t('РЕЖИМ ПРОСТОЯ', 'IDLE MODE')}</a>
    <div class="ix-stage"></div>
    <div class="ix-foot"><span>${example}</span><button type="button" class="ix-help" aria-haspopup="dialog">${icon('info')}${t('Как агент определяет простой?', 'How does idle detection work?')}</button></div>
    <dialog class="ix-guide" aria-labelledby="ix-guide-title"><form method="dialog"><button aria-label="${t('Закрыть', 'Close')}">${icon('close')}</button></form>
      ${tag('MUTATING COMPUTE AGENT')}
      <h3 id="ix-guide-title">${t('Когда компьютер свободен?', 'When is a device idle?')}</h3>
      <p>${t('Установите и включите агент на каждом устройстве. Выберите, по какому признаку он будет сам менять лимиты.', 'Install and enable the agent on each device. Choose which signal it should use to switch limits automatically.')}</p>
      <div class="ix-methods">${methods.map((m, i) => `<button data-method="${i}" type="button">${icon(['activity', 'mouse', 'lock', 'cpu'][i])}${m}</button>`).join('')}</div>
      <p class="ix-explain" aria-live="polite"></p>
      <div class="ix-defaults"><div>${tag(active)}<strong>${cores(1)} · ${gib(1)}</strong></div><div>${tag(idle)}<strong>${cores(4)} · ${gib(8)}</strong></div></div>
      <p>${t('Это стандартные лимиты для задач на компьютере с 8 ядрами и 16 ГиБ. В простое доступна половина ядер и памяти. Укажите 0 ядер при работе, чтобы новые задачи запускались только в простое.', 'These are the default job limits on an 8-core, 16 GiB computer. Idle jobs can use up to half the cores and memory. Set the active CPU limit to zero to accept new jobs only while idle.')}</p>
      <p>${t('При обнаружении активности лимит снижается сразу. Задачи сверх лимита можно остановить, дать им время или дождаться завершения.', 'The limit drops as soon as activity is detected. Stop excess jobs immediately, give them a grace period or wait until they finish.')}</p>
      <small>${t('Агент и Linux расходуют ресурсы дополнительно. Примеры на странице не меняют настройки устройств.', 'The agent and Linux use additional resources. These examples do not change device settings.')}</small></dialog>`;
  const guide = root.querySelector('.ix-guide');
  function explain(i) {
    guide.querySelectorAll('[data-method]').forEach((btn, n) => btn.setAttribute('aria-pressed', i === n));
    guide.querySelector('.ix-explain').textContent = t(
      [
        'По умолчанию агент ждёт 5 минут без ввода с клавиатуры и мыши или 5 минут после блокировки экрана. Интервал можно изменить.',
        'Таймер идёт, пока вы не печатаете и не двигаете мышью. Короткая пауза не меняет лимиты.',
        'Простой начинается после того, как экран пробыл заблокированным весь заданный интервал.',
        'Загрузка процессора должна оставаться ниже выбранного порога весь интервал. Начальное значение порога — 20%.',
      ],
      [
        'By default, the agent waits for 5 minutes without keyboard or mouse activity or 5 minutes after screen lock. You can adjust this delay.',
        'The timer runs while you leave the keyboard and mouse alone. Short pauses do not change the limits.',
        'The device becomes idle once the screen has been locked for the full interval.',
        'CPU usage must stay below the threshold for the whole interval. The initial threshold is 20%.',
      ],
    )[i];
  }
  root.querySelector('.ix-help').onclick = () => {
    explain(0);
    guide.showModal();
  };
  guide.onclick = (e) => {
    const b = e.target.closest('[data-method]');
    if (b) explain(+b.dataset.method);
    if (e.target === guide) {
      const r = guide.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) guide.close();
    }
  };

  function scene() {
    const n = s.away ? s.idle : s.busy;
    const steps = [s.busy, s.idle, s.busy];
    const multi = (copy, visual, cl = '') =>
      `<div class="ix-pair ${cl}"><div class="ix-copy">${copy}</div>${visual}</div>`;
    const stages = () => tabs('stage', times);
    switch (variant) {
      case 1: {
        const copy = t(
          [
            'Пока вы печатаете, по умолчанию задачам доступно не больше одного ядра и 1 ГиБ памяти.',
            'Пять минут без ввода. Агент сам повышает лимит до половины ядер и памяти.',
            'Первое движение мыши возвращает рабочий лимит. Вы можете настроить оба режима.',
          ],
          [
            'While you type, jobs are limited to one core and 1 GiB of memory by default.',
            'Five minutes without input. The agent raises the limit to half the cores and memory.',
            'The first mouse movement restores the active limit. Both limits are yours to set.',
          ],
        );
        return multi(
          head(
            t('Вы за кофе.', 'Coffee for you.'),
            t('Компьютер за делом.', 'Work for your PC.'),
            t(
              'Подключите свои устройства один раз. Агент сам меняет лимиты задач, когда вы уходите и возвращаетесь.',
              'Install the agent on each device. It adjusts job limits to your routine automatically.',
            ),
          ) +
            `<div class="ix-chapters">${times.map((item, i) => action('stage', i, `<small>${['10:00', '10:05', '10:12'][i]}</small><b>${item}</b>${cap(steps[i])}`, '', true)).join('')}</div><p class="ix-state" aria-live="polite">${copy[s.stage]}</p>`,
          `<div class="ix-studio" data-scene="${s.stage}">${art('studio')}<div class="ix-badge">${icon(s.stage === 1 ? 'coffee' : 'keys')}${cap(steps[s.stage])} · ${gib(s.stage === 1 ? 8 : 1)}</div></div>`,
        );
      }
      case 2:
        return multi(
          head(
            t('Одно нажатие.', 'One keystroke.'),
            t('И вы в приоритете.', 'You come first.'),
            t(
              'Агент даёт задачам больше мощности после пяти минут без ввода. Начните печатать, и он сразу вернёт рабочий лимит.',
              'After five minutes without input, the agent gives jobs more room. Start typing and it restores the active limit immediately.',
            ),
          ) +
            only() +
            `<p class="ix-small">${t('Включите, чтобы агент принимал новые задачи только в ваше отсутствие.', 'Turn this on to accept new jobs only while you’re away.')}</p>`,
          `<div class="ix-machine"><div class="ix-display" aria-live="polite">${tag(s.away ? idle : active)}<strong>${cap(n)}</strong>${tag(limits)}</div>
          ${bars(n, 'ix-lamps')}${action('away', +!s.away, `<span>${s.away ? t('Я вернулся', 'I’m back') : t('Отойти на 5 минут', 'Step away for 5 min')}</span><i>␣</i>`, 'ix-space')}
          <p>${t('Нажмите на клавишу, чтобы сменить режим', 'Press the key to switch modes')}</p></div>`,
        );
      case 3:
        return multi(
          head(
            t('Ваша работа', 'Your work'),
            t('на первом плане.', 'comes first.'),
            t(
              'Установите агент один раз. Через 5 минут без ввода он увеличит лимит для задач. Вернётесь к клавиатуре — сразу снизит.',
              'Set up the agent once. Five quiet minutes raise the job limit. Typing again brings it right back down.',
            ),
          ) +
            toggle(
              'away',
              s.away ? t('Продолжить печатать', 'Start typing') : t('Отойти на 5 минут', 'Step away for 5 min'),
            ) +
            `<div class="ix-line">${t('Рабочий лимит', 'Active limit')} ${select('busy', active, [0, 1, 2], cores)}</div>`,
          `<div class="ix-stack" data-away="${s.away}">
          <div class="ix-window ix-editor"><div><i></i>project.py</div><pre aria-hidden="${!!s.away}"><em>def</em> main():<br>    job = build()<br>    <em>return</em> job${s.away ? '' : '.run()'}<b></b></pre></div>
          <div class="ix-window ix-jobs"><div><i></i>Mutating Compute <span class="ix-mini">${s.away ? '' : cap(n)}</span></div>${number(n)}</div>
        </div>`,
        );
      case 4: {
        const names = t(['Ноутбук', 'Домашний ПК', 'Мини-ПК'], ['Laptop', 'Home PC', 'Mini PC']);
        return `<div class="ix-center">${head(t('Три устройства.', 'Three devices.'), t('У каждого свой режим.', 'Each on its own rhythm.'), t('Установите агент на все устройства. Выберите, за каким вы сейчас работаете. Через 5 минут без ввода на остальных лимит вырастет сам.', 'Enable the agent on each device. Choose the one you’re using. After 5 minutes without input the others raise their limits automatically.'))}</div>
        <div class="ix-shelf">${names.map((name, i) => action('device', i, `<div>${art(['notebook', 'desktop', 'mini'][i])}${icon('pointer')}</div><b>${name}</b><span>${s.device === i ? active : idle} · ${cap(s.device === i ? s.busy : 4)}</span>${bars(s.device === i ? s.busy : 4)}`, 'ix-host', true)).join('')}</div>
        <div class="ix-even">${action('device', 3, t('Отошёл от всех на 5 мин', 'Away from all for 5 min'), 'ix-outline', true)}${only()}</div>`;
      }
      case 5:
        return `<div class="ix-spread">${head(t('Ваши дела', 'Your work'), t('в первую очередь.', 'gets priority.'))}<p class="ix-lead">${auto} ${modes}</p></div>
        <div class="ix-book"><div>${tag(t('Вы за компьютером', 'You’re working'))}<strong>${s.busy ? 1 : 0}</strong><b>${s.busy ? t('ядро и 1 ГиБ для задач', 'core and 1 GiB for jobs') : t('новых задач', 'new jobs')}</b>${only()}</div>
        <div>${tag(t('Пять минут без ввода', 'Five minutes without input'))}<strong>½</strong><b>${t('ядер и памяти для задач', 'of CPU and memory for jobs')}</b><span>${cap(4)} · ${gib(8)}</span></div></div>`;
      case 6: {
        const high = Math.max(0, s.pause - s.wait),
          left = (100 * (s.wait + 2)) / 34,
          right = (100 * (s.pause + 2)) / 34;
        return `<div class="ix-spread">${head(t('Короткая пауза?', 'A short pause?'), t('Ничего не меняется.', 'Nothing changes.'))}<p class="ix-lead">${t('Агент даёт задачам до 4 ядер, только если вы отошли надолго. Пошевелите мышью — лимит сразу снизится до 1 ядра.', 'Jobs can use up to 4 cores after a longer break. Move the mouse and the limit drops back to 1 core.')}</p></div>
        <div class="ix-plot"><div class="ix-plot-head">${tag(limits)}<strong aria-live="polite">${high ? mins(high) + t(' с повышенным лимитом', ' at the higher limit') : t('Всё время действует рабочий лимит', 'Active limit throughout')}</strong></div>
        <div class="ix-curve"><aside><b>${cores(4)}</b><b>${cores(1)}</b></aside><div>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient x1="0" x2="0" y1="0" y2="1" id="ix-fill"><stop stop-color="#ff288a" stop-opacity=".65"/><stop offset="1" stop-color="#ff288a" stop-opacity=".06"/></linearGradient></defs>
        <path d="M0 80 ${high ? `H${left} V15 H${right} V80` : ''} H100 V100 H0Z" fill="url(#ix-fill)"/>
        <path d="M0 80 ${high ? `H${left} V15 H${right} V80` : ''} H100" fill="none" stroke="var(--hot)" stroke-width="4" vector-effect="non-scaling-stroke"/></svg>
        <span style="left:5.88%">${icon('coffee')}</span><span style="left:${right}%">${icon('keys')}</span></div></div>
        <div class="ix-controls">${range('pause', t('Длина перерыва', 'Break length'), 1, 30, mins)}${range('wait', t('Ожидание без ввода', 'Delay without input'), 1, 15, mins)}</div></div>`;
      }
      case 7: {
        const reasons = t(
          [
            'без ввода или с заблокированным экраном',
            'без ввода',
            'с заблокированным экраном',
            'при загрузке CPU ниже 20%',
          ],
          [
            'without input or with the screen locked',
            'without input',
            'with the screen locked',
            'below 20% CPU usage',
          ],
        );
        return multi(
          head(t('Ваши устройства.', 'Your devices.'), t('Ваши правила.', 'Your rules.')) +
            `<p class="ix-phrase">${t('Пока я работаю, лимит Compute —', 'While I work, cap Compute at')} ${select('busy', active, [0, 1, 2, 3], cores)}. ${t('Через', 'After')} ${waiting()} ${select('mode', t('Признак простоя', 'Signal'), [0, 1, 2, 3], (i) => reasons[i])}${t(' —', ', use')} ${select('idle', idle, [4, 5, 6, 7, 8], cores)}.</p><p class="ix-small">${t('Меняйте значения прямо в тексте. Настройте агент на каждом устройстве один раз — дальше он переключает лимиты сам.', 'Pick the highlighted values. Each device follows its rule automatically.')}</p>`,
          `<div class="ix-chipbox"><div class="ix-chip">${bars(n)}<span>${cap(n)}</span></div>${tabs('away', [active, idle])}</div>`,
        );
      }
      case 8:
        return multi(
          head(
            t('Заблокировали экран?', 'Screen locked?'),
            t('Дальше агент сам.', 'The agent takes over.'),
            t(
              'Если вы часто читаете с экрана, выберите блокировку как признак простоя. Пока экран не заблокирован, пауза в наборе ничего не изменит.',
              'Read long articles on screen? Choose screen lock as the idle signal. A pause in typing won’t affect the limit while the screen is unlocked.',
            ),
          ) +
            `<div class="ix-line">${t('Ожидание после блокировки', 'Delay after lock')} ${waiting()}</div>${only()}`,
          `<div class="ix-computer"><div class="ix-bezel"><div class="ix-screen" data-lock="${s.away}">
        <div aria-hidden="${!!s.away}">${icon('keys')}<strong>${cap(s.busy)}</strong>${tag(limits)}</div>
        <div aria-hidden="${!s.away}">${icon('lock')}<strong>${cap(s.idle)}</strong>${tag(t('Блокировка · ', 'Locked · ') + mins(s.wait))}</div></div><i></i></div>
        ${toggle('away', s.away ? t('Разблокировать экран', 'Unlock screen') : t('Заблокировать на ', 'Lock for ') + mins(s.wait))}</div>`,
        );
      case 9: {
        const lane = (
          key,
          label,
        ) => `<div class="ix-row"><div><b>${label}</b><strong aria-live="polite">${cap(s[key])}</strong></div>
          <div class="ix-keyrow" role="group" aria-label="${label}">${repeat(9, (i) => action(key, i, `<span>${i}</span>`, 'ix-key ' + (i > 0 && i <= s[key] ? 'is-lit' : ''), true))}</div></div>`;
        return multi(
          head(
            t('Сколько ядер', 'How many cores'),
            t('дать задачам?', 'can jobs use?'),
            t(
              'Задайте два лимита на каждом устройстве. По умолчанию агент ждёт 5 минут без ввода или после блокировки. Вернётесь — он сразу применит рабочий лимит.',
              'Set two limits on each device. By default the agent waits 5 minutes without input or after screen lock. The active limit returns the moment you do.',
            ),
          ) +
            `<p class="ix-small">${t('Нажмите 0 в верхнем ряду, чтобы новые задачи запускались только в простое.', 'Choose 0 in the top row to accept new jobs only when idle.')}</p>`,
          `<div class="ix-keyboard">${tag(limits)}${lane('busy', active)}${lane('idle', idle)}
        <div class="ix-keybase">${icon('keys')}${action('reset', 1, t('Сбросить лимиты', 'Reset limits'), 'ix-reset')}</div></div>`,
        );
      }
      case 10: {
        const available = Math.max(s.pause - s.wait, 0);
        return multi(
          head(
            t('Ваш перерыв —', 'While you rest,'),
            t('время для задач.', 'jobs keep going.'),
            t(
              'Пока вы работаете, задачам доступно одно ядро. После паузы без ввода агент сам поднимает лимит до четырёх. Проверьте, сколько времени останется задачам.',
              'Jobs can use one core while you work. After a set time without input, the agent automatically raises the limit to four.',
            ),
          ) +
            range('pause', t('Перерыв', 'Break'), 1, 30, mins) +
            range('wait', t('Ожидание', 'Delay'), 1, 15, mins),
          `<div class="ix-dial" style="--idlearc:${(available / s.pause) * 360}deg">
          <div class="ix-ring">${art('cup')}<b aria-live="polite">${mins(available)}</b><span>${t('с лимитом в 4 ядра', 'with a 4-core limit')}</span></div>
          <div class="ix-keyline"><span>${t('Ожидание', 'Delay')} · ${mins(Math.min(s.pause, s.wait))}</span><span>${idle} · ${mins(available)}</span></div></div>`,
        );
      }
      case 11: {
        const quiet = s.method === 1 || s.method === 0;
        return `<div class="ix-spread">${head(t('Мышь замерла.', 'Mouse still.'), t('А процессор?', 'CPU busy?'))}
        <p class="ix-lead">${t('Вы отошли на 10 минут, а компьютер рендерит видео. Выберите, по какому сигналу агент будет сам менять лимиты.', 'You stepped away for 10 minutes while a video renders. Choose a signal for the agent to use when switching limits.')}</p></div>
        <div class="ix-scope"><div class="ix-tracks">${[1, 2, 3]
          .map((k, i) =>
            action(
              'method',
              k,
              `${icon(['mouse', 'lock', 'cpu'][i])}<b>${methods[k]}</b>
        <div aria-hidden="true">${repeat(44, (j) => `<i style="height:${i === 0 ? (j < 6 ? 28 + 22 * Math.sin(j * 44) : 3) : i === 1 ? 4 : 49 + 30 * Math.sin(j * 0.6) + 17 * Math.cos(j * 37)}%"></i>`)}</div>
        <span>${t(['Нет ввода', 'Не заблокирован', 'Нагрузка 82%'], ['No input', 'Unlocked', '82% load'])[i]}</span>`,
              'ix-track',
              true,
            ),
          )
          .join('')}
        ${action('method', 0, t('По умолчанию · ввод и блокировка', 'Default · input and lock'), 'ix-outline', true)}</div>
        <div class="ix-reading">${number(quiet ? 4 : 1, quiet ? idle : active)}<p aria-live="polite">${t(['Ввода нет больше 5 минут. Лимит вырос.', 'Мышь и клавиатура бездействуют дольше 5 минут.', 'Экран не заблокирован. Агент сохраняет рабочий лимит.', 'Загрузка выше порога 20%. Действует рабочий лимит.'], ['No input for over 5 minutes. The limit rises.', 'The keyboard and mouse have been idle for over 5 minutes.', 'The screen is unlocked. The active limit stays in place.', 'CPU load is above 20%. The active limit leaves room for rendering.'])[s.method]}</p></div></div>`;
      }
      case 12: {
        const cases = t(['Читаю статью', 'Рендерю видео', 'Ушёл на обед'], ['Reading', 'Rendering', 'Lunch break']);
        const info = t(
          [
            'Экран не заблокирован. Ввода нет 7 минут, загрузка CPU — 6%.',
            'Экран не заблокирован. Ввода нет 15 минут, загрузка CPU — 82%.',
            'Экран заблокирован 20 минут. Ввода нет, загрузка CPU — 4%.',
          ],
          [
            'Screen unlocked. No input for 7 minutes, CPU at 6%.',
            'Screen unlocked. No input for 15 minutes, CPU at 82%.',
            'Screen locked for 20 minutes. No input, CPU at 4%.',
          ],
        );
        const result = [true, s.scene === 2, s.scene !== 1][s.compared];
        return multi(
          head(
            t('Вы всё ещё', 'Still'),
            t('за компьютером?', 'at your desk?'),
            t(
              'Выберите ситуацию и сравните, как агент определит простой по разным сигналам. Оба лимита можно настроить.',
              'Choose a scenario. Compare how different detection methods affect the job limit.',
            ),
          ) +
            tabs('scene', cases) +
            `<div class="ix-story">${art(['book', 'notebook', 'cup'][s.scene])}<p>${info[s.scene]}</p></div>`,
          `<div class="ix-choice">${tag(t('После 5 минут покоя', 'After 5 quiet minutes'))}${[1, 2, 3].map((k, i) => action('compared', i, icon(['mouse', 'lock', 'cpu'][i]) + methods[k] + '<i></i>', 'ix-radio', true)).join('')}
          <div class="ix-decision">${tag(result ? idle : active)}<strong>${cap(result ? 4 : 1)}</strong><p>${t(['Чтобы спокойно читать, выберите блокировку экрана.', 'Порог нагрузки CPU в 20% оставит приоритет рендеру.', 'Здесь все три способа дадут одинаковый результат.'], ['Choose screen lock to keep the active limit while you read.', 'A CPU threshold of 20% gives rendering priority.', 'All three methods agree in this case.'])[s.scene]}</p></div></div>`,
        );
      }
      case 13: {
        const captions = t(
          [
            'Вы печатаете. Агент ограничивает задачи, оставляя место вашим приложениям.',
            'Пять минут без ввода. Агент открывает задачам до половины ядер.',
            'Движение мыши. Рабочий лимит возвращается сразу.',
          ],
          [
            'You type. The agent limits jobs to leave room for your apps.',
            'Five minutes without input. Jobs get up to half the cores.',
            'Move the mouse. The active limit returns immediately.',
          ],
        );
        return `<div class="ix-spread">${head(t('Подключите один раз.', 'Set up once.'), t('Дальше всё само.', 'Then forget it.'))}<div class="ix-settings">${only()}<p class="ix-small">${t('На каждом устройстве можно задать свои лимиты.', 'Each device can have its own limits.')}</p></div></div>
        <div class="ix-film">${['keyboard', 'cup', 'mouse'].map((type, i) => `<div>${tag(['09:30', '09:35', '09:50'][i] + ' / ' + titleFor(i))}${art(type)}<strong>${cap(steps[i])}</strong><p>${!s.busy && i !== 1 ? t(i ? 'Агент перестаёт принимать новые задачи, как только вы двигаете мышью.' : 'Пока вы печатаете, агент не принимает новые задачи.', i ? 'New jobs stop as soon as you move the mouse.' : 'While you type, no new jobs are accepted.') : captions[i]}</p></div>`).join('')}</div>`;
      }
      case 14: {
        const devices = t(['Ноутбук', 'Домашний ПК', 'Рабочая станция'], ['Laptop', 'Home PC', 'Workstation']);
        const free = (i, h) =>
          ![
            [8, 9, 10, 14, 15, 16],
            [7, 18, 19, 20, 21],
            [9, 10, 11, 12, 13, 14, 15, 16, 17],
          ][i].includes(h);
        const count = devices.filter((_, i) => free(i, s.time)).length;
        return `<div class="ix-spread">${head(t('У каждого устройства', 'Every device has'), t('свой перерыв.', 'its own breaks.'))}<p class="ix-lead">${t('Установите агент на все компьютеры. Каждый сам замечает простой. Передвигайте ползунок, чтобы увидеть суммарный лимит в течение дня.', 'Install the agent on all your computers. Each detects its own idle time. Drag to explore their combined limit during the day.')}</p></div>
        <div class="ix-day"><div class="ix-clock"><strong>${pad(s.time)}:00</strong><span>${t('Общий лимит задач', 'Total job limit')}</span><b>${cap(count * 4 + (3 - count) * s.busy)}</b>${only()}</div>
        <div class="ix-score">${devices.map((name, i) => `<div><span>${name}</span><div>${repeat(24, (j) => `<i class="${free(i, j) ? 'free' : ''} ${j === s.time ? 'now' : ''}"></i>`)}</div><b>${cores(free(i, s.time) ? 4 : s.busy)}</b></div>`).join('')}
        <div><span>${t('Время суток', 'Time of day')}</span><input type="range" min="0" max="23" value="${s.time}" data-range="time" aria-label="${t('Время суток', 'Time of day')}" aria-valuetext="${pad(s.time)}:00" style="--value:${(s.time / 23) * 100}%"><b>${pad(s.time)}:00</b></div>
        <div class="ix-keyline"><span>${active}</span><span>${idle}</span></div></div></div>`;
      }
      case 15: {
        const opts = t(
          ['Остановить сразу', 'Дать 5 минут', 'Дождаться конца'],
          ['Stop now', 'Allow 5 min', 'Wait for completion'],
        );
        const desc = t(
          [
            'По умолчанию агент останавливает задачу, которая не помещается в новый лимит.',
            'Если задача не успеет за 5 минут, агент остановит её. В нашем примере ей нужно ещё 8 минут.',
            'Задача сможет доработать ещё 8 минут, даже если временно превысит рабочий лимит.',
          ],
          [
            'By default, the agent stops a job that does not fit the new limit.',
            'A job still running after the 5-minute grace period stops. This one needs 8 more minutes.',
            'The job can use the 8 minutes it needs, temporarily exceeding the active limit.',
          ],
        );
        return `<div class="ix-spread">${head(t('Вы вернулись.', 'You’re back.'), t('А задача?', 'What about the job?'))}<p class="ix-lead">${t('Когда вы отошли, агент поднял лимит до 4 ядер. Задача заняла 2. Вы нажали клавишу, и лимит снова 1 ядро. Что делать с задачей?', 'While you were away the agent raised the limit to 4 cores. A job took 2. One keystroke brings the limit back to 1. What should the agent do?')}</p></div>
        <div class="ix-filmstrip">${tabs('finish', opts)}<div class="ix-tape" style="--stop:${[50, 75, 90][s.finish]}%"><div><b>${icon('keys')}${t('Вы вернулись', 'You return')}</b></div><span></span>
        <footer><span>12:00</span><span>12:10</span><span>12:20</span></footer></div>
        <div class="ix-conclusion" aria-live="polite"><strong>${['12:10', '12:15', '12:18'][s.finish]}</strong><p>${desc[s.finish]}</p></div></div>`;
      }
      case 16:
        return multi(
          head(
            t('Два лимита.', 'Two limits.'),
            t('Один компьютер.', 'One computer.'),
            t(
              'Оставьте задачам минимум, пока работаете, и дайте больше, когда отходите. Агент на каждом устройстве переключает лимиты сам.',
              'Keep jobs small while you work. Give them more room when you step away. Each agent switches limits automatically.',
            ),
          ) +
            `<div class="ix-line">${t('Ждать без ввода', 'Wait without input')} ${waiting()}</div>${tabs('away', [active, idle])}`,
          `<div class="ix-mixer"><div class="ix-level">${tag(limits)}<strong>${cap(n)}</strong>${bars(n)}</div>
        ${range('busy', active, 0, 3)}${range('idle', idle, 4, 8)}
        <div class="ix-screws" aria-hidden="true"></div></div>`,
        );
      case 17: {
        const scenarios = t(['Смотрю видео', 'Работаю по SSH', 'Отошёл'], ['Video', 'SSH session', 'Away']);
        const texts = t(
          [
            'Плеер не даёт экрану погаснуть. Агент учитывает этот сигнал, даже если мышь не двигалась.',
            'Агент заметил удалённый сеанс в терминале и сохранил рабочий лимит.',
            'Нет ввода уже 5 минут. Агент может дать задачам до половины ядер.',
          ],
          [
            'The player keeps the display awake. The agent respects that signal even if the mouse is still.',
            'The agent detected a remote terminal session and kept the active limit.',
            'Five minutes with no input. Jobs can use up to half of the cores.',
          ],
        );
        const allow = s.scene === 2 || !s.protect;
        return multi(
          head(
            t('Смотрите кино?', 'Watching a film?'),
            t('Смотрите спокойно.', 'Enjoy the show.'),
            t(
              'Пять минут без ввода ещё не означают, что компьютер свободен. В этом примере агент на Mac учитывает и другие сигналы.',
              'Five minutes without input needn’t mean your computer is idle. On Mac, the agent can also use other signals.',
            ),
          ) +
            tabs('scene', scenarios) +
            `<p class="ix-state">${allow ? texts[2] : texts[s.scene]}</p>${s.scene === 2 ? '' : `<button class="ix-switch" data-set="protect" data-n="${+!s.protect}" role="switch" aria-checked="${!!s.protect}"><i></i>${s.scene ? t('Учитывать удалённые сеансы', 'Consider remote sessions') : t('Учитывать запрет сна экрана', 'Respect display wake locks')}</button>`}`,
          `<div class="ix-tv"><div class="ix-video" data-show="${s.scene}">${s.scene === 0 ? '' : s.scene === 1 ? '<code>$ ssh studio<br>▸ _</code>' : icon('coffee')}</div><div>${icon('activity')}${limits}<strong>${cap(allow ? 4 : 1)}</strong></div></div>`,
        );
      }
      case 18: {
        const story = t(
          [
            'Вы печатаете. Агент оставляет ресурсы вашим приложениям.',
            'Мышь и клавиатура бездействуют 5 минут. Агент повышает лимит.',
            'Вы подвинули мышь. Рабочий лимит возвращается сразу.',
          ],
          [
            'You type. The agent leaves room for your apps.',
            'The mouse and keyboard have been still for 5 minutes. The limit rises.',
            'You move the mouse. The active limit returns at once.',
          ],
        );
        return multi(
          head(
            t('Включите один раз.', 'Turn it on once.'),
            t('Дальше агент сам.', 'Stay focused.'),
            t(
              'Установите агент на все устройства. Пролистайте события одного утра и посмотрите, как меняются лимиты задач.',
              'Install the agent on each device. Here’s how it switches limits over a morning without you touching a setting.',
            ),
          ) +
            `<div class="ix-actions">${action('card', (s.card + 1) % 3, (s.card === 2 ? t('Сначала', 'Start over') : t('Дальше', 'Next')) + icon('next'))}${only()}</div>`,
          `<div class="ix-deck">${times.map((_, i) => `<div class="ix-ticket" data-place="${(i - s.card + 3) % 3}" aria-hidden="${i !== s.card}">${tag(['09:00', '10:05', '10:20'][i] + ' / ' + titleFor(i))}${icon(['keys', 'coffee', 'mouse'][i])}<strong>${cap(steps[i])}</strong><p>${story[i]}</p>${bars(steps[i])}</div>`).join('')}</div>`,
        );
      }
      case 19:
        return multi(
          head(
            t('Столько места,', 'Only as much room'),
            t('сколько разрешите.', 'as you allow.'),
            t(
              'Четыре задачи занимают по одному ядру. Выберите лимит на время работы. Когда вы вернётесь, агент оставит только те задачи, которые в него помещаются.',
              'Four jobs use one core each. All fit within the idle limit. Return to see how many can keep running.',
            ),
          ) +
            `<div class="ix-line">${t('При работе', 'While active')} ${select('busy', active, [0, 1, 2, 3], cores)}</div>${toggle('away', s.away ? t('Я вернулся', 'I’m back') : t('Отойти на 5 минут', 'Step away for 5 min'))}`,
          `<div class="ix-orbs">${tag(limits)}<strong>${n ? cap(n) : cores(0)}</strong>
        <div class="ix-cells" style="--count:${n}">${repeat(8, (i) => `<div><i class="${i < n ? 'inside' : ''}"></i></div>`)}<span></span></div>
        <p aria-live="polite">${s.away ? t('Пять минут без ввода. Все четыре задачи работают.', 'No input for five minutes. All four jobs are running.') : t('Агент сразу остановил задачи сверх лимита. Осталось ', 'The agent stopped jobs over the limit. Still running — ') + n + '.'}</p></div>`,
        );
      case 20: {
        const rooms = t(
          ['За ноутбуком', 'За компьютером', 'На перерыве'],
          ['At the laptop', 'At the desktop', 'On a break'],
        );
        return `<div class="ix-center">${head(t('Сменили компьютер?', 'New desk.'), t('Агент подстроится.', 'Limits adjust automatically.'), t('Поставьте агент на каждое устройство. Через 5 минут без ввода оно отдаёт задачам больше мощности. Начните печатать, и агент сразу снизит лимит.', 'Install the agent on each device. It gives jobs more capacity after 5 quiet minutes and scales back the moment you type.'))}${tabs('room', rooms)}</div>
        <div class="ix-rooms" data-seat="${s.room}">${art('rooms')}${[0, 1].map((i) => action('room', i, `<span>${icon(i === s.room ? 'keys' : 'coffee')}${cap(i === s.room ? 1 : 4)}</span>`, 'ix-side', true)).join('')}</div>`;
      }
    }
  }

  // Preserve focus and native range drags while updating the diagram in place.
  function sync(parent, desired) {
    const nodes = Array.from(desired.childNodes);
    while (parent.childNodes.length > nodes.length) parent.lastChild.remove();
    for (const [index, b] of nodes.entries()) {
      const a = parent.childNodes[index];
      if (!a) {
        parent.appendChild(b);
        continue;
      }
      if (a.nodeName !== b.nodeName) {
        a.replaceWith(b);
        continue;
      }
      if (a.nodeType === 3) {
        if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue;
        continue;
      }
      for (const attr of Array.from(a.attributes)) if (!b.hasAttribute(attr.name)) a.removeAttribute(attr.name);
      for (const { name, value } of b.attributes) if (a.getAttribute(name) !== value) a.setAttribute(name, value);
      sync(a, b);
      if ((a.nodeName === 'INPUT' || a.nodeName === 'SELECT') && a.value !== b.value) a.value = b.value;
    }
  }
  const stage = root.querySelector('.ix-stage');
  function refresh() {
    const markup = document.createElement('template');
    markup.innerHTML = scene();
    sync(stage, markup.content);
    if (variant === 14)
      root.querySelector('.ix-foot>span').textContent = t(
        'Пример дня для трёх восьмиядерных ПК. Расписание задавать не нужно.',
        'A sample day for three 8-core devices. No scheduling needed.',
      );
    if (variant === 4 || variant === 20)
      root.querySelector('.ix-foot>span').textContent = t(
        'Пример для устройств с 8 ядрами. Показаны лимиты через 5 минут.',
        'Sample limits after five minutes on devices with eight cores each.',
      );
  }
  stage.addEventListener('click', (event) => {
    const button = event.target.closest('[data-set]');
    if (!button) return;
    const key = button.dataset.set;
    if (key === 'reset') Object.assign(s, { busy: 1, idle: 4 });
    else s[key] = +button.dataset.n;
    refresh();
  });
  stage.addEventListener('input', (event) => {
    const input = event.target;
    if (!input.dataset.range) return;
    s[input.dataset.range] = +input.value;
    refresh();
  });
  refresh();
};

export const newDesigns = [
  { ru: 'Две комнаты', en: 'Two rooms', hint: 'Можно нажать на любую половину миниатюры.' },
  { ru: 'Клавиши', en: 'Keycaps', hint: 'Нажмите на клавишу мышью или наберите 1 или 2 на клавиатуре.' },
  { ru: 'Пропуска', en: 'Access passes', hint: 'Наведите курсор на один из пропусков.' },
  { ru: 'Диспетчер', en: 'Operator', hint: 'Выберите одну из реплик в разговоре с агентом.' },
  {
    ru: 'День и ночь',
    en: 'Day and night',
    hint: 'Потяните шторку между сценами, затем выберите подпись.',
  },
  {
    ru: 'Закончите фразу',
    en: 'Finish the sentence',
    hint: 'Оба продолжения фразы работают как ссылки.',
  },
  { ru: 'Терминал', en: 'Terminal', hint: 'На экране можно выбрать пункт мышью или стрелками и Enter.' },
  { ru: 'Кабель', en: 'Plug in', hint: 'Перетащите штекер в разъём или нажмите на нужную сторону.' },
  {
    ru: 'Участники',
    en: 'People',
    hint: 'Измените число участников. Compute подскажет, какой пул подойдёт.',
  },
  { ru: 'Две планеты', en: 'Two planets', hint: 'Нажмите на планету или на её название.' },
];

const image = (file, cls = '') => `<img src="${file}.webp" class="${cls}" draggable="false" alt="">`;
const eye = (num = 1) => `<span class="jelly-eyes" aria-hidden="true">${'<i></i>'.repeat(num)}</span>`;
const accent = `<svg aria-hidden="true" viewBox="0 0 54 52" fill="none" stroke="currentColor" stroke-width="4.5" stroke-linecap="round"><path d="m6 26 13 18M23 5l7 31M48 12l-6 23"/></svg>`;

function accessPattern(group) {
  // Guilloché rosettes with one centre for a private card, three for a shared one.
  const rosette = Array.from(
    { length: 36 },
    (_, k) => `<ellipse rx="29" ry="61" transform="rotate(${k * 5})"/>`,
  ).join('');
  const origins = group ? [59, 122, 185] : [122];
  return `<svg viewBox="0 0 244 140" fill="none" aria-hidden="true">
   ${origins.map((x, i) => `<g transform="translate(${x},${group && i !== 1 ? 79 : 70}) scale(${group && i !== 1 ? 0.72 : 1})"><g stroke="currentColor" stroke-width=".8">${rosette}</g><ellipse rx="6" ry="21" fill="currentColor"/></g>`).join('')}
  </svg>`;
}

function glowWire() {
  return `<svg class="wire" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="none" aria-hidden="true">
    <path stroke="#9d0344" stroke-width="20"/>
    <path stroke="#ff1e7a" stroke-width="17"/>
    <path stroke="#ffa9cf" stroke-width="4"/>
  </svg>`;
}

export function newChoice(n, { ru, label, poolNames, action, pick, pair, title, icon, kicker }) {
  const who = ru ? ['Только я', 'Я и коллеги'] : ['Just me', 'My team and I'];
  const t = (rus, eng) => (ru ? rus : eng);

  const caption = (text) => `<span class="path-caption">${text}</span>`;
  const header = (question) => `<div class="choice-question">${pick}${title(question)}</div>`;
  switch (n) {
    case 6: {
      const info = t(
        ['Мои устройства и мои задачи', 'Один пул для всей команды'],
        ['My devices and my jobs', 'One pool for the entire team'],
      );
      return `${header(t('Для кого собираем пул?', 'Who is this pool for?'))}
      <div class="rooms">
        ${pair(
          (i) => `<span class="room-scene">${image('duplex')}</span>
          <span class="room-label"><span><strong>${label[i]}</strong>${caption(info[i])}</span>${action}</span>`,
        )}
      </div>`;
    }
    case 7:
      return `<div class="key-question">${pick}${title(t('Кто будет <em>запускать задачи?</em>', 'Who will <em>run jobs?</em>'))}
      <p>${t('На клавиатуре нажмите', 'Use your keyboard')} <kbd>1</kbd> ${t('или', 'or')} <kbd>2</kbd></p>
      </div>
      <div class="keyboard">
       <div class="key-case"><div class="serial" aria-hidden="true">MUTATING COMPUTE <i></i><i></i><i></i></div>
       <div class="key-well">${pair((i) => `<span class="key-stem"><span class="key-top"><b aria-hidden="true">${i + 1}</b>${eye(i ? 3 : 1)}<strong>${who[i]}</strong></span></span>`)}</div></div>
      </div>`;
    case 8: {
      const pass = t(['Личный', 'Командный'], ['Personal', 'Team']);
      const info = t(['Только для вас', 'Для вас и коллег'], ['Just for you', 'You and your team']);
      return `<div class="lanyard-copy">${pick}${title(t('Выберите <em>пропуск.</em>', 'Pick your <em>pass.</em>'))}
     <p>${t('От него зависит, кто сможет запускать задачи на ваших устройствах.', 'Choose who can run jobs on your devices.')}</p></div>
     <div class="badges">${pair(
       (i) => `<span class="strap" aria-hidden="true"><i></i></span>
     <span class="pass">
      <span class="eyelet" aria-hidden="true"></span>
      <span class="pass-top" aria-hidden="true">MUTATING COMPUTE <b>${i ? 'B' : 'A'}</b></span>
      <span class="holo">${accessPattern(i)}</span>
      <strong>${pass[i]}</strong>${caption(info[i])}
      <span class="pass-stub" aria-hidden="true"><i></i>${action}</span>
     </span>`,
     )}</div>`;
    }
    case 9:
      return `<div class="helpdesk">${image('operator')}${accent}</div>
      <div class="chat">${kicker(t('Агент Mutating Compute', 'Mutating Compute Agent'))}
      ${title(t('Дадим коллегам доступ к пулу?', 'Will your team have access to the pool?'))}
      <div class="replies">${pair((i) => `<strong>${t(['Нет, только мне', 'Да, будем работать вместе'], ['No, just me', 'Yes, let’s share it'])[i]}</strong><span class="reply-arrow">${icon('arrow')}</span>`)}</div></div>`;
    case 10:
      return `<div class="reveal-head">${pick}${title(t('Чьи задачи будем выполнять?', 'Whose jobs will run here?'))}</div>
      <div class="comparison">
      <div class="scenes">${image('loft', 'after')}${image('studio', 'before')}
        <div class="split-pull" aria-hidden="true"><i>${icon('arrow')}${icon('arrow')}</i></div>
        <input type="range" min="0" max="100" value="50" aria-label="${t('Сравнить домашнее рабочее место и офис', 'Compare a home desk and an office')}">
      </div>
      <div class="captions">${pair((i) => `<strong>${t(['Только мои', 'Всей команды'], ['Just mine', 'My team’s'])[i]}</strong>${action}`)}</div></div>`;
    case 11:
      return `<div class="sentence">${kicker(t('Закончите фразу', 'Finish the sentence'))}
      ${title(t('Я запускаю задачи', 'I run jobs'))}
      <div class="phrase">${pair((i) => `${image(i ? 'office' : 'me')}<strong>${t(['для себя', 'с командой'], ['on my own', 'with my team'])[i]}<svg aria-hidden="true" class="underline" viewBox="0 0 350 20" preserveAspectRatio="none"><path d="M5 14Q148 -1 345 7Q157 6 60 16" stroke="currentColor" stroke-linecap="round" fill="none" stroke-width="5"/></svg></strong>${icon('arrow')}`, `<span class="conjunction">${t('или', 'or')}</span>`)}</div>
     </div>`;
    case 12:
      return `<div class="console-intro">${pick}${title(t('Кому открыть <em>доступ?</em>', 'Who gets <em>access?</em>'))}
      <p>${t('Выберите на экране, кто сможет запускать задачи.', 'Use the screen to pick who can run jobs.')}</p>
      <span class="key-guide" aria-hidden="true"><kbd>↑</kbd> <kbd>↓</kbd> <kbd>Enter ↵</kbd></span></div>
      <div class="monitor">${image('terminal')}
      <div class="terminal"><div class="terminal-id" aria-hidden="true">TMC / COMPUTE<span>●</span></div>
      <div class="menu-text" aria-hidden="true">$ choose-pool<span></span></div>
      ${pair((i) => `<span class="prompt" aria-hidden="true">›</span><strong>${poolNames[i]}</strong><span aria-hidden="true">↵</span>`)}
      </div></div>`;
    case 13:
      return `<div class="plug-title">${header(t('Куда подключимся?', 'Where should we plug in?'))}
      <p>${t('Потяните за штекер или выберите разъём.', 'Drag the plug or choose a socket.')}</p></div>
      <div class="patchbay">
        ${pair(
          (i) => `<span class="outlet" aria-hidden="true"><span><i></i><i></i></span></span>
        <strong>${label[i]}</strong>${caption(t(['Доступ только у меня', 'Общий доступ для коллег'], ['Private access', 'Access for everyone I invite'])[i])}`,
        )}
        ${glowWire()}<div class="patch-plug" aria-hidden="true"><span><i></i></span></div>
      </div>`;
    case 14:
      return `<div class="people-counter">${pick}${title(t('Сколько человек будут запускать задачи?', 'How many people will run jobs?'))}
      <div class="stepper">
        <button type="button" data-delta="-1" aria-label="${t('На одного меньше', 'Remove one person')}">−</button>
        <output aria-live="polite"></output>
        <button type="button" data-delta="1" aria-label="${t('Ещё один человек', 'Add one person')}">+</button>
      </div></div>
      <div class="group-preview">
       <div class="crew" aria-hidden="true">${Array.from({ length: 5 }, () => `<i><b></b></i>`).join('')}</div>
       <p class="group-advice" aria-live="polite"></p>
       <div class="group-links">${pair((i) => `<strong>${poolNames[i]}</strong>${icon('arrow')}`)}</div>
      </div>`;
    case 15:
      return `<div class="universe">${image('worlds')}
       <div class="cosmos-copy">${pick}${title(t('Для кого <em>ваш пул?</em>', 'Who is <em>the pool for?</em>'))}</div>
       <div class="world-labels">${pair((i) => `<span class="planet-link"><strong>${label[i]}</strong>${icon('arrow')}</span>`)}</div>
      </div>`;
    default:
      throw new Error('Unknown design ' + n);
  }
}

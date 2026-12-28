import { newDesigns, newChoice } from './collection.mjs';

export const originals = [
  { ru: 'Миниатюры', en: 'Miniatures', hint: 'После выбора внизу остаются обе кнопки.' },
  { ru: 'Короткий вопрос', en: 'Quick choice', hint: 'Переключатель закрепляется под шапкой.' },
  {
    ru: 'Два маршрута',
    en: 'Two paths',
    hint: 'Схема реагирует на наведение. Внизу остаётся тёмная панель.',
  },
  {
    ru: 'Сравнение цен',
    en: 'Compare costs',
    hint: 'Выберите размер пула. Сравнить тарифы можно и в процессе чтения.',
  },
  {
    ru: 'Световое табло',
    en: 'Dot display',
    hint: 'Проведите по строкам. Для смены ветки останется одна кнопка.',
  },
];
export const designs = [...originals, ...newDesigns];

const paths = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  theme: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 0 0 18z" fill="currentColor"/>',
  arrow: '<path d="M4 12h16m-7-7 7 7-7 7"/>',
  up: '<path d="M12 20V4m-7 7 7-7 7 7"/>',
  swap: '<path d="M3 8h17l-4-4M21 16H4l4 4"/>',
  personal: '<circle cx="12" cy="7.5" r="4"/><path d="M4.5 21v-1a7.5 6 0 0 1 15 0v1"/>',
  organization:
    '<circle cx="9" cy="7.5" r="3.8"/><path d="M2 21v-1a7 6 0 0 1 14 0v1M16 4a3.8 3.8 0 0 1 0 7.2M18 15a6 6 0 0 1 4 5v1"/>',
  check: '<path d="m5 12 5 5 9-10"/>',
};
export function icon(name) {
  return `<svg class="mc-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
}
const branches = ['personal', 'organization'];
const names = { ru: ['Для себя', 'Для организации'], en: ['For myself', 'For an organization'] };
export function dock(n, lang) {
  const ru = lang === 'ru';
  const group = branches
    .map(
      (type, i) => `<button data-switch="${type}" type="button">${icon(type)}${names[lang][i]}</button>`,
    )
    .join('');
  const swap = `<button type="button" data-swap>${icon('swap')}<span>${ru ? 'К личному пулу' : 'Personal pool'}</span><span>${ru ? 'К пулу организации' : 'Organization pool'}</span></button>`;
  return `<nav class="path-dock dock-${n > originals.length ? 3 : n}" aria-label="${ru ? 'Сменить тип пула' : 'Change pool type'}" hidden>
   ${n === 5 ? swap : group}${n === 4 ? `<button type="button" class="dock-price">${ru ? 'Тарифы' : 'Pricing'}</button>` : ''}
   <button type="button" class="dock-return" title="${ru ? 'К выбору пула' : 'Back to pool selection'}" aria-label="${ru ? 'К выбору пула' : 'Back to pool selection'}">${icon('up')}</button>
   </nav>`;
}

export function choices(n, lang, prices) {
  const ru = lang === 'ru';
  const pair = (content, separator = '') =>
    branches
      .map(
        (type, i) =>
          `<button class="path" data-pick="${type}" type="button" aria-pressed="false">${content(i, type)}</button>`,
      )
      .join(separator);
  const kicker = (t) => `<div class="section-index">05 / ${t}</div>`;
  const label = names[lang];
  const action = `<span class="pick-arrow">${icon('arrow')}${n === 6 ? '' : icon('check')}</span>`;
  const poolNames = ru ? ['Личный пул', 'Пул организации'] : ['Personal pool', 'Organization pool'];
  const pick = kicker(ru ? 'Выбор пула' : 'Choose a pool');
  const title = (text) => `<h2 id="choice-title-${n}">${text}</h2>`;
  let body = '';
  if (n > originals.length) {
    body = newChoice(n, { ru, label, poolNames, action, pick, pair, title, icon, kicker });
  }
  if (n === 1) {
    const copy = ru
      ? [
          'Только вы запускаете задачи. Первые два устройства бесплатно.',
          'Коллеги по приглашению используют общий пул компьютеров.',
        ]
      : [
          'Only you can run jobs. Your first two devices are free.',
          'Invite your team to run jobs on a shared pool of computers.',
        ];
    body = `${pick}${title(ru ? 'Для кого вы собираете пул?' : 'Who is the pool for?')}
      <div class="portraits">${pair(
        (i) => `
        <span class="portrait-copy"><strong>${label[i]}</strong><span>${copy[i]}</span>${action}</span>
        <img src="${i ? 'office' : 'me'}.webp" width="700" height="700" alt="">`,
      )}</div>`;
  }
  if (n === 2) {
    const who = ru ? ['Только я', 'Я и коллеги'] : ['Just me', 'My team and I'];
    body = `<div>${pick}${title(ru ? 'Кто будет запускать задачи?' : 'Who will run jobs?')}</div>
      <div class="quick-pair">${pair((i, type) => `<span class="quick-people people-${i}" aria-hidden="true"><i></i>${i ? '<i></i><i></i>' : ''}</span><strong>${who[i]}</strong>${action}`)}</div>`;
  }
  if (n === 3) {
    const copy = ru
      ? ['Доступ только у меня', 'Доступ по приглашению']
      : ['Only I have access', 'Access by invitation'];
    body = `<div class="routes-head">${pick}${title(ru ? 'Кому нужен доступ?' : 'Who needs access?')}</div>
    <div class="routes-stage"><canvas width="1540" height="480" aria-hidden="true"></canvas>
    ${pair((i, type) => `<span class="route-symbol">${icon(type)}</span><strong>${poolNames[i]}</strong><span class="path-caption">${copy[i]}</span>${action}`)}</div>`;
  }
  if (n === 4) {
    const copy = ru
      ? [
          'Задачи запускаете только вы. Два устройства входят бесплатно.',
          'Участники делят общий пул. Оплата с первого устройства.',
        ]
      : [
          'Only you can submit jobs. Two devices are included for free.',
          'Share capacity with your team. Every device is billed.',
        ];
    body = `<div class="price-lead">${kicker(ru ? 'Выбор пула · цена за месяц' : 'Pool selection · monthly cost')}
      ${title(ru ? 'Сколько стоит <em>ваш пул?</em>' : 'What will <em>your pool cost?</em>')}
      <div class="device-count" role="group" aria-label="${ru ? 'Число устройств' : 'Devices'}">${Object.keys(
        prices.personal,
      )
        .map(
          (count) =>
            `<button type="button" data-count="${count}" aria-pressed="${count === '7'}">${count} ${ru ? (count === '2' ? 'устройства' : 'устройств') : 'devices'}</button>`,
        )
        .join('')}</div></div>
      <div class="cost-options" data-rates='${JSON.stringify(prices)}'>
      ${pair((i, type) => `<span class="cost-copy"><strong>${label[i]}</strong><span>${copy[i]}</span></span><span class="cost-total" aria-live="polite"></span>${action}`)}</div>`;
  }
  if (n === 5) {
    const copy = ru
      ? ['Мои задачи на моих устройствах', 'Общие компьютеры для всей команды']
      : ['My jobs on my own devices', 'Shared computers for the whole team'];
    body = `<div class="board-frame"><div class="led-board" aria-hidden="true"></div></div>
      <div class="directory">${kicker(ru ? 'Как вы планируете использовать Compute?' : 'How will you use Compute?')}
      <h2 id="choice-title-5" class="visually-hidden-choice">${ru ? 'Выберите тип пула' : 'Choose your pool'}</h2>
      ${pair((i) => `<span><strong>${label[i]}</strong><span class="path-caption">${copy[i]}</span></span>${action}`)}</div>`;
  }
  return `<section class="branch-pick section-shell pick-${n}" data-design="${n}" aria-labelledby="choice-title-${n}">${body}</section>`;
}

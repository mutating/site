import { copyText } from '../../themes/mutating/assets/js/clipboard.js';
import { initComputeNetwork } from '../../themes/mutating/assets/js/compute-network.js';
import { initComputePython } from '../../themes/mutating/assets/js/compute-python.js';
import { initComputeActions } from '../../themes/mutating/assets/js/compute-actions.js';

const cues = [
  'Стрелка у заголовка', 'Плюс в круге', 'Подчёркивание', 'Текст действия', 'Рамка и шеврон',
  'Переключатель', 'Заголовок в кнопке', 'Курсор на значке', 'Подсказка над списком', 'Нумерованные вкладки'
];
const icons = [
  'В цветах сайта', 'В цветах Python', 'Клавиша Py', 'Файл .py', 'Питон',
  'Консоль >>>', 'Пакет', 'Процессор', 'Ноутбук', 'Запуск'
];
const $ = selector => document.querySelector(selector);
const pad = n => String(n).padStart(2, '0');
const pictures = JSON.parse($('#images').textContent);
const list = $('#network .compute-network__methods');
const cue = $('#cue');
const icon = $('#icon');
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const headerHeight = () => {
  const top = $('.tools').offsetHeight + 8;
  document.documentElement.style.setProperty('--tmc-header-clearance', top + 'px');
  return top;
};

initComputeNetwork($('#live'), motion, headerHeight);
initComputePython($('#live'), motion);
initComputeActions($('#live'), motion, 'ru-RU', el => {
  el.style.setProperty('--range-progress', 100 * (el.value - el.min) / (el.max - el.min) + '%');
});

const svg = path => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
const arrow = svg('M4 12h16m-7-7 7 7-7 7');
const cursor = svg('m6 5 15 6-7 2 5 6-3 2-5-6-2 6Z M6 1v1M2 5H1m2-3 1 1');
const hint = `<span class="cue-hint">${cursor} Выберите задачу, чтобы открыть пример</span>`;

list.insertAdjacentHTML('beforebegin', hint);
[...list.children].forEach((row, i) => {
  const toggle = row.querySelector('button');
  toggle.insertAdjacentHTML('beforeend', `<span aria-hidden="true" class="cue-arrow">${arrow}</span>`);
  row.querySelector('p').insertAdjacentHTML('afterend', `<span aria-hidden="true" class="cue-action">
    <span>${i ? 'Показать пример' : 'Открыть расчёт'}</span><span>Скрыть</span>${arrow}</span>`);
  row.insertAdjacentHTML('beforeend', `<span aria-hidden="true" class="cue-end">
    ${svg('M5 12h14M12 5v14')}</span>
    <span class="cue-number" aria-hidden="true">${pad(i+1)}</span>`);
  const badge = document.createElement('div');
  badge.className = 'cue-art';
  row.prepend(badge);
  badge.append(row.querySelector('img'));
  badge.insertAdjacentHTML('beforeend', `<span>${cursor}${svg('m5 12 5 5L20 7')}</span>`);
});

// Use the very same row and styles in every sample, with a single focusable button per option.
const sample = list.children[1].cloneNode(true);
const label = sample.querySelector('button');
label.outerHTML = `<span class="compute-network__toggle">${label.innerHTML}</span>`;
for (const [names, view, select] of [[cues, 'cues', cue], [icons, 'icons', icon]]) {
  names.forEach((name, i) => {
    const n = pad(i+1);
    const isCue = select === cue;
    select.add(new Option(`${isCue ? 'Индикация' : 'Python'} ${n} · ${name}`, n));
    const tile = document.createElement('div');
    tile.className = 'tile';
    tile.innerHTML = `<button type="button" data-choice="${n}"><b>${n}</b> ${name}</button>
      ${isCue
        ? `<div class="sample compute" data-cue="${n}" aria-hidden="true">${hint}<div class="compute-network__methods">${sample.outerHTML}</div></div>`
        : `<img alt="" src="${pictures[i]}">`}`;
    tile.querySelector('button').onclick = () => {
      select.value = n;
      show('live');
      select.focus({preventScroll:true});
    };
    $('#' + view + ' .options').append(tile);
  });
}

let current, saveTimer;
const positions = {};
function show(view) {
  if (current) positions[current] = scrollY;
  for (const button of document.querySelectorAll('.tools [data-view]')) {
    const active = button.dataset.view === view;
    $('#' + button.dataset.view).hidden = !active;
    button.setAttribute('aria-pressed', active);
  }
  $('.settings').hidden = view !== 'live';
  current = view;
  update();
  headerHeight();
  scrollTo({top: view === 'live' ? 0 : positions[view] || 0, behavior: 'instant'});
}

function update() {
  $('.compute-network__guide').dataset.cue = cue.value;
  for (const image of document.querySelectorAll('[data-python]')) image.src = pictures[Number(icon.value)-1];
  for (const [view, value] of [['cues', cue.value], ['icons', icon.value]]) {
    $(`[data-view="${view}"] b`).textContent = value;
    for (const button of document.querySelectorAll(`#${view} [data-choice]`)) {
      button.setAttribute('aria-pressed', button.dataset.choice === value);
    }
  }
  // WebKit limits history changes when cycling through the options with the keyboard.
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    history.replaceState(null, '', `#${current}-${cue.value}-${icon.value}`);
  }, 180);
}

for (const tab of document.querySelectorAll('.tools [data-view]')) tab.onclick = () => show(tab.dataset.view);
cue.onchange = icon.onchange = update;
$('#phone').onclick = () => {
  const mobile = $('#live').classList.toggle('phone');
  $('#phone').setAttribute('aria-pressed', mobile);
  scrollTo({top:0, behavior:'instant'});
};
$('#theme').onclick = () => {
  const html = document.documentElement;
  html.dataset.theme = html.dataset.theme === 'dark' ? 'light' : 'dark';
};

let timer;
$('#copy').onclick = async () => {
  const choice = `Индикация ${cue.value}, Python ${icon.value}`;
  try {
    await copyText(choice);
    $('#copy').textContent = 'Скопировано';
    clearTimeout(timer);
    timer = setTimeout(() => { $('#copy').textContent = 'Скопировать выбор'; }, 1500);
  } catch {
    window.prompt('Скопируйте выбор', choice);
  }
};

const [, start, first, second] = location.hash.match(/^#(live|icons|cues)-(0[1-9]|10)-(0[1-9]|10)$/) || [];
cue.value = first || '05';
icon.value = second || '05';
show(start || 'live');

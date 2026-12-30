function initResources(section, motion) {
  const example = section.querySelector('#control-example');
  const [work, arrow, idle] = example.children;
  const swap = section.querySelector('[data-demo-controls]');
  const help = section.querySelector('[aria-controls="control-guide"]');
  const guide = section.querySelector('dialog');

  swap.addEventListener('click', () => {
    const returning = section.toggleAttribute('data-returning');
    // Keep the reading order in sync with the two desks on screen.
    const desks = returning ? [idle, work] : [work, idle];
    example.replaceChildren(desks[0], arrow, desks[1]);
    if (motion.matches) return;
    desks.forEach((desk, index) => {
      desk.getAnimations().forEach(animation => animation.cancel());
      desk.animate([
        { opacity: .65, transform: 'translateY(5px) scale(.984)' },
        { opacity: 1, transform: 'none' },
      ], { duration: 310, delay: index * 40, easing: 'cubic-bezier(.24,.72,.23,1)', fill: 'backwards' });
    });
  });
  swap.hidden = false;
  help.addEventListener('click', () => guide.showModal());
  help.hidden = false;
}

const titles = [
  'Исходная пара', 'Керамика и медь', 'Розовая ветка', 'Малиновое стекло', 'Латунные прорези',
  'Клавиши', 'Световая дорожка', 'Круглая сцена', 'Цепочка контактов',
  'Радиоприёмник', 'Модули', 'По дуге', 'Ромбы',
  'Окна под аркой', 'Вечерняя мастерская', 'Два блока', 'Сад на подставке',
  'Неоновый свод', 'Переключатели', 'Домашний кабинет', 'Восемь бутонов',
  'Шар на ножке', 'Арка', 'Панорамный экран', 'Ретро с двумя ручками', 'Семь лепестков',
  'Компактный моноблок', 'Поворотная капсула', 'Клавиатура в корпусе', 'Системный блок', 'Орбита',
  'Ноутбук', 'Под шляпкой', 'Чемоданчик', 'На кронштейне', 'Домик',
  'Восемь граней', 'Корона', 'Студия звука', 'Дерево', 'Кабинет у окна',
];
const $ = selector => document.querySelector(selector);
const art = JSON.parse($('#images').textContent);
const pad = value => String(value).padStart(2, '0');
const favoriteKey = 'compute-desk-favorites-v1';
const arrow = '<svg class="arrow" viewBox="0 0 66 26" aria-hidden="true"><path d="M3 13H62M50 2L62 13 50 24"/></svg>';
const heart = '<svg aria-hidden="true"><use href="#heart"/></svg>';
const counter = $('#picks b');
const list = $('.cards');
const preview = $('#preview');
const choice = $('#choice');
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const group = i => i <= 20 ? 'first' : 'second';
let view = 'second', lastList = 'second', selection = 21, original = false;
let expanded = false, phone = false;
const positions = { first: 0, second: 0, picks: 0 };
const current = { first: 1, second: 21 };
const favorites = new Set();
try {
  for (const i of JSON.parse(localStorage.getItem(favoriteKey) || '[]')) {
    if (Number.isInteger(i) && i > 0 && i < titles.length) favorites.add(i);
  }
} catch { /* Private file views may not allow storage. */ }

initResources($('#resources'), motion);
function pressed(button, value) {
  button.setAttribute('aria-pressed', String(value));
}

const tiles = [], numbers = [];
for (let i = 1; i < titles.length; ++i) {
  const name = titles[i];
  const tile = document.createElement('article');
  tile.className = 'tile';
  tile.dataset.number = i;
  tile.innerHTML = `<button class="inspect" aria-label="На странице, ${pad(i)} · ${name}">
    <span class="name"><b>${pad(i)}</b>${name}</span>
    <span class="pair"><img width="1060" height="972" alt="" src="${art[i].work}">${arrow}<img width="1060" height="972" alt="" src="${art[i].idle}"></span>
    <span class="legend"><span>За работой <strong>1 ядро</strong></span><span>Простой <strong>4 ядра</strong></span></span>
  </button><button class="circle fave" aria-label="В избранное, ${pad(i)} · ${name}">${heart}</button>`;
  tile.querySelector('.inspect').onclick = () => { select(i); show('live'); };
  tile.querySelector('.fave').onclick = () => toggle(i);
  tiles[i] = tile;
  list.append(tile);
  const number = document.createElement('button');
  number.textContent = pad(i);
  number.title = name;
  number.onclick = () => select(i);
  $('#numbers').append(number);
  numbers[i] = number;
  choice.add(new Option(pad(i) + ' · ' + name, i));
}

function updateList() {
  counter.textContent = favorites.size;
  $('#heading').textContent = {first: 'Первая серия', second: 'Новые формы', picks: 'Избранное'}[view] || 'Рабочее место';
  $('#empty').hidden = view !== 'picks' || favorites.size > 0;
  for (let i = 1; i < titles.length; ++i) {
    tiles[i].hidden = view === 'picks' ? !favorites.has(i) : group(i) !== view;
    pressed(tiles[i].querySelector('.fave'), favorites.has(i));
    numbers[i].classList.toggle('picked', favorites.has(i));
  }
  pressed($('#save'), favorites.has(selection));
}

function toggle(i) {
  if (favorites.has(i)) favorites.delete(i);
  else favorites.add(i);
  try { localStorage.setItem(favoriteKey, JSON.stringify([...favorites])); } catch {}
  updateList();
}

function updatePreview() {
  choice.value = selection;
  const id = original ? 0 : selection;
  for (const img of preview.querySelectorAll('img[data-state]')) {
    img.src = art[id][img.dataset.state];
  }
  $('#landing').hidden = expanded;
  $('#landing').classList.toggle('phone', phone);
  $('#full').hidden = !expanded;
  $('#save').disabled = original;
  pressed($('#original'), original);
  $('#original').textContent = original ? 'К варианту ' + pad(selection) : 'Исходник';
  pressed($('#zoom'), expanded);
  pressed($('#phone'), phone && !expanded);
  pressed($('#save'), favorites.has(selection) && !original);
  numbers.forEach((button, i) => {
    button.hidden = group(i) !== group(selection);
    pressed(button, selection === i);
  });
  if (view === 'live') history.replaceState(null, '', '#desk-' + pad(selection));
}

function select(i) {
  selection = i;
  current[group(i)] = i;
  original = false;
  updatePreview();
}

function show(next) {
  if (view !== 'live') {
    lastList = view;
    positions[view] = scrollY;
  }
  view = next;
  if (view === 'first' || view === 'second') {
    selection = current[view];
    original = false;
  }
  for (const key of ['first','second','picks','live']) pressed($('#' + key), key === view);
  $('#gallery').hidden = view === 'live';
  preview.hidden = $('#controls').hidden = view !== 'live';
  updateList();
  if (view === 'live') {
    updatePreview();
    choice.focus({ preventScroll:true });
  } else {
    history.replaceState(null, '', '#' + view);
    if (!tiles[selection].hidden) tiles[selection].querySelector('.inspect').focus({ preventScroll:true });
  }
  scrollTo({top:positions[view] || 0,behavior:'instant'});
}

$('#theme').onclick = () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
};
$('#first').onclick = () => show('first');
$('#second').onclick = () => show('second');
$('#go').onclick = () => show(group(selection));
$('#picks').onclick = () => show('picks');
$('#live').onclick = () => show('live');
function step(delta) {
  const start = group(selection) === 'first' ? 1 : 21;
  select(start + (selection - start + delta + 20) % 20);
}
$('#prev').onclick = () => step(-1);
$('#next').onclick = () => step(1);
$('#original').onclick = () => { original = !original; updatePreview(); };
$('#phone').onclick = () => { phone = expanded || !phone; expanded = false; updatePreview(); };
$('#zoom').onclick = () => { expanded = !expanded; updatePreview(); };
$('#save').onclick = () => toggle(selection);
choice.onchange = () => select(Number(choice.value));
document.addEventListener('keydown', e => {
  if (view !== 'live' || document.querySelector('dialog[open]') || e.altKey || e.metaKey || e.ctrlKey) return;
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    e.preventDefault();
    $(e.key === 'ArrowLeft' ? '#prev' : '#next').click();
  }
  if (e.key === 'Escape') {
    if (expanded) $('#zoom').click();
    else show(lastList);
  }
});
const deepLink = location.hash.match(/^#desk-(0[1-9]|[1-3][0-9]|40)$/);
if (deepLink) {
  select(Number(deepLink[1]));
  view = group(selection);
  show('live');
} else if (location.hash === '#picks') show('picks');
else if (location.hash === '#first') show('first');
else updateList();

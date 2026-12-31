const variants = [
  ['desktop', 'Ретро-компьютеры'],
  ['mix', 'Парк устройств'],
  ['key', 'Клавиши'],
  ['chip', 'Процессоры'],
  ['branch', 'Ветка'],
  ['server', 'Серверная'],
  ['orbit', 'Орбита'],
  ['lamp', 'Лампочки'],
  ['ticket', 'Билеты'],
  ['mark', 'Знак Compute'],
];
const orbits = {
  2: [[9, 50], [91, 50]],
  7: [[8, 33], [94, 50], [72, 23], [27, 77], [27, 23], [8, 67], [72, 77]],
  12: [[19, 26], [81, 74], [68, 20], [32, 80], [6, 35], [94, 65],
       [81, 26], [19, 74], [32, 20], [68, 80], [94, 35], [6, 65]],
};

const $ = selector => document.querySelector(selector);
const number = i => String(i + 1).padStart(2, '0');
const estimate = $('#calculator');
const seeds = $('#calculator .compute-ledger__seeds');
const choices = document.querySelectorAll('[data-count]');
const select = $('#variant');
const overview = $('#overview');
const stage = $('#stage');
const cards = [];
const art = document.createElement('div');
art.className = 'pool-art';
art.append(...seeds.children);
seeds.append(art);
initEstimate(estimate, 'ru-RU');
const selectedCount = () => $('[data-devices][aria-pressed="true"]').dataset.devices;

function paint(layer, kind) {
  layer.dataset.kind = kind;
  Array.from(layer.children).forEach((item, i) => {
    item.removeAttribute('style');
    item.dataset.number = number(i);
    if (kind === 'mix' || kind === 'orbit') {
      item.style.setProperty('--item', `var(--${devices[i]})`);
    }
  });
  setQuantity(layer, selectedCount());
}

function setQuantity(layer, count) {
  layer.dataset.quantity = count;
  if (layer.dataset.kind !== 'orbit') return;
  orbits[count].forEach(([x, y], i) => {
    layer.children[i].style.setProperty('--x', x + '%');
    layer.children[i].style.setProperty('--y', y + '%');
  });
}

variants.forEach(([kind, name], i) => {
  const tile = document.createElement('a');
  tile.href = '#' + number(i);
  tile.className = 'tile';
  tile.innerHTML = `<div class="tile-label"><small>${number(i)}</small>${name}
    <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 16 16 4M5 4h11v11"/></svg></div>`;
  const copy = seeds.cloneNode(true);
  paint(copy.firstElementChild, kind);
  tile.append(copy);
  cards.push(tile);
  $('#tiles').append(tile);
  select.add(new Option(number(i) + '  ·  ' + name, i));
});

function syncCount() {
  const count = selectedCount();
  choices.forEach(button => button.setAttribute('aria-pressed', button.dataset.count === count));
  setQuantity(art, count);
  for (const layer of overview.querySelectorAll('.pool-art')) {
    setQuantity(layer, count);
    Array.from(layer.children).forEach((item, i) => item.classList.toggle('is-lit', i < Number(count)));
  }
}

estimate.addEventListener('click', event => {
  if (event.target.closest('[data-devices]')) syncCount();
});
choices.forEach(button => {
  button.onclick = () => $(`[data-devices="${button.dataset.count}"]`).click();
});
syncCount();

let current = 0;
let returnY = 0;
function show() {
  const index = variants.findIndex((_, i) => number(i) === location.hash.slice(1));
  const single = index >= 0;
  const changedMode = single !== overview.hidden;
  if (single && changedMode) returnY = scrollY;
  overview.hidden = single;
  stage.hidden = !single;
  $('.counts').hidden = single;
  $('.pager').hidden = !single;
  $('#all').setAttribute('aria-pressed', !single);
  $('#single').setAttribute('aria-pressed', single);
  if (single) {
    current = index;
    select.selectedIndex = index;
    paint(art, variants[index][0]);
    $('#calculator .section-index').href = '#' + number(index);
  }
  if (changedMode) {
    (single ? $('#single') : cards[current]).focus({ preventScroll: true });
    window.scrollTo({ top: single ? 0 : returnY, behavior: 'instant' });
  }
}

const openVariant = i => { location.hash = number((i + variants.length) % variants.length); };
$('#prev').onclick = () => openVariant(current - 1);
$('#next').onclick = () => openVariant(current + 1);
$('#all').onclick = () => { location.hash = 'all'; };
$('#single').onclick = () => openVariant(current);
select.onchange = () => openVariant(select.selectedIndex);
$('#theme').onclick = () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
};
document.addEventListener('keydown', event => {
  if (stage.hidden || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.key === 'Escape') $('#all').click();
  if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
    event.preventDefault();
    openVariant(current + (event.key === 'ArrowRight' ? 1 : -1));
  }
});
history.scrollRestoration = 'manual';
window.addEventListener('hashchange', show);
show();

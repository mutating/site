// Only the review page includes these controls. Every example uses the same room.
const looks = [
  ['Раскрытие', 'Unfold'],
  ['Из комнаты', 'From the room'],
  ['Створки', 'Doors'],
  ['Каскад', 'Cascade'],
  ['Волна', 'Wave'],
  ['Сдвиг', 'Slide'],
  ['Импульс', 'Pulse'],
  ['Окна', 'Windows'],
  ['Печать', 'Printer'],
  ['Орбиты', 'Orbits'],
];

const symbols = {
  repeat: '<path d="M4 10a8.3 8.3 0 1 1 1.4 7M4 4v6h6"/>',
  reset: '<path d="M4 5v14m15-14L6 12l13 7z"/>',
  back: '<path d="M20 12H4m7-7-7 7 7 7"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
};
const symbol = (name) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${symbols[name]}</svg>`;
export function motionControls(lang) {
  const t = (ru, en) => (lang === 'ru' ? ru : en);
  const names = looks.map(([ru, en]) => t(ru, en));
  const number = (i) => String(i + 1).padStart(2, '0');
  const reset = t('Вернуться к выбору комнаты', 'Reset room choice');
  const replay = t('Повторить первый выбор', 'Replay first choice');
  return `<nav id="selection" class="section-shell review second-series transport" data-room-motion aria-label="${t('Сравнить переходы', 'Compare transitions')}">
    <div class="fx-title">
      <a href="more.html#v6" aria-label="${t('К макетам', 'Back to designs')}" title="${t('К макетам', 'Back to designs')}">${symbol('back')}</a>
      <label><span class="fx-name" aria-live="polite">${names[0]}</span>${symbol('down')}
      <select aria-label="${t('Переход', 'Transition')}">
      ${names.map((name, i) => `<option value="${i + 1}">${number(i)} · ${name}</option>`).join('')}
      </select></label>
    </div>
    <div class="fx-tabs" role="group" aria-label="${t('Варианты', 'Variations')}">
      ${names.map((name, i) => `<button type="button" data-look="${i + 1}" data-name="${name}" title="${name}" aria-label="${number(i)} · ${name}" aria-pressed="${!i}">${number(i)}</button>`).join('')}
    </div>
    <div class="fx-controls">
      <button type="button" data-speed aria-label="${t('Скорость перехода', 'Transition speed')}" title="${t('Скорость перехода', 'Transition speed')}">1×</button>
      <button type="button" data-repeat title="${replay}" aria-label="${replay}">${symbol('repeat')}<span>${t('Повторить', 'Replay')}</span></button>
      <button type="button" data-reset title="${reset}" aria-label="${reset}">${symbol('reset')}<span>${t('Сначала', 'Reset')}</span></button>
    </div>
  </nav>`;
}

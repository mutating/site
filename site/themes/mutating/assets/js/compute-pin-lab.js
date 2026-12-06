import { initComputeGlobe } from './compute-globe.js';

const stage = document.querySelector('.lab-stage');
const preview = stage.querySelector('[data-preview]');
const pageLink = stage.querySelector('[data-page-link]');
const choices = [...document.querySelectorAll('[data-choice]')];
const series = document.querySelectorAll('[data-series]');
const seriesLinks = document.querySelectorAll('[data-series-link]');
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const smallScreen = matchMedia('(max-width: 740px)');
const scheme = matchMedia('(prefers-color-scheme: dark)');
const themes = document.querySelectorAll('[data-theme-choice]');

function updatePageLink() {
  const theme = document.documentElement.dataset.theme || (scheme.matches ? 'dark' : 'light');
  pageLink.search = new URLSearchParams({ variant: preview.dataset.pinStyle, theme }).toString();
}

function setCurrent(link, current) {
  if (current) link.setAttribute('aria-current', 'true');
  else link.removeAttribute('aria-current');
}

function showChoice() {
  const choice = choices.find(link => link.hash === location.hash) || choices[0];
  const activeSet = choice.closest('[data-series]');
  for (const set of series) set.hidden = set !== activeSet;
  for (const link of seriesLinks) setCurrent(link, link.dataset.seriesLink === activeSet.dataset.series);
  for (const link of choices) setCurrent(link, link === choice);
  const id = choice.dataset.choice;
  preview.dataset.pinStyle = id;
  stage.querySelector('[data-current-number]').textContent = id;
  stage.querySelector('[data-current-name]').textContent = choice.querySelector('strong').textContent;
  const source = stage.querySelector('[data-current-source]');
  source.textContent = choice.dataset.source;
  source.hidden = !choice.dataset.source;
  updatePageLink();
}

showChoice();
window.addEventListener('hashchange', showChoice);
for (const link of choices) {
  link.addEventListener('click', () => {
    if (smallScreen.matches) stage.scrollIntoView({ block: 'start', behavior: 'instant' });
  });
}
for (const button of stage.querySelectorAll('[data-step]')) {
  button.addEventListener('click', () => {
    const group = [...document.querySelector('[data-series]:not([hidden])').querySelectorAll('[data-choice]')];
    const next = group.findIndex(link => link.dataset.choice === preview.dataset.pinStyle) + Number(button.dataset.step);
    location.hash = group[(next + group.length) % group.length].hash;
  });
}

function syncTheme() {
  const theme = document.documentElement.dataset.theme || (scheme.matches ? 'dark' : 'light');
  for (const button of themes) button.setAttribute('aria-pressed', String(button.dataset.themeChoice === theme));
  updatePageLink();
}
for (const button of themes) {
  button.addEventListener('click', () => {
    const theme = button.dataset.themeChoice;
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('compute-pin-lab-theme', theme); } catch {}
    syncTheme();
  });
}
scheme.addEventListener('change', syncTheme);
syncTheme();
initComputeGlobe(stage, motion);

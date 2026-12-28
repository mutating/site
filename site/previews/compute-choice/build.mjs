// Generate a local design review from the actual development build of Compute.
// From the repository root: node site/previews/compute-choice/build.mjs [destination]
import { execFileSync } from 'node:child_process';
import {
  copyFileSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { choices, designs, originals, dock, icon } from './designs.mjs';
import { motionControls } from './transitions.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const out = resolve(process.argv[2] || join(here, 'dist'));
const site = mkdtempSync(join(tmpdir(), 'mc-choices-'));
mkdirSync(out, { recursive: true });
const read = (name) => readFileSync(join(site, name), 'utf8');
const write = (name, file) => writeFileSync(join(out, name), file);
const copy = (path, name = path) => copyFileSync(join(site, path), join(out, name));
const two = (n) => String(n).padStart(2, '0');

function copyLayout(html) {
  const eye = readFileSync(join(site, 'ui/assets/muta-eye-surface-alpha-v1.webp')).toString('base64');
  const styles = [...html.matchAll(/<link rel="stylesheet" href="([^"]+)"/g)]
    .map(([, path]) => read(path))
    .join('\n');
  write(
    'site.css',
    styles
      .replaceAll('../assets/muta-eye-surface-alpha-v1.webp', 'data:image/webp;base64,' + eye)
      .replace(/url\(\/fonts\/(?:[\w-]+\/)?([\w-]+\.woff2)\)/g, (url, file) => {
        copy(url.slice(5, -1), file);
        return 'url(' + file + ')';
      }),
  );
  for (const [, path, name] of html.matchAll(/<script src="(\/js\/(site|compute)\.min\.[^"]+)"/g))
    copy(path, name + '.js');
  for (const [, image] of html.matchAll(/src="\/(compute-[\w-]+\.webp)"/g)) copy(image);
  for (const name of readdirSync(join(here, 'art')).filter((file) => file.endsWith('.webp')))
    copyFileSync(join(here, 'art', name), join(out, name));
  for (const ext of ['css', 'js']) {
    const files = ['choice', 'collection'].map((base) =>
      readFileSync(join(here, base + '.' + ext), 'utf8'),
    );
    write('choice.' + ext, files.join('\n'));
    copyFileSync(join(here, 'room-motion.' + ext), join(out, 'room-motion.' + ext));
  }
  copy('favicon.ico');
}

function shell(lang, title, body, theme, script = '') {
  return `<!DOCTYPE html><html lang="${lang}" data-language="${lang}" data-wordmark-font-ready="true">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>${title} · Mutating Compute</title>
<link rel="icon" href="favicon.ico"><link rel="stylesheet" href="site.css"><link rel="stylesheet" href="choice.css">
${theme}${script}<script defer src="choice.js"></script></head>${body}</html>`;
}
const url = (n, lang) => two(n) + (lang === 'ru' ? '' : '-en') + '.html';
const secondSeries = designs.slice(originals.length);
function series(more) {
  return (more ? secondSeries : originals).map((design, i) => ({
    ...design,
    number: i + 1 + (more ? originals.length : 0),
  }));
}

function page(html, n, lang, theme, prices, previewMotion = false) {
  const ru = lang === 'ru';
  const name = designs[n - 1][lang];
  const more = n > originals.length;
  const motionURL = (language) => (language === 'en' ? 'motion-en.html' : 'motion.html');
  const nav = previewMotion
    ? motionControls(lang)
    : `<div class="review section-shell${more ? ' second-series' : ''}" id="selection">
    <a href="${more ? 'more' : 'index'}.html#v${n}">${icon('grid')} ${ru ? 'Все варианты' : 'Overview'}</a>
    <div class="review-list">${series(more)
      .map(
        (d) =>
          `<a href="${url(d.number, lang)}" title="${d[lang]}" ${n === d.number ? 'aria-current="page"' : ''}>${two(d.number)}</a>`,
      )
      .join('')}</div>
    ${n === 6 ? `<a href="${motionURL(lang)}" class="motion-shortcut">${ru ? '10 переходов' : '10 transitions'} ${icon('arrow')}</a>` : `<span>${name}</span>`}</div>`;
  const body = html
    .slice(html.indexOf('<body'), html.indexOf('<script src="/js/site.'))
    // The gallery supplies its own chooser and dock, reusing the real sections below.
    .replace(/<section [^>]*class="[^"]*compute-choice"[^>]*>[\s\S]*?<\/nav>/, '')
    .replaceAll('section-index compute-step', 'section-index')
    .replace(/src="\/(compute-[^"]+)"/g, 'src="$1"')
    // A local file loaded into canvas cannot be sampled by the globe renderer.
    .replace(
      /data-globe-atlas="\/(compute-[\w-]+\.webp)"/g,
      (_, image) =>
        'data-globe-atlas="data:image/webp;base64,' +
        readFileSync(join(site, image)).toString('base64') +
        '"',
    )
    .replace(
      /href="[^"]+\?tmc-language-choice=(ru|en)"/g,
      (_, language) => `href="${previewMotion ? motionURL(language) : url(n, language)}"`,
    )
    .replace(/(href|data-home-url)="\//g, '$1="https://mutating.tech/')
    .replace('</main>', nav + choices(n, lang, prices) + dock(n, lang) + '</main>');
  return shell(
    lang,
    previewMotion
      ? ru
        ? 'Две комнаты · 10 переходов'
        : 'Two rooms · 10 transitions'
      : two(n) + ' · ' + name,
    body + '</body>',
    theme,
    '<script defer src="site.js"></script><script defer src="compute.js"></script>' +
      (previewMotion
        ? '<link rel="stylesheet" href="room-motion.css"><script defer src="room-motion.js"></script>'
        : ''),
  );
}

function gallery(theme, prices, more = false) {
  const items = series(more);
  const links = items
    .map(({ ru, number }) => `<a href="#v${number}" title="${ru}">${two(number)}</a>`)
    .join('');
  return shell(
    'ru',
    more ? 'Десять новых вариантов развилки' : 'Пять вариантов развилки',
    `<body class="compute-page gallery${more ? ' second-series' : ''}">
    <header class="gallery-head"><div class="section-shell">
      <a class="gallery-brand" href="#top"><i></i><b>Mutating Compute</b></a>
      <nav class="review-list" aria-label="Перейти к варианту">${links}</nav>
      <button type="button" id="theme" aria-label="Сменить тему">${icon('theme')}</button>
    </div></header>
    <main class="compute" id="top">
      <div class="gallery-intro section-shell"><div>
      <a class="other-series" href="${more ? 'index' : 'more'}.html">${more ? '01–05 · Первая подборка' : '06–15 · Новая подборка'} ${icon('arrow')}</a>
      <h1>${more ? 'Ещё десять' : 'Пять вариантов'} <em>${more ? 'развилок.' : 'развилки.'}</em></h1></div>
      <p>${more ? 'Выберите ответ в любом макете. Откроется нужная ветка лендинга, а внизу появится переключатель из варианта №3.' : 'Нажмите на ответ, чтобы пройти выбранную ветку. По ссылке «На лендинге» можно увидеть сам момент выбора после раздела о CI.'}</p></div>
      ${items
        .map(
          ({ ru, hint, number }, i) => `<article id="v${number}" class="gallery-item">
        <div class="gallery-meta section-shell"><h2><span>${two(number)}</span> ${ru}</h2>
        <p>${hint}</p><a href="${url(number, 'ru')}">На лендинге ${icon('arrow')}</a></div>
        ${choices(number, 'ru', prices)}
      </article>`,
        )
        .join('')}
    </main></body>`,
    theme,
  );
}
try {
  execFileSync(
    'hugo',
    [
      '--source',
      resolve(here, '../..'),
      '--environment',
      'development',
      '--destination',
      site,
      '--quiet',
    ],
    { stdio: 'inherit' },
  );
  for (const lang of ['ru', 'en']) {
    const html = read((lang === 'ru' ? 'ru/' : '') + 'products/compute/index.html');
    const theme = html.match(/<script data-tmc-theme-cookie-domain[^]*?<\/script>/)[0];
    const prices = {
      personal: Object.fromEntries(
        [...html.matchAll(/data-devices="(\d+)" data-fee="([\d.]+)"/g)].map(([, size, fee]) => [
          size,
          +fee,
        ]),
      ),
      organization: +html.match(/data-plans="organization"[^]*?data-monthly="([\d.]+)"/)[1],
    };
    if (lang === 'ru') {
      copyLayout(html);
      write('index.html', gallery(theme, prices));
      write('more.html', gallery(theme, prices, true));
    }
    designs.forEach((d, i) => write(url(i + 1, lang), page(html, i + 1, lang, theme, prices)));
    write(lang === 'ru' ? 'motion.html' : 'motion-en.html', page(html, 6, lang, theme, prices, true));
  }
} finally {
  rmSync(site, { recursive: true, force: true });
}

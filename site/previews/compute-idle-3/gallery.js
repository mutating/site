(() => {
  const params = new URLSearchParams(location.search);
  const gallery = document.body.classList.contains('id-gallery');
  const section = document.getElementById('resources');
  const items = window.idleBriefs.map((item, k) => ({ ...item, num: 41 + k }));
  const current = items.find((b) => b.num === +params.get('v'));
  const lang = gallery ? (params.get('lang') === 'en' ? 'en' : 'ru') : document.documentElement.lang;
  const t = (ru, en) => (lang === 'en' ? en : ru);
  if (!gallery && !current) return;
  const theme = params.get('theme') === 'dark' ? 'dark' : 'light';
  const view = params.get('view') || (location.protocol === 'file:' && !location.search ? 'blind' : 'grid');
  const blind = gallery && view === 'blind';
  document.body.classList.toggle('id-blind', blind);
  const offline = location.protocol === 'file:';
  document.documentElement.lang = lang;
  document.documentElement.dataset.theme = theme;
  const key = 'compute-idle-41-60';
  let saved = new Set();
  try {
    saved = new Set(JSON.parse(localStorage.getItem(key) || '[]'));
  } catch {}
  const number = current?.num || 0;
  const url = (n = number, mode = 'grid', l = lang, d = theme, live = false) => {
    const page = live ? (l === 'ru' ? '/ru' : '') + '/products/compute/' : offline ? location.pathname : '/idle/';
    const p = new URLSearchParams();
    if (n) p.set('v', n);
    if (!live && l === 'en') p.set('lang', 'en');
    if (d === 'dark') p.set('theme', d);
    if (mode !== 'grid' || offline) p.set('view', mode);
    return page + (String(p) ? '?' + p : '') + (live ? '#resources' : '');
  };
  const ids =
    view === 'saved' && saved.has(number)
      ? items.map((i) => i.num).filter((i) => saved.has(i))
      : items.map((i) => i.num);
  const step = (delta) => ids[(ids.indexOf(number) + delta + ids.length) % ids.length];
  const next = (dir) => url(step(dir), view, lang, document.documentElement.dataset.theme, !gallery);
  const heart = (n) =>
    `<button type="button" class="id-star" data-heart="${n}" aria-label="${t('В избранное', 'Favorite')} ${n}" aria-pressed="${saved.has(n)}"><svg viewBox="0 0 24 24" width="21" height="21" aria-hidden="true"><path d="M12 20C8 17 2 13.3 2 8A5.4 5.4 0 0 1 12 5.3 5.4 5.4 0 0 1 22 8C22 13.3 16 17 12 20Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg></button>`;
  const arrow = (dir) =>
    `<a data-dir="${dir}" aria-label="${dir === 1 ? t('Следующий', 'Next') : t('Предыдущий', 'Previous')}" href="${next(dir)}">${dir === 1 ? '→' : '←'}</a>`;
  const pager = `<div class="id-move">${arrow(-1)}<b class="id-number">№ ${number}</b>${arrow(1)}</div>`;
  const title = (b) => b[lang].slice(0, 2).join(' ');
  const tabs = [
    ['blind', t('Без текста', 'Images only')],
    ['grid', t('С текстом', 'With copy')],
    ['words', t('Только текст', 'Copy only')],
    ['saved', t('Избранное', 'Favorites')],
    ['scores', t('Рейтинг', 'Ranking')],
  ];
  function drawList() {
    const target = document.getElementById('id-results');
    const card = (b) =>
      `<article><a href="${url(b.num, view)}"><img alt="" width="740" height="${blind ? 363 : 420}" src="${window.idleImage('thumbs/' + (blind ? 'blind' : lang) + '-' + theme + '-' + b.num)}" loading="${b.num <= 44 ? 'eager' : 'lazy'}"><span><b>${b.num}</b>${blind ? '' : title(b)}</span></a>${heart(b.num)}</article>`;
    if (view === 'words') {
      target.innerHTML = `<div class="id-words">${items.map((b) => `<article><a href="${url(b.num, view)}"><b>${b.num}</b><div><strong>${title(b)}</strong><p>${b[lang][2]}</p></div></a>${heart(b.num)}</article>`).join('')}</div>`;
    } else if (view === 'scores') {
      const factors = t(
        ['Без текста', 'Объяснение', 'Компактность', 'В миниатюре', 'Красота'],
        ['Image alone', 'Explanation', 'Brevity', 'Thumbnail', 'Visuals'],
      );
      const sum = (b) => b.scores.reduce((a, c) => a + c);
      target.innerHTML = `<p class="id-note">${t('Моя оценка по пяти критериям, до 10 баллов за каждый. Сначала я смотрел, видно ли без подписи, как присутствие человека влияет на работу Compute.', 'My assessment, up to 10 points per column. First I checked whether the illustration alone shows how Compute reacts when someone starts working.')}</p><div class="id-scroll"><table><thead><tr><th>№</th><th>${t('Заголовок', 'Headline')}</th>${factors.map((f) => `<th>${f}</th>`).join('')}<th>${t('Итог', 'Total')}</th></tr></thead><tbody>${[
        ...items,
      ]
        .sort((a, b) => sum(b) - sum(a))
        .map(
          (b) =>
            `<tr><td>${b.num}</td><td><a href="${url(b.num, view)}">${title(b)} ↗</a></td>${b.scores.map((val, k) => `<td data-label="${factors[k]}">${val}</td>`).join('')}<td>${sum(b)}</td></tr>`,
        )
        .join('')}</tbody></table></div>`;
    } else {
      const show = items.filter((i) => view !== 'saved' || saved.has(i.num));
      target.innerHTML = show.length
        ? `<div class="id-grid">${show.map(card).join('')}</div>`
        : `<p class="id-note">${t('Нажмите на сердечко у понравившегося варианта. Избранное сохранится в этом браузере.', 'Tap a heart to save a variation in this browser.')}</p>`;
    }
  }
  if (gallery) {
    document.getElementById('id-nav').innerHTML =
      `<nav class="id-tools"><a class="id-brand" href="${url(0, view)}"><i></i>Compute <span>/ 41–60</span></a>
   ${current ? pager + heart(number) + `<a class="id-reveal" href="${url(number, blind ? 'grid' : 'blind')}">${blind ? t('С текстом', 'With copy') : t('Без текста', 'Image only')}</a>` + (offline ? '' : `<a class="id-live" href="${url(number, blind ? 'grid' : view, lang, theme, true)}">${t('На лендинге', 'On page')} ↗</a>`) : ''}
   <div class="id-trailing"><a href="${url(number, view, t('en', 'ru'))}">${t('EN', 'RU')}</a><a aria-label="${t('Сменить тему', 'Toggle theme')}" href="${url(number, view, lang, theme === 'dark' ? 'light' : 'dark')}">◐</a></div></nav>
   ${current ? `<div class="id-jump"><a href="${url(0, view)}">${view === 'saved' ? '♥' : t('Все', 'All')}</a>${ids.map((n) => `<a href="${url(n, view)}" aria-current="${n === number}" title="${blind ? n : title(items[n - 41])}">${n}</a>`).join('')}</div>` : ''}`;
    if (!current) {
      section.hidden = true;
      document.getElementById('id-list').innerHTML =
        `<header><div class="section-index">MUTATING COMPUTE / ${t('СЕКЦИЯ', 'SECTION')} 03 / 41–60</div>
      <h1>${blind ? t('Сначала иллюстрации', 'Illustrations first') : t('Нагрузка во время работы', 'Resource use while you work')}<em>.</em></h1>
      <div class="id-summary"><p>${blind ? t('Выберите понятные с первого взгляда варианты. Откройте любой, чтобы добавить текст.', 'Pick the images that make sense at a glance. Open one to reveal the copy.') : t('Отмечайте сердечком удачные варианты. Сравнить их можно в избранном.', 'Save a shortlist using the hearts, then compare your favorites.')}</p>
      <div class="id-filter">${tabs.map(([mode, label]) => `<a href="${url(0, mode)}" aria-current="${mode === view}">${label}</a>`).join('')}</div></div></header><div id="id-results"></div>`;
      drawList();
    } else {
      document
        .querySelector('.id-jump [aria-current=true]')
        .scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'instant' });
    }
  } else {
    document.body.insertAdjacentHTML(
      'beforeend',
      `<nav class="id-dock"><a href="${url(0, view)}">${t('Все', 'All')}</a>${pager}${heart(number)}<a href="${url(number, view)}">${t('Отдельно', 'Solo')} ↗</a></nav>`,
    );
  }
  if (current) {
    document.title = '№ ' + number + ' · ' + (blind ? 'Mutating Compute' : title(current));
    const stepNode = section.querySelector('.compute-step');
    section.classList.remove('compute-control');
    section.classList.toggle('nd-blind', blind);
    window.idleSection(section, current, lang);
    if (stepNode) section.querySelector('.compute-step').replaceWith(stepNode);
    if (!gallery) {
      const align = () => section.scrollIntoView({ behavior: 'instant', block: 'start' });
      align();
      document.fonts.ready.then(align);
      new MutationObserver(() =>
        document.querySelectorAll('.id-dock [data-dir]').forEach((a) => (a.href = next(+a.dataset.dir))),
      ).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    }
    document.addEventListener('keydown', (e) => {
      if (
        e.target.closest('dialog,input,textarea,select,[contenteditable]') ||
        e.altKey ||
        e.shiftKey ||
        e.ctrlKey ||
        e.metaKey
      )
        return;
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') location.href = next(e.key === 'ArrowRight' ? 1 : -1);
    });
  }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-heart]');
    if (!b) return;
    const n = Number(b.dataset.heart);
    if (saved.has(n)) saved.delete(n);
    else saved.add(n);
    try {
      localStorage.setItem(key, JSON.stringify([...saved]));
    } catch {}
    b.setAttribute('aria-pressed', saved.has(n));
    if (!current && view === 'saved') drawList();
  });
})();

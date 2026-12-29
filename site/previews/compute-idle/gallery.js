(() => {
  const section = document.querySelector('#resources');
  const gallery = document.body.classList.contains('id-gallery');
  const q = new URLSearchParams(location.search);
  if (!gallery && !q.has('v')) return;
  const lang = gallery ? (q.get('lang') === 'en' ? 'en' : 'ru') : document.documentElement.lang;
  document.documentElement.lang = lang;
  const en = lang === 'en',
    t = (r, e) => (en ? e : r);
  const pad = (i) => String(i).padStart(2, '0');
  const ideas = window.idleIdeas;
  const name = (i) => ideas[i - 1][en ? 1 : 0];
  const mode = q.get('view') || 'grid';
  const favoriteKey = 'compute-idle-favorites';
  let likes = new Set();
  try {
    likes = new Set(JSON.parse(localStorage.getItem(favoriteKey) || '[]'));
  } catch {}
  const theme = q.get('theme') === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = theme;
  const v = Math.min(20, Math.max(0, parseInt(q.get('v')) || 0));
  const url = (n = v, tab = 'grid', landing = false, l = lang, d = theme) => {
    const search = new URLSearchParams();
    if (n) search.set('v', n);
    if (l === 'en' && !landing) search.set('lang', l);
    if (d === 'dark') search.set('theme', d);
    if (!n && tab !== 'grid') search.set('view', tab);
    return (
      (landing ? (l === 'ru' ? '/ru' : '') + '/products/compute/' : '/idle/') +
      (String(search) ? '?' + search : '') +
      (landing ? '#resources' : '')
    );
  };
  const star = (n) =>
    `<button class="id-star" aria-pressed="${likes.has(n)}" data-star="${n}" aria-label="${t('В избранное', 'Favorite')} ${pad(n)}"><svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path stroke-width="1.8" stroke-linejoin="round" stroke="currentColor" d="M12 20C8 17 2 13.3 2 8.05A5.4 5.4 0 0 1 12 5.3a5.4 5.4 0 0 1 10 2.75C22 13.3 16 17 12 20Z"/></svg></button>`;
  const prev = v === 1 ? 20 : v - 1,
    next = v === 20 ? 1 : v + 1;
  const arrows = `<a aria-label="${t('Предыдущий', 'Previous')}" href="${url(prev, mode, !gallery)}">←</a><span class="id-number">${pad(v)} / 20</span><a aria-label="${t('Следующий', 'Next')}" href="${url(next, mode, !gallery)}">→</a>`;
  if (gallery) {
    const list = document.querySelector('#id-list');
    document.querySelector('#id-nav').innerHTML = `<nav class="id-tools">
      <a href="${url(0)}" class="id-brand"><i></i>Compute <span>/ Idle</span></a>
      ${v ? `<div class="id-move">${arrows}</div><span class="id-current">${name(v)}</span>${star(v)}<a href="${url(v, mode, true)}">${t('На лендинге', 'On page')} ↗</a>` : ''}
      <div class="id-trailing"><a href="${url(v, mode, false, en ? 'ru' : 'en')}">${en ? 'RU' : 'EN'}</a><a aria-label="${t('Сменить тему', 'Change theme')}" href="${url(v, mode, false, lang, theme === 'light' ? 'dark' : 'light')}">◐</a></div>
    </nav>${
      v
        ? `<div class="id-jump"><a href="${url(0)}">${t('Все', 'All')}</a>${ideas
            .slice(0, 20)
            .map(
              (_, i) =>
                `<a href="${url(i + 1)}" title="${name(i + 1)}" aria-current="${v === i + 1}">${pad(i + 1)}</a>`,
            )
            .join('')}</div>`
        : ''
    }`;
    if (!v) {
      section.hidden = true;
      list.innerHTML = `<header><div class="section-index">MUTATING COMPUTE &nbsp;/&nbsp; 03</div><h1>${t('Режим простоя', 'Idle mode')}<em>.</em></h1>
        <div class="id-summary"><p>${t('Выберите эскиз, чтобы попробовать его в деле. Отмечайте понравившиеся варианты сердцем.', 'Open a design to try it. Save your favorites with the heart.')}</p>
        <nav class="id-filter">${[
          ['grid', t('Все 20', 'All 20')],
          ['saved', t('Избранное', 'Saved')],
          ['rank', t('Рейтинг', 'Ranking')],
        ]
          .map(([k, label]) => `<a aria-current="${mode === k}" href="${url(0, k)}">${label}</a>`)
          .join('')}</nav></div></header>
        <div id="id-results"></div>`;
      showList();
    } else {
      document.title = pad(v) + ' · ' + name(v) + ' — Mutating Compute';
      document
        .querySelector('.id-jump [aria-current=true]')
        .scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'instant' });
    }
  } else if (v) {
    document.body.insertAdjacentHTML(
      'beforeend',
      `<nav class="id-dock"><a href="${url(0)}">${t('Все', 'All')}</a>${arrows}${star(v)}<a href="${url(v)}">${t('Отдельно', 'Solo')} ↗</a></nav>`,
    );
  }
  function showList() {
    const results = document.getElementById('id-results');
    if (mode === 'rank') {
      results.innerHTML = `<p class="id-note">${t('10 ИИ-агентов предложили 40 идей. После объединения похожих осталось 24. Это моя оценка по пяти критериям, до 10 баллов за каждый. При равной сумме учитывал, как быстро можно проверить идею одним действием.', 'Ten AI agents, 40 ideas, 24 distinct approaches. Each editorial score is out of 10. A simpler first interaction breaks ties.')}</p>
      <div class="id-scroll"><table><thead><tr><th>№</th><th>${t('Идея', 'Idea')}</th>${t(
        ['Понятность', 'Доходчивость', 'Компактность', 'Ясность', 'Красота', 'Итог'],
        ['Intuition', 'Explanation', 'Brevity', 'Clarity', 'Beauty', 'Total'],
      )
        .map((x) => `<th>${x}</th>`)
        .join('')}</tr></thead>
      <tbody>${ideas.map(([title, english, desc, , scores], i) => `<tr><td>${pad(i + 1)}</td><td>${i < 20 ? `<a href="${url(i + 1)}">${name(i + 1)} ↗</a>` : name(i + 1)}${en ? '' : `<p>${desc}</p>`}</td>${scores.map((x, i) => `<td data-label="${t(['Понятность', 'Доходчивость', 'Компактность', 'Ясность', 'Красота'], ['Intuition', 'Explanation', 'Brevity', 'Clarity', 'Beauty'])[i]}">${x}</td>`).join('')}<td>${scores.reduce((x, y) => x + y, 0)}</td></tr>`).join('')}</tbody></table></div>`;
    } else {
      results.innerHTML = `<div class="id-grid">${
        ideas
          .slice(0, 20)
          .map((_, i) => i + 1)
          .filter((n) => mode !== 'saved' || likes.has(n))
          .map(
            (n) => `<article>
        <a href="${url(n)}"><img alt="" src="/idle/thumbs/${lang}-${theme}-${n}.webp" width="740" height="420" loading="${n <= 4 ? 'eager' : 'lazy'}"><span><b>${pad(n)}</b>${name(n)}</span></a>${star(n)}</article>`,
          )
          .join('') ||
        `<p>${t('Здесь появятся варианты, отмеченные сердцем.', 'Tap a heart to save a design.')}</p>`
      }</div>`;
    }
  }
  if (v) {
    const old = section.querySelector('.compute-step');
    section.classList.remove('compute-control');
    window.mountIdle(section, v, t);
    if (old) section.querySelector('.compute-step').replaceWith(old);
    if (!gallery) {
      const align = () => section.scrollIntoView({ block: 'start', behavior: 'instant' });
      align();
      document.fonts.ready.then(align);
    }
    document.addEventListener('keydown', (e) => {
      if (
        e.target.closest('input,textarea,select,dialog,[contenteditable]') ||
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey
      )
        return;
      if (['ArrowRight', 'ArrowLeft'].includes(e.key))
        location.href = url(e.key === 'ArrowRight' ? next : prev, mode, !gallery);
    });
  }
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-star]');
    if (!btn) return;
    const n = Number(btn.dataset.star);
    if (likes.has(n)) likes.delete(n);
    else likes.add(n);
    btn.setAttribute('aria-pressed', likes.has(n));
    try {
      localStorage.setItem(favoriteKey, JSON.stringify([...likes]));
    } catch {}
    if (!v && mode === 'saved') showList();
  });
})();

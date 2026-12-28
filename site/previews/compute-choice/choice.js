const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const language = document.documentElement.lang;
const gallery = document.body.classList.contains('gallery');
const pad = (n) => String(n).padStart(2, '0');

function initPrices(section) {
  const rates = JSON.parse($('.cost-options', section).dataset.rates);
  const currency = new Intl.NumberFormat(language, { minimumFractionDigits: 2 });
  const counts = all('[data-count]', section);
  function update(count) {
    counts.forEach((b) => b.setAttribute('aria-pressed', String(count === b.dataset.count)));
    for (const choice of all('[data-pick]', section)) {
      const amount =
        choice.dataset.pick === 'personal' ? rates.personal[count] : count * rates.organization;
      $('.cost-total', choice).textContent =
        '$' + (Number.isInteger(amount) ? amount : currency.format(amount));
    }
  }
  for (const button of counts)
    button.onclick = () => {
      if (gallery) update(button.dataset.count);
      else $(`[data-devices="${button.dataset.count}"]`).click();
    };
  if (!gallery)
    for (const b of all('[data-devices]')) {
      b.addEventListener('click', () => update(b.dataset.devices));
    }
  $('[data-count][aria-pressed=true]', section).click();
}

// The sign uses the same grid for its three glyphs.
function initSign(section) {
  const board = $('.led-board', section);
  const patterns = [
    [
      '...#########...',
      '..###########..',
      '.##.........##.',
      '.##.........##.',
      '.##..##.##..##.',
      '.##..##.##..##.',
      '.##.........##.',
      '.##.##...##.##.',
      '.##..#####..##.',
      '.##.........##.',
      '..###########..',
      '...#########...',
      '......###......',
      '.....#####.....',
      '...#########...',
    ],
    [
      '.....#####.....',
      '....#######....',
      '...###...###...',
      '...##.....##...',
      '...##.....##...',
      '...###...###...',
      '....#######....',
      '.....#####.....',
      '...............',
      '....#######....',
      '..###########..',
      '.###.......###.',
      '###.........###',
      '##...........##',
      '##...........##',
    ],
    [
      '..........#####..........',
      '.........#######.........',
      '...###..###...###..###...',
      '..#####.##.....##.#####..',
      '.##...####.....####...##.',
      '.##...#####...#####...##.',
      '..#####..#######..#####..',
      '...###....#####....###...',
      '.........................',
      '..#####..#######..#####..',
      '.####..###########..####.',
      '###...###.......###...###',
      '##...###.........###...##',
      '##...##...........##...##',
      '##...##...........##...##',
    ],
  ];
  const grid = Array.from({ length: 31 * 21 }, (_, i) => {
    const dot = document.createElement('i');
    dot.style.setProperty('--delay', (i % 31) * 5 + 'ms');
    board.append(dot);
    return dot;
  });
  function show(type) {
    const glyph = patterns[type === 'personal' ? 1 : type === 'organization' ? 2 : 0];
    const left = (31 - glyph[0].length) / 2;
    grid.forEach((el, i) =>
      el.classList.toggle('on', glyph[Math.floor(i / 31) - 3]?.[(i % 31) - left] === '#'),
    );
  }
  show();
  return show;
}

// The signal follows the two bundles of paths. Render the detailed field only
// on resize or selection; each animation frame just advances the highlights.
function initRoutes(section) {
  const canvas = $('canvas', section);
  const ctx = canvas.getContext('2d');
  const field = document.createElement('canvas');
  const c = field.getContext('2d');
  const sides = ['personal', 'organization'];
  let w,
    h,
    scale,
    active,
    frame,
    visible = false;
  const { PI, sin, cos } = Math;
  function line(t, index, sign) {
    const f = sin(PI * t);
    const wave = sin(t * PI * 2 + index * 0.025);
    return [
      w * 0.5 + sign * w * 0.309 * t,
      h * 0.5 + h * f * (wave * 0.21 + sin(t * PI * 2.6 + index * 0.012) * index * 0.0024),
    ];
  }
  function render() {
    const bounds = canvas.getBoundingClientRect();
    if (!bounds.width) return;
    w = bounds.width;
    h = bounds.height;
    scale = Math.min(2, devicePixelRatio);
    canvas.width = field.width = Math.round(w * scale);
    canvas.height = field.height = Math.round(h * scale);
    c.setTransform(scale, 0, 0, scale, 0, 0);
    const r = Math.min(w * 0.066, h * 0.245);
    const glow = c.createRadialGradient(w / 2, h / 2, r / 4, w / 2, h / 2, Math.min(h * 0.49, r * 2.55));
    glow.addColorStop(0, '#ff317f91');
    glow.addColorStop(1, '#ff146900');
    c.fillStyle = glow;
    c.fillRect(0, 0, w, h);
    for (const side of sides) {
      const sign = side === 'personal' ? -1 : 1;
      c.globalAlpha = active && active !== side ? 0.26 : 1;
      for (let i = -77; i <= 77; i++) {
        c.beginPath();
        for (let j = 0; j <= 150; j++) c.lineTo(...line(j / 150, i, sign));
        c.strokeStyle = i % 10 === 0 ? '#ffafdaa3' : '#ff339835';
        c.lineWidth = active === side ? 1.3 : 0.8;
        c.stroke();
      }
      for (let i = 1; i < 1000; i++) {
        const [x, y] = line((i * 0.618034) % 1, (i % 159) - 79, sign);
        const d = i % 5 === 0 ? 2 : 1;
        c.fillStyle = i % 3 ? '#ff308d9a' : '#ffb7dbb3';
        c.fillRect(x + cos(i) * 13, y + sin(i * 2) * h * (i % 79) * 0.003, d, d);
      }
    }
    c.globalAlpha = 1;
    c.translate(w / 2, h / 2);
    for (const radius of [1.23, 1.48, 1.82]) {
      c.beginPath();
      c.arc(0, 0, r * radius, 0, 2 * PI);
      c.strokeStyle = '#ff7abc34';
      c.lineWidth = 0.85;
      c.stroke();
    }
    const orb = c.createRadialGradient(-0.44 * r, -0.49 * r, 0.01 * r, 0, 0, r);
    for (const [offset, color] of [
      [0, '#fff'],
      [0.12, '#ffc7e6'],
      [0.36, '#ff67ad'],
      [0.68, '#fa005f'],
      [0.88, '#ab004b'],
      [1, '#ff89bd'],
    ])
      orb.addColorStop(offset, color);
    c.fillStyle = orb;
    c.beginPath();
    c.arc(0, 0, r, 0, 2 * PI);
    c.fill();
    c.beginPath();
    c.ellipse(0, 0, r * 0.135, r * 0.52, 0.08, 0, 2 * PI);
    c.fillStyle = '#260616';
    c.fill();
    c.beginPath();
    c.arc(-r * 0.12, -r * 0.27, r * 0.059, 0, 2 * PI);
    c.fillStyle = '#fff';
    c.fill();
    draw(0);
  }
  function draw(time) {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(field, 0, 0);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    for (const [i, side] of sides.entries()) {
      if (active && side !== active) continue;
      ctx.shadowBlur = 9;
      ctx.shadowColor = '#ff2992';
      ctx.fillStyle = '#fff4fc';
      for (let j = 0; j < 4; j++) {
        const t = 0.23 + 0.7 * ((time / 3300 + j * 0.25) % 1);
        const [x, y] = line(t, j * 32 - 48, i ? 1 : -1);
        ctx.beginPath();
        ctx.arc(x, y, active ? 2.6 : 1.8, 0, PI * 2);
        ctx.fill();
      }
      ctx.shadowBlur = 0;
    }
  }
  function animate(time) {
    draw(time);
    frame = requestAnimationFrame(animate);
  }
  function play() {
    cancelAnimationFrame(frame);
    if (visible && !motion.matches && !document.hidden) frame = requestAnimationFrame(animate);
  }
  new ResizeObserver(render).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    play();
  }).observe(canvas);
  motion.addEventListener('change', play);
  document.addEventListener('visibilitychange', play);
  return (type) => {
    if (type !== active) {
      active = type;
      render();
    }
  };
}

function initChoice(section) {
  const n = +section.dataset.design;
  if (n === 4) initPrices(section);
  const highlight =
    n === 5
      ? initSign(section)
      : n === 3
        ? initRoutes(section)
        : n >= 6
          ? initCollection(section, n)
          : null;
  const buttons = all('[data-pick]', section);
  const reset = () => highlight?.(section.dataset.selected);
  for (const b of buttons) {
    if (highlight) {
      b.addEventListener('pointerenter', () => highlight(b.dataset.pick));
      b.addEventListener('pointerleave', reset);
      b.addEventListener('focus', () => highlight(b.dataset.pick));
      b.addEventListener('blur', reset);
    }
    if (gallery)
      b.onclick = () => {
        const size = $('[data-count][aria-pressed=true]', section)?.dataset.count;
        const target = new URLSearchParams({ pool: b.dataset.pick });
        if (size) target.set('size', size);
        if (section.dataset.people) target.set('people', section.dataset.people);
        location.href = pad(n) + '.html?' + target;
      };
  }
  return reset;
}

function initGallery() {
  $('#theme').onclick = () => {
    const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem('tmc-theme', theme);
    } catch {}
  };
  for (const item of all('.branch-pick')) initChoice(item);
  const tabs = all('.review-list a');
  const blocks = all('.gallery-item');
  const mark = () => {
    const index =
      scrollY + innerHeight >= document.documentElement.scrollHeight - 1
        ? blocks.length - 1
        : blocks.findLastIndex((el) => el.getBoundingClientRect().top <= innerHeight * 0.45);
    tabs.forEach((link, i) => link.toggleAttribute('data-current', i === index));
  };
  addEventListener('scroll', mark, { passive: true });
  mark();
}

function initPage() {
  const nav = $('.review');
  const fork = $('.branch-pick');
  const dock = $('.path-dock');
  const team = $('.compute-team'),
    office = $('.compute-office');
  const personal = $('[data-estimate]'),
    pricing = $('#pricing');
  const org = [team, office],
    mine = [$('#calculator'), $('#electricity')];
  const download = $('#download'),
    faq = $('#faq');
  const state = initChoice(fork);
  const preview = nav.hasAttribute('data-room-motion');
  const header = $('.tmc-header-shell');
  const desktop = matchMedia('(min-width: 761px)');
  const params = new URLSearchParams(location.search);
  const langLinks = all('[data-language-option]');
  const urls = langLinks.map((link) => link.getAttribute('href'));
  const isOrg = () => fork.dataset.selected === 'organization';
  const setIndex = (el, n) => {
    const tag = $('.section-index', el);
    tag.textContent = (n ? pad(n) + ' / ' : '') + tag.textContent.replace(/^\d+ \/ /, '');
  };
  $('#applications').after(nav, fork, team, office, personal, pricing);
  setIndex($('#applications'), 4);
  setIndex(team);
  setIndex(pricing, 6);
  setIndex(download, 6);
  setIndex(faq, 7);
  $('.compute-pricing__controls').style.justifyContent = 'flex-end';
  team.hidden = office.hidden = personal.hidden = pricing.hidden = true;
  const top = () => Math.max(12, header.getBoundingClientRect().bottom + 12);
  function measure() {
    document.documentElement.style.setProperty('--choice-clearance', top() + 'px');
  }
  new ResizeObserver(measure).observe(header);
  measure();
  const overhead = () =>
    top() +
    (preview ? nav.offsetHeight + 10 : 0) +
    (!dock.hidden && dock.classList.contains('dock-2') && desktop.matches ? dock.offsetHeight + 12 : 0);
  const offsetFor = (el) => {
    // In the transition preview the toolbar stays pinned. The room is the
    // reliable scroll anchor even when the reader is further down the page.
    if (preview && el === nav) {
      return Math.round(
        fork.getBoundingClientRect().top +
          scrollY -
          top() -
          nav.offsetHeight -
          parseFloat(getComputedStyle(nav).marginBottom),
      );
    }
    return Math.round(el.getBoundingClientRect().top + scrollY - overhead() - 10);
  };
  const align = (el, focus = false) => {
    window.scrollTo({ top: offsetFor(el), behavior: 'instant' });
    if (focus) {
      el.tabIndex = -1;
      el.focus({ preventScroll: true });
    }
  };
  function stage() {
    const point = overhead() + Math.min(230, innerHeight * 0.28);
    const candidates = [...(isOrg() ? org : mine), pricing];
    if (pricing.hidden || download.getBoundingClientRect().top <= point) return 0;
    return Math.max(
      0,
      candidates.findLastIndex((el) => el.getBoundingClientRect().top <= point),
    );
  }
  function showBranch(type, step = 0) {
    if (type) {
      fork.dataset.selected = dock.dataset.selected = type;
    } else {
      delete fork.dataset.selected;
      delete dock.dataset.selected;
    }
    team.hidden = office.hidden = !isOrg();
    personal.hidden = type !== 'personal';
    setIndex(download, type ? 7 : 6);
    setIndex(faq, type ? 8 : 7);
    pricing.hidden = dock.hidden = !type;
    document.body.classList.toggle('selected-path', !!type);
    if (type) $('[data-compute]').dispatchEvent(new CustomEvent('compute:pool', { detail: type }));
    for (const button of all('[data-pick],[data-switch]')) {
      button.setAttribute(
        'aria-pressed',
        String((button.dataset.pick || button.dataset.switch) === type),
      );
    }
    langLinks.forEach((link, i) => {
      link.href = urls[i] + (type ? '?pool=' + type : '');
    });
    state();
    if (!type) return nav;
    return step === 2 ? pricing : (isOrg() ? org : mine)[step];
  }
  const transitions = preview
    ? initRoomMotion({ nav, fork, dock, download, showBranch, offsetFor, align, langLinks })
    : null;
  function select(type, step = 0, focus = false) {
    transitions?.stop();
    const target = showBranch(type, step);
    transitions?.update();
    align(target, focus);
    return target;
  }
  for (const b of all('[data-pick]'))
    b.onclick = () => {
      if (transitions && !fork.dataset.selected) transitions.open(b.dataset.pick);
      else select(b.dataset.pick, 0, true);
    };
  for (const b of all('[data-switch]'))
    b.onclick = () => {
      if (b.dataset.switch !== fork.dataset.selected) select(b.dataset.switch, stage());
      else align(isOrg() ? team : mine[0]);
    };
  const swap = $('[data-swap]');
  if (swap) swap.onclick = () => select(isOrg() ? 'personal' : 'organization', stage());
  $('.dock-return').onclick = () => {
    transitions?.stop();
    align(nav);
    $('[aria-pressed=true][data-pick]', fork).focus({ preventScroll: true });
  };
  const price = $('.dock-price');
  if (price) price.onclick = () => align(pricing, true);
  $('.compute-cost__owned a').onclick = (e) => {
    e.preventDefault();
    if (pricing.hidden) {
      align(nav);
      $('[data-pick]', fork).focus({ preventScroll: true });
    } else align(pricing, true);
  };
  const start = params.get('pool');
  const size = params.get('size');
  if (['2', '7', '12'].includes(size)) $(`[data-count="${size}"]`, fork)?.click();
  const target = ['personal', 'organization'].includes(start) ? select(start) : nav;
  if (!location.hash) {
    align(target);
    // Correct late font metrics without pulling the reader back after input.
    let moved = false;
    for (const e of ['pointerdown', 'wheel', 'keydown', 'touchstart'])
      addEventListener(e, () => (moved = true), { once: true, passive: true });
    document.fonts.ready.then(() =>
      requestAnimationFrame(() => {
        if (!moved) align(target);
      }),
    );
  }
}

if (gallery) initGallery();
else initPage();

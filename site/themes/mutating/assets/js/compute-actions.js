import { decimalReader } from "./compute-numbers.js";
import { estimateActions } from "./compute-actions-prices.js";

function actionFormatter(locale, copy, rates) {
  const number = new Intl.NumberFormat(locale, { maximumFractionDigits: 4 });
  const plural = new Intl.PluralRules(locale);
  const money = new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const num = value => number.format(value);
  const unit = value => '$' + num(value);
  const cash = value => value === null ? '—' : Number.isInteger(value) ? unit(value) : '$' + money.format(value);
  function count(n, nouns) {
    const form = plural.select(n);
    const noun = form === 'one' ? nouns[0] : form === 'few' ? nouns[1] : nouns.at(-1);
    return num(n) + ' ' + noun;
  }

  function subscription(m) {
    if (!m.fits) return copy.unavailable;
    if (!m.devices) return copy.none;
    if (!m.bundle) return count(m.devices, copy.device) + ' × ' + cash(rates.organization);
    const { size, price, extra } = m.bundle;
    const base = price ? copy.bundle.replace('%s', size) + ' (' + cash(price) + ')' : copy.free.replace('%s', size);
    return extra ? base + ' + ' + num(extra) + ' × ' + cash(rates.extra) : base;
  }

  function comparison(state, m) {
    if (!m.fits || !state.minutes) return copy.example;
    // Keep the reference example tied to the published rate even when
    // the visitor is using a different local price in the calculator.
    const example = state.kwh === rates.kwh ? m : estimateActions({ ...state, kwh: rates.kwh }, rates);
    const saved = example.savings('git');
    if (!saved) return copy.same;
    return (saved > 0 ? copy.cheaper : copy.dearer).replace('%s', cash(Math.abs(saved)));
  }

  function format(state, m) {
    const minutes = num(state.minutes);
    const runners = count(m.runners, copy.runner) + ' 24/7';
    const devices = m.fits ? count(m.devices, copy.device) : copy.unavailable;
    const pool = m.fits ? devices + ' Compute' : copy.unavailable;
    const pc = count(m.runners, copy.pc);
    const term = state.months + ' ' + copy.month;
    const vm = count(m.runners, copy.vm);
    const load = devices + ' × ' + num(m.perDevice) + ' = ' + num(m.devices * m.perDevice);
    const values = {
      minutes, runners, pool, percent: state.availability + '%',
      runnerMinutes: num(rates.runnerMinutes), perDevice: num(m.perDevice),
      poolFormula: !state.minutes ? copy.none : m.fits ? minutes + ' ÷ ' + num(m.perDevice) : copy.unavailable,
      loadResult: !m.fits ? copy.busy : !state.minutes ? copy.empty : copy.capacity.replace('%s', load),
      gitResources: minutes + ' ' + copy.min,
      rentResources: vm + (state.rent === rates.rent ? ' · AWS' : ' · Linux'),
      buyResources: pc + ' · ' + term, computeResources: devices,
      pc, vm, months: state.months, period: copy.period.replace('%s', term),
      buyUnit: cash(state.buy), rentUnit: cash(state.rent), hardware: cash(m.hardware),
      amortized: cash(m.amortized), gross: cash(m.gross), credit: cash(m.credit), hostedRate: unit(rates.hosted),
      hours: num(m.hours), extra: num(m.extra), watts: num(state.watts), idle: num(state.idle),
      kwh: num(m.kwh), rate: unit(state.kwh), power: cash(m.power),
      idleHours: num(m.idleHours), pcKwh: num(m.pcKwh), pcPower: cash(m.pcPower),
      bundle: subscription(m), monthly: cash(m.monthly), bonaire: unit(rates.kwh),
      comparison: comparison(state, m),
      powerRule: state.off ? copy.full : copy.extra,
      status: [minutes + ' ' + copy.min + ' CI', runners, pool, cash(m.cost.compute)].join(' · '),
    };
    for (const key of Object.keys(m.cost)) {
      values[key] = cash(m.cost[key]);
      values[key + 'Total'] = cash(m.total[key]);
      if (key === 'compute') continue;
      const delta = m.savings(key);
      values[key + 'Benefit'] = !m.fits ? copy.shortage : !delta ? copy.equal : delta > 0 ? copy.savings : copy.more;
      values[key + 'Saving'] = cash(delta === null ? null : Math.abs(delta));
    }
    return values;
  }
  return { format, deviceCount: n => count(n, copy.device) };
}

// A sample day runs from noon to noon to show the overnight peak in one piece.
// The time picker is independent of the calculator's monthly idle fraction.
function initIdleExample(dialog, deviceCount) {
  const chart = dialog.querySelector('.compute-idle');
  const slider = chart.querySelector('input');
  const time = chart.querySelector('[data-hour]');
  const shares = chart.querySelectorAll('[data-share]');
  const machines = chart.querySelector('[data-machines]');
  const reading = chart.querySelector('.compute-idle__reading');
  const jobs = chart.querySelector('.compute-idle__example > span');
  const idle = [
    12, 11, 10, 10, 12, 15, 20, 23, 26, 30, 36, 43,
    50, 55, 59, 60, 58, 53, 45, 32, 21, 15, 12, 12,
  ];
  const scale = chart.querySelector('svg').viewBox.baseVal.height;
  const average = idle.reduce((sum, n) => sum + n, 0) / idle.length;
  chart.querySelector('[data-average]').textContent = average + '%';
  chart.style.setProperty('--average', (100 * average / scale) + '%');

  // Smooth through the hourly samples, keeping the marker exactly on the line.
  const y = i => scale - idle[(i + 24) % 24];
  const tangent = i => (y(i + 1) - y(i - 1)) / 6;
  let path = 'M0 ' + y(0);
  for (let i = 0; i < 24; i++) {
    const x = i * 10;
    path += ` C${x + 10 / 3} ${y(i) + tangent(i)} ${x + 20 / 3} ${y(i + 1) - tangent(i + 1)} ${x + 10} ${y(i + 1)}`;
  }
  chart.querySelector('[data-curve]').setAttribute('d', path);
  chart.querySelector('[data-area]').setAttribute('d', `${path} V${scale} H0 Z`);

  function update() {
    const i = slider.valueAsNumber;
    const fraction = idle[i % 24];
    const hour = (12 + i) % 24;
    time.textContent = String(hour).padStart(2, '0') + ':00';
    for (const share of shares) share.textContent = fraction + '%';
    machines.textContent = deviceCount(Math.ceil(2 * 100 / fraction));
    chart.style.setProperty('--hour', (100 * i / 24) + '%');
    chart.style.setProperty('--available', (100 * fraction / scale) + '%');
    slider.setAttribute('aria-valuetext', reading.textContent.trim() + '. ' + jobs.textContent + ' — ' + machines.textContent);
  }
  slider.addEventListener('input', update);
  return () => {
    slider.value = slider.defaultValue;
    update();
  };
}

// Native dialog focus and Escape handling are independent of the card flipper.
function initDetails(dialog) {
  const pages = dialog.querySelectorAll('[data-view]');
  const back = dialog.querySelector('[data-back]');
  const index = dialog.querySelector('[data-open="all"]');
  const scroll = dialog.querySelector('.compute-actions__scroll');
  const stack = [];

  function show(name) {
    if (stack.at(-1) !== name) stack.push(name);
    for (const page of pages) {
      page.hidden = page.dataset.view !== name;
      if (!page.hidden) dialog.setAttribute('aria-label', page.querySelector('h4').textContent);
    }
    index.hidden = name === 'all';
    back.hidden = stack.length < 2;
    if (!dialog.open) dialog.showModal();
    scroll.scrollTop = 0;
    scroll.focus({ preventScroll: true });
  }

  back.addEventListener('click', () => {
    stack.pop();
    show(stack.at(-1));
  });
  dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { stack.length = 0; });
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  });
  return show;
}

export function initComputeActions(root, motion, locale, updateRangeProgress) {
  const card = root.querySelector('.compute-actions');
  if (!card) return;
  const dialog = document.querySelector('.compute-actions-dialog');
  const show = initDetails(dialog);
  const all = selector => [...card.querySelectorAll(selector), ...dialog.querySelectorAll(selector)];
  const results = all('[data-result]');
  const fields = all('[data-input]');
  const modes = all('[data-mode]');
  const offers = dialog.querySelectorAll('[data-offer]');
  const restore = dialog.querySelector('[data-restore-rate]');
  const idleSubtraction = dialog.querySelector('[data-idle-subtraction]');
  const rates = JSON.parse(card.dataset.rates);
  const defaults = { pool: 'personal', plan: 'free', months: 24 };
  for (const field of fields) {
    defaults[field.dataset.input] = field.type === 'checkbox' ? field.defaultChecked : Number(field.defaultValue);
  }
  const inputs = { ...defaults };
  const { format, deviceCount } = actionFormatter(locale, JSON.parse(card.dataset.messages), rates);
  const resetExample = initIdleExample(dialog, deviceCount);
  resetExample();
  let previous;

  function flash(selector) {
    for (const item of card.querySelectorAll(selector)) {
      item.animate([{ opacity: .42 }, { opacity: 1 }], { duration: 200, easing: 'ease-out' });
    }
  }

  function render(origin) {
    // A partial entry such as the 3 in 30 W must not overwrite the idle reading.
    const state = { ...inputs, idle: Math.min(inputs.idle, inputs.watts) };
    const model = estimateActions(state, rates);
    const values = format(state, model);
    for (const label of results) {
      const value = String(values[label.dataset.result]);
      if (label.textContent !== value) label.textContent = value;
    }
    for (const button of modes) {
      const active = String(state[button.dataset.mode]) === button.dataset.value;
      button.setAttribute('aria-pressed', String(active));
    }
    for (const offer of offers) offer.hidden = offer.dataset.offer !== state.pool;
    restore.hidden = state.kwh === rates.kwh;
    idleSubtraction.hidden = state.off;
    for (const field of fields) {
      const key = field.dataset.input;
      if (key === 'idle') field.max = state.watts;
      if (field !== origin) {
        field.setCustomValidity('');
        if (field.type === 'checkbox') field.checked = state[key];
        else field.value = state[key];
      }
      if (field.type === 'range') {
        updateRangeProgress(field);
        field.setAttribute('aria-valuetext', key === 'minutes' ? values.status : values.percent + ' · ' + values.pool);
      }
    }
    if (previous && !motion.matches && !dialog.open) {
      if (previous.runners !== model.runners) flash('[data-result="runners"], [data-result="rent"], [data-result="buy"]');
      if (previous.devices !== model.devices) flash('[data-result="pool"], [data-result="compute"]');
    }
    previous = model;
  }

  for (const field of fields) {
    const key = field.dataset.input;
    const read = field.inputMode === 'decimal' ? decimalReader(field) : () => field.valueAsNumber;
    let committed = inputs[key];
    field.addEventListener('input', () => {
      if (field.type === 'checkbox') inputs[key] = field.checked;
      else {
        const value = read();
        // Never price a truncated prefix if the final number is out of range.
        inputs[key] = field.validity.valid && Number.isFinite(value) ? value : committed;
        if (field.validity.rangeOverflow) field.reportValidity();
      }
      render(field);
    });
    if (field.type === 'range' || field.type === 'checkbox') continue;
    field.addEventListener('focus', () => {
      committed = inputs[key];
      if (key === 'minutes') field.select();
    });
    if (key === 'minutes') {
      // WebKit otherwise collapses the focus selection at the end of the first tap.
      let firstClick;
      field.addEventListener('mousedown', () => { firstClick = document.activeElement !== field; });
      field.addEventListener('mouseup', event => {
        if (firstClick) event.preventDefault();
      });
    }
    field.addEventListener('blur', () => render());
    field.addEventListener('keydown', event => {
      if (event.key === 'Enter' && field.reportValidity()) field.blur();
    });
  }
  for (const button of modes) {
    const { mode, value } = button.dataset;
    button.addEventListener('click', () => {
      inputs[mode] = typeof defaults[mode] === 'number' ? Number(value) : value;
      render();
    });
  }
  for (const button of all('[data-open]')) {
    button.addEventListener('click', () => show(button.dataset.open));
  }
  restore.addEventListener('click', () => {
    inputs.kwh = rates.kwh;
    render();
    dialog.querySelector('[data-input="kwh"]').focus();
  });
  dialog.querySelector('[data-reset]').addEventListener('click', () => {
    Object.assign(inputs, defaults);
    resetExample();
    render();
  });
  render();
}

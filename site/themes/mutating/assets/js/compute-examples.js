import { initStudio } from './compute-studio.js';

function initResources(section, motion) {
  const help = section.querySelector('[aria-controls="control-guide"]');
  const guide = section.querySelector('dialog');
  help.addEventListener('click', () => guide.showModal());
  help.hidden = false;
  initStudio(section, motion);
}

function initOffice(office, updateRangeProgress) {
  const hour = office.querySelector('input');
  const windows = office.querySelectorAll('.compute-office__windows span');
  const tasks = office.querySelectorAll('[data-office-task]');
  const available = [42, 18, 6, 8, 20, 32, 24, 10, 12, 16, 28, 38, 46, 54, 56, 59];

  function updateOffice() {
    const free = available[hour.valueAsNumber - Number(hour.min)];
    updateRangeProgress(hour);
    const time = hour.value.padStart(2, '0') + ':00';
    office.querySelector('[data-office-time]').textContent = time;
    hour.setAttribute('aria-valuetext', time);
    office.querySelector('output').textContent = `${free} / ${windows.length}`;
    const level = free < 20 ? 'busy' : free < 40 ? 'break' : 'quiet';
    tasks.forEach(task => task.setAttribute('aria-hidden', String(task.dataset.officeTask !== level)));
    // A fixed permutation keeps the same windows lit as capacity grows.
    windows.forEach((pane, i) => pane.classList.toggle('is-lit', (i * 17) % windows.length < free));
  }

  hour.addEventListener('input', updateOffice);
  updateOffice();
}

function initEstimate(estimate, locale) {
  const plans = estimate.querySelectorAll('[data-devices]');
  const seeds = estimate.querySelectorAll('.compute-ledger__seeds span');
  const unit = Number(estimate.dataset.unit);
  const free = Number(plans[0].dataset.devices);
  const whole = new Intl.NumberFormat(locale);
  const fraction = new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const money = value => '$' + (Number.isInteger(value) ? whole : fraction).format(value);

  function select(plan) {
    const count = Number(plan.dataset.devices);
    const fee = Number(plan.dataset.fee);
    const extra = count - free;
    const subtotal = extra * unit;
    const discount = subtotal - fee;
    plans.forEach(button => button.setAttribute('aria-pressed', String(button === plan)));
    seeds.forEach((seed, i) => seed.classList.toggle('is-lit', i < count));
    estimate.querySelector('.compute-receipt h3').textContent = plan.textContent;
    estimate.querySelector('[data-extra-count]').textContent = `${extra} × ${money(unit)}`;
    estimate.querySelector('[data-subtotal]').textContent = money(subtotal);
    estimate.querySelector('[data-discount]').textContent = (discount ? '−' : '') + money(discount);
    estimate.querySelector('[data-fee-total]').textContent = money(fee);
  }

  plans.forEach(button => button.addEventListener('click', () => select(button)));
  select(estimate.querySelector('[aria-pressed="true"]'));
}

export function initComputeExamples(root, locale, updateRangeProgress, motion) {
  initResources(root.querySelector('[data-resource-demo]'), motion);
  initOffice(root.querySelector('.compute-office'), updateRangeProgress);
  initEstimate(root.querySelector('#calculator'), locale);
}

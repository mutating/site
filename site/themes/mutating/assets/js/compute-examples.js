import { cents, decimalReader } from "./compute-numbers.js";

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

function initEstimate(root, locale) {
  const estimate = root.querySelector('#calculator');
  const plans = estimate.querySelectorAll('[data-devices]');
  const seeds = estimate.querySelectorAll('.compute-ledger__seeds span');
  const power = root.querySelector('[data-power-fields]');
  const usage = power.querySelector('#compute-kwh');
  const rate = power.querySelector('#compute-rate');
  const total = power.querySelector('output');
  const label = power.querySelector('[data-personal-label]');
  const powerOnly = label.textContent;
  const unit = Number(estimate.dataset.unit);
  const free = Number(plans[0].dataset.devices);
  const whole = new Intl.NumberFormat(locale);
  const fraction = new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const money = value => '$' + (Number.isInteger(value) ? whole : fraction).format(value);

  const readUsage = decimalReader(usage);
  const readRate = decimalReader(rate);

  function updatePower() {
    const bundle = estimate.hidden ? null : estimate.querySelector('[data-devices][aria-pressed="true"]');
    const fee = bundle ? Number(bundle.dataset.fee) : 0;
    const kwh = readUsage();
    const price = readRate();
    const amount = cents(fee + kwh * price);
    const valid = kwh >= 0 && price >= 0 && Number.isFinite(amount);
    label.textContent = bundle ? label.dataset.personalLabel.replace('%s', bundle.textContent) : powerOnly;
    total.classList.toggle('is-invalid', !valid);
    total.textContent = valid ? `${money(amount)} ${total.dataset.month}` : total.dataset.invalid;
  }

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
    updatePower();
  }

  plans.forEach(button => button.addEventListener('click', () => select(button)));
  root.addEventListener('compute:pool', updatePower);
  usage.addEventListener('input', updatePower);
  rate.addEventListener('input', updatePower);
  select(estimate.querySelector('[aria-pressed="true"]'));
  power.hidden = false;
}

export function initComputeExamples(root, locale, updateRangeProgress, motion) {
  initResources(root.querySelector('[data-resource-demo]'), motion);
  initOffice(root.querySelector('.compute-office'), updateRangeProgress);
  initEstimate(root, locale);
}

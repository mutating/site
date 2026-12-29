import { initComputeActions } from "./compute-actions.js";
import { initComputeChoice } from "./compute-choice.js";
import { initComputeExamples } from "./compute-examples.js";
import { initComputeGlobe } from "./compute-globe.js";
import { initComputeNetwork } from "./compute-network.js";
import { initComputePython } from "./compute-python.js";

(() => {
  const root = document.querySelector('[data-compute]');
  if (!root) return;
  const locale = document.documentElement.lang === 'ru' ? 'ru-RU' : 'en-US';
  const dollars = new Intl.NumberFormat('en-US', {
    style: 'currency', currency: 'USD', maximumFractionDigits: 2,
  });
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');

  // Keep keyboard focus clear of both the header and the floating pool switch.
  const header = document.querySelector('.tmc-header-shell');
  const dock = root.querySelector('.compute-dock');
  root.addEventListener('keydown', event => {
    if (event.key !== 'Tab') return;
    window.__tmcAnchorAlignmentInterrupted = true;
    requestAnimationFrame(() => {
      const target = document.activeElement;
      if (!target.closest('.compute-section') || target.closest('dialog')) return;
      const rect = target.getBoundingClientRect();
      const top = (header?.getBoundingClientRect().bottom || 0) + 8;
      // The dock can appear during the very scroll caused by Tab.
      const bottom = target.closest('.compute-branch') ? dock.offsetTop : innerHeight;
      // A tall room can only fit in part. Keep its label and arrow visible.
      const tallRoom = target.matches('.compute-room') && rect.height + 8 > bottom - top;
      const shift = rect.top < top && !tallRoom ? rect.top - top : Math.max(0, rect.bottom + 8 - bottom);
      if (shift) window.scrollBy({ top: shift, behavior: 'instant' });
    });
  });

  // A compact viewport can wrap the header even before the first anchor click.
  function measureHeader() {
    if (!header) return 0;
    const style = getComputedStyle(header);
    const top = Number.parseFloat(style.top) || 0;
    const clearance = style.position === 'sticky'
      ? Math.ceil(header.getBoundingClientRect().height + top + 8) : 0;
    document.documentElement.style.setProperty('--tmc-header-clearance', `${clearance}px`);
    return clearance;
  }
  root.querySelectorAll('a[href^="#"]').forEach(link => link.addEventListener('click', measureHeader));

  initComputeGlobe(root, motion);
  initComputeNetwork(root, motion, measureHeader);
  initComputeActions(root, motion, locale, updateRangeProgress);
  initComputePython(root, motion);
  initComputeExamples(root, locale, updateRangeProgress, motion);

  root.querySelectorAll('.compute-faq__summary').forEach((summary) => {
    summary.addEventListener('click', () => {
      const previousTop = summary.getBoundingClientRect().top;
      // Native accordion toggling can close a long answer above this row.
      requestAnimationFrame(() => {
        const offset = summary.getBoundingClientRect().top - previousTop;
        if (previousTop >= 0 && previousTop < window.innerHeight && Math.abs(offset) > 1) {
          window.scrollBy({ top: offset, behavior: 'instant' });
        }
      });
    });
  });

  function updateRangeProgress(input) {
    const min = Number(input.min);
    const fraction = (Number(input.value) - min) / (Number(input.max) - min);
    input.style.setProperty('--range-progress', `${fraction * 100}%`);
  }

  const pricing = root.querySelector('[data-pricing]');
  const annualHints = [...pricing.querySelectorAll('[data-annual-hint]')].map((element) => {
    const price = element.previousElementSibling.querySelector('[data-price]');
    const savings = Number(price.dataset.monthly) * 12 - Number(price.dataset.yearly);
    return {
      element,
      monthly: element.textContent,
      yearly: savings > 0
        ? pricing.dataset.yearlySavings.replace('%s', dollars.format(savings).replace(/\.00$/, ''))
        : '',
    };
  });
  const copyElements = [...pricing.querySelectorAll('[data-pricing-copy]')];
  const audienceCopy = {
    personal: Object.fromEntries(copyElements.map((element) => [
      element.dataset.pricingCopy, element.textContent,
    ])),
    organization: JSON.parse(pricing.dataset.organizationCopy),
  };
  let audience = 'personal';
  let period = 'monthly';
  function updatePricing() {
    copyElements.forEach((element) => {
      element.textContent = audienceCopy[audience][element.dataset.pricingCopy];
    });
    pricing.querySelectorAll('[data-period]').forEach((button) => {
      button.setAttribute('aria-pressed', String(button.dataset.period === period));
    });
    pricing.querySelectorAll('[data-plans]').forEach((plans) => {
      plans.hidden = plans.dataset.plans !== audience;
    });
    pricing.querySelectorAll('[data-price]').forEach((price) => {
      price.textContent = `$${price.dataset[period]}`;
      if (price.dataset.monthly !== '0') {
        price.nextElementSibling.textContent = period === 'yearly' ? pricing.dataset.year : pricing.dataset.month;
      }
    });
    annualHints.forEach(({ element, monthly, yearly }) => {
      element.textContent = period === 'yearly' ? yearly : monthly;
    });
    pricing.querySelector('[data-billing-status]').textContent = period === 'yearly'
      ? pricing.dataset.yearlyStatus : pricing.dataset.monthlyStatus;
  }
  root.addEventListener('compute:pool', ({ detail }) => {
    audience = detail;
    updatePricing();
  });
  pricing.querySelectorAll('[data-period]').forEach((button) => {
    button.addEventListener('click', () => { period = button.dataset.period; updatePricing(); });
  });
  pricing.querySelector('[data-pricing-controls]').hidden = false;
  updatePricing();
  initComputeChoice(root, motion);
})();

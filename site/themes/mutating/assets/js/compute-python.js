import { copyText } from "./clipboard.js";

export function initComputePython(root, motion) {
  for (const sdk of root.querySelectorAll('.compute-sdk')) initExample(sdk, motion);
}

function initExample(sdk, motion) {
  const targets = sdk.querySelectorAll('[data-place]');
  const steps = sdk.querySelectorAll('[data-step]');
  const plugin = sdk.querySelector('[data-mark="plugin"]');
  const feedback = sdk.querySelector('.compute-sdk__feedback');
  let copyTimer;

  function explain(step) {
    for (const button of steps) {
      button.setAttribute('aria-pressed', String(button.dataset.step === step));
    }
    for (const mark of sdk.querySelectorAll('[data-mark]')) {
      mark.classList.toggle('is-current', mark.dataset.mark === step);
    }
    for (const note of sdk.querySelectorAll('[data-help]')) {
      const { help, target } = note.dataset;
      const visible = help === step && (!target || target === sdk.dataset.mode);
      note.setAttribute('aria-hidden', String(!visible));
    }
  }

  for (const button of steps) {
    button.addEventListener('click', () => explain(button.dataset.step));
  }
  sdk.addEventListener('click', event => {
    const part = event.target.closest('[data-part], [data-mark]');
    if (part && window.getSelection().isCollapsed) explain(part.dataset.part || part.dataset.mark);
  });

  function resetCopy() {
    clearTimeout(copyTimer);
    feedback.textContent = '';
    for (const button of sdk.querySelectorAll('[data-copy]')) {
      delete button.dataset.state;
      delete button.dataset.message;
    }
  }

  for (const button of targets) {
    button.addEventListener('click', () => {
      const mode = button.dataset.place;
      if (sdk.dataset.mode === mode) return;
      sdk.dataset.mode = mode;
      for (const target of targets) target.setAttribute('aria-pressed', String(target === button));
      for (const item of sdk.querySelectorAll('[data-for]')) item.hidden = item.dataset.for !== mode;
      if (plugin) plugin.textContent = mode === 'local' ? '"directories"' : '"mutacomp"';
      resetCopy();
      explain(steps[0].dataset.step);
      if (!motion.matches) {
        for (const mark of sdk.querySelectorAll('pre:not([hidden]) .is-current')) {
          mark.animate([{ opacity: .52 }, { opacity: 1 }], 280);
        }
      }
    });
  }

  for (const button of sdk.querySelectorAll('[data-copy]')) {
    button.addEventListener('click', async () => {
      const box = button.closest('.compute-sdk__box');
      const code = box.querySelector('pre:not([hidden]) code');
      const mode = sdk.dataset.mode;
      let state = 'copied';
      try {
        await copyText(code.textContent);
      } catch {
        if (mode !== sdk.dataset.mode) return;
        window.getSelection().selectAllChildren(code);
        state = 'manual';
      }
      if (mode !== sdk.dataset.mode) return;
      resetCopy();
      button.dataset.state = state;
      button.dataset.message = sdk.dataset[state];
      feedback.textContent = sdk.dataset[state];
      copyTimer = setTimeout(resetCopy, 1800);
    });
  }
}

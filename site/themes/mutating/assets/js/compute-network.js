export function initComputeNetwork(root, motion) {
  const network = root.querySelector('.compute-network');
  const faces = network.querySelector('.compute-network__faces');
  const setup = faces.querySelector('.compute-network__setup');
  const buttons = network.querySelectorAll('.compute-network__toggle');
  let selected = null;

  function select(button, keyboard = false) {
    const previous = selected;
    selected = button === previous ? null : button;
    const face = selected ? document.getElementById(selected.getAttribute('aria-controls')) : setup;
    faces.dataset.switched = '';
    for (const item of faces.children) item.inert = item !== face;
    for (const item of buttons) item.setAttribute('aria-expanded', String(item === selected));

    // On a narrow screen the illustration sits above the list.
    const trigger = selected || previous;
    if (!selected) trigger.focus({ preventScroll: true });
    // The interactive example precedes its trigger in tab order.
    const example = face.querySelector('.compute-sdk');
    if (example && keyboard) example.querySelector('.compute-network__close').focus({ preventScroll: true });
    if (faces.getBoundingClientRect().bottom <= trigger.getBoundingClientRect().top) {
      const target = selected ? faces : trigger.closest('article');
      target.scrollIntoView({ block: example ? 'start' : 'nearest', behavior: motion.matches ? 'instant' : 'smooth' });
    }
  }

  for (const button of buttons) {
    button.disabled = false;
    button.addEventListener('click', event => select(button, event.detail === 0));
  }
  for (const close of faces.querySelectorAll('.compute-network__close')) {
    close.addEventListener('click', () => select(null));
  }
  network.addEventListener('keydown', event => {
    if (event.key === 'Escape' && selected) select(null);
  });
}

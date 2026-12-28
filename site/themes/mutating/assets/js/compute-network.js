export function initComputeNetwork(root, motion, measureHeader) {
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
    if (selected && keyboard) face.querySelector('.compute-network__close').focus({ preventScroll: true });
    // On short screens a side-by-side example can also start behind the header.
    const panel = faces.getBoundingClientRect();
    const clearance = measureHeader();
    if (keyboard || !selected || panel.top < clearance || panel.bottom <= trigger.getBoundingClientRect().top) {
      const target = selected ? faces : trigger.closest('article');
      target.scrollIntoView({ block: selected ? 'start' : 'nearest', behavior: motion.matches ? 'instant' : 'smooth' });
    }
  }

  // WebKit can leave focus on the body after a pointer click. Keep Escape
  // local to this example and let dialogs return focus to their opener.
  network.addEventListener('click', event => {
    if (document.activeElement === document.body) event.target.closest('button')?.focus({ preventScroll: true });
  }, { capture: true });

  for (const button of buttons) {
    button.disabled = false;
    button.addEventListener('click', event => select(button, event.detail === 0));
  }
  for (const close of faces.querySelectorAll('.compute-network__close')) {
    close.addEventListener('click', () => select(null));
  }
  // A direct link to an example should reveal the face the browser scrolls to.
  function followExample() {
    for (const button of buttons) {
      if (location.hash === '#' + button.getAttribute('aria-controls') && button !== selected) select(button);
    }
  }
  window.addEventListener('hashchange', followExample);
  followExample();

  network.addEventListener('keydown', event => {
    if (event.key === 'Escape' && selected) select(null);
  });
}

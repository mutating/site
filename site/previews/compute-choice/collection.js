// These interactions only decorate the two real branch buttons. Clicking either
// option, pressing Enter or tapping all use the same branch navigation.
function initCollection(section, n) {
  const buttons = all('[data-pick]', section);
  if (n === 7 || n === 12) {
    const hasKeys = n === 7;
    const canUseShortcut = (event) => {
      if (
        event.defaultPrevented ||
        event.repeat ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey
      )
        return false;
      if (event.target !== document.body && !buttons.includes(event.target)) return false;
      const rect = section.getBoundingClientRect();
      return rect.top + rect.height * 0.5 > 70 && rect.top + rect.height * 0.5 < innerHeight;
    };
    if (hasKeys) {
      document.addEventListener('keydown', (event) => {
        if ((event.key === '1' || event.key === '2') && canUseShortcut(event)) {
          event.preventDefault();
          buttons[Number(event.key) - 1].click();
        }
      });
    } else {
      const point = (type) =>
        buttons.forEach((b) =>
          b.toggleAttribute('data-cursor', b.dataset.pick === (type || 'personal')),
        );
      point();
      document.addEventListener('keydown', (event) => {
        if (!['ArrowDown', 'ArrowUp'].includes(event.key) || !canUseShortcut(event)) return;
        event.preventDefault();
        const current = buttons.findIndex((b) => b.hasAttribute('data-cursor'));
        buttons[(current + 1) % 2].focus({ preventScroll: true });
      });
      return point;
    }
  }
  if (n === 10) {
    const range = $('input', section);
    function split() {
      const share = Number(range.value);
      $('.scenes', section).style.setProperty('--seam', share + '%');
      range.setAttribute(
        'aria-valuetext',
        language === 'ru'
          ? `Личное пространство ${share}%, офис ${100 - share}%`
          : `Personal ${share}%, office ${100 - share}%`,
      );
    }
    range.addEventListener('input', split);
    split();
  }
  if (n === 13) initLead(section, buttons);
  if (n === 14) initParticipants(section, buttons);
}

function initLead(section, buttons) {
  const plug = $('.patch-plug', section);
  const panel = $('.patchbay', section);
  const wire = all('.wire path', panel);
  const clamp = (v, floor, ceiling) => Math.min(Math.max(floor, v), ceiling);
  let pointer = null;
  function draw() {
    const { width: w, height: h, left, top } = panel.getBoundingClientRect();
    const box = plug.getBoundingClientRect();
    const x = box.left - left + box.width * (pointer === null ? 0.42 : 0.5);
    const y = box.top - top + box.height * (pointer === null ? 0.89 : 0.94);
    // Route the live lead through the gap between the two labels.
    const d =
      pointer !== null
        ? `M${x} ${y} C${x} ${y + 0.1 * h},${w * 0.5} ${y},${w * 0.5} ${y + 0.14 * h} S${w * 0.34} ${h * 0.93},${w * 0.34} ${h * 1.12}`
        : `M${x} ${y} C${x} ${h * 1.05},${w * 0.34} ${Math.max(h * 0.74, y)},${w * 0.34} ${h * 1.12}`;
    wire.forEach((path, i) => {
      path.setAttribute('d', d);
      path.setAttribute('stroke-width', clamp(w * 0.015, 10, 23) * [1, 0.84, 0.22][i]);
    });
  }
  new ResizeObserver(draw).observe(panel);
  function move(event) {
    const box = panel.getBoundingClientRect();
    const x = clamp(event.clientX - box.left, 0, box.width);
    const y = clamp(event.clientY - box.top, 0, box.height);
    plug.style.left = x + 'px';
    plug.style.top = y + 'px';
    draw();
    let target;
    for (const button of buttons) {
      const area = button.getBoundingClientRect();
      const match =
        event.clientX >= area.left &&
        event.clientX <= area.right &&
        event.clientY >= area.top - 15 &&
        event.clientY <= area.bottom;
      button.toggleAttribute('data-target', match);
      if (match) target = button;
    }
    return target;
  }
  function reset() {
    pointer = null;
    buttons.forEach((b) => b.removeAttribute('data-target'));
    plug.classList.remove('dragging');
    plug.style.removeProperty('top');
    plug.style.removeProperty('left');
    draw();
  }
  plug.addEventListener('pointerdown', (event) => {
    if (pointer !== null || event.button !== 0) return;
    event.preventDefault();
    pointer = event.pointerId;
    plug.setPointerCapture(pointer);
    plug.classList.add('dragging');
    move(event);
  });
  plug.addEventListener('pointermove', (event) => {
    if (event.pointerId === pointer) move(event);
  });
  plug.addEventListener('pointerup', (event) => {
    if (event.pointerId !== pointer) return;
    const target = move(event);
    reset();
    target?.click();
  });
  plug.addEventListener('lostpointercapture', (event) => {
    if (pointer === event.pointerId) reset();
  });
}

function initParticipants(section, buttons) {
  const count = $('output', section);
  const heads = all('.crew i', section);
  const controls = all('[data-delta]', section);
  const ru = language === 'ru';
  const urlCount = Number(new URLSearchParams(location.search).get('people'));
  let people = Number.isInteger(urlCount) && urlCount >= 1 && urlCount <= 5 ? urlCount : 3;
  function render() {
    const solo = people === 1;
    section.dataset.people = people;
    count.textContent = ru
      ? ['1 человек', '2 человека', '3 человека', '4 человека', '5+ человек'][people - 1]
      : ['1 person', '2 people', '3 people', '4 people', '5+ people'][people - 1];
    $('.group-advice', section).textContent = ru
      ? solo
        ? 'В личном пуле доступ только у вас.'
        : 'В пуле организации можно работать вместе.'
      : solo
        ? 'Only you can use a personal pool.'
        : 'Share an organization pool with your team.';
    controls[0].disabled = solo;
    controls[1].disabled = people === 5;
    buttons.forEach((b, i) => b.toggleAttribute('data-recommended', i === (solo ? 0 : 1)));
    heads.forEach((dot, i) => {
      const dir = i % 2 === 0 ? -1 : 1;
      const step = Math.ceil(i / 2);
      const shift = people % 2 === 0 ? -0.5 : 0;
      const scale = 1.17 - people * 0.065;
      dot.style.setProperty('--order', i);
      dot.style.setProperty('--tilt', dir * step * 8 - 4 + 'deg');
      dot.style.translate =
        (dir * step + shift) * 73 * scale + '% ' + (i === 0 ? -3 : i % 2 ? 7 : -10) + '%';
      dot.style.scale = String(scale * (i === 0 ? 1.08 : 0.97));
      dot.toggleAttribute('data-away', i >= people);
    });
  }
  controls.forEach((control) =>
    control.addEventListener('click', () => {
      people = Math.max(1, Math.min(people + Number(control.dataset.delta), 5));
      render();
    }),
  );
  render();
}

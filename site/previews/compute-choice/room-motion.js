// Only this prototype exposes playback controls. All ten transitions reveal
// real sections in the same document, with their live inputs and event handlers.
function initRoomMotion({ nav, fork, dock, download, showBranch, offsetFor, align, langLinks }) {
  const tabs = all('[data-look]', nav);
  const menu = $('select', nav);
  const speed = $('[data-speed]', nav);
  const replay = $('[data-repeat]', nav);
  const reset = $('[data-reset]', nav);
  const ru = language === 'ru';
  const link = new URL(location.href);
  const durations = [960, 1120, 1280, 1200, 1370, 1030, 1420, 1330, 1350, 1460];
  let number = Number(link.searchParams.get('v'));
  if (!Number.isInteger(number) || number < 1 || number > tabs.length) number = 1;
  let rate = motion.matches ? 0 : 1;
  let playing, pending, lastType;
  function update() {
    const current = tabs[number - 1];
    for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab === current));
    menu.value = String(number);
    $('.fx-name', nav).textContent = current.dataset.name;
    if (fork.dataset.selected) lastType = fork.dataset.selected;
    replay.disabled = reset.disabled = !lastType;
    speed.textContent = rate === 1 ? '1×' : rate === 0.5 ? (ru ? '0,5×' : '0.5×') : ru ? 'Выкл.' : 'Off';
    for (const a of langLinks) {
      const other = new URL(a.href);
      other.searchParams.set('v', number);
      a.href = other;
    }
    // Reloading the link should let the reviewer try the first choice again.
    link.searchParams.set('v', number);
    link.searchParams.delete('pool');
    try {
      history.replaceState(history.state, '', link);
    } catch {
      /* some file: viewers disallow it */
    }
  }
  function stop() {
    clearTimeout(pending);
    pending = null;
    if (!playing) return;
    cancelAnimationFrame(playing.frame);
    playing.cleanup();
    playing = null;
    nav.style.removeProperty('--progress');
    nav.removeAttribute('data-playing');
    document.body.classList.remove('branch-opening');
  }
  function open(type, focus = true) {
    stop();
    const from = scrollY;
    const previous = download.getBoundingClientRect().top + scrollY;
    const label = $('.section-index', download);
    const before = label.textContent;
    const target = showBranch(type);
    update();
    if (!rate || !window.requestAnimationFrame) {
      align(target, focus);
      return;
    }
    document.body.classList.add('branch-opening');
    nav.dataset.playing = 'true';
    const to = offsetFor(target);
    const button = $('[data-pick="' + type + '"]', fork);
    const art = createRoomTransition({
      number,
      target,
      button,
      dock,
      download,
      previous,
      side: type === 'personal' ? -1 : 1,
      next: type === 'personal' ? $('#electricity') : $('#office'),
    });
    // Keep the old section number while the download heading moves away.
    const after = label.textContent;
    label.textContent = before;
    const job = {
      draw: art.draw,
      cleanup() {
        art.cleanup();
        label.textContent = after;
      },
      frame: 0,
    };
    playing = job;
    const duration = durations[number - 1];
    let last,
      elapsed = 0;
    function render(p) {
      const phase = Math.min(1, Math.max(0, (p - 0.075) / 0.9));
      // Keep the arrow on screen while it feeds the light and the spheres.
      // Otherwise expose the leading edge early, even on a short laptop.
      const lead = number === 7 || number === 10 ? 0 : 0.4;
      const u = phase + lead * phase * (1 - phase);
      const scroll = u * u * (3 - 2 * u);
      window.scrollTo({ top: Math.round(from + (to - from) * scroll), behavior: 'instant' });
      nav.style.setProperty('--progress', p);
      job.draw(p);
    }
    function tick(now) {
      if (playing !== job) return;
      if (last !== undefined) elapsed += (now - last) * rate;
      last = now;
      if (elapsed >= duration) {
        stop();
        align(target, focus);
      } else {
        render(elapsed / duration);
        job.frame = requestAnimationFrame(tick);
      }
    }
    render(0);
    job.frame = requestAnimationFrame(tick);
  }
  function rewind() {
    stop();
    showBranch(null);
    update();
    align(nav);
  }
  function repeat() {
    if (!lastType) return;
    if (!rate) {
      rate = 1;
      update();
    }
    rewind();
    // Leave the unchosen frame on screen long enough to see the arrow turn.
    pending = setTimeout(() => open(lastType, false), 340);
  }
  function change(n) {
    number = n;
    // Choosing an effect only prepares the room. Replay is always explicit.
    rewind();
  }
  tabs.forEach((tab) => (tab.onclick = () => change(Number(tab.dataset.look))));
  menu.onchange = () => change(Number(menu.value));
  replay.onclick = repeat;
  reset.onclick = () => {
    lastType = null;
    rewind();
  };
  speed.onclick = () => {
    rate = rate === 1 ? 0.5 : rate === 0 ? 1 : motion.matches ? 0 : 1;
    if (!rate && playing) stop();
    update();
  };
  motion.addEventListener('change', () => {
    stop();
    rate = motion.matches ? 0 : 1;
    update();
  });
  // Scrolling, clicking a control in the new block, and switching audience
  // must take precedence over the animation, including during a replay.
  window.addEventListener('wheel', stop, { passive: true });
  window.addEventListener('touchmove', stop, { passive: true });
  document.addEventListener(
    'pointerdown',
    (event) => {
      if (!nav.contains(event.target)) stop();
    },
    { passive: true },
  );
  document.addEventListener('keydown', (event) => {
    if (
      ['Escape', 'PageDown', 'PageUp', 'Home', 'End', 'ArrowUp', 'ArrowDown', 'Tab', ' '].includes(
        event.key,
      )
    )
      stop();
  });
  let lastWidth = innerWidth;
  window.addEventListener('resize', () => {
    if (lastWidth !== innerWidth) stop();
    lastWidth = innerWidth;
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stop();
  });
  update();
  return { open, stop, update };
}

function createRoomTransition({ number, target, button, dock, download, previous, side, next }) {
  const clamp = (x) => Math.min(1, Math.max(0, x));
  const part = (p, start, end) => clamp((p - start) / (end - start));
  const smooth = (x) => x * x * (3 - 2 * x);
  const out = (x) => 1 - (1 - x) ** 3;
  const spring = (x) => 1 + (x - 1) ** 2 * (2.25 * (x - 1) + 1.25);
  const px = (n) => n.toFixed(2) + 'px';
  const percent = (n) => (n * 100).toFixed(2) + '%';
  const shift = (x, y) => 'translate3d(' + px(x) + ',' + px(y) + ',0)';
  const place = (el, x, y, w, h) =>
    Object.assign(el.style, { left: px(x), top: px(y), width: px(w), height: px(h) });
  const saved = new Map();
  function save(node) {
    if (!saved.has(node)) saved.set(node, node.getAttribute('style'));
    return node.style;
  }
  const arrow = $('.pick-arrow', button);
  const page = target.getBoundingClientRect();
  const tip = arrow.getBoundingClientRect();
  const w = page.width,
    h = page.height;
  const x = tip.left + tip.width * 0.5 - page.left;
  const y = tip.top + tip.height * 0.5 - page.top;
  const edge = Math.min(32, w * 0.055);
  // Keep the front of the reveal visible longer on narrow, tall panels.
  const extent = (a) => h * a - (h - Math.min(h, innerHeight * 0.72)) * a * (1 - a);
  const oldY = previous - (download.getBoundingClientRect().top + scrollY);
  const content = save(target),
    lower = save(next),
    old = save(download),
    bar = save(dock),
    direction = save(arrow);
  // Clip anything travelling past the viewport, not the space above the panel.
  const layer = document.createElement('div');
  layer.className = 'open-viewport';
  layer.setAttribute('aria-hidden', 'true');
  layer.style.top = px(page.top + scrollY);
  const box = document.createElement('div');
  box.className = 'open-art';
  place(box, page.left + scrollX, 0, w, h);
  layer.append(box);
  document.body.append(layer);
  function element(name) {
    const el = document.createElement('div');
    el.className = name;
    box.append(el);
    return el;
  }
  function svg(markup) {
    const canvas = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    canvas.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    canvas.innerHTML = markup;
    box.append(canvas);
    return canvas;
  }
  function clip(top, right, bottom, left, radius = edge) {
    content.clipPath =
      'inset(' + [top, right, bottom, left].map(px).join(' ') + ' round ' + px(radius) + ')';
  }
  function ring() {
    const rim = element('portal');
    return (l, t, width, height, radius, opacity) => {
      place(rim, l, t, width, height);
      rim.style.borderRadius = px(radius);
      rim.style.opacity = opacity;
    };
  }
  content.willChange = 'transform,opacity,clip-path';
  old.pointerEvents = 'none';
  old.position = 'relative';
  old.zIndex = '0';
  // Keep the agent section visible behind the opening until it fades out.
  // A negative z-index would hide it behind the page background on phones.
  if (getComputedStyle(target).position === 'static') content.position = 'relative';
  content.zIndex = '1';
  direction.transition = 'none';
  const scenes = [unfold, zoom, doors, cascade, wave, slide, pulse, windows, printer, orbits];
  const transition = scenes[number - 1]();
  function draw(p) {
    const arrowTurn = spring(part(p, 0, 0.28));
    direction.transform =
      'rotate(' +
      90 * arrowTurn +
      'deg) scale(' +
      (1 + 0.105 * Math.sin(Math.PI * part(p, 0, 0.32))) +
      ')';
    // The former next section leaves from its previous position. The DOM
    // below the incoming panel already has the final height and tab order.
    const exit = part(p, 0.08, 0.58);
    old.opacity = 1 - smooth(part(exit, 0, 0.81));
    old.transform =
      number === 6
        ? shift(-side * w * smooth(exit), oldY)
        : shift(0, oldY + Math.min(h, innerHeight) * smooth(exit));
    const tail = out(part(p, 0.66, 1));
    lower.opacity = tail;
    lower.translate = '0 ' + px((1 - tail) * 48);
    bar.opacity = part(p, 0.73, 0.92);
    bar.transform = shift(0, (1 - spring(part(p, 0.73, 1))) * 72);
    transition(p);
  }
  function cleanup() {
    layer.remove();
    for (const [node, value] of saved) {
      if (value === null) node.removeAttribute('style');
      else node.setAttribute('style', value);
    }
  }
  return { draw, cleanup };

  // 01. A rounded panel unrolls; the two columns settle at different depths.
  function unfold() {
    const columns = [...target.children].map(save);
    return (p) => {
      const a = smooth(part(p, 0.285, 0.96));
      clip(0, 0, h - extent(a), 0);
      content.opacity = part(p, 0.22, 0.4);
      columns.forEach((column, i) => {
        const settle = out(part(p, 0.3 + i * 0.105, 0.91 + i * 0.075));
        column.opacity = settle;
        column.translate = '0 ' + px((1 - settle) * -66);
      });
    };
  }

  // 02. Preserve the arrow as the anchor of the expanding card.
  function zoom() {
    const drawRim = ring();
    content.transformOrigin = px(x) + ' ' + px(y);
    return (p) => {
      const a = part(p, 0.285, 1);
      const grow = spring(smooth(a) ** 1.6);
      const scale = 0.045 + 0.955 * grow;
      content.transform = 'scale(' + scale + ') rotate(' + side * (1 - grow) * 9 + 'deg)';
      content.opacity = smooth(part(a, 0.06, 0.45));
      content.borderRadius = px(edge + Math.min(h, w) * 0.42 * (1 - smooth(a)));
      const radius = 30 + out(part(p, 0.08, 0.56)) * Math.min(160, w * 0.32);
      drawRim(
        x - radius,
        y - radius,
        2 * radius,
        2 * radius,
        radius,
        Math.sin(Math.PI * part(p, 0.08, 0.56)) * 0.72,
      );
    };
  }

  // 03. Two matching leaves swing away from the centre of the new section.
  function doors() {
    box.style.perspective = px(w * 1.6);
    const panels = [-1, 1].map((dir) => {
      const face = element('face');
      place(face, dir < 0 ? 0 : w / 2, 0, w / 2, h);
      face.style.borderRadius = px(edge);
      face.style.transformOrigin = dir < 0 ? '0 50%' : '100% 50%';
      return face.style;
    });
    return (p) => {
      const lift = out(part(p, 0.15, 0.5));
      const a = smooth(part(p, 0.34, 0.96));
      panels.forEach((panel, i) => {
        const angle = (1 - 2 * i) * 89 * a;
        panel.opacity = lift * (1 - part(p, 0.79, 0.94));
        panel.transform = shift(0, 48 * (1 - lift)) + ' rotateY(' + angle + 'deg)';
      });
      const start = 0.5 * w * (1 - smooth(part(p, 0.35, 0.9)));
      clip(0, start, 0, start, edge);
      content.opacity = part(p, 0.33, 0.55);
      content.transform = 'scale(' + (0.94 + 0.06 * a) + ')';
    };
  }

  // 04. Choreograph the actual calculator fields, receipt and machines.
  function cascade() {
    const rows = [...target.firstElementChild.children].map(save);
    const detail = save(target.lastElementChild);
    const seeds = all(
      '.compute-ledger__seeds span,.compute-team__machines span,.compute-team__people span',
      target,
    ).map(save);
    return (p) => {
      content.opacity = smooth(part(p, 0.18, 0.45));
      rows.forEach((node, i) => {
        const a = part(p, 0.31 + i * 0.062, 0.63 + i * 0.062);
        node.opacity = part(a, 0.01, 0.64);
        node.translate = '0 ' + px(82 * (1 - spring(a)));
      });
      const a = part(p, 0.43, 0.97);
      detail.opacity = part(a, 0.02, 0.54);
      detail.translate = px((1 - spring(a)) * Math.min(195, w * 0.24)) + ' ' + px((1 - out(a)) * 102);
      detail.rotate = (1 - spring(a)) * 13 + 'deg';
      seeds.forEach((node, i) => {
        const pop = part(p, 0.55 + i * 0.018, 0.8 + i * 0.018);
        node.scale = String(spring(pop));
        node.opacity = pop;
      });
    };
  }

  // 05. A moving liquid boundary, whose crest begins on the chosen side.
  function wave() {
    const curve = svg(
      '<path fill="none" stroke="#ff99bc" stroke-width="26" opacity=".35"/><path fill="none" stroke="#ff3488" stroke-width="9"/><path fill="none" stroke="#ffe1ef" stroke-width="2"/>',
    );
    const paths = all('path', curve);
    const crest = Math.min(h * 0.215, w * 0.15);
    return (p) => {
      const a = smooth(part(p, 0.29, 0.972));
      const ripple = Math.sin(Math.PI * a);
      const points = [];
      for (let i = 0; i <= 48; i++) {
        const t = i / 48;
        const wave = Math.sin(t * 6.28 * 1.42 + side * a * 6.4) + 0.25 * Math.sin(t * 15 + side * a * 7);
        const height = extent(a) + ripple * crest * (wave + 0.64 * side * (t - 0.5));
        points.push([t * w, height]);
      }
      content.clipPath =
        'polygon(0 0,100% 0,' +
        points
          .map(([x, y]) => px(x) + ' ' + px(y))
          .reverse()
          .join(',') +
        ')';
      curve.style.opacity = part(p, 0.19, 0.34) * (1 - part(p, 0.85, 0.98));
      const d = 'M' + points.map((v) => v.join(' ')).join('L');
      for (const path of paths) path.setAttribute('d', d);
    };
  }

  // 06. Roll the previous section out in the opposite direction.
  function slide() {
    content.transformOrigin = side < 0 ? '100% 20%' : '0% 20%';
    return (p) => {
      const a = part(p, 0.325, 1);
      const distance = 1 - spring(smooth(a) ** 1.68);
      content.opacity = part(a, 0, 0.29);
      content.transform = shift(side * distance * w, 0) + ' rotate(' + side * distance * 4 + 'deg)';
    };
  }

  // 07. A travelling light traces a real connection from the selected arrow.
  function pulse() {
    const centre = w / 2;
    const track =
      'M' +
      x +
      ' ' +
      (y + 12) +
      ' C' +
      x +
      ' ' +
      y * 0.3 +
      ' ' +
      centre +
      ' ' +
      y * 0.64 +
      ' ' +
      centre +
      ' 0';
    const connection = svg(
      '<g fill="none" stroke-linecap="round" class="pulse-wire">' +
        '<path d="' +
        track +
        '" pathLength="1" stroke="#ec166e" stroke-width="8"/>' +
        '<path d="' +
        track +
        '" pathLength="1" stroke="#ff92c7" stroke-width="3"/>' +
        '<path d="' +
        track +
        '" pathLength="1" stroke="#fff9fc" stroke-width="3"/></g>',
    );
    const lines = all('path', connection);
    const light = element('edge');
    const drawRim = ring();
    return (p) => {
      const run = smooth(part(p, 0.1, 0.5));
      lines.forEach((line, i) => {
        line.setAttribute('stroke-dasharray', (i === 2 ? 0.095 : 1) + ' 1.2');
        line.setAttribute('stroke-dashoffset', (i === 2 ? 0.095 : 1) - run);
      });
      connection.style.opacity = part(p, 0.1, 0.17) * (1 - smooth(part(p, 0.55, 0.93)));
      const width = out(part(p, 0.4, 0.7)) * w;
      light.style.width = px(width);
      light.style.left = px((w - width) / 2);
      light.style.opacity = 1 - part(p, 0.63, 0.88);
      const height = smooth(part(p, 0.47, 0.96)) * h;
      clip(0, (w - width) / 2, h - height, (w - width) / 2);
      drawRim((w - width) / 2, 0, width, height, edge, part(p, 0.4, 0.51) * (1 - part(p, 0.66, 0.94)));
    };
  }

  // 08. Windows light up in sequence, then become apertures onto the real UI.
  function windows() {
    const cols = w < 590 ? 5 : 10;
    const rows = Math.min(11, Math.max(4, Math.round(h / (w / cols))));
    const dx = w / cols,
      dy = h / rows;
    const tile = svg(
      '<defs><clipPath id="room-window-grid" clipPathUnits="userSpaceOnUse"></clipPath></defs>',
    );
    const mask = $('clipPath', tile);
    const list = Array.from({ length: rows * cols }, (_, i) => {
      const col = i % cols,
        row = Math.floor(i / cols);
      const delay =
        0.16 * ((side < 0 ? col : cols - col - 1) / cols) +
        0.16 * (row / rows) +
        (0.028 * ((i * 7) % 9)) / 9;
      const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
      mask.append(rect);
      const lamp = element('window');
      place(lamp, col * dx, row * dy, dx + 1, dy + 1);
      return { rect, delay, lamp: lamp.style, col, row };
    });
    content.clipPath = 'url(#room-window-grid)';
    return (p) => {
      list.forEach(({ rect, delay, lamp, col, row }) => {
        const t = p - delay;
        const progress = smooth(part(t, 0.415, 0.672));
        const size = spring(part(t, 0.17, 0.41));
        lamp.transform = 'scale(' + 0.86 * size + ')';
        lamp.opacity = (1 - part(t, 0.4, 0.585)) * size;
        const width = (dx + 1.5) * progress;
        const height = (dy + 1.5) * progress;
        rect.setAttribute('x', (col + 0.5) * dx - width * 0.5);
        rect.setAttribute('y', (row + 0.5) * dy - height * 0.5);
        rect.setAttribute('width', width);
        rect.setAttribute('height', height);
        rect.setAttribute('rx', Math.min(width * 0.2, (1 - progress) * 0.2 * dx));
      });
    };
  }

  // 09. Feed the panel out of a narrow illuminated slot. The growing
  // clipping rectangle prevents the paper from covering the room.
  function printer() {
    const slot = element('slot');
    const paper = element('perforation');
    place(paper, 0, 0, w, 13);
    const sheet = Math.min(h, innerHeight * 0.8);
    return (p) => {
      const start = out(part(p, 0.18, 0.41));
      const end = smooth(part(p, 0.82, 1));
      const width = w * start * (1 - end);
      slot.style.left = px((w - width) * 0.5);
      slot.style.width = px(width);
      const run = part(p, 0.325, 0.93);
      const feed = smooth(run) + 0.012 * Math.sin(9 * Math.PI * run) * Math.sin(Math.PI * run);
      const length = sheet * feed;
      const above = sheet - length;
      content.transform = shift(0, -above);
      clip(above, 0, (h - sheet) * (1 - smooth(part(p, 0.76, 0.98))), 0, edge * end);
      paper.style.transform = shift(0, length);
      paper.style.opacity = part(p, 0.3, 0.38) * (1 - part(p, 0.77, 0.94));
    };
  }

  // 10. Each glossy bead flies to a real device or team member in the panel.
  function orbits() {
    const nodes = all(
      '.compute-ledger__seeds span,.compute-team__machines span,.compute-team__people span',
      target,
    );
    const beads = nodes.map((node, i) => {
      const rect = node.getBoundingClientRect();
      const ball = element('sphere');
      const radius = Math.min(36, rect.width * 0.47);
      place(ball, -radius, -radius, 2 * radius, 2 * radius);
      return {
        ball: ball.style,
        node: save(node),
        tx: rect.left - page.left + rect.width * 0.5,
        ty: rect.top - page.top + rect.height * 0.5,
        delay: (0.16 * i) / nodes.length,
        angle: (i / nodes.length) * 2 * Math.PI,
      };
    });
    const centre = side < 0 ? w * 0.27 : w * 0.73;
    return (p) => {
      const a = smooth(part(p, 0.34, 0.85));
      content.clipPath = 'circle(' + px(Math.hypot(w * 0.76, h) * a) + ' at ' + px(centre) + ' 0px)';
      content.opacity = part(p, 0.3, 0.55);
      for (const { ball, node, tx, ty, delay, angle } of beads) {
        const flight = part(p - delay, 0.12, 0.79);
        const travel = smooth(flight);
        const arc = Math.sin(Math.PI * flight);
        const radians = angle + flight * 4.4;
        const swirl = Math.min(235, w * 0.26) * arc;
        const bx = x + (tx - x) * travel + swirl * Math.cos(radians);
        const by = y + (ty - y) * travel + swirl * (0.45 * Math.sin(radians) + 0.25);
        const size = part(flight, 0, 0.25) * (0.48 + travel * 0.52);
        ball.transform = shift(bx, by) + ' scale(' + size + ')';
        ball.opacity = 1 - part(flight, 0.83, 1);
        node.opacity = part(flight, 0.8, 1);
      }
    };
  }
}

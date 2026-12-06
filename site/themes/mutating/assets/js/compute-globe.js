import { initGelatinMaterial, projectGelatinPoint } from './compute-gelatin.js';

const TAU = Math.PI * 2;
const GLOBE_RADIUS = .42;
const PRESS_DEPTH = .046;
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const mix = (a, b, t) => a + (b - a) * t;
const pixel = (value) => value.toFixed(2);

const axisAngle = (x, y, z, angle) => {
  const s = Math.sin(angle / 2);
  return [x * s, y * s, z * s, Math.cos(angle / 2)];
};
function multiply([x, y, z, w], [a, b, c, d]) {
  const q = [w*a + x*d + y*c - z*b, w*b - x*c + y*d + z*a,
    w*c + x*b - y*a + z*d, w*d - x*a - y*b - z*c];
  const n = Math.hypot(...q);
  return q.map((v) => v / n);
}
function rotation([x, y, z, w]) {
  const a = 1 - 2*(y*y + z*z), b = 2*(x*y - z*w), c = 2*(x*z + y*w);
  const d = 2*(x*y + z*w), e = 1 - 2*(x*x + z*z), f = 2*(y*z - x*w);
  const g = 2*(x*z - y*w), h = 2*(y*z + x*w), i = 1 - 2*(x*x + y*y);
  return ([u, v, t]) => [a*u + b*v + c*t, d*u + e*v + f*t, g*u + h*v + i*t];
}
function trackballRotation(a, b) {
  const cross = [a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0]];
  const length = Math.hypot(...cross);
  if (length < 1e-7) return [0, 0, 0, 1];
  const dot = a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
  return axisAngle(...cross.map((v) => v / length), Math.atan2(length, dot));
}

function setCaptionSide(node, onRight) {
  if (node.captionOnRight === onRight) return;
  node.captionOnRight = onRight;
  const side = onRight ? 'right' : 'left';
  node.pin.dataset.captionSide = side;
  node.card.dataset.captionSide = side;
}

export function initComputeGlobe(root, motion) {
  const grid = root.querySelector('[data-hero-grid]');
  if (!grid) return;
  const planet = grid.querySelector('.compute-hero__planet');
  const grip = planet.querySelector('[data-globe-grip]');
  const paintGelatin = initGelatinMaterial(planet, schedule);
  if (!paintGelatin) return;
  const svg = grid.querySelector('[data-hero-routes]');
  const pulse = svg.querySelector('[data-hero-pulse]');
  const [pulseHalo, pulseTrail] = pulse.querySelectorAll('path');
  const pulseHead = pulse.querySelector('circle');
  const degrees = Math.PI / 180;
  const tilt = Number(planet.dataset.globeTilt) * degrees;
  const pitch = Number(planet.dataset.globePitch) * degrees;
  const initial = multiply(axisAngle(0, 0, 1, tilt), axisAngle(1, 0, 0, pitch));
  const restRotation = rotation(initial);
  let orientation = initial;
  const nodes = [...grid.querySelectorAll('[data-hero-pin]')].map((pin) => {
    const key = pin.dataset.heroPin;
    const card = grid.querySelector(`[data-hero-device="${key}"]`);
    return {
      key, pin, card, surface: pin.dataset.globePoint.split(',').map(Number),
      leader: svg.querySelector(`[data-hero-leader="${key}"]`),
      route: svg.querySelector(`[data-hero-route="${key}"]`),
      job: grid.querySelector(`[data-hero-job="${pin.dataset.heroJobKey}"]`),
    };
  });
  for (const node of nodes) {
    setCaptionSide(node, node.pin.dataset.captionSide === 'right');
    node.pin.style.left = "0";
    node.pin.style.top = "0";
  }

  const eligible = nodes.filter((node) => node.route && node.job);
  const source = grid.querySelector('[data-hero-source]');
  let frame, raf = 0, last = 0, time = 0, next = .22, flight, bag = [], drag, visible = true;
  let momentum = [0, 0, 0];
  const shape = { x: 0, y: 0, press: 0, contact: [0, 0, 1] };
  const velocity = { x: 0, y: 0, press: 0 };
  let contact, materialVisible;
  let needsLayout = true;
  function measure() {
    const bounds = grid.getBoundingClientRect();
    const relative = (element) => {
      const r = element.getClientRects()[0];
      // Keep a hidden source and its jobs at the grid origin at any scroll position.
      if (!r) return { x: 0, y: 0, w: 0, h: 0 };
      return { x: r.left - bounds.left, y: r.top - bounds.top, w: r.width, h: r.height };
    };
    frame = {
      globe: relative(planet), w: bounds.width,
      inlineGap: parseFloat(getComputedStyle(grid).getPropertyValue('--globe-inline-gap')) || 9,
      routesVisible: getComputedStyle(svg).display !== 'none',
    };
    for (const node of nodes) {
      node.w = node.card.offsetWidth;
      node.h = node.card.offsetHeight;
      if (node.job) {
        const job = relative(node.job);
        node.origin = { x: job.x + job.w / 2, y: job.y + job.h };
      }
    }
    svg.setAttribute('viewBox', `0 0 ${bounds.width} ${bounds.height}`);
  }

  function renderGeometry(frameMs) {
    const { globe } = frame;
    const rotate = rotation(orientation);
    if (contact) shape.contact = rotate(contact);
    const rendered = paintGelatin(rotate, shape, globe.w, frameMs);
    if (materialVisible !== rendered) {
      materialVisible = rendered;
      planet.toggleAttribute('data-globe-rendered', rendered);
      grip.hidden = !rendered;
    }
    // A static poster keeps its original pin positions until its material is ready.
    const project = rendered ? point => projectGelatinPoint(point, rotate, shape) : restRotation;
    for (const node of nodes) {
      const [x, y, z] = project(node.surface);
      const pinX = .5 + x * GLOBE_RADIUS, pinY = .5 + y * GLOBE_RADIUS;
      node.x = globe.x + globe.w * pinX;
      node.y = globe.y + globe.h * pinY;
      // A city disappears at the Earth's horizon so it cannot show through
      // an ocean or another continent on the facing hemisphere.
      const light = clamp((z - .03) / .27, 0, 1);
      const depth = light * light * (3 - 2 * light);
      node.light = depth;
      node.card.style.setProperty('--globe-label-light', depth);
      node.labelOpacity = depth;
      node.card.style.zIndex = String(2 + Math.round((z + 1) * 4));
      node.pin.style.transform = `translate3d(${pixel(pinX * globe.w)}px, ${pixel(pinY * globe.h)}px, 0) translate(-50%, -50%)`;
      node.pin.style.opacity = node.light;
      node.pin.style.zIndex = String(4 + Math.round((z + 1) * 4));

      // Face inward when the current side has too little room for the joined label.
      const gap = frame.inlineGap;
      const left = node.x - gap - 5, right = frame.w - 5 - node.x - gap;
      const room = node.captionOnRight ? right : left;
      const other = node.captionOnRight ? left : right;
      if (room < node.w && (other >= node.w || other > room + 6)) {
        setCaptionSide(node, !node.captionOnRight);
      }
      // A long name can exceed either half of a narrow globe.
      const labelWidth = Math.max(0, Math.min(node.w, node.captionOnRight ? right : left));
      const labelX = node.captionOnRight ? node.x + gap : node.x - gap - labelWidth;
      const label = {
        x: clamp(labelX, 5, frame.w - labelWidth - 5),
        y: node.y - node.h / 2, w: labelWidth, h: node.h,
      };
      node.label = label;
      const scale = labelWidth < node.w ? ` scaleX(${labelWidth / node.w})` : '';
      node.card.style.transform = `translate(${pixel(label.x)}px, ${pixel(label.y)}px)${scale}`;
      if (!frame.routesVisible) continue;
      const lx = clamp(node.x, label.x, label.x + label.w);
      const ly = clamp(node.y, label.y, label.y + label.h);
      const length = Math.hypot(lx - node.x, ly - node.y) || 1;
      const px = node.x + (lx - node.x) / length * 13;
      const py = node.y + (ly - node.y) / length * 13;
      node.leader.setAttribute('d', `M${pixel(px)},${pixel(py)} L${pixel(lx)},${pixel(ly)}`);
      node.leader.style.opacity = depth * .16;
    }
    // Fade overlapping names while keeping the device positions visible.
    const placed = [];
    for (const node of nodes) {
      const a = node.label;
      // A device's land marker takes precedence over a neighbouring caption.
      for (const pin of nodes) {
        if (pin === node || !pin.light) continue;
        const gap = Math.max(a.x - pin.x, pin.x - a.x - a.w, a.y - pin.y, pin.y - a.y - a.h);
        const overlap = clamp((18 - gap) / 4, 0, 1); // Keep some space around each cap.
        node.labelOpacity *= 1 - overlap * Math.min(1, 2 * pin.light);
      }
      for (const other of placed) {
        const b = other.label;
        const x = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
        const y = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
        const overlap = clamp((x + 4) / 6, 0, 1) * clamp((y + 4) / 6, 0, 1);
        const prominence = Math.min(1, 2 * other.labelOpacity);
        node.labelOpacity *= 1 - overlap * prominence;
      }
      node.card.style.opacity = node.labelOpacity;
      placed.push(node);
    }
    // Hidden routes only need their initial geometry and updated layout bounds.
    if (!frame.routesVisible && !needsLayout) return;
    for (const node of eligible) {
      const { origin } = node;
      const end = node.y - 14;
      const bend = mix(origin.y, end, .48);
      // Both control points stay between source and target, so the curve
      // cannot fold back or switch sides as the device rotates.
      node.route.setAttribute('d',
        `M${pixel(origin.x)},${pixel(origin.y)} C${pixel(origin.x)},${pixel(bend)} ${pixel(node.x)},${pixel(bend)} ${pixel(node.x)},${pixel(end)}`);
      node.route.style.opacity = node.light * (flight?.node === node ? .7 : .2);
    }
  }

  function renderPulse() {
    if (motion.matches || !flight) {
      if (pulse.hasAttribute('data-target')) {
        pulse.setAttribute('visibility', 'hidden');
        delete pulse.dataset.target;
      }
      return;
    }
    const { node, start, duration } = flight;
    if (pulse.dataset.target !== node.key) {
      pulse.dataset.target = node.key;
      pulse.dataset.job = node.job.dataset.heroJob;
      pulse.setAttribute('visibility', 'visible');
    }
    if (!frame.routesVisible) return;
    const progress = clamp((time - start) / duration, 0, 1);
    const length = node.route.getTotalLength();
    const distance = length * progress;
    const tail = Math.max(0, distance - 38);
    let trail = '';
    for (let i = 0; i <= 10; i++) {
      const p = node.route.getPointAtLength(mix(tail, distance, i / 10));
      trail += `${i ? 'L' : 'M'}${pixel(p.x)},${pixel(p.y)}`;
    }
    const head = node.route.getPointAtLength(distance);
    pulseHalo.setAttribute('d', trail);
    pulseTrail.setAttribute('d', trail);
    pulseHead.setAttribute('cx', pixel(head.x));
    pulseHead.setAttribute('cy', pixel(head.y));
    const clearance = Math.min(...nodes.filter((other) => other !== node)
      .map((other) => Math.hypot(head.x - other.x, head.y - other.y)));
    pulse.style.opacity = mix(1, node.light, clamp((progress - .75) * 4, 0, 1)) * clamp((clearance - 14) / 14, 0, 1);
  }

  function updateGelatin(dt, now) {
    const held = drag?.active;
    // A moving grip pulls the surrounding gel. Holding it still leaves only
    // the indentation under the pointer. A released surface settles by inertia.
    const pull = held ? Math.exp(-Math.max(0, now - drag.movedAt) / 55) : 0;
    const targets = { x: held ? drag.pullX * pull : 0, y: held ? drag.pullY * pull : 0 };
    const pressTarget = held ? PRESS_DEPTH : 0;
    const pressDamping = held ? 28 : 15;
    const steps = Math.ceil(dt * 120);
    for (let step = 0; step < steps; step++) {
      const h = dt / steps;
      for (const axis of ['x', 'y']) {
        velocity[axis] += ((targets[axis] - shape[axis]) * 290 - velocity[axis] * 22) * h;
        shape[axis] += velocity[axis] * h;
      }
      velocity.press += ((pressTarget - shape.press) * 480 - velocity.press * pressDamping) * h;
      shape.press += velocity.press * h;
    }
  }

  function tick(now) {
    raf = 0;
    if (needsLayout) measure();
    const animate = !motion.matches && visible && !document.hidden;
    const frameMs = animate && last ? now - last : 0;
    last = animate ? now : 0;
    if (animate) {
      const dt = frameMs / 1000;
      time += dt;
      // Bound spring catch-up after a long stall. Rotation and route timing
      // use elapsed time so a slow renderer does not change their speed.
      updateGelatin(Math.min(dt, .2), now);
      if (!drag) {
        const speed = Math.hypot(...momentum);
        const decay = Math.exp(-1.7 * dt);
        if (speed > .002) {
          orientation = multiply(axisAngle(...momentum.map((v) => v / speed), speed * (1 - decay) / 1.7), orientation);
          momentum = momentum.map((v) => v * decay);
        } else momentum = [0, 0, 0];
        orientation = multiply(orientation, axisAngle(0, 1, 0, dt * TAU / 220));
      }
      if (flight && time >= flight.start + flight.duration) {
        flight = undefined;
        next = time + .14 + Math.random() * .24;
      }
      if (!flight && time >= next && eligible.length) {
        if (!bag.length) {
          bag = [...eligible];
          for (let i = bag.length - 1; i > 0; i--) {
            const j = Math.floor(Math.random() * (i + 1));
            [bag[i], bag[j]] = [bag[j], bag[i]];
          }
        }
        flight = { node: bag.pop(), start: time, duration: 1.25 + Math.random() * .45 };
      }
    }
    renderGeometry(frameMs);
    renderPulse();
    needsLayout = false;
    if (animate) schedule();
  }
  function schedule() {
    if (!raf) raf = requestAnimationFrame(tick);
  }
  function pointerVector(event, rect, onSurface = false) {
    const x = (event.clientX - rect.left - rect.width / 2) / (rect.width / 2);
    const y = (event.clientY - rect.top - rect.height / 2) / (rect.height / 2);
    const r2 = x*x + y*y;
    // Join a sphere to a hyperbolic sheet with a continuous tangent.
    // This avoids a sudden acceleration when the cursor crosses its rim.
    const z = onSurface || r2 <= .5 ? Math.sqrt(Math.max(0, 1 - r2)) : .5 / Math.sqrt(r2);
    const length = Math.hypot(x, y, z);
    return [x / length, y / length, z / length];
  }
  grip.addEventListener('pointerdown', (event) => {
    if (drag || event.button !== 0) return;
    momentum = [0, 0, 0];
    const rect = grip.getBoundingClientRect();
    drag = { id: event.pointerId, rect, point: pointerVector(event, rect),
      x: event.clientX, y: event.clientY, time: event.timeStamp, movedAt: performance.now(),
      pullX: 0, pullY: 0, active: event.pointerType !== 'touch' };
    const [x, y, z, w] = orientation;
    contact = rotation([-x, -y, -z, w])(pointerVector(event, rect, true));
    if (drag.active && !motion.matches) {
      // A quick click may start and end between two frames. Give it a
      // bounded impulse immediately, even if the held state is never drawn.
      velocity.press = Math.max(velocity.press, (PRESS_DEPTH - shape.press) * 25);
    }
    grip.setPointerCapture(event.pointerId);
    if (drag.active) grip.dataset.dragging = '';
    schedule();
  });
  grip.addEventListener('pointermove', (event) => {
    if (drag?.id !== event.pointerId) return;
    if (!drag.active) {
      const dx = Math.abs(event.clientX - drag.x), dy = Math.abs(event.clientY - drag.y);
      if (dx < 8 || dx < dy) return;
      drag.active = true;
      grip.dataset.dragging = '';
    }
    const point = pointerVector(event, drag.rect);
    const turn = trackballRotation(drag.point, point);
    orientation = multiply(turn, orientation);
    const length = Math.hypot(...turn.slice(0, 3));
    const elapsed = Math.max((event.timeStamp - drag.time) / 1000, .008);
    const speed = Math.min(2 * Math.atan2(length, turn[3]) / elapsed, 4.5);
    const blend = 1 - Math.exp(-30 * elapsed);
    momentum = momentum.map((v, i) => mix(v, length ? turn[i] / length * speed : 0, blend));
    drag.pullX = clamp((event.clientX - drag.x) / drag.rect.width / elapsed * .025, -.036, .036);
    drag.pullY = clamp((event.clientY - drag.y) / drag.rect.height / elapsed * .025, -.036, .036);
    drag.x = event.clientX;
    drag.y = event.clientY;
    drag.movedAt = performance.now();
    drag.point = point;
    drag.time = event.timeStamp;
    schedule();
  });
  function endDrag(event) {
    if (drag?.id !== event.pointerId) return;
    const decay = event.type === 'pointerup' && drag.active && !motion.matches
      ? Math.exp(-8 * Math.max(0, event.timeStamp - drag.time) / 1000) : 0;
    momentum = momentum.map((v) => v * decay);
    drag = undefined;
    delete grip.dataset.dragging;
    schedule();
  }
  grip.addEventListener('pointerup', endDrag);
  grip.addEventListener('pointercancel', endDrag);
  grip.addEventListener('lostpointercapture', endDrag);
  grip.addEventListener('keydown', (event) => {
    const axes = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [1, 0], ArrowDown: [-1, 0] };
    if (!axes[event.key]) return;
    event.preventDefault();
    momentum = [0, 0, 0];
    orientation = multiply(axisAngle(...axes[event.key], 0, Math.PI / 12), orientation);
    schedule();
  });

  grid.dataset.globeReady = '';
  grip.hidden = true;
  grip.tabIndex = 0;
  grip.setAttribute('role', 'group');
  function relayout() {
    needsLayout = true;
    schedule();
  }
  if ('ResizeObserver' in window) {
    const observer = new ResizeObserver(relayout);
    for (const element of [grid, source, ...nodes.map((node) => node.card)]) observer.observe(element);
  } else window.addEventListener('resize', relayout);
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      last = 0;
      if (visible) schedule();
    }).observe(planet);
  }
  document.addEventListener('visibilitychange', () => { last = 0; if (!document.hidden) schedule(); });
  motion.addEventListener('change', () => {
    momentum = [0, 0, 0];
    for (const axis of ['x', 'y', 'press']) shape[axis] = velocity[axis] = 0;
    schedule();
  });
  document.fonts?.ready.then(relayout);
  relayout();
}

import { initGelatinMaterial, projectGelatinPoint } from './compute-gelatin.js';

const TAU = Math.PI * 2;
const RADIUS = 126;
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

// Each curve is sampled on the unit sphere, then split at the visible horizon.
const circle = (point) => Array.from({ length: 73 }, (_, i) => point(i / 72 * TAU));
const mesh = [
  ...Array.from({ length: 6 }, (_, i) => {
    const angle = i * Math.PI / 6;
    return circle((t) => [Math.cos(angle) * Math.sin(t), Math.cos(t), Math.sin(angle) * Math.sin(t)]);
  }),
  ...[-.83, -.5, 0, .5, .83].map((y) => {
    const r = Math.sqrt(1 - y*y);
    return circle((t) => [r * Math.cos(t), y, r * Math.sin(t)]);
  }),
];
const pointText = (p) => `${pixel(150 + p[0] * RADIUS)},${pixel(150 + p[1] * RADIUS)}`;
function projectMesh(rotate) {
  const paths = ['', ''];
  for (const curve of mesh) {
    let last = rotate(curve[0]);
    let side = Number(last[2] >= 0);
    paths[side] += `M${pointText(last)}`;
    for (let i = 1; i < curve.length; i++) {
      const point = rotate(curve[i]);
      const next = Number(point[2] >= 0);
      if (next !== side) {
        const t = last[2] / (last[2] - point[2]);
        const rim = pointText([mix(last[0], point[0], t), mix(last[1], point[1], t)]);
        paths[side] += `L${rim}`;
        paths[next] += `M${rim}`;
        side = next;
      }
      paths[side] += `L${pointText(point)}`;
      last = point;
    }
  }
  return paths;
}

// The SVG is local to its label, so it inherits the same depth and collision fade.
function captionLeader(node, shape) {
  const x = node.x - node.label.x, y = node.y - node.label.y;
  const cx = node.w / 2, cy = node.h / 2;
  const dx = x - cx, dy = y - cy;
  const edge = Math.max(Math.abs(dx) / cx, Math.abs(dy) / cy);
  if (edge <= 1) return '';
  let ex = cx + dx / edge, ey = cy + dy / edge;
  if (shape !== 'line') {
    const side = node.labelOnRight ? 0 : node.w;
    // Follow the side to the top/bottom edge when the frame pushes a caption
    // over its pin. The port stays at mid-height for an unobstructed callout.
    const overhang = (x - side) * (node.labelOnRight ? 1 : -1);
    const corner = clamp(overhang / 12, 0, 1);
    ex = clamp(side + (node.labelOnRight ? 1 : -1) * Math.max(0, overhang - 12), 0, node.w);
    ey = mix(cy, y < cy ? 0 : node.h, corner);
  }
  const mid = (x + ex) / 2;
  let firstX = ex, firstY = ey;
  const direct = `L${pixel(ex)},${pixel(ey)}`;
  let rest = direct;
  if (shape === 'elbow' || shape === 'curve') {
    firstX = x;
    rest = shape === 'elbow' ? `V${pixel(ey)} H${pixel(ex)}` : `Q${pixel(x)},${pixel(ey)} ${pixel(ex)},${pixel(ey)}`;
  } else if (shape === 'step') {
    firstX = mid;
    firstY = y;
    rest = `H${pixel(mid)} V${pixel(ey)} H${pixel(ex)}`;
  }
  // Stop at the marker's rim, including when a small viewport straightens a bend.
  let vx = firstX - x, vy = firstY - y, length = Math.hypot(vx, vy);
  if (length <= node.pinRadius && rest !== direct) {
    vx = ex - x;
    vy = ey - y;
    length = Math.hypot(vx, vy);
    rest = direct;
  }
  if (length <= node.pinRadius) return '';
  const trim = node.pinRadius / length;
  return `M${pixel(x + vx * trim)},${pixel(y + vy * trim)} ${rest}`;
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
  const pinStyle = grid.closest('[data-pin-style]');
  const grip = planet.querySelector('[data-globe-grip]');
  const paintGelatin = initGelatinMaterial(planet, schedule);
  const front = planet.querySelector('[data-globe-front]');
  const back = planet.querySelector('[data-globe-back]');
  const svg = grid.querySelector('[data-hero-routes]');
  const pulse = svg.querySelector('[data-hero-pulse]');
  const [pulseHalo, pulseTrail] = pulse.querySelectorAll('path');
  const pulseHead = pulse.querySelector('circle');
  const degrees = Math.PI / 180;
  const tilt = paintGelatin ? Number(planet.dataset.globeTilt) * degrees : -Math.PI / 10;
  const pitch = paintGelatin ? Number(planet.dataset.globePitch) * degrees : .19;
  const initial = multiply(axisAngle(0, 0, 1, tilt), axisAngle(1, 0, 0, pitch));
  const restRotation = rotation(initial);
  const inverseInitial = rotation([-initial[0], -initial[1], -initial[2], initial[3]]);
  const labelOffsets = { A: [-6, 29], B: [12, 29], C: [12, -29], D: [paintGelatin ? -30 : -12, 29], E: [-12, -29], F: [0, -29], G: [8, -29] };
  let orientation = initial;
  function surfacePoint(pin) {
    if (pin.dataset.globePoint) return pin.dataset.globePoint.split(',').map(Number);
    // The schematic globes in the design lab use screen positions on a wireframe.
    const style = getComputedStyle(pin);
    const size = planet.getBoundingClientRect().width;
    const x = (parseFloat(style.left) / size - .5) * 300 / RADIUS;
    const y = (parseFloat(style.top) / size - .5) * 300 / RADIUS;
    const hemisphere = pin.hasAttribute('data-hero-rear') ? -1 : 1;
    return inverseInitial([x, y, hemisphere * Math.sqrt(1 - x*x - y*y)]);
  }
  const nodes = [...grid.querySelectorAll('[data-hero-pin]')].map((pin) => {
    const key = pin.dataset.heroPin;
    const surface = surfacePoint(pin);
    const card = grid.querySelector(`[data-hero-device="${key}"]`);
    const labelOnRight = pinStyle && restRotation(surface)[0] <= 0;
    return {
      key, pin, card, surface, labelOnRight, offset: labelOffsets[key] || [0, 29],
      connector: pinStyle && card.querySelector('.p-connector path'),
      leader: svg.querySelector(`[data-hero-leader="${key}"]`),
      route: svg.querySelector(`[data-hero-route="${key}"]`),
      job: grid.querySelector(`[data-hero-job="${pin.dataset.heroJobKey}"]`),
    };
  });
  for (const node of nodes) {
    if (pinStyle) setCaptionSide(node, node.labelOnRight);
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
    const sourceBounds = relative(source);
    const pinCSS = pinStyle && getComputedStyle(grid);
    const leaderShape = pinCSS?.getPropertyValue('--globe-leader').trim();
    frame = {
      globe: relative(planet), w: bounds.width, h: bounds.height,
      sourceBottom: sourceBounds.h ? sourceBounds.y + sourceBounds.h + 7 : null,
      inlineGap: parseFloat(pinCSS?.getPropertyValue('--globe-inline-gap')) || 0,
      joined: pinCSS?.getPropertyValue('--globe-joined').trim() === '1',
      leaderShape,
      leaderSpan: leaderShape ? parseFloat(pinCSS.getPropertyValue('--globe-leader-span')) : 0,
      leaderRise: leaderShape ? parseFloat(pinCSS.getPropertyValue('--globe-leader-rise')) : 0,
      routesVisible: getComputedStyle(svg).display !== 'none',
    };
    if (pinStyle) {
      grid.toggleAttribute('data-globe-leaders', Boolean(leaderShape));
      grid.toggleAttribute('data-globe-joined', frame.joined);
    }
    for (const node of nodes) {
      node.w = node.card.offsetWidth;
      node.h = node.card.offsetHeight;
      if (pinStyle && !frame.joined) setCaptionSide(node, node.labelOnRight);
      if (leaderShape) {
        const mark = node.pin.firstElementChild;
        node.pinRadius = Math.min(mark.offsetWidth, mark.offsetHeight) / 2;
      }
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
    const rendered = paintGelatin?.(rotate, shape, globe.w, frameMs) ?? false;
    if (paintGelatin) {
      if (materialVisible !== rendered) {
        materialVisible = rendered;
        planet.toggleAttribute('data-globe-rendered', rendered);
        grip.hidden = !rendered;
      }
    } else {
      const [rear, near] = projectMesh(rotate);
      back.setAttribute('d', rear);
      front.setAttribute('d', near);
    }
    // A static poster keeps its original pin positions until its material is ready.
    const project = rendered ? point => projectGelatinPoint(point, rotate, shape)
      : paintGelatin ? restRotation : rotate;
    for (const node of nodes) {
      const [x, y, z] = project(node.surface);
      const pinX = .5 + x * RADIUS / 300, pinY = .5 + y * RADIUS / 300;
      node.x = globe.x + globe.w * pinX;
      node.y = globe.y + globe.h * pinY;
      // A city disappears at the Earth's horizon so it cannot show through
      // an ocean or another continent on the facing hemisphere.
      const light = paintGelatin ? clamp((z - .03) / .27, 0, 1) : clamp((z + .32) / .55, 0, 1);
      const depth = light * light * (3 - 2 * light);
      node.light = paintGelatin ? depth : mix(.26, 1, depth);
      node.card.style.setProperty('--globe-label-light', depth);
      node.labelOpacity = paintGelatin ? depth : mix(.18, 1, depth);
      node.card.style.zIndex = String(2 + Math.round((z + 1) * 4));
      node.pin.style.transform = `translate3d(${pixel(pinX * globe.w)}px, ${pixel(pinY * globe.h)}px, 0) translate(-50%, -50%)`;
      node.pin.style.opacity = node.light;
      node.pin.style.zIndex = String(4 + Math.round((z + 1) * 4));

      // Keep the vertical offset at the poles, even on a small globe.
      // Only the layouts with a source card need a vertical exclusion zone.
      let labelX = node.x + x * 8 + node.offset[0] - node.w / 2;
      let labelY = node.y + node.offset[1] - node.h / 2;
      let labelWidth = node.w;
      const gap = frame.leaderSpan || frame.inlineGap;
      if (frame.joined) {
        const left = node.x - gap - 5, right = frame.w - 5 - node.x - gap;
        const room = node.captionOnRight ? right : left;
        const other = node.captionOnRight ? left : right;
        if (room < node.w && (other >= node.w || other > room + 6)) {
          setCaptionSide(node, !node.captionOnRight);
        }
        // On the narrowest screens a long name can exceed either half of the
        // globe. Fit it to the larger side without breaking the joined edge.
        labelWidth = Math.min(node.w, node.captionOnRight ? right : left);
        labelX = node.captionOnRight ? node.x + gap : node.x - gap - labelWidth;
        labelY = node.y - node.h / 2;
      } else if (gap) {
        labelX = node.labelOnRight ? node.x + gap : node.x - gap - node.w;
        // Raise or lower an inline caption before the frame edge would push it over its pin.
        const clearance = node.labelOnRight ? frame.w - 5 - node.w - labelX : labelX - 5;
        const lift = clamp(1 - clearance / 28, 0, 1) * (node.h / 2 + 16);
        labelY = node.y - node.h / 2 + Math.sign(node.offset[1]) * Math.max(frame.leaderRise || 0, lift);
      }
      const top = frame.sourceBottom ?? (frame.leaderShape ? 5 : null);
      const label = {
        x: clamp(labelX, 5, frame.w - labelWidth - 5),
        y: top === null ? labelY : clamp(labelY, top, frame.h - node.h - 5),
        w: labelWidth, h: node.h,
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
    // Keep labels attached to their points. Fade overlapping names instead of
    // moving them to a different side as the globe turns.
    const placed = [];
    const fadeWidth = paintGelatin ? 6 : 10;
    for (const node of nodes) {
      const a = node.label;
      if (paintGelatin) {
        // A device's land marker takes precedence over a neighbouring caption.
        for (const pin of nodes) {
          if (pin === node || !pin.light) continue;
          const gap = Math.max(a.x - pin.x, pin.x - a.x - a.w, a.y - pin.y, pin.y - a.y - a.h);
          const overlap = clamp((18 - gap) / 4, 0, 1); // 14px pin radius plus a 4px fade.
          node.labelOpacity *= 1 - overlap * Math.min(1, 2 * pin.light);
        }
      }
      for (const other of placed) {
        const b = other.label;
        const x = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
        const y = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
        const overlap = clamp((x + 4) / fadeWidth, 0, 1) * clamp((y + 4) / fadeWidth, 0, 1);
        const prominence = paintGelatin ? Math.min(1, 2 * other.labelOpacity)
          : .92 * clamp((other.labelOpacity - .18) / .82, 0, 1);
        node.labelOpacity *= 1 - overlap * prominence;
      }
      node.card.style.opacity = node.labelOpacity;
      if (frame.leaderShape && node.labelOpacity) node.connector.setAttribute('d', captionLeader(node, frame.leaderShape));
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
      if (paintGelatin) updateGelatin(Math.min(dt, .2), now);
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
    if (paintGelatin) {
      const [x, y, z, w] = orientation;
      contact = rotation([-x, -y, -z, w])(pointerVector(event, rect, true));
      if (drag.active && !motion.matches) {
        // A quick click may start and end between two frames. Give it a
        // bounded impulse immediately, even if the held state is never drawn.
        velocity.press = Math.max(velocity.press, (PRESS_DEPTH - shape.press) * 25);
      }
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
  planet.querySelector('[data-globe-fallback]')?.setAttribute('display', 'none');
  grip.hidden = Boolean(paintGelatin);
  grip.tabIndex = 0;
  grip.setAttribute('role', 'group');
  function relayout() {
    needsLayout = true;
    schedule();
  }
  if (pinStyle) new MutationObserver(relayout).observe(pinStyle, { attributes: true, attributeFilter: ['data-pin-style'] });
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

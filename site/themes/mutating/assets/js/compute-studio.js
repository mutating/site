import frames from './compute-studio-frames.json';
import { createRenderer, displays, duration, stroke } from './compute-studio-render.js';

const delay = 3000; // Compress the agent's five-minute idle timeout for the demo.
const clamp = (x, low, high) => Math.max(low, Math.min(x, high));

async function loadStudio(path) {
  const images = ['room', 'pose', 'walk', 'head'].map(async (name) => {
    const img = new Image();
    img.src = path + name + '.webp';
    await img.decode();
    return img;
  });
  const [room, pose, walk, head] = await Promise.all(images);
  return { frames, room, pose, walk, head };
}

function start(stage, section, motion, assets) {
  const canvas = stage.querySelector('canvas');
  const draw = createRenderer(canvas, assets);
  const captions = [...section.querySelectorAll('figcaption')];
  const text = section.querySelector('#control-example').dataset;
  const look = { yaw: 0, pitch: 0 };
  const velocity = { yaw: 0, pitch: 0 };
  let turning = false;
  const time = [stroke * 1.5, 0];
  // Deadlines are absolute. No delayed callback can put a reoccupied desk to sleep.
  const deadlines = [Infinity, -Infinity];
  let side = 0,
    started = null,
    shake = -Infinity,
    gaze = null;
  let raf = 0,
    last = 0,
    visible = true,
    alarm = 0;

  function status(now) {
    captions.forEach((caption, i) => {
      const state = deadlines[i] === Infinity ? 'active' : now >= deadlines[i] ? 'idle' : 'waiting';
      if (caption.dataset.state === state) return;
      caption.dataset.state = state;
      caption.querySelector('span').textContent = text[state];
      caption.querySelector('b').textContent = state === 'idle' ? text.high : text.low;
    });
  }

  function schedule() {
    if (!raf && visible && !document.hidden) raf = requestAnimationFrame(tick);
  }

  function arrive() {
    side = 1 - side;
    deadlines[side] = Infinity;
    started = null;
    gaze = null;
    stage.dataset.seat = side ? 'laptop' : 'desktop';
  }

  function turnHead(dt) {
    // Critically damped rotation. Keep angular velocity across pointer events
    // so a reversal or leaving the canvas eases through a stop.
    const step = Math.min(dt, 34) / 90;
    const decay = Math.exp(-step);
    turning = false;
    for (const axis of ['yaw', 'pitch']) {
      const target = gaze?.[axis] ?? 0;
      const offset = look[axis] - target;
      const change = (velocity[axis] + offset) * step;
      look[axis] = target + (offset + change) * decay;
      velocity[axis] = (velocity[axis] - change) * decay;
      if (motion.matches || (Math.abs(look[axis] - target) < 0.03 && Math.abs(velocity[axis]) < 0.03)) {
        look[axis] = target;
        velocity[axis] = 0;
      } else {
        turning = true;
      }
    }
  }

  function tick(now) {
    raf = 0;
    if (!visible || document.hidden) return;
    const dt = last ? clamp(now - last, 0, 80) : 0;
    // Only the sampled typing and walking cycles can skip duplicate frames.
    if (last && dt < 24 && !motion.matches && !gaze && !turning) {
      schedule();
      return;
    }
    last = now;
    if (started !== null) {
      // She reaches the second seat as the first computer times out.
      if (now - started >= delay) deadlines[1 - side] = Infinity;
      if (motion.matches || now - started >= duration) arrive();
    }
    const elapsed = started === null ? null : Math.max(0, now - started);
    const typing = !motion.matches && elapsed === null && !gaze;
    if (typing) time[side] += dt;
    turnHead(dt);
    const beat = clamp((now - shake) / 490, 0, 1);
    const nod = motion.matches ? 0 : 17 * Math.sin(beat * 4 * Math.PI) * Math.sin(beat * Math.PI);
    const levels = deadlines.map((at) =>
      motion.matches ? Number(now >= at) : clamp((now - at) / 185, 0, 1),
    );
    const action = elapsed !== null ? 'moving' : gaze ? 'looking' : typing ? 'typing' : 'still';
    if (stage.dataset.action !== action) stage.dataset.action = action;
    status(now);
    draw({ side, time, elapsed, levels, look, nod });
    if (motion.matches) {
      clearTimeout(alarm);
      const due = deadlines.find((at) => Number.isFinite(at) && at > now);
      if (due !== undefined) alarm = setTimeout(schedule, Math.ceil(due - now));
      return;
    }
    const pending = deadlines.some((at) => Number.isFinite(at) && now < at + 185);
    if (typing || elapsed !== null || turning || beat < 1 || pending) schedule();
    else last = 0; // Time spent watching a stationary pointer is not part of the next turn.
  }

  function transfer() {
    const now = performance.now();
    if (started !== null) {
      // Do not queue a second trip, even if clicks continue throughout the walk.
      if (now - shake > 490) shake = now;
    } else {
      gaze = null;
      deadlines[side] = now + delay;
      started = now;
      if (motion.matches) arrive();
    }
    schedule();
  }

  function forget() {
    if (!gaze) return;
    gaze = null;
    schedule();
  }

  function follow(e) {
    if (e.pointerType !== 'mouse' || motion.matches || started !== null) return;
    const bounds = canvas.getBoundingClientRect();
    const display = displays[side];
    const x = ((e.clientX - bounds.left) * 1160) / bounds.width - display.eye;
    const y = ((e.clientY - bounds.top) * 556) / bounds.height - 203;
    const front = side ? 1 : -1;
    const radius = Math.hypot(display.x - display.eye, display.y - 203);
    if (front * x <= 0 || Math.hypot(x, y) > radius) return forget();
    // ±30 degrees in yaw, plus a small vertical adjustment of the chin.
    gaze = {
      yaw: -front * clamp(((front * x) / radius - 0.45) * 65 + (y / radius) * 18, -30, 30),
      pitch: clamp((-y / radius) * 24 - 5, -16, 16),
    };
    schedule();
  }

  stage.addEventListener('pointermove', follow);
  stage.addEventListener('pointerleave', forget);
  stage.addEventListener('pointercancel', forget);
  stage.addEventListener('click', transfer);
  window.addEventListener('blur', forget);
  window.addEventListener('scroll', forget, { passive: true });
  motion.addEventListener('change', () => {
    gaze = null;
    schedule();
  });
  function resume() {
    clearTimeout(alarm);
    cancelAnimationFrame(raf);
    raf = 0;
    last = 0;
    schedule();
  }
  document.addEventListener('visibilitychange', resume);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (!visible) gaze = null;
    resume();
  }).observe(stage);

  stage.dataset.seat = 'desktop';
  tick(performance.now());
  stage.querySelector('img').hidden = true;
  canvas.hidden = false;
  return transfer;
}

export function initStudio(section, motion) {
  const stage = section.querySelector('[data-studio]');
  // Keep the complete illustrated first frame if JS, canvas or the atlases fail.
  if (
    !stage ||
    !window.IntersectionObserver ||
    !window.CanvasRenderingContext2D ||
    !CanvasRenderingContext2D.prototype.roundRect
  )
    return;
  let loading = false;
  let requested = false;
  function requestTransfer() {
    requested = true;
    load();
  }
  async function load() {
    if (loading) return;
    loading = true;
    observer.disconnect();
    stage.setAttribute('aria-busy', 'true');
    try {
      const assets = await loadStudio(stage.dataset.studio);
      const transfer = start(stage, section, motion, assets);
      if (requested) transfer();
    } catch {
      stage.dataset.action = 'poster';
      stage.disabled = true;
    } finally {
      stage.removeAttribute('aria-busy');
      stage.removeEventListener('click', requestTransfer);
    }
  }
  // Keep the keyboard target in the tab order even on a slow connection.
  // A first click while loading requests one trip once all frames are ready.
  const observer = new IntersectionObserver(
    ([entry]) => {
      if (entry.isIntersecting) load();
    },
    { rootMargin: '480px 0px' },
  );
  stage.addEventListener('click', requestTransfer);
  stage.disabled = false;
  observer.observe(stage);
}

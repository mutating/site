// Projections of the glass onto the 1160 × 556 artboard, including the
// monitor's swivel and the laptop lid's 17° tilt in Blender.
export const displays = [
  { x: 237.64, y: 150.52, eye: 321, matrix: [0.88948, -0.145, 0, 0.94832], width: 185, rows: 4, size: 78 },
  {
    x: 922.71,
    y: 166.13,
    eye: 839,
    matrix: [0.71934, 0.22042, -0.2031, 0.97362],
    width: 149,
    rows: 5,
    size: 89,
  },
];
const clamp = (value) => Math.max(0, Math.min(1, value));
const smooth = (x) => clamp(x) ** 2 * (3 - 2 * clamp(x));
const lerp = (a, b, t) => a + (b - a) * t;
const rad = Math.PI / 180;
const palette = ['#ff719d', '#fee4c2', '#d0a9ff', '#fff2d8', '#ff5787'];
const lines = [
  [4, 2, 5],
  [3, 5],
  [2, 4, 2, 3],
  [6, 2],
  [2, 3, 4],
  [5, 4, 2],
  [3, 5, 3],
  [4, 3],
];

function pill(ctx, x, y, w, h, r, color) {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  ctx.fill();
}

function code(ctx, screen, phase) {
  const { rows, width } = screen;
  const step = 20;
  const offset = Math.floor(phase / 4);
  const progress = phase / 4 - offset;
  const scroll = smooth((progress - 0.8) * 5);
  const top = (-rows * step) / 2;
  ctx.beginPath();
  ctx.rect(-width * 0.52, top - 3, width * 1.04, rows * step + 6);
  ctx.clip();
  for (let row = 0; row <= rows; row++) {
    const line = (offset + row) % lines.length;
    const chunks = lines[line];
    const y = top + (row + 0.5 - scroll) * step;
    let x = -width * 0.46 + (line % 3) * width * 0.048;
    const unit = width * 0.055;
    const writing = row === rows - 1;
    if (row === rows && !scroll) continue;
    let left = writing
      ? Math.min(1, progress * 1.25) * chunks.reduce((a, b) => a + b, 0)
      : row === rows
        ? 0
        : 100;
    for (let i = 0; i < chunks.length; i++) {
      const n = Math.min(chunks[i], left);
      if (n <= 0) break;
      const bar = Math.max(2, unit * n);
      pill(ctx, x, y - 3.1, bar, 6.2, 3.1, palette[(line + i * 2) % palette.length]);
      x += bar + unit * 0.55;
      left -= n;
    }
    if (writing && scroll < 0.3) pill(ctx, x, y - 6, 3, 12, 1.5, '#ff8da8');
  }
}

function screen(ctx, mark, display, phase, idle) {
  ctx.save();
  // Text, glow and original SVG share the same plane throughout the fade.
  ctx.transform(...display.matrix, display.x, display.y);
  if (idle < 1) {
    ctx.save();
    ctx.globalAlpha = 1 - idle;
    code(ctx, display, phase);
    ctx.restore();
  }
  if (idle > 0) {
    const zoom = display.size * (0.78 + 0.22 * idle);
    ctx.globalAlpha = idle;
    const glow = ctx.createRadialGradient(0, 0, 0, 0, 0, zoom * 0.75);
    glow.addColorStop(0, '#ff087ee0');
    glow.addColorStop(0.5, '#ff00765e');
    glow.addColorStop(1, '#ff007600');
    ctx.fillStyle = glow;
    ctx.fillRect(-zoom, -zoom, zoom * 2, zoom * 2);
    ctx.scale(zoom / 18, zoom / 18);
    ctx.translate(-9, -8.5);
    ctx.fillStyle = '#ff498e';
    ctx.fill(mark);
  }
  ctx.restore();
}

function lights(ctx, side, idle) {
  ctx.save();
  const x = side ? 858 : 302;
  for (let k = 0; k < 4; k++) {
    const alpha = k === 0 ? 1 : idle;
    if (!alpha) continue;
    ctx.globalAlpha = alpha;
    const left = x + (k - 3.5) * 43.7 - 19.4;
    ctx.shadowColor = '#fc005b';
    ctx.shadowBlur = 11;
    pill(ctx, left, 521.8, 38.8, 10.2, 5, '#ff4784');
    ctx.shadowBlur = 0;
    pill(ctx, left + 2, 522.8, 34.8, 6, 3, '#ff95af');
  }
  ctx.restore();
}

function pushKey(ctx, [x, y, angle, w, alpha]) {
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(580 + x, 413 - y);
  // Sink one key along the normal of its own keyboard half.
  const c = Math.cos(angle * rad),
    s = Math.sin(angle * rad);
  ctx.transform(c, -s * 0.317, s, c * 0.317, 0, 0);
  ctx.shadowColor = '#bc2c50';
  ctx.shadowBlur = 9;
  pill(ctx, -w / 2, -9, w, 18, 4, '#ad5444');
  ctx.shadowBlur = 0;
  pill(ctx, -w / 2, -8 + alpha * 9, w, 17, 4, '#fb9d8b');
  ctx.restore();
}

function shadow(ctx, x, y, w, h, opacity) {
  ctx.save();
  ctx.translate(580 + x, 413 - y);
  ctx.scale(w, h);
  const contact = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
  contact.addColorStop(0, 'rgba(93,25,23,' + opacity + ')');
  contact.addColorStop(1, 'rgba(93,25,23,0)');
  ctx.fillStyle = contact;
  ctx.fillRect(-1, -1, 2, 2);
  ctx.restore();
}

// The two end sequences contain the exact chairs as they roll and swivel.
// In the aisle, only the walking cycle reverses direction. The woman always
// faces forward and the wheels stay in front of her as she passes behind them.
export const rise = 820,
  walk = 1800,
  duration = rise * 2 + walk;
export const stroke = 172;

export function createRenderer(canvas, assets) {
  const ctx = canvas.getContext('2d');
  const { head, walk: gait, pose } = assets.frames;
  const mark = new Path2D(assets.frames.mark);

  function draw(sheet, frame, x, y = 0, flip = false) {
    const [u, v, w, h, dx, dy] = frame.rect;
    ctx.save();
    ctx.translate(580 + x, 413 - y);
    if (flip) ctx.scale(-1, 1);
    ctx.drawImage(sheet, u, v, w, h, dx, dy, w, h);
    ctx.restore();
  }

  // The head and bun are separate passes from the same Blender camera.
  // Mix neighboring poses about each part's projected pivot on a transparent
  // surface so the silhouette stays opaque where the views overlap.
  const tile = document.createElement('canvas');
  const scale = canvas.width / 1160;
  const radius = 96;
  tile.width = tile.height = radius * 2 * scale;
  const mix = tile.getContext('2d');
  mix.globalCompositeOperation = 'lighter';

  function portrait([x, y], yaw, tilt) {
    const angle = Math.min(120, Math.abs(yaw));
    const views = [];
    function row(level, weight) {
      if (!weight) return;
      // Level: 0°…120° by 2°. Tilted: 14°…74° by 4°, eight degrees between rows.
      const start = level ? 61 + 16 * (level < 0 ? level + 2 : level + 1) : 0;
      const column = level ? clamp((angle - 14) / 60) * 15 : angle / 2;
      const left = Math.floor(column);
      const fraction = column - left;
      for (let i = left; i <= Math.ceil(column); i++) {
        const deg = level ? 14 + 4 * i : 2 * i;
        // Component of the residual rotation along the camera's viewing axis.
        const roll = (tilt - level * 8) * Math.sin(angle * rad) * Math.cos(18.5 * rad)
          - (angle - deg) * Math.sin(18.5 * rad);
        views.push({
          index: 2 * (start + i),
          weight: weight * (i === left ? 1 - fraction : fraction),
          roll: roll * rad,
        });
      }
    }
    const level = Math.max(-2, Math.min(2, tilt / 8));
    const low = Math.floor(level);
    row(low, 1 - (level - low));
    row(low + 1, level - low);

    for (let layer = 0; layer < 2; layer++) {
      if (views.length === 1) {
        draw(assets.head, head[views[0].index + layer], x, y, yaw < 0);
        continue;
      }
      let cx = 0, cy = 0;
      mix.clearRect(0, 0, tile.width, tile.height);
      for (const { index, weight, roll } of views) {
        const { rect, pivot: [px, py] } = head[index + layer];
        const [u, v, w, h, dx, dy] = rect;
        cx += px * weight;
        cy += py * weight;
        mix.save();
        mix.translate(tile.width / 2, tile.height / 2);
        mix.scale(scale, scale);
        mix.rotate(roll);
        mix.globalAlpha = weight;
        mix.drawImage(assets.head, u, v, w, h, dx - px, dy + py, w, h);
        mix.restore();
      }
      ctx.save();
      ctx.translate(580 + x, 413 - y);
      if (yaw < 0) ctx.scale(-1, 1);
      ctx.drawImage(tile, cx - radius, -cy - radius, radius * 2, radius * 2);
      ctx.restore();
    }
  }

  return ({ side, time, elapsed, look, nod, levels }) => {
    const direction = side === 0 ? 1 : -1;
    const moving = elapsed !== null;
    const crossing = moving && elapsed >= rise && elapsed < rise + walk;
    const arriving = moving && elapsed >= rise + walk;
    const station = arriving ? 1 - side : side;
    const progress = moving ? clamp((arriving ? duration - elapsed : elapsed) / rise) : 0;
    const step = Math.round((time[station] / stroke) * 4) % 24;
    const frames = [pose[45], pose[91]];
    if (!crossing) frames[station] = pose[46 * station + (moving ? 24 + Math.round(progress * 20) : step)];
    let model = frames[station],
      neck = model.neck;
    let turn = (station === 0 ? 44 : -44) + look.yaw;
    let tilt = look.pitch;
    let center = 0;
    if (crossing) {
      const phase = (elapsed - rise) / walk;
      // The camera and the feet must advance on the same frame. Moving the
      // camera between poses would slide the planted shoe across the platform.
      model = gait[Math.round(phase * (gait.length - 1))];
      center = direction * model.x;
      neck = [direction * model.neck[0], model.neck[1]];
      // Look towards the next desk just before the shoulders start to turn.
      turn = direction * (-30 - 58 * smooth(phase / 0.17) + 48 * smooth((phase - 0.64) / 0.34));
      tilt = 0;
    } else if (moving) {
      const resting = station === 0 ? 44 : -44;
      const facing = -direction * (arriving ? 40 : 30);
      const pivot = smooth((progress - 0.18) / 0.82);
      turn = lerp(resting + look.yaw, facing, pivot);
      tilt *= 1 - pivot;
    }
    ctx.setTransform(canvas.width / 1160, 0, 0, canvas.height / 556, 0, 0);
    ctx.clearRect(0, 0, 1160, 556);
    ctx.drawImage(assets.room, 0, 0, 1160, 556);
    displays.forEach((d, i) => {
      screen(ctx, mark, d, time[i] / stroke, levels[i]);
      lights(ctx, i, levels[i]);
    });
    for (const frame of frames) {
      const [x, y] = frame.chair;
      shadow(ctx, x, y, 94, 25, 0.3);
      shadow(ctx, x, y - 2, 62, 14, 0.2);
    }
    const sign = crossing ? direction : 1;
    if (model.key) pushKey(ctx, model.key);
    for (const [x, floor, lift = 0] of model.feet) {
      shadow(ctx, sign * x, floor, 44, 10, 0.38 * clamp(1 - lift / 16));
    }
    if (crossing) draw(assets.walk, model, center, 0, direction < 0);
    draw(assets.pose, frames[0], -214.44);
    draw(assets.pose, frames[1], 214.44);
    portrait(neck, turn + nod, tilt);
  };
}

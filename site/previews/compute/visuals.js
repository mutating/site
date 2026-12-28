// Normalized drawing space for the five procedural illustrations.
function illustrate(canvas) {
  const dark = document.documentElement.dataset.theme === "dark";
  const ctx = canvas.getContext("2d");
  const art = canvas.dataset.art;
  const wide = art === "team";
  const size = canvas.closest(".gallery") ? 480 : 1220;
  canvas.width = wide ? size * 2 : size;
  canvas.height = size;
  ctx.scale(size / 1000, size / 1000);
  ctx.translate(wide ? 1000 : 500, 500);
  let seed = 1609;
  function rand() {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const { sin, cos, PI, sqrt, pow } = Math;
  const tau = 2 * PI;
  const pink = dark ? "#ff4099" : "#ff107d";
  const deep = dark ? "#ffc9dc" : "#480723";
  function point(x, y, r, color, alpha = 1) {
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.fillRect(x - r / 2, y - r / 2, r, r);
  }
  function path(count, coords, color, width = 1, alpha = 1) {
    ctx.beginPath();
    for (let j = 0; j <= count; j++) ctx.lineTo(...coords(j / count));
    ctx.strokeStyle = color;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = width;
    ctx.stroke();
  }
  function glow(x, y, r, alpha = 0.3) {
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, pink);
    g.addColorStop(1, "#ff208600");
    ctx.fillStyle = g;
    ctx.globalAlpha = alpha;
    ctx.fillRect(x - r, y - r, r * 2, r * 2);
  }
  // A grainy membrane shaded by depth and a light above the pool.
  function cell(x, y, r, twist = 0) {
    glow(x, y, r * 1.55, 0.38);
    const n = Math.ceil(78000 * (r / 200) ** 1.5);
    for (let j = 0; j < n; j++) {
      const a = j * 2.399963,
        h = (2 * j) / n - 1,
        s = sqrt(1 - h * h);
      const u = s * cos(a),
        v = s * sin(a);
      const ripple =
        1 +
        0.065 * sin(5 * u + twist) * cos(5 * v + 2 * h) +
        0.025 * sin(10 * v - 4 * u + twist);
      const radius = r * (ripple + 0.02 * rand());
      const light = -0.4 * u - 0.64 * v + 0.62 * h + 0.08 * sin(15 * u + 8 * v);
      const shade =
        light > 0.89
          ? "#fff1ed"
          : light > 0.6
            ? "#ff97bd"
            : light > 0.09
              ? "#ff247d"
              : light > -0.38
                ? "#bc004e"
                : "#450629";
      point(
        x + radius * u,
        y + radius * v,
        1.4 + rand() * 2.1,
        shade,
        h < 0 ? 0.19 : 0.85,
      );
    }
    for (let j = 0; j < r * 3; j++) {
      const a = tau * rand(),
        d = r * (1.02 + rand() ** 3 * 0.37);
      point(x + cos(a) * d, y + sin(a) * d, rand() * 3, pink, 0.55);
    }
  }
  if (art === "pool") {
    const orbits = [
      [-337, -178, 82],
      [98, -350, 65],
      [332, -96, 108],
      [225, 293, 65],
      [-185, 317, 94],
      [-389, 102, 36],
    ];
    for (const [x, y, r] of orbits) {
      for (let j = 0; j < 46; j++) {
        const bend = rand() * 155 - 18;
        path(
          90,
          (t) => [
            x * t - (y / 400) * sin(t * PI) * bend,
            y * t + (x / 400) * sin(t * PI) * bend,
          ],
          j % 3 ? pink : deep,
          1.25,
          0.38,
        );
      }
      cell(x, y, r, x);
    }
    cell(0, 0, 207);
    for (let i = 0; i < 3; i++) {
      const tilt = (i * PI) / 3 + 0.4;
      for (let j = 0; j < 1950; j++) {
        const t = rand() * tau;
        const u = cos(t) * (434 + rand() * 9),
          v = sin(t) * (249 + rand() * 6);
        point(
          u * cos(tilt) - v * sin(tilt),
          v * cos(tilt) + u * sin(tilt),
          rand() * 2.5,
          pink,
          0.57,
        );
      }
    }
  }
  if (art === "cost") {
    ctx.rotate(-0.28);
    glow(0, 10, 465, 0.32);
    // A stack of seven engraved layers. The two free ones are highlighted.
    for (let k = 0; k < 7; k++) {
      const y = 251 - k * 86;
      const rim = (t, d) => [
        d * cos(t),
        y + d * (sin(t) * 0.38 + 0.05 * sin(6 * t + k * 0.65)),
      ];
      for (let j = 0; j < 310; j++) {
        const d = 350 - j * 1.07;
        path(
          280,
          (t) => rim(t * tau, d),
          j % 8 === 0 ? deep : k > 4 ? "#ff0879" : "#e85388",
          j % 8 === 0 ? 1.4 : 1.1,
          j % 8 === 0 ? 0.62 : 0.24,
        );
      }
      for (let j = 0; j < 640; j++) {
        const t = (j * PI) / 640;
        const [x, v] = rim(t, 350);
        path(2, (u) => [x, v + u * 19], j % 8 ? pink : deep, 1.5, 0.86);
      }
      for (let j = 0; j < 1200; j++) {
        const [x, v] = rim(rand() * tau, 350 + rand() ** 3 * 64);
        point(x, v, rand() * 3, pink, rand());
      }
    }
  }
  if (art === "code") {
    // Project parallel strands of a trefoil in depth order.
    const pieces = [];
    for (let j = 0; j < 126; j++) {
      const a = (tau * j) / 126;
      const d = 56 + rand() * 38;
      for (let k = 0; k < 720; k++) {
        const t = (tau * k) / 720,
          b = a + t * 4;
        const r = 268 + 129 * cos(3 * t) + d * cos(b);
        const x = r * cos(2 * t),
          y = r * sin(2 * t),
          z = 155 * sin(3 * t) + d * sin(b);
        pieces.push([x, y * 0.89 - z * 0.45, z * 0.89 + y * 0.45, j, k]);
      }
    }
    glow(0, 0, 490, 0.23);
    const last = [];
    for (const [x, y, z, j, k] of pieces) last[j * 720 + k] = [x, y, z];
    pieces.sort((a, b) => a[2] - b[2]);
    ctx.rotate(-0.42);
    ctx.scale(0.94, 0.94);
    for (const [x, y, z, j, k] of pieces) {
      const [a, b] = last[j * 720 + ((k + 1) % 720)];
      const highlight = j % 14 === 0 || k % 90 === 0;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(a, b);
      ctx.globalAlpha = highlight ? 0.92 : 0.38 + z * 0.0008;
      ctx.strokeStyle = highlight ? deep : z > 120 ? "#ff69a9" : pink;
      ctx.lineWidth = highlight ? 2.4 : 1.25;
      ctx.stroke();
      if (rand() < 0.035)
        point(
          x + rand() * 52 - 26,
          y + rand() * 52 - 26,
          rand() * 3.5,
          pink,
          0.76,
        );
    }
  }
  if (art === "team") {
    // A rising and falling surface represents available capacity over time.
    for (let j = 0; j < 138; j++) {
      const z = j / 137;
      const surface = (t) => {
        const x = t * 2000 - 1000;
        const height = pow(Math.abs(x / 1000), 1.75) * 410;
        const ripple =
          sin(10 * t + z * 5) * 0.23 +
          sin(22 * t - z * 3) * 0.22 +
          cos(32 * t + z * 4) * 0.1;
        return [
          x,
          346 + z * 193 - height * (1.52 + ripple) - 72 * sin(9 * t + z * 6),
        ];
      };
      path(
        350,
        surface,
        j % 12 ? pink : deep,
        j % 12 ? 1.4 : 2.5,
        0.28 + 0.48 * z,
      );
      for (let k = 0; k < 110; k++) {
        const [x, y] = surface(rand());
        point(x, y - 190 * rand() ** 5, rand() * 3, pink, rand());
      }
    }
  }
  if (art === "trust") {
    glow(0, 0, 465, 0.3);
    const project = (x, y, z) => [(x - y) * 0.85, (x + y) * 0.43 - z * 0.94];
    for (const face of [-1, 1]) {
      if (face === 1) cell(0, 0, 156);
      for (let f = 0; f < 3; f++) {
        for (let i = 0; i <= 42; i++) {
          for (let axis = 0; axis < 2; axis++) {
            const line = (t) => {
              const p = [i / 21 - 1, t * 2 - 1];
              if (axis) p.reverse();
              p.splice(f, 0, face);
              const [x, y, z] = p;
              const d = 237 + 8 * sin(x * 4 + z * 3) * cos(y * 5 + z * 2);
              return project(x * d, y * d, z * d);
            };
            const edge = i % 42 === 0;
            path(
              54,
              line,
              edge ? deep : pink,
              edge ? 2.5 : 1.25,
              edge ? 0.94 : face < 0 ? 0.18 : 0.48,
            );
            for (let j = 0; j < 36; j++) {
              const [x, y] = line(rand());
              point(x + rand() * 9, y + rand() * 9, rand() * 2.8, pink, 0.57);
            }
          }
        }
      }
    }
  }
}
document.querySelectorAll("canvas[data-art]").forEach(illustrate);

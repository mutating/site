import { readFileSync, mkdirSync, copyFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = fileURLToPath(new URL(".", import.meta.url));
const out = resolve(process.argv[2] || join(here, "dist"));
const assets = join(here, "../../themes/mutating/static");
mkdirSync(out, { recursive: true });
for (const file of ["demo.js", "style.css", "visuals.js"])
  copyFileSync(join(here, file), join(out, file));
for (const file of [
  "fonts/science-gothic-wordmark.woff2",
  "fonts/geist/geist-98bbbccb.woff2",
  "fonts/geist/geist-875ccdd4.woff2",
  "fonts/geist-mono/geist-mono-013b2f2f.woff2",
  "fonts/geist-mono/geist-mono-44e03052.woff2",
])
  copyFileSync(join(assets, file), join(out, file.split("/").pop()));

const concepts = [
  [
    "pool",
    "Личный пул",
    "День из жизни домашнего пула.",
    "Разные<br>устройства.<br><em>Один пул.</em>",
    "Объедините ноутбук, телефон и домашний ПК в Mutating Compute. В часы простоя они выполняют ваши задачи. Вернулись к работе? Все ресурсы снова ваши.",
    "Посмотреть пример",
    "day",
    "Начните с двух устройств.",
  ],
  [
    "cost",
    "Экономика",
    "Сколько стоят вычисления на своём железе?",
    "Зачем арендовать<br><em>то, что уже ваше?</em>",
    "Запускайте сборки и тесты на своей технике в часы простоя. С Mutating Compute первые два устройства в личном пуле бесплатны.",
    "Рассчитать расходы",
    "bill",
    "Подключите первый компьютер бесплатно.",
  ],
  [
    "code",
    "Python и CI",
    "От локального запуска к параллельным задачам.",
    "Один скрипт.<br><em>Целый пул.</em>",
    "Отладьте команду в локальной папке. Подключите Mutating Compute и распределите работу между свободными устройствами через тот же Python API.",
    "Пройти практикум",
    "lab",
    "Готовы к первому запуску?",
  ],
  [
    "team",
    "Для организаций",
    "Как меняется мощность пула в течение дня.",
    "Офис пустеет.<br><em>Пул растёт.</em>",
    "Пока команда отдыхает, её компьютеры могут собирать проекты и прогонять тесты. Mutating Compute объединяет свободные машины в общий пул организации.",
    "Сравнить часы",
    "shift",
    "Подключите технику команды.",
  ],
  [
    "trust",
    "Изоляция",
    "Кто может использовать ваши устройства?",
    "Свои команды.<br><em>Ноль доверия.</em>",
    "Ваши устройства выполняют только задачи из доверенных источников. Даже для вашей собственной команды Mutating Compute создаёт одноразовую виртуальную машину.",
    "Проверить запрос",
    "journey",
    "Ваши устройства. Ваши правила.",
  ],
];
const page = (id, title, html, theme = "light") =>
  writeFileSync(
    join(out, id + ".html"),
    `<!doctype html>
<html lang="ru" data-theme="${theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>${title} · Mutating Compute</title>
<link rel="stylesheet" href="style.css"><script defer src="visuals.js"></script><script defer src="demo.js"></script></head><body class="${id}">${html}</body></html>`,
  );
const brand =
  '<a class="brand" href="https://mutating.tech/ru/"><i></i>TMC</a>';
const toggle = '<button class="theme" aria-label="Сменить тему">◐</button>';
const agent =
  '<a class="cta" href="agent.html">Скачать агент <span>↗</span></a>';
const repo = (name) =>
  `<a class="repo" href="https://github.com/mutating/${name}">${name} ↗</a>`;
const navs = {
  pool: { day: "Один день", continuum: "Пул", jobs: "Задачи", plans: "Тарифы" },
  cost: { bill: "Калькулятор", meter: "Расходы", questions: "Условия" },
  code: {
    lab: "Практикум",
    balance: "Пакеты",
    integrations: "CI и pytest",
    runtime: "Среда",
  },
  team: {
    shift: "Нагрузка",
    pilot: "Пилот",
    budget: "Бюджет",
    departments: "Команда",
  },
  trust: {
    journey: "Запрос",
    boundary: "Контроль",
    paths: "Источники",
    access: "Доступ",
  },
};
for (const [
  i,
  [id, name, desc, title, lead, more, target, end],
] of concepts.entries()) {
  const dark = ["code", "team"].includes(id);
  copyFileSync(join(here, "art", id + ".webp"), join(out, id + ".webp"));
  const story = readFileSync(join(here, "stories", id + ".html"), "utf8")
    .replaceAll(
      "{{platforms}}",
      "macOS ✦ Android ✦ Android TV (64 бит) ✦ Linux ✦ Windows ✦ Облако по выбору ✦ ".repeat(
        6,
      ),
    )
    .replace(/{{(\w+)}}/g, (_, lib) => repo(lib));
  const extra = {
    pool: "",
    cost: "",
    code: '<div class="command"><b>$</b> pip install throng mutacomp</div>',
    team: '<a class="gauge" href="#shift"><span id="clock"></span><span id="free"></span> ↓</a>',
    trust: "",
  };
  const intro = `<div class="intro"><small>Mutating Compute <b>✦ Скоро</b></small><h1>${title}</h1><p>${lead}</p>${extra[id]}<div class="actions">${agent}<a href="#${target}">${more} ↓</a></div></div>`;
  const art = `<figure><img src="${id}.webp" alt="" fetchpriority="high"></figure>`;
  const closing = {
    pool: `<section class="end"><div><small>Mutating Compute Agent</small><h2>${end}</h2>${agent}</div><img src="${id}.webp" loading="lazy" alt=""></section>`,
    cost: `<section class="bottom"><small>Личный пул</small><h2>${end}</h2><div class="actions">${agent}<a href="#bill">Вернуться к расчёту ↑</a></div></section>`,
    code: `<section class="bottom"><small>Quick start</small><h2>${end}</h2><pre><code><em>$</em> pip install throng mutacomp</code></pre><div class="actions">${agent}${repo("mutacomp")}</div></section>`,
    team: `<section class="bottom"><h2>${end}</h2><div class="actions"><a class="cta" href="mailto:contact@mutating.tech">Связаться с нами ↗</a><a href="agent.html">Скачать агент ↓</a></div></section>`,
    trust: `<section class="bottom"><small>Mutating Compute Agent</small><h2>${end}</h2>${agent}</section>`,
  };
  page(
    id,
    name,
    `<header>${brand}<nav>${Object.entries(navs[id])
      .map(([key, label]) => `<a href="#${key}">${label}</a>`)
      .join("")}</nav>${toggle}<a href="index.html">Все варианты ↗</a></header>
<main><div class="hero">${intro}${art}</div>${story}
${closing[id]}</main>
<footer><a href="index.html">← Все варианты</a><a href="${concepts[(i + 1) % 5][0]}.html">Следующий вариант →</a></footer>`,
    dark ? "dark" : "light",
  );
}
page(
  "agent",
  "Скачать агент",
  `<header>${brand}${toggle}<a href="index.html">Все варианты ↗</a></header>
<main class="simple"><small>Скачать агент / Скоро</small><h1>Mutating<br><em>Compute Agent</em></h1>
<p>Готовим версии для macOS, Windows, Linux, Android и 64-битных приставок Android TV. Установщики появятся здесь после запуска.</p>
<a class="cta" href="mailto:contact@mutating.tech?subject=Mutating%20Compute%20Agent">Узнать о запуске ↗</a></main>`,
);
page(
  "index",
  "Пять вариантов",
  `<header>${brand}${toggle}<small>Обзор / 05</small></header><main class="simple"><small>Mutating Compute</small><h1>Пять <em>вариантов.</em></h1>
<div class="gallery">${concepts.map(([id, name, desc], i) => `<a href="${id}.html"><img src="${id}.webp" alt=""><small>0${i + 1} ↗</small><h3>${name}</h3><p>${desc}</p></a>`).join("")}</div></main>`,
);

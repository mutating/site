const root = document.documentElement;
document.querySelector(".theme").onclick = () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  document.querySelectorAll("canvas[data-art]").forEach(illustrate);
};
const $ = (selector) => document.querySelector(selector);
const many = (count, fn) =>
  Array.from({ length: count }, (_, i) => fn(i)).join("");
const money = (value) =>
  "$" +
  value.toLocaleString("ru-RU", {
    maximumFractionDigits: 2,
    minimumFractionDigits: Number.isInteger(value) ? 0 : 2,
  });
let fee = 0,
  stage = 0,
  example = 0;
function electricity() {
  const usage = $("#kwh").valueAsNumber,
    price = $("#rate").valueAsNumber;
  $("#total").textContent =
    usage >= 0 && price >= 0
      ? money(fee + usage * price) + " / месяц"
      : "Введите неотрицательные числа";
}
document
  .querySelectorAll(".cost input")
  .forEach((input) => (input.oninput = electricity));
const journey = [
  [
    "01 / Отправитель",
    "Ноутбук знаком",
    "Ему разрешено отправлять задания. Это ещё не повод доверять самому коду.",
  ],
  [
    "02 / Изоляция",
    "Создаём VM",
    "На свободном устройстве появляется отдельная виртуальная машина. Основная система остаётся за её пределами.",
  ],
  [
    "03 / Выполнение",
    "Внутри идёт расчёт",
    "Скрипт выполняется в одноразовой среде. После завершения результат возвращается отправителю.",
  ],
  [
    "04 / Очистка",
    "VM уничтожена",
    "Для следующего независимого запуска Compute создаст новую среду.",
  ],
  [
    "01 / Отправитель",
    "Доступ закрыт",
    "Источник не входит в круг доверенных. Команда не попадает на устройство, виртуальная машина не создаётся.",
  ],
];
function verdict() {
  const data = journey[stage];
  [...$("#verdict").children].forEach((el, i) => (el.textContent = data[i]));
  $(".chamber").dataset.stage = stage;
  $("#next").textContent = stage >= 3 ? "Сначала ↺" : "Дальше →";
}
if ($("#next"))
  $("#next").onclick = () => {
    if (stage === 4) $("[data-mode=source] button").click();
    else {
      stage = (stage + 1) % 4;
      verdict();
    }
  };
function lanes(start) {
  const count = [1, 1, 4][example];
  $("#lanes").innerHTML = many(
    count,
    (i) =>
      `<div>${example ? "VM 0" + (i + 1) : "./project"}<i style="--duration:${0.8 + 0.25 * i}s"></i></div>`,
  );
  $("#lanes").classList.toggle("running", start);
}
if ($("#run")) $("#run").onclick = () => lanes(true);
function office() {
  const h = Number($("#hour").value);
  const free = [42, 18, 6, 8, 20, 32, 24, 10, 12, 16, 28, 38, 46, 54, 56, 59][
    h - 8
  ];
  $("#time").textContent = h + ":00";
  $("#clock").textContent = h + ":00";
  $("#free").textContent = "Свободно " + free + " из 60 ПК";
  $("#count").textContent = free + " / 60";
  $("#task").textContent =
    free < 20
      ? "Большинство сотрудников на месте. Пул подхватывает отдельные задания CI."
      : free < 40
        ? "Появились свободные машины для параллельных тестов."
        : "Есть место для большой партии сборок и длительных расчётов.";
  $(".windows").innerHTML = many(
    60,
    (i) => `<i class="${(i * 17) % 60 < free ? "lit" : ""}"></i>`,
  );
}
if ($("#hour")) {
  $("#hour").oninput = office;
  office();
}
const modes = {
  day(panel, i) {
    const texts = [
      [
        "Вы за ноутбуком",
        "В GitHub Actions начинается сборка. Её подхватывает свободный ПК. Телефон и приставка тоже готовы к работе.",
      ],
      [
        "Пора на обед",
        "Ноутбук освободился. Теперь все четыре устройства могут разбирать очередь тестов.",
      ],
      [
        "Кино на большом экране",
        "Приставка занята фильмом, телефон у вас в руках. Ноутбук и ПК продолжают считать.",
      ],
    ];
    panel.querySelector("h3").textContent = texts[i][0];
    panel.querySelector("p").textContent = texts[i][1];
    document.querySelectorAll(".network span").forEach((el, n) => {
      const idle = [
        [1, 2, 3],
        [0, 1, 2, 3],
        [0, 2],
      ][i].includes(n);
      el.classList.toggle("lit", idle);
      el.dataset.status = idle ? "В пуле" : "Занято";
    });
  },
  bill(panel, i) {
    const n = [2, 7, 12][i];
    fee = [0, 4, 7.5][i];
    $(".receipt h3").textContent = n + (n === 2 ? " устройства" : " устройств");
    $(".receipt strong").textContent = money(fee);
    $(".lines").innerHTML = [
      ["Первые два", "$0"],
      [n - 2 + " × $1", money(n - 2)],
      ["Скидка пакета", "−" + money(n - 2 - fee)],
      ["Облако выключено", "$0"],
    ]
      .map(([k, v]) => `<div>${k}<b>${v}</b></div>`)
      .join("");
    $(".seeds").innerHTML = many(
      12,
      (j) => `<i class="${j < n ? "lit" : ""}"></i>`,
    );
    electricity();
  },
  weights(panel, i) {
    panel.innerHTML = (i ? [60, 40, 20] : [40, 40, 40])
      .map((n, j) => `<div>VM 0${j + 1}<i style="width:${n}%"></i>${n}</div>`)
      .join("");
  },
  source(panel, i) {
    stage = i ? 4 : 0;
    verdict();
  },
  fleet(panel, i) {
    panel.textContent = money([10, 60, 250, 500][i] * 2) + " / месяц";
  },
  code(panel, i) {
    example = i;
    lanes(false);
    $(".explain h3").textContent = [
      "Отладьте скрипт",
      "Подключите Compute",
      "Раздайте работу",
    ][i];
    $(".explain p").textContent = [
      "throng создаёт временную копию каталога. Проверьте вывод команды на своей машине.",
      "Теперь каталог отправляется в отдельную среду Compute. Строка запуска осталась прежней.",
      "Четыре независимые задачи могут идти одновременно. Для каждой создаётся свежая среда.",
    ][i];
    const manager = i
      ? "throng['mutacomp']('./project')['mutacomp']"
      : "throng('./project')['directories']";
    const run =
      i === 2
        ? `with manager.pool(size=4, reuse=False) as pool:
    for results in pool.run_many(['make a', 'make b', 'make c', 'make d']):
        print(results[0].stdout)`
        : `result = manager.run('python3 task.py')
print(result.stdout)`;
    panel.querySelector("code").innerHTML = (
      "from throng import throng\n\nmanager = " +
      manager +
      "\n" +
      run
    )
      .replace(/'[^']*'/g, "<em>$&</em>")
      .replace(/\b(from|import|with|as|for|in)\b/g, "<b>$&</b>");
  },
};
for (const group of document.querySelectorAll("[data-mode]")) {
  const buttons = [...group.children];
  function choose(i) {
    buttons.forEach((button, j) =>
      button.setAttribute("aria-pressed", i === j),
    );
    modes[group.dataset.mode](group.nextElementSibling, i);
  }
  buttons.forEach((button, i) => (button.onclick = () => choose(i)));
  choose(0);
}

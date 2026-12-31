import { expect, test, type Locator } from "@playwright/test";
import { signIn } from "./support";

test.use({ viewport: { width: 375, height: 812 } });

const option = (parent: Locator, n: number) => parent.getByRole("group", { name: "Опция " + n, exact: true });

async function enter(field: Locator, value: string) {
  // End text input before the next control scrolls the dialog in WebKit.
  await field.fill(value);
  await field.blur();
}

async function identity(row: Locator, name: string, key: string) {
  await enter(row.getByLabel("Название опции"), name);
  await enter(row.getByLabel("Ключ опции"), key);
}

/** Publish the magazine example on mobile and check that each variation keeps its own values and default. */
test("fixed and free variations on a narrow screen keep independent defaults and exact values", async ({ page, request, browserName }) => {
  const dialog = page.getByRole("dialog");
  async function preview(name: string) {
    if (process.env.INTRA_SCREENSHOTS) {
      await page.screenshot({ path: process.env.INTRA_SCREENSHOTS + "/" + browserName + "-variation-" + name + ".png", fullPage: true });
    }
  }
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  async function values(row: Locator, price: string, id: string, ship: string) {
    await enter(row.getByLabel(/Цена/), price);
    await enter(row.getByLabel(/Артикул/), id);
    await row.getByLabel(/Доставка/).selectOption(ship);
  }
  async function fits() {
    expect(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
  }

  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-variations");
  await button("Новый тип").click();
  await enter(dialog.getByLabel("Название типа"), "Журналы");
  await button("Добавить поле").click();
  await enter(dialog.getByLabel("Название поля", { exact: true }), "Подписка");
  await dialog.getByLabel("Тип значения").selectOption("variation");
  await enter(dialog.getByLabel("Поле опции", { exact: true }), "Цена");
  await dialog.getByLabel("Тип поля опции").selectOption("decimal");
  await button("Добавить поле опции").click();
  await enter(dialog.getByLabel("Поле опции", { exact: true }).last(), "Артикул");
  await button("Добавить поле опции").click();
  await enter(dialog.getByLabel("Поле опции", { exact: true }).last(), "Доставка");
  await dialog.getByLabel("Тип поля опции").last().selectOption("bool");
  await expect(dialog.getByLabel("Тип поля опции").first().locator("option")).toHaveCount(3);
  await identity(option(dialog, 1), "Нет подписки", "none");
  await button("Добавить опцию").click();
  await identity(option(dialog, 2), "Журнал А", "none");
  await button("Создать").click();
  await expect(dialog.getByRole("alert")).toContainText("уникальный ключ");
  await enter(option(dialog, 2).getByLabel("Ключ опции"), "a");
  await button("Добавить опцию").click();
  await identity(option(dialog, 3), "Журнал Б", "b");
  await option(dialog, 1).getByRole("radio").check();
  await button("Добавить поле").click();
  await enter(dialog.getByLabel("Название поля", { exact: true }).last(), "Бонус");
  await dialog.getByLabel("Тип значения").last().selectOption("variation");
  await dialog.getByLabel("Вид вариации").last().selectOption("free");
  await enter(dialog.getByLabel("Поле опции", { exact: true }).last(), "Дни");
  await fits();
  await preview("schema");
  await button("Создать").click();
  await expect(page.getByText("Тип создан")).toBeVisible();
  await expect(page.getByText("Опции задаются в тарифе.")).toBeVisible();

  await button("Новый тариф").click();
  await enter(dialog.getByLabel("Название тарифа"), "Базовый");
  const fixed = dialog.getByRole("group", { name: "Подписка", exact: true });
  const free = dialog.getByRole("group", { name: "Бонус", exact: true });
  await expect(fixed.getByLabel("Ключ опции")).toHaveCount(0);
  await expect(fixed.getByRole("button")).toHaveCount(0);
  await expect(option(fixed, 1).getByRole("radio")).toBeChecked();
  await values(option(fixed, 1), "0", "0", "false");
  await values(option(fixed, 2), "1.000000000123400", "23242", "true");
  await values(option(fixed, 3), "2", "7475", "false");
  await option(fixed, 3).getByRole("radio").check();
  await identity(option(free, 1), "Без бонуса", "none");
  await enter(option(free, 1).getByLabel(/Дни/), "0");
  await button("Добавить опцию").click();
  await identity(option(free, 2), "Удалить", "temp");
  await option(free, 2).getByRole("radio").check();
  await button("Добавить опцию").click();
  await identity(option(free, 3), "Подарок", "gift_1");
  await button("Удалить опцию 2").click();
  await expect(option(free, 1).getByRole("radio")).toBeChecked();
  await expect(option(free, 2).getByLabel("Ключ опции")).toHaveValue("gift_1");
  await option(free, 2).getByRole("radio").check();
  await expect(option(fixed, 3).getByRole("radio")).toBeChecked();
  await fits();
  await preview("values");
  await button("Создать").click();
  await expect(option(free, 2).getByLabel(/Дни/)).toHaveValue("");
  await enter(option(free, 2).getByLabel(/Дни/), "9007199254740993");
  await button("Создать").click();
  await expect(page.getByText("Тариф создан")).toBeVisible();
  await page.reload();
  const article = page.getByRole("article");
  await expect(article.locator(".default-badge")).toHaveCount(2);
  await expect(article.locator(".option-header").filter({ hasText: "По умолчанию" })).toHaveText([
    /Журнал Б/, /Подарок/,
  ]);
  await expect(article.getByText("1.000000000123400")).toBeVisible();
  await expect(article.getByText("9007199254740993")).toBeVisible();
  await expect(page.locator("html")).toHaveJSProperty("scrollWidth", 375);
  await expect(page.getByRole("button", { name: /Изменить/ })).toHaveCount(0);
  await preview("mobile");
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.getByRole("navigation", { name: "Типы тарифов" })).toBeVisible();
  await preview("catalogue");
  await button("Удалить тариф «Базовый»").click();
  await button("Удалить").click();
  await expect(page.getByText("Тариф удалён")).toBeVisible();
  await button("Удалить тип «Журналы»").click();
  await button("Удалить").click();
  await expect(page.getByText("Тип удалён")).toBeVisible();
});

test.describe("variation forms", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  /** Deleting a row must not transfer its values or radio selection to the next option. */
  test("removing rows preserves field kinds and the chosen option, even when row numbers change", async ({ page, request, browserName }) => {
    const dialog = page.getByRole("dialog");
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    const fields = dialog.getByLabel("Поле опции", { exact: true });
    await page.goto("/tariffs");
    await signIn(page, request, browserName + "-variation-fields");
    await button("Новый тип").click();
    await enter(dialog.getByLabel("Название типа"), "Выпуски");
    await button("Добавить поле").click();
    await button("Добавить поле").click();
    await enter(dialog.getByLabel("Название поля", { exact: true }).last(), " Издание ");
    await dialog.getByLabel("Тип значения").last().selectOption("variation");
    await expect(button("Удалить поле опции 1")).toHaveCount(0);
    await expect(button("Удалить опцию 1")).toHaveCount(0);
    await expect(option(dialog, 1).getByRole("radio")).toBeChecked();
    await enter(fields.first(), "Цена");
    await dialog.getByLabel("Тип поля опции").selectOption("decimal");
    await button("Добавить поле опции").click();
    await enter(fields.last(), "Черновик");
    await button("Добавить поле опции").click();
    await enter(fields.last(), " Цена ");
    await dialog.getByLabel("Тип поля опции").last().selectOption("bool");
    await button("Удалить поле опции 2").click();
    await button("Удалить поле 1").click();
    await expect(fields).toHaveCount(2);
    await expect(dialog.getByLabel("Тип поля опции").last()).toHaveValue("bool");
    await identity(option(dialog, 1), " Первое ", "a");
    await button("Добавить опцию").click();
    await identity(option(dialog, 2), "Временное", "temp");
    await button("Добавить опцию").click();
    await identity(option(dialog, 3), "Второе", "b_2");
    await option(dialog, 3).getByRole("radio").check();
    await button("Удалить опцию 2").click();
    await expect(option(dialog, 2).getByRole("radio")).toBeChecked();
    await button("Создать").click();
    await expect(dialog.getByRole("alert")).toContainText("Названия полей не должны повторяться");
    await enter(fields.last(), " В наличии ");
    await button("Добавить опцию").click();
    await identity(option(dialog, 3), "Третье", "c");
    const saving = page.waitForRequest("**/api/types");
    await button("Создать").click();
    expect((await saving).postDataJSON()).toEqual({
      name: "Выпуски",
      fields: [{
        name: "Издание", kind: "variation", mode: "fixed", default: "b_2",
        fields: [{ name: "Цена", kind: "decimal" }, { name: "В наличии", kind: "bool" }],
        options: [{ name: "Первое", key: "a" }, { name: "Второе", key: "b_2" }, { name: "Третье", key: "c" }],
      }],
    });
    await expect(page.getByText("Тип создан")).toBeVisible();
    await expect(page.locator(".option-header").filter({ hasText: "По умолчанию" })).toHaveText([/Второе/]);
    await button("Удалить тип «Выпуски»").click();
    await button("Удалить").click();
    await expect(page.getByText("Тип удалён")).toBeVisible();
  });

  /** Controls from a discarded mode must neither block submission nor supply options for a free variation. */
  test("switching the field kind or mode drops obsolete options and hidden required controls", async ({ page, request, browserName }) => {
    const dialog = page.getByRole("dialog");
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    await page.goto("/tariffs");
    await signIn(page, request, browserName + "-variation-mode");
    await button("Новый тип").click();
    await enter(dialog.getByLabel("Название типа"), "Настройки");
    await button("Добавить поле").click();
    await enter(dialog.getByLabel("Название поля", { exact: true }), "Доступ");
    await dialog.getByLabel("Тип значения").selectOption("variation");
    await identity(option(dialog, 1), "Удаляемая", "gone");
    await dialog.getByLabel("Тип значения").selectOption("bool");
    await expect(dialog.getByLabel("Вид вариации")).toHaveCount(0);
    await button("Добавить поле").click();
    await enter(dialog.getByLabel("Название поля", { exact: true }).last(), "Срок");
    await dialog.getByLabel("Тип значения").last().selectOption("variation");
    await enter(dialog.getByLabel("Поле опции", { exact: true }), "Дни");
    await identity(option(dialog, 1), "Краткий", "bad-key");
    const key = option(dialog, 1).getByLabel("Ключ опции");
    await button("Создать").click();
    expect(await key.evaluate((input: HTMLInputElement) => input.validity.patternMismatch)).toBe(true);
    await enter(key, "brief");
    await button("Добавить опцию").click();
    await identity(option(dialog, 2), "Долгий", "long");
    await option(dialog, 2).getByRole("radio").check();
    await button("Удалить опцию 2").click();
    await expect(option(dialog, 1).getByRole("radio")).toBeChecked();
    await dialog.getByLabel("Вид вариации").selectOption("free");
    await expect(dialog.getByRole("radio")).toHaveCount(0);
    await expect(dialog.getByLabel("Поле опции", { exact: true })).toHaveValue("Дни");
    const saving = page.waitForRequest("**/api/types");
    await button("Создать").click();
    expect((await saving).postDataJSON()).toEqual({
      name: "Настройки",
      fields: [
        { name: "Доступ", kind: "bool" },
        { name: "Срок", kind: "variation", mode: "free", fields: [{ name: "Дни", kind: "int" }] },
      ],
    });
    await expect(page.getByText("Тип создан")).toBeVisible();
    await expect(page.getByText("Опции задаются в тарифе.")).toBeVisible();
    await expect(page.locator(".option-header")).toHaveCount(0);
    await button("Удалить тип «Настройки»").click();
    await button("Удалить").click();
    await expect(page.getByText("Тип удалён")).toBeVisible();
  });

  /** Keep defaults independent across a size rejection and discard both when the draft is cancelled. */
  test("two free variations keep independent defaults, and a cancelled draft clears both", async ({ page, request, browserName }) => {
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    const dialog = page.getByRole("dialog");
    const names = ["Доставка", "Уведомления"];
    const fields = names.map(name => ({
      name, kind: "variation", mode: "free", fields: [{ name: "Включено", kind: "bool" }],
    }));
    const type = { id: "service", version: "v3", name: "Услуги", documents: 0, fields, plans: [] };
    // Simulate accounts changing between the preview and confirmation without changing real assignments.
    await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 3, types: [type] } }));
    await page.route("**/api/tariffs", route => route.fulfill({
      status: 503, json: { detail: "Каталог недоступен" },
    }), { times: 1 });
    const url = "**/api/types/service/plans";
    await page.route(url, route => route.fulfill({
      status: 412, json: { detail: "Число счетов изменилось. Обновите страницу." },
    }));
    // nginx can reject an oversized form before the application sends a JSON response.
    await page.route(url, route => route.fulfill({ status: 413, body: "Too large" }), { times: 1 });
    await page.goto("/tariffs");
    await signIn(page, request, browserName + "-variation-draft");
    await expect(page.getByRole("alert")).toContainText("Каталог недоступен");
    await button("Обновить").click();
    await button("Новый тариф").click();
    const groups = names.map(name => dialog.getByRole("group", { name, exact: true }));
    for (const group of groups) {
      await identity(option(group, 1), "Да", "yes");
      await group.getByRole("button", { name: "Добавить опцию" }).click();
      await option(group, 2).getByRole("radio").check();
    }
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await button("Новый тариф").click();
    await enter(dialog.getByLabel("Название тарифа"), "Общий");
    const options = [
      { name: "Нет", key: "off", values: [false] },
      { name: "Да", key: "on", values: [true] },
    ];
    for (const group of groups) {
      await expect(group.getByRole("radio")).toHaveCount(1);
      await expect(option(group, 1).getByRole("radio")).toBeChecked();
      await expect(group.getByLabel("Ключ опции")).toHaveValue("");
      await group.getByRole("button", { name: "Добавить опцию" }).click();
      for (const [index, item] of options.entries()) {
        const row = option(group, index + 1);
        await identity(row, item.name, item.key);
        await row.getByLabel(/Включено/).selectOption(String(item.values[0]));
      }
    }
    await option(groups[0], 2).getByRole("radio").check();
    await expect(option(groups[1], 1).getByRole("radio")).toBeChecked();
    const confirm = dialog.getByRole("checkbox", { name: /Счетов — 3/ });
    await button("Создать").click();
    await expect(confirm).not.toBeChecked();
    await confirm.check();
    const key = option(groups[1], 2).getByLabel("Ключ опции");
    await enter(key, "off");
    await button("Создать").click();
    await expect(dialog.getByRole("alert")).toContainText("уникальный ключ");
    await enter(key, "on");
    await button("Создать").click();
    await expect(dialog.getByRole("alert")).toContainText("1 МиБ");
    await expect(confirm).toBeChecked();
    const saving = page.waitForRequest(url);
    await button("Создать").click();
    const sent = await saving;
    expect(sent.headers()["if-match"]).toBe('"v3"');
    expect(sent.postDataJSON()).toEqual({
      name: "Общий", confirm_accounts: 3,
      values: { Доставка: { default: "on", options }, Уведомления: { default: "off", options } },
    });
    await expect(dialog.getByRole("alert")).toContainText("Число счетов изменилось");
    await expect(button("Создать")).toHaveCount(0);
    await expect(key).toBeDisabled();
    await expect(button("Обновить")).toBeVisible();
  });

  /** A validation retry must preserve the inherited option and keep similarly named price fields distinct. */
  test("the plan inherits a non-first default and keeps its draft after a nested price error", async ({ page, request, browserName }) => {
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    const dialog = page.getByRole("dialog");
    await page.goto("/tariffs");
    await signIn(page, request, browserName + "-variation-retry");
    await expect(button("Новый тип")).toBeVisible();
    const data = {
      name: "Доставка",
      fields: [
        {
          name: "Способ", kind: "variation", mode: "fixed", default: "post",
          fields: [{ name: "Цена за кг", kind: "decimal" }, { name: "Цена  за кг", kind: "decimal" }],
          options: [{ name: "Самовывоз", key: "0" }, { name: "Почта", key: "post" }],
        },
        {
          name: "Упаковка", kind: "variation", mode: "free",
          fields: [{ name: "__proto__", kind: "bool" }, { name: "constructor", kind: "int" }],
        },
      ],
    };
    const created = await page.request.post("/api/types", {
      data, headers: { Origin: new URL(page.url()).origin, "X-Requested-With": "Intra" },
    });
    expect(created.status()).toBe(201);
    const { id } = await created.json();
    await page.goto("/tariffs?type=" + id);
    await button("Новый тариф").click();
    const fixed = dialog.getByRole("group", { name: "Способ", exact: true });
    const free = dialog.getByRole("group", { name: "Упаковка", exact: true });
    await expect(option(fixed, 2).getByRole("radio")).toBeChecked();
    await expect(option(fixed, 2).getByText("Выбор типа")).toBeVisible();
    await expect(option(free, 1).getByRole("radio")).toBeChecked();
    await enter(dialog.getByLabel("Название тарифа"), "Весна");
    await enter(option(fixed, 1).getByLabel(/№1/), "0");
    await enter(option(fixed, 1).getByLabel(/№2/), "0.00");
    await enter(option(fixed, 2).getByLabel(/№1/), "1.234567890123456789");
    const price = option(fixed, 2).getByLabel(/№2/);
    await enter(price, "oops");
    await identity(option(free, 1), " Без упаковки ", "0");
    await enter(free.getByLabel(/constructor/), "-9007199254740993");
    const enabled = free.getByLabel(/__proto__/);
    await button("Создать").click();
    await expect(enabled).toHaveValue("");
    expect(await enabled.evaluate((input: HTMLSelectElement) => input.validity.valueMissing)).toBe(true);
    await enabled.selectOption("false");
    const url = "**/api/types/" + id + "/plans";
    const first = page.waitForRequest(url);
    // Enter can submit while the end of a long form is outside the viewport.
    await page.setViewportSize({ width: 375, height: 630 });
    await price.press("Enter");
    const alert = dialog.getByRole("alert");
    await expect(alert).toContainText(/Способ.*Почта.*post.*Цена/);
    await expect.soft(alert).toBeInViewport();
    await expect.soft(alert).toContainText(/№1 «Способ».*№2 «Цена\s+за кг»/);
    await expect(option(fixed, 2).getByRole("radio")).toBeChecked();
    await expect(enabled).toHaveValue("false");
    await enter(price, " 2,50 ");
    const otherPrice = option(fixed, 2).getByLabel(/№1/);
    await otherPrice.fill("1.2.3");
    await otherPrice.press("Enter");
    await expect(alert).toContainText(/№1 «Способ».*№1 «Цена за кг»/);
    await expect(alert).toBeInViewport();
    await enter(otherPrice, "1.234567890123456789");
    const retry = page.waitForRequest(url);
    await button("Создать").click();
    const sent = await retry;
    const key = (await first).headers()["idempotency-key"];
    expect(key).toBeTruthy();
    expect(sent.headers()["idempotency-key"]).toBe(key);
    expect(sent.postDataJSON()).toEqual({
      name: "Весна", confirm_accounts: 0,
      values: {
        Способ: { options: [
          { key: "0", values: ["0", "0.00"] },
          { key: "post", values: ["1.234567890123456789", "2,50"] },
        ] },
        Упаковка: { default: "0", options: [
          { key: "0", name: "Без упаковки", values: [false, "-9007199254740993"] },
        ] },
      },
    });
    await expect(page.getByText("Тариф создан")).toBeVisible();
    await page.reload();
    const article = page.getByRole("article");
    await expect(article.locator(".option-header").filter({ hasText: "По умолчанию" })).toHaveText([/Почта/, /Без упаковки/]);
    await expect(article.locator("dd")).toHaveText(["0", "0.00", "1.234567890123456789", "2.50", "Нет", "-9007199254740993"]);
    await button("Удалить тариф «Весна»").click();
    await button("Удалить").click();
    await expect(page.getByText("Тариф удалён")).toBeVisible();
    await button("Удалить тип «Доставка»").click();
    await button("Удалить").click();
    await expect(page.getByText("Тип удалён")).toBeVisible();
  });
});

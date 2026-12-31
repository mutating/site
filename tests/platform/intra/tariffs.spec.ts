import { expect, test } from "@playwright/test";
import { signIn } from "./support";

/** Two administrators working from the same snapshot must refresh after the first publication. */
test("two open forms cannot publish from a stale snapshot", async ({ page, context, request, browserName }) => {
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const dialog = page.getByRole("dialog");
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-conflict");
  await button("Новый тип").click();
  await dialog.getByLabel("Название типа").fill("Хранение");
  for (const name of ["ГиБ", " ГиБ "]) {
    await button("Добавить поле").click();
    await dialog.getByLabel("Название поля").last().fill(name);
  }
  await button("Создать").click();
  await expect(dialog.getByRole("alert")).toContainText("повторяться");
  await button("Удалить поле 2").click();
  await button("Создать").click();
  await button("Новый тариф").click();
  await dialog.getByLabel("Название тарифа").fill("Устаревший");
  await dialog.getByLabel(/ГиБ/).fill("10");
  const second = await context.newPage();
  await second.goto(page.url());
  await second.getByRole("button", { name: "Новый тариф" }).click();
  await second.getByLabel("Название тарифа").fill("Облако");
  await second.getByLabel(/ГиБ/).fill("11");
  await second.getByRole("button", { name: "Создать", exact: true }).click();
  await expect(second.getByText("Тариф создан")).toBeVisible();
  await button("Создать").click();
  await expect(dialog.getByRole("alert")).toContainText("Данные изменились");
  await expect(button("Создать")).toHaveCount(0);
  await button("Обновить").click();
  await expect(page.getByRole("heading", { name: "Облако" })).toBeVisible();
  await expect(page.getByText("Устаревший")).toHaveCount(0);
  await button("Удалить тариф «Облако»").click();
  await button("Удалить").click();
  await expect(page.getByText("Тариф удалён")).toBeVisible();
  await button("Удалить тип «Хранение»").click();
  await button("Удалить").click();
  await expect(page.getByText("Тип удалён")).toBeVisible();
});

test("retrying after a lost response creates the tariff type only once", async ({ page, request, browserName }) => {
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-retry");
  await page.getByRole("button", { name: "Новый тип" }).click();
  const name = "Повтор " + browserName;
  await page.getByLabel("Название типа").fill(name);
  const create = page.getByRole("button", { name: "Создать", exact: true });
  let committed = "";
  await page.route("**/api/types", async route => {
    const result = await route.fetch();
    expect(result.status()).toBe(201);
    committed = (await result.json()).id;
    await route.abort();
  }, { times: 1 });
  await create.click();
  await expect(page.getByRole("alert")).toContainText(/Нет ответа от Intra.*повторите отправку из этой же формы/);
  await create.click();
  await expect(page.getByText("Тип создан")).toBeVisible();
  const catalogue = await (await page.request.get("/api/tariffs")).json();
  expect(catalogue.types.filter((item: { name: string }) => item.name === name))
    .toEqual([expect.objectContaining({ id: committed })]);
  await page.getByRole("button", { name: "Удалить тип «" + name + "»" }).click();
  await page.getByRole("button", { name: "Удалить", exact: true }).click();
  await expect(page.getByText("Тип удалён")).toBeVisible();
});

test("a lost plan response and a concurrent deletion cannot duplicate a tariff", async ({ page, request, browserName, context }) => {
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-plan-retry");
  await button("Новый тип").click();
  await page.getByLabel("Название типа").fill("Ресурсы");
  await button("Создать").click();
  await button("Новый тариф").click();
  await page.getByLabel("Название тарифа").fill("Старый");
  await button("Создать").click();
  await expect(button("Удалить тариф «Старый»")).toBeVisible();
  const second = await context.newPage();
  await second.goto(page.url());
  await expect(second.getByRole("button", { name: "Удалить тариф «Старый»" })).toBeVisible();
  await button("Новый тариф").click();
  await page.getByLabel("Название тарифа").fill("Новый");
  await page.route("**/api/types/*/plans", async route => {
    expect((await route.fetch()).status()).toBe(201);
    await route.abort();
  }, { times: 1 });
  await button("Создать").click();
  await expect(page.getByRole("alert")).toContainText(/Нет ответа от Intra.*повторите отправку из этой же формы/);
  await second.getByRole("button", { name: "Удалить тариф «Старый»" }).click();
  await second.getByRole("button", { name: "Удалить", exact: true }).click();
  await expect(second.getByText("Тариф удалён")).toBeVisible();
  await button("Создать").click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText("Обновите страницу");
  await button("Обновить").click();
  await expect(page.getByRole("article")).toHaveCount(1);
  await button("Удалить тариф «Новый»").click();
  await button("Удалить").click();
  await expect(page.getByText("Тариф удалён")).toBeVisible();
  await button("Удалить тип «Ресурсы»").click();
  await button("Удалить").click();
  await expect(page.getByText("Тип удалён")).toBeVisible();
});

// Chromium can change its timezone while the editor is open via the DevTools session.
test.use({ timezoneId: async ({ browserName }, use) => {
  await use(browserName === "chromium" ? undefined : "Asia/Kolkata");
} });

test("identically named types remain distinct during selection and deletion", async ({ page, request, browserName }) => {
  const types = ["Облако", "Облако", " Облако "].map((name, i) => ({
    id: "12345678-ffff-4000-8000-00000000000" + i, name, version: "v" + i, documents: 0, fields: [], plans: [],
  }));
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types } }));
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-same-type");
  const nav = page.getByRole("navigation", { name: "Типы тарифов" });
  const names = nav.locator("button span:first-child");
  await expect(names).toHaveCount(3);
  const labels = await names.allInnerTexts();
  expect(new Set(labels).size).toBe(3);
  await nav.getByRole("button").first().click();
  await page.getByRole("button", { name: /Удалить тип/ }).click();
  await expect(page.locator("dialog h3")).toContainText(labels[0]);
  await page.getByRole("button", { name: "Отмена" }).click();
  await page.setViewportSize({ width: 375, height: 812 });
  const select = page.getByRole("combobox", { name: "Тип тарифа" });
  await expect(select.locator("option")).toHaveText(labels);
  await select.selectOption({ label: labels[1] });
  await expect(page).toHaveURL("/tariffs?type=" + types[1].id);
  await expect(page.getByRole("button", { name: /Изменить тип/ })).toHaveCount(0);
  await page.getByRole("button", { name: /Удалить тип/ }).click();
  await expect(page.locator("dialog h3")).toContainText(labels[1]);
  await expect(page.locator("dialog h3")).not.toContainText(labels[0]);
});

test("zero-width characters cannot hide duplicate type or field labels", async ({ page, request, browserName }) => {
  const fields = ["Цена", "Цена\u200b"].map(name => ({ name, kind: "int" }));
  const types = ["Хранение", "Хранение\u200b"].map((name, i) => ({
    name, fields, id: "type" + i, version: "v", documents: 0, plans: [],
  }));
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types } }));
  await page.route("**/api/types/type0/plans", route => route.fulfill({ json: { id: "new" } }));
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-zero-width");
  for (const selector of [".groups button span:first-child", ".detail dt"]) {
    const labels = page.locator(selector);
    await expect(labels).toHaveCount(2);
    const rendered = (await labels.allInnerTexts()).map(text => text.replace(/\u200b/g, ""));
    expect.soft(new Set(rendered).size).toBe(2);
  }
  await page.getByRole("button", { name: "Новый тариф" }).click();
  await page.getByLabel("Название тарифа").fill("Пробный");
  await page.locator('[name="field0"]').fill("2");
  await page.locator('[name="field1"]').fill("3");
  const sent = page.waitForRequest("**/api/types/type0/plans");
  await page.getByRole("button", { name: "Создать", exact: true }).click();
  expect((await sent).postDataJSON().values).toEqual({ "Цена": "2", "Цена\u200b": "3" });
});

/** Show stored names across line breaks so the administrator can identify the requested record. */
test("line breaks in stored names remain readable", async ({ page, request, browserName }) => {
  const group = { id: "cloud", name: "Cloud\nBasic", version: "v", documents: 0, fields: [], plans: [] };
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types: [group] } }));
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-multiline");
  await expect(page.getByRole("button", { name: "Удалить тип «Cloud Basic»" })).toBeVisible();
});

/** Legacy records must be distinguishable even though immutable names cannot be changed. */
test("existing unnamed records can be identified without renaming", async ({ page, request, browserName }) => {
  const plan = {
    id: "old", name: "", version: "v1", published_at: "2026-03-15T10:00:00Z",
    users: 0, accounts: 0, values: { cores: "2" },
  };
  const group = { id: "compute", name: "", version: "a", documents: 0, fields: [{ name: "cores", kind: "int" }], plans: [plan] };
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types: [group] } }));
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-unnamed");
  await expect(page.getByRole("button", { name: "Удалить тип «Без названия»" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Удалить тариф «Без названия»" })).toBeVisible();
  await expect(page.locator("article dd")).toHaveText("2");
});

test("visually identical field names retain distinct labels and exact keys", async ({ page, request, browserName }) => {
  const fields = ["Цена за час", "Цена  за час", "Цена за час · №1"].map(name => ({ name, kind: "decimal" }));
  const plan = {
    id: "base", name: "Базовый", version: "v1", published_at: "2026-03-15T10:00:00Z",
    users: 0, accounts: 0, values: { "Цена за час": "5", "Цена  за час": "8", "Цена за час · №1": "11" },
  };
  const type = { id: "cloud", name: "Cloud", fields, documents: 0, plans: [plan], version: "a" };
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types: [type] } }));
  await page.route("**/api/types/cloud/plans", route => route.fulfill({ json: { id: plan.id } }));
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-labels");
  await expect(page.locator("article dt")).toHaveCount(3);
  const labels = await page.locator("article dt").allInnerTexts();
  expect(new Set(labels.map(s => s.trim().replace(/\s+/g, " "))).size).toBe(3);
  await page.getByRole("button", { name: "Новый тариф" }).click();
  await page.getByLabel("Название тарифа").fill("Next");
  await page.getByLabel(/Цена за час.*№1 Десятичное/).fill("5");
  await page.getByLabel(/Цена за час.*№3 Десятичное/).fill("11");
  await page.getByLabel(/Цена за час.*№2/).fill("9");
  const saving = page.waitForRequest("**/api/types/cloud/plans");
  await page.getByRole("button", { name: "Создать", exact: true }).click();
  expect((await saving).postDataJSON().values).toEqual({ ...plan.values, "Цена  за час": "9" });
});

/** Keep the submitted draft stable in flight and editable again if validation fails. */
test("a pending creation freezes the submitted values and lets the admin correct errors", async ({ page, request, browserName }) => {
  const plan = {
    id: "limited", name: " Basic ", version: "v1", published_at: "2026-03-15T10:00:00Z",
    users: 0, accounts: 0, values: { price: "5" },
  };
  const fields = [{ name: "price", kind: "decimal" }];
  const group = { id: "cloud", name: "  Cloud ", version: "a", documents: 0, fields, plans: [plan] };
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types: [group] } }));
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/types/cloud/plans", async route => {
    await gate;
    await route.fulfill({ status: 409, json: { detail: "Проверьте цену." } });
  });
  await page.goto("/tariffs");
  await signIn(page, request, browserName + "-saving");
  await page.getByRole("button", { name: "Новый тариф" }).click();
  await page.getByLabel("Название тарифа").fill("Next");
  const price = page.getByLabel(/price/);
  await price.fill("10");
  const sent = page.waitForRequest("**/api/types/cloud/plans");
  await page.getByRole("button", { name: "Создать", exact: true }).click();
  const captured = (await sent).postDataJSON();
  await expect(price).toBeDisabled();
  await expect(page.getByLabel("Название тарифа")).toBeDisabled();
  expect(captured.name).toBe("Next");
  expect(captured.values).toEqual({ price: "10" });
  release();
  await expect(page.getByRole("alert")).toHaveText("Проверьте цену.");
  await expect(price).toBeEditable();
  await expect(price).toHaveValue("10");
  await page.getByRole("button", { name: "Отмена" }).click();
  let create!: () => void;
  const saving = new Promise<void>(resolve => { create = resolve; });
  await page.route("**/api/types", async route => {
    await saving;
    await route.fulfill({ json: { id: group.id } });
  });
  await page.getByRole("button", { name: "Новый тип" }).click();
  await page.getByLabel("Название типа").fill("Custom");
  await page.getByRole("button", { name: "Добавить поле" }).click();
  await page.getByLabel("Название поля").fill("cores");
  await page.getByRole("button", { name: "Создать" }).click();
  await expect(page.getByRole("button", { name: "Сохранение…" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Добавить поле" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Удалить поле 1" })).toBeDisabled();
  await expect(page.getByLabel("Тип значения")).toBeDisabled();
  create();
  await expect(page.getByText("Тип создан")).toBeVisible();
});

test("a removed type cannot silently switch the editor to another tariff", async ({ page, request, browserName }) => {
  const first = { id: "first", name: "Хранение", version: "1", documents: 0, fields: [], plans: [] };
  const second = { ...first, id: "second", name: "Резерв" };
  let types = [first, second];
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types } }));
  await page.route("**/api/types/second", route => {
    types = [first];
    return route.fulfill({ status: 404, json: { detail: "Запись не найдена." } });
  });
  await page.goto("/tariffs?type=second");
  await signIn(page, request, browserName + "-removed");
  await page.getByRole("button", { name: "Удалить тип «Резерв»" }).click();
  await page.getByRole("button", { name: "Удалить", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Запись не найдена.");
  await page.getByRole("button", { name: "Обновить" }).click();
  await expect(page.getByRole("button", { name: /Хранение/ }).first()).toBeVisible();
  await expect(page).toHaveURL("/tariffs");
  await expect(page.getByRole("alert")).toContainText("Тип тарифа больше недоступен");
  await expect(page.getByRole("button", { name: "Новый тариф" })).toHaveCount(0);
  await page.getByRole("button", { name: /Хранение/ }).click();
  await expect(page).toHaveURL("/tariffs?type=first");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Новый тариф" })).toBeVisible();
});

test("a stale editor cannot submit changes as a different administrator", async ({ page, context, request, browserName }) => {
  // Simulate a tab that missed the other tab's notification.
  await page.addInitScript(() => { Object.defineProperty(window, "BroadcastChannel", { value: undefined }); });
  await page.goto("/tariffs");
  const original = browserName + "-original";
  const replacement = browserName + "-replacement";
  await signIn(page, request, original);
  await expect(page.getByText(original)).toBeVisible();
  const missed = await context.newPage();
  await missed.addInitScript(() => { Object.defineProperty(window, "BroadcastChannel", { value: undefined }); });
  await missed.goto("/tariffs");
  await expect(missed.getByText(original)).toBeVisible();
  await page.getByRole("button", { name: "Новый тип" }).click();
  await page.getByLabel("Название типа").fill("Не сохранять");
  const second = await context.newPage();
  await second.goto("/");
  await second.getByRole("button", { name: "Выйти" }).click();
  await signIn(second, request, replacement);
  await expect(second.getByText(replacement)).toBeVisible();
  await expect(page.getByText(original)).toBeVisible();
  const result = page.waitForResponse("**/api/types");
  await page.getByRole("button", { name: "Создать" }).click();
  expect((await result).status()).toBe(412);
  await expect(page.getByRole("alert")).toContainText("другой администратор");
  await page.getByRole("button", { name: "Обновить" }).click();
  await expect(page.getByText(replacement)).toBeVisible();
  await expect(page.getByText("Создайте первый тип тарифа")).toBeVisible();

  // A failed logout remounts the catalogue. Retrying it must also refresh the session.
  const logout = missed.waitForResponse("**/api/session");
  await missed.getByRole("button", { name: "Выйти" }).click();
  expect((await logout).status()).toBe(412);
  await missed.getByRole("button", { name: "Обновить" }).click();
  await expect(missed.getByText(replacement)).toBeVisible();
  await expect(missed.getByText("Создайте первый тип тарифа")).toBeVisible();
  await expect(missed.getByRole("alert")).toHaveCount(0);
});

test.describe("UTC date outside the local input range", () => {
  test.use({ timezoneId: "America/New_York" });

  /** Display dates outside the usual local calendar range without changing the publication instant. */
  test("an early UTC publication is displayed without moving it", async ({ page, request, browserName }) => {
    const plan = {
      id: "early", name: "Ранний", version: "v1", published_at: "0001-01-01T00:00:00+00:00",
      users: 0, accounts: 0, values: {},
    };
    const type = { id: "old", name: "Legacy", version: "v1", documents: 0, fields: [], plans: [plan] };
    await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types: [type] } }));
    await page.goto("/tariffs");
    await signIn(page, request, browserName + "-boundary");
    await expect(page.locator("article time")).toHaveText(plan.published_at);
    await page.getByRole("button", { name: "Удалить тариф «Ранний»" }).click();
    await expect(page.locator("dialog time")).toHaveText(plan.published_at);
  });
});

test.describe("publication across a daylight saving transition", () => {
  test.use({ timezoneId: "Europe/Berlin" });

  test("both occurrences of a repeated hour can be chosen and identified", async ({ page, request, browserName }) => {
    const plans = ["00:30:00.123456", "01:30:00.123456", "01:30:00.123457"].map((time, index) => ({
      id: "fall" + index, name: "Осень", version: "v1", published_at: "2027-10-31T" + time + "Z",
      users: 0, accounts: 0, values: {},
    }));
    const group = { id: "dst", name: "Europe", version: "a", documents: 0, fields: [], plans };
    await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types: [group] } }));
    await page.route("**/api/types/dst/plans", route => {
      plans.unshift({ ...plans[0], ...route.request().postDataJSON(), id: "new" });
      return route.fulfill({ status: 201, json: { id: "new" } });
    });
    await page.goto("/tariffs");
    await signIn(page, request, browserName + "-overlap");
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    const occurrence = page.getByRole("combobox", { name: /переводе часов/ });
    await button("Новый тариф").click();
    await page.getByLabel("Название тарифа").fill("Смена");
    await page.getByLabel(/Публикация/).fill("2027-10-31T02:31");
    await button("Создать").click();
    await expect(occurrence).toHaveValue("");
    await occurrence.selectOption({ label: "Второй раз (UTC+01:00)" });
    const create = page.waitForRequest("**/api/types/dst/plans");
    await button("Создать").click();
    expect((await create).postDataJSON().published_at).toBe("2027-10-31T01:31:00.000Z");
    // The old catalogue also has three autumn plans. Wait for the new record
    // so the list cannot disappear between counting and reading its captions.
    await expect(page.getByRole("heading", { name: "Смена" })).toBeVisible();
    const times = page.getByRole("article").filter({ hasText: "Осень" }).locator("time");
    await expect(times).toHaveCount(3);
    const labels = await times.allInnerTexts();
    expect(new Set(labels).size).toBe(3);
    await button("Удалить тариф «Осень»").last().click();
    await expect(page.locator("dialog time")).toHaveText(labels[2]);
    await button("Отмена").click();
    await button("Новый тариф").click();
    await page.getByLabel("Название тарифа").fill("Первый");
    await page.getByLabel(/Публикация/).fill("2027-10-31T02:30");
    await occurrence.selectOption({ label: "Первый раз (UTC+02:00)" });
    const first = page.waitForRequest("**/api/types/dst/plans");
    await button("Создать").click();
    expect((await first).postDataJSON().published_at).toBe("2027-10-31T00:30:00.000Z");
  });

  test("a nonexistent local time cannot silently change the publication hour", async ({ page, request, browserName }) => {
    const plan = {
      id: "autumn", name: "Осень", version: "v1", published_at: "2027-10-31T01:30:00.123456Z",
      users: 0, accounts: 0, values: {},
    };
    const group = { id: "dst", name: "Europe", version: "a", documents: 0, fields: [], plans: [plan] };
    await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 0, types: [group] } }));
    const dates: string[] = [];
    await page.route("**/api/types/dst/plans", route => {
      dates.push(route.request().postDataJSON().published_at);
      return route.fulfill({ json: { id: "new" } });
    });
    await page.goto("/tariffs");
    await signIn(page, request, browserName + "-clock");
    await page.getByRole("button", { name: "Новый тариф" }).click();
    const title = page.getByLabel("Название тарифа");
    await title.fill("🕐".repeat(201));
    await page.getByRole("button", { name: "Создать", exact: true }).click();
    await expect(page.getByRole("alert")).toContainText("200 символов");
    await title.fill("🕐".repeat(200));
    await expect(title).toHaveValue("🕐".repeat(200));
    const time = page.getByLabel(/Публикация/);
    const create = page.getByRole("button", { name: "Создать", exact: true });
    await time.fill("2027-03-28T02:30");
    await create.click();
    await expect(page.getByRole("alert")).toContainText("не существует");
    expect(dates).toEqual([]);
    await time.fill("2027-03-28T03:30");
    await create.click();
    await expect(page.getByText("Тариф создан")).toBeVisible();
    expect(dates).toEqual(["2027-03-28T01:30:00.000Z"]);

  });
});

test("billing confirmations, exact values, publication time and locked plans", async ({ page, request, browserName }) => {
  const clock = browserName === "chromium" ? await page.context().newCDPSession(page) : null;
  await clock?.send("Emulation.setTimezoneOverride", { timezoneId: "Asia/Kolkata" });
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const dialog = page.getByRole("dialog");
  const fields = [{ name: "Лимит", kind: "int" }, { name: "Цена", kind: "decimal" }, { name: "Доступ", kind: "bool" }];
  const values = { "Лимит": "9007199254740993", "Цена": "0.0000000001234000", "Доступ": true };
  const plan = {
    id: "active", name: "Годовой", values, users: 1, accounts: 2,
    published_at: "2026-03-15T10:00:11.123456Z", version: "v1",
  };
  const types = [
    { id: "first", name: "Новый", version: "a", documents: 2, fields, plans: [] },
    { id: "second", name: "Рабочий", version: "b", documents: 0, fields, plans: [plan] },
  ];
  // Supply a populated catalogue without mutating any account in the browser test database.
  await page.route("**/api/tariffs", route => route.fulfill({ json: { accounts: 2, types } }));
  await page.route("**/api/types/first/plans", route => route.fulfill({
    status: 412, json: { detail: "Число счетов изменилось. Обновите страницу." },
  }));
  await page.goto("/tariffs?type=second");
  await signIn(page, request, browserName + "-billing");
  await expect(page.getByText(values["Цена"], { exact: true })).toBeVisible();
  await expect(page.getByText("Да", { exact: true })).toBeVisible();
  await expect(button("Изменить тип «Рабочий»")).toHaveCount(0);
  await expect(button("Изменить тариф «Годовой»")).toHaveCount(0);
  await expect(page.locator("article time")).toContainText("15:30:11.123456");
  await expect(page.getByText(values["Лимит"], { exact: true })).toBeVisible();
  await button("Удалить тариф «Годовой»").click();
  await expect(dialog.getByText(/Удаление недоступно/)).toBeVisible();
  await expect(button("Удалить")).toHaveCount(0);
  await button("Закрыть").click();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("combobox", { name: "Тип тарифа" }).selectOption("first");
  await expect(page).toHaveURL("/tariffs?type=first");
  await button("Удалить тип «Новый»").click();
  await expect(dialog.getByText(/описания полей. Количество — 2/)).toBeVisible();
  await button("Отмена").click();
  await button("Новый тариф").click();
  await dialog.getByLabel("Название тарифа").fill("Запланированный");
  await dialog.getByLabel(/Публикация/).fill("2031-03-15T15:30");
  await dialog.getByLabel(/Лимит/).fill("  ");
  await dialog.getByLabel(/Цена/).fill(values["Цена"]);
  await dialog.getByLabel(/Доступ/).selectOption("false");
  await button("Создать").click();
  const confirmation = dialog.getByRole("checkbox");
  await expect(confirmation).not.toBeChecked();
  await confirmation.check();
  await button("Создать").click();
  await expect(dialog.getByRole("alert")).toContainText("Заполните все названия");
  await dialog.getByLabel(/Лимит/).fill("0");
  const create = page.waitForRequest("**/api/types/first/plans");
  await button("Создать").click();
  const post = await create;
  expect(post.method()).toBe("POST");
  expect(post.headers()["if-match"]).toBe('"a"');
  expect(post.postDataJSON()).toEqual({
    name: "Запланированный", values: { ...values, "Лимит": "0", "Доступ": false },
    published_at: "2031-03-15T10:00:00.000Z", confirm_accounts: 2,
  });
  await expect(dialog.getByRole("alert")).toContainText("Число счетов изменилось");
  await expect(button("Создать")).toHaveCount(0);
  await button("Обновить").click();
  await expect(page.getByRole("combobox", { name: "Тип тарифа" })).toHaveValue("first");
});

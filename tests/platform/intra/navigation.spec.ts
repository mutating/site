import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("sign-in validation, rate limit, deep link and logout in another tab", async ({ page, context, request, browserName }) => {
  const login = browserName + "-login";
  const code = page.getByLabel("Код из приложения");
  await page.goto("/users?page=2");
  await expect(page.getByRole("heading", { name: "Вход в Intra" })).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
  const password = page.getByLabel("Пароль");
  await password.fill("🪐".repeat(256));
  expect(await password.evaluate((element: HTMLInputElement) => Array.from(element.value).length)).toBe(256);
  await code.fill("12345");
  expect(await code.evaluate((element: HTMLInputElement) => element.validity.patternMismatch)).toBe(true);
  await code.fill("123 456");
  await expect(code).toHaveValue("123456");
  await code.fill("123 4567");
  expect(await code.evaluate((element: HTMLInputElement) => element.validity.patternMismatch)).toBe(true);
  await page.route("**/api/login", route => route.fulfill({ status: 429, body: "Busy" }), { times: 1 });
  await signIn(page, request, login);
  await expect(page.getByRole("alert")).toContainText("Слишком много попыток");
  await expect(code).toHaveValue("");
  await expect(code).toBeFocused();
  await expect(page.getByLabel("Логин")).toHaveValue(login);
  await page.getByLabel("Пароль").fill(login);
  await code.fill("000000");
  await page.getByRole("button", { name: "Войти" }).click();
  await expect(page.getByRole("alert")).toContainText("Проверьте логин, пароль и код");
  await expect(code).toHaveValue("");
  await expect(page.getByRole("table")).toHaveCount(0);
  await password.fill(process.env.INTRA_TEST_PASSWORD!);
  const otp = (await (await request.get("/test/code")).json()).code;
  await code.fill(otp.slice(0, 3) + "\u00a0" + otp.slice(3));
  await page.getByRole("button", { name: "Войти" }).click();
  await expect(page.getByText("user10@example.org")).toBeVisible();
  await expect(page.getByRole("link", { name: "Пользователи", exact: true })).toHaveAttribute("aria-current", "page");

  const second = await context.newPage();
  await second.goto("/");
  await second.getByRole("button", { name: "Выйти" }).click();
  await expect(second.getByRole("button", { name: "Войти" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Войти" })).toBeVisible();
  await expect(page.getByText("user10@example.org")).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Разделы Intra" })).toHaveCount(0);
  await signIn(second, request, browserName + "-switched");
  await expect(page.getByText(browserName + "-switched")).toBeVisible();
  await expect(page.getByText("user10@example.org")).toBeVisible();
});

test("a late directory response cannot undo Back, and failed logout can be retried", async ({ page, request, browserName }) => {
  const table = page.getByRole("table");
  const leave = page.getByRole("button", { name: "Выйти" });
  const alert = page.getByRole("alert");
  await page.route("**/api/session", route => route.fulfill({ status: 503, body: "Unavailable" }), { times: 1 });
  await page.goto("/users");
  await expect(alert).toHaveText("Не удалось выполнить запрос.");
  await expect(page.getByLabel("Пароль")).toHaveCount(0);
  await page.getByRole("button", { name: "Повторить" }).click();
  await signIn(page, request, browserName + "-history");
  await expect(table).toContainText("user0@example.org");

  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const nextPage = "**/api/users?page=2";
  await page.route(nextPage, async route => {
    await gate;
    await route.continue();
  }, { times: 1 });
  const started = page.waitForRequest(nextPage);
  const completed = page.waitForResponse(nextPage);
  await page.getByRole("button", { name: "Далее" }).click();
  await started;
  await expect(table).toHaveAttribute("aria-busy", "true");
  await expect(page.getByRole("heading", { name: "Пользователи платформы" })).toBeFocused();
  await expect(page.getByRole("button", { name: "Далее" })).toBeDisabled();
  await page.goBack();
  await expect(table).toHaveAttribute("aria-busy", "false");
  release();
  expect((await (await completed).json()).page).toBe(2);

  await page.route("**/api/session", route => route.abort(), { times: 1 });
  await leave.click();
  await expect(alert).toContainText("Нет ответа от Intra");
  await expect(page).toHaveURL("/users");
  await expect(table).toContainText("user0@example.org");
  await expect(table).not.toContainText("user10@example.org");
  await leave.click();
  await expect(page.getByLabel("Пароль")).toBeVisible();
  await expect(table).toHaveCount(0);
});

test("a late 401 from the previous login cannot log out the new administrator", async ({ page, request, browserName }) => {
  await page.goto("/users");
  await signIn(page, request, browserName + "-previous");
  const url = "**/api/users?page=2";
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route(url, async route => {
    await gate;
    await route.fulfill({ status: 401, json: { detail: "Войдите в Intra." } });
  }, { times: 1 });
  const started = page.waitForRequest(url);
  await page.getByRole("button", { name: "Далее" }).click();
  await started;
  await page.getByRole("button", { name: "Выйти" }).click();
  await signIn(page, request, browserName + "-next");
  await expect(page.getByText("user10@example.org")).toBeVisible();
  const stale = page.waitForResponse(url);
  release();
  await (await stale).finished();
  await page.getByRole("button", { name: "Назад", exact: true }).click({ timeout: 3000 });
  await expect(page.getByText("user0@example.org")).toBeVisible();
  await expect(page.getByText(browserName + "-next")).toBeVisible();
});

test("a pending logout finishes before another login can replace the session", async ({ page, context, request, browserName }) => {
  await page.goto("/users");
  await signIn(page, request, browserName + "-leaving");
  let finish!: () => void;
  const pending = new Promise<void>(resolve => { finish = resolve; });
  let expire!: () => void;
  const delayedPage = new Promise<void>(resolve => { expire = resolve; });
  const url = "**/api/users?page=2";
  await page.route(url, async route => {
    await delayedPage;
    await route.fulfill({ status: 401, json: { detail: "Войдите в Intra." } });
  }, { times: 1 });
  await page.route("**/api/session", async route => {
    if (route.request().method() !== "DELETE") return route.continue();
    const response = await route.fetch();
    expire();
    await pending;
    await route.fulfill({ response });
  });
  const sent = page.waitForRequest(url);
  const expired = page.waitForResponse(url);
  await page.getByRole("button", { name: "Далее" }).click();
  await sent;
  await page.getByRole("button", { name: "Выйти" }).click();
  await (await expired).finished();
  const second = await context.newPage();
  await second.goto("/");
  await expect(second.getByLabel("Логин")).toBeVisible();
  await expect(page.getByLabel("Логин")).toHaveCount(0);
  const login = browserName + "-concurrent";
  await signIn(second, request, login);
  await expect(second.getByRole("button", { name: "Проверяем…" })).toBeDisabled();
  finish();
  await expect(second.getByText(login)).toBeVisible();
  await expect(page.getByText(login)).toBeVisible();
  await second.reload();
  await expect(second.getByText(login)).toBeVisible();
});

test("directory handles errors, empty pages and long profiles on narrow screens", async ({ page, request, browserName }) => {
  const users = "**/api/users?*";
  const repeat = page.getByRole("button", { name: "Повторить" });
  await page.route("**/api/dashboard", route => route.abort(), { times: 1 });
  await page.goto("/");
  await signIn(page, request, browserName + "-directory");
  await expect(page.getByRole("alert")).toContainText("Нет ответа от Intra");
  await repeat.click();
  await page.route(users, route => route.fulfill({ status: 503, json: { detail: "Список временно недоступен" } }), { times: 1 });
  await page.getByRole("link", { name: /Пользователи платформы/ }).press("Enter");
  await expect(page.getByRole("alert")).toHaveText("Список временно недоступен");
  await page.route(users, route => route.fulfill({ json: { page: 1, page_size: 10, total: 0, items: [] } }), { times: 1 });
  await repeat.click();
  await expect(page.getByText("На платформе пока нет пользователей.")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Страницы пользователей" })).toHaveCount(0);

  const long = "Я".repeat(100);
  await page.route(users, route => {
    const n = Number(new URL(route.request().url()).searchParams.get("page"));
    const items = Array.from({ length: n === 10 ? 1 : 10 }, (_, i) => ({
      // Distinct legacy SQLite rows can have the same visible UUID.
      id: n + "-" + Math.max(i, 1), first_name: i ? long : " ", last_name: i ? long : "", nickname: null,
      email: "x".repeat(60) + n + "-" + i + "@example.org", created_at: "2025-01-01T00:00:00Z",
    }));
    return route.fulfill({ json: { page: n, page_size: 10, total: 91, items } });
  });
  await page.goto("/users?page=invalid");
  const pager = page.getByRole("navigation", { name: "Страницы пользователей" });
  await expect(page).toHaveURL("/users");
  await expect(pager).toContainText("1–10 из 91");
  await expect(page.getByText("Без имени")).toBeVisible();
  await expect(page.locator("tbody time").first()).toHaveAttribute("datetime", "2025-01-01T00:00:00Z");
  await pager.getByRole("button", { name: "Страница 5" }).click();
  await expect(pager).toContainText("41–50 из 91");
  await expect(page.locator("tbody tr")).toHaveCount(10);
  await expect(page.getByText(/1-0@example.org/)).toHaveCount(0);
  await expect(pager.getByRole("button", { name: /Страница / })).toHaveText(["3", "4", "5", "6", "7"]);
  for (const width of [320, 640, 921]) {
    await page.setViewportSize({ width, height: 800 });
    await expect(page.locator("html")).toHaveJSProperty("scrollWidth", width);
  }
  await page.goto("/users?page=10");
  await expect(pager).toContainText("91–91 из 91");
  await expect(pager.getByRole("button", { name: "Далее" })).toBeDisabled();
});

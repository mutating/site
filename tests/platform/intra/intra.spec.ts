import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

async function signIn(page: Page, request: APIRequestContext, login: string) {
  await page.getByLabel("Логин").fill(login);
  await page.getByLabel("Пароль").fill(process.env.INTRA_TEST_PASSWORD!);
  await page.getByLabel("Код из приложения").fill((await (await request.get("/test/code")).json()).code);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
}

function screenshots(page: Page, browserName: string) {
  return async (name: string) => {
    if (process.env.INTRA_SCREENSHOTS) {
      await page.screenshot({ path: process.env.INTRA_SCREENSHOTS + "/" + browserName + "-" + name + ".png", fullPage: true });
    }
  };
}

test("dashboard opens the platform user directory with paged history", async ({ page, request, browserName }) => {
  const screenshot = screenshots(page, browserName);
  await page.goto("/");
  await signIn(page, request, browserName + "-users");
  const card = page.getByRole("link", { name: /Пользователи платформы/ });
  await expect(card).toHaveAttribute("href", "/users");
  await expect(card.locator("strong")).toHaveText("12");
  await card.click();
  await expect(page).toHaveURL("/users");
  const rows = page.locator("tbody tr");
  const pager = page.getByRole("navigation", { name: "Страницы пользователей" });
  const button = (name: string) => pager.getByRole("button", { name, exact: true });
  await expect(rows).toHaveCount(10);
  await expect(rows.first()).toContainText("Анна Соколова");
  await expect(rows.first()).toContainText("@member0");
  await expect(pager).toContainText("1–10 из 12");
  await expect(button("Назад")).toBeDisabled();
  await screenshot("users");
  await button("Далее").click();
  await expect(page).toHaveURL("/users?page=2");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("user10@example.org");
  await expect(pager).toContainText("11–12 из 12");
  await expect(button("Страница 2")).toHaveAttribute("aria-current", "page");
  await expect(button("Далее")).toBeDisabled();
  await page.reload();
  await expect(rows).toHaveCount(2);
  await page.goBack();
  await expect(rows).toHaveCount(10);
  await expect(page).toHaveURL("/users");
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: "Переключить тему" }).click();
  await expect(page.locator("html")).toHaveJSProperty("scrollWidth", 375);
  await screenshot("users-mobile");
  await button("Страница 2").click();
  await expect(rows).toHaveCount(2);
  await button("Назад").click();
  await expect(rows).toHaveCount(10);
  await page.goto("/users?page=999");
  await expect(page).toHaveURL("/users?page=2");
  await expect(rows).toHaveCount(2);
  await page.getByRole("link", { name: "Пользователи", exact: true }).click();
  await expect(page).toHaveURL("/users");
  await expect(rows).toHaveCount(10);
  await page.getByRole("button", { name: "Выйти" }).click();
  await expect(page.getByRole("button", { name: "Войти" })).toBeVisible();
  await expect(rows).toHaveCount(0);
});

test("login, required values, both CRUDs, mobile layout and logout", async ({ page, request, browserName }) => {
  const screenshot = screenshots(page, browserName);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const dialog = page.getByRole("dialog");
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Вход в Intra" })).toBeVisible();
  await screenshot("login");
  await signIn(page, request, browserName);
  await expect(page.getByText("Пользователи платформы")).toBeVisible();
  await expect(page.getByText("Устройства Compute")).toBeVisible();
  await screenshot("dashboard");
  await page.getByRole("link", { name: "Тарифы" }).click();
  await button("Новый тип").click();
  await page.getByLabel("Название типа").fill("Compute");
  for (const [index, [name, kind]] of [["Ядра", "int"], ["Цена за час", "decimal"], ["Интернет", "bool"]].entries()) {
    await button("Добавить поле").click();
    await page.getByLabel("Название поля").nth(index).fill(name);
    await page.getByLabel("Тип значения").nth(index).selectOption(kind);
  }
  await button("Создать").click();
  await button("Изменить тип «Compute»").click();
  await page.getByLabel("Название типа").fill("Вычисления");
  await button("Сохранить").click();
  await button("Новый тариф").click();
  await page.getByLabel("Название тарифа").fill("Стандарт");
  await dialog.getByLabel(/Ядра/).fill("0");
  await dialog.getByLabel(/Цена за час/).fill("0,0000012300");
  await button("Создать").click();
  await expect(dialog.getByLabel(/Интернет/)).toHaveValue("");
  await dialog.getByLabel(/Интернет/).selectOption("false");
  await screenshot("editor");
  await button("Создать").click();
  await expect(page.getByText("Тариф создан")).toBeVisible();
  await expect(page.getByText("0.0000012300")).toBeVisible();
  await expect(page.getByText("Нет", { exact: true })).toBeVisible();
  await page.reload();
  await expect(button("Изменить тариф «Стандарт»")).toBeVisible();
  await screenshot("tariffs");
  await page.setViewportSize({ width: 375, height: 812 });
  await button("Переключить тему").click();
  await screenshot("mobile");
  await button("Изменить тариф «Стандарт»").click();
  await expect(dialog.getByLabel(/Интернет/)).toHaveValue("false");
  await page.getByLabel("Название тарифа").fill("Базовый");
  await dialog.getByLabel(/Ядра/).fill("4");
  await expect(page.locator("html")).toHaveJSProperty("scrollWidth", 375);
  await button("Сохранить").click();
  await button("Удалить тип «Вычисления»").click();
  await expect(dialog.getByText(/Сначала удалите/)).toBeVisible();
  await page.keyboard.press("Escape");
  await button("Удалить тариф «Базовый»").click();
  await button("Удалить").click();
  await expect(page.getByText("Тариф удалён")).toBeVisible();
  await button("Удалить тип «Вычисления»").click();
  await button("Удалить").click();
  await expect(page.getByText("Создайте первый тип тарифа")).toBeVisible();
  await button("Выйти").click();
  await expect(button("Войти")).toBeVisible();
  await page.reload();
  await expect(button("Войти")).toBeVisible();
});

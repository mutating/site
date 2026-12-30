import type { APIRequestContext, Page } from "@playwright/test";

export async function signIn(page: Page, request: APIRequestContext, login: string) {
  await page.getByLabel("Логин").fill(login);
  await page.getByLabel("Пароль").fill(process.env.INTRA_TEST_PASSWORD!);
  await page.getByLabel("Код из приложения").fill((await (await request.get("/test/code")).json()).code);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
}

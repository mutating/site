import type { Page, Route } from "@playwright/test";
import { expect, startSession, test } from "./fixtures";
import type { ConnectedComputer } from "../../../../platform/web/src/lib/types";

const TOTAL = 62;

async function mockConnected(page: Page, total = TOTAL) {
  const items: ConnectedComputer[] = Array.from({ length: total }, (_, index) => ({
    id: `node-${index + 1}`,
    name: `Node ${index + 1}`,
    os: "linux",
    architecture: "amd64",
    runtime: "oci",
    online: index % 2 === 0,
    pool: null,
    pool_membership_id: null,
    pool_revision: 0,
    connection_revision: 1,
    can_move: true,
    transfer_pending: false,
  }));
  await page.route("**/v1/connected-computers?limit=10&offset=*", async (route: Route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get("offset") ?? 0);
    await route.fulfill({
      json: {
        items: items.slice(offset, offset + 10),
        total: items.length,
        online: items.filter((item) => item.online).length,
      },
    });
  });
}

const pager = (page: Page) => page.getByRole("navigation", { name: "Страница" });
const pageButtons = (page: Page) => pager(page).locator('button[aria-label^="Страница "]');

test("connected pagination shows a five-page window and clamps an out-of-range URL", async ({ page, account }) => {
  await mockConnected(page);
  await startSession(page, account);

  await page.goto("compute/computers", { waitUntil: "domcontentloaded" });
  await expect(pager(page)).toContainText("1–10 из 62");
  await expect(pageButtons(page)).toHaveCount(5);
  await expect(pageButtons(page)).toHaveText(["1", "2", "3", "4", "5"]);
  await expect(pager(page).getByRole("button", { name: "Страница 1", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(pager(page).getByRole("button", { name: "Назад" })).toBeDisabled();
  await expect(pager(page).getByRole("button", { name: "Далее" })).toBeEnabled();

  await page.goto("compute/computers?page=4", { waitUntil: "domcontentloaded" });
  await expect(pager(page)).toContainText("31–40 из 62");
  await expect(pageButtons(page)).toHaveText(["2", "3", "4", "5", "6"]);
  await expect(pager(page).getByRole("button", { name: "Страница 4", exact: true })).toHaveAttribute("aria-current", "page");

  await page.goto("compute/computers?page=7", { waitUntil: "domcontentloaded" });
  await expect(pager(page)).toContainText("61–62 из 62");
  await expect(pageButtons(page)).toHaveText(["3", "4", "5", "6", "7"]);
  await expect(pager(page).getByRole("button", { name: "Страница 7", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(pager(page).getByRole("button", { name: "Далее" })).toBeDisabled();

  await page.goto("compute/computers?page=999", { waitUntil: "domcontentloaded" });
  await expect(page).toHaveURL(/compute\/computers\?page=7$/);
  await expect(pager(page)).toContainText("61–62 из 62");
  await expect(pager(page).locator('[aria-current="page"]')).toHaveText("7");
});

test("connected pagination exposes labels, live range and button semantics", async ({ page, account }) => {
  await mockConnected(page, 12);
  await startSession(page, account);
  await page.goto("compute/computers?page=2", { waitUntil: "domcontentloaded" });

  const navigation = pager(page);
  await expect(navigation).toHaveAttribute("aria-label", "Страница");
  await expect(navigation.locator("span[aria-live='polite']")).toHaveText("11–12 из 12");
  await expect(navigation.getByRole("button", { name: "Назад" })).toHaveAttribute("aria-label", "Назад");
  await expect(navigation.getByRole("button", { name: "Далее" })).toHaveAttribute("aria-label", "Далее");
  await expect(navigation.getByRole("button", { name: "Страница 1" })).toHaveAttribute("aria-label", "Страница 1");
  await expect(navigation.getByRole("button", { name: "Страница 2" })).toHaveAttribute("aria-current", "page");
  await expect(navigation.locator('[aria-current="page"]')).toHaveCount(1);
  expect(await navigation.locator("button").evaluateAll((buttons: HTMLButtonElement[]) => buttons.map((button: HTMLButtonElement) => button.getAttribute("type"))))
    .toEqual(["button", "button", "button", "button"]);
});

test("connected pagination survives reload and browser history", async ({ page, account }) => {
  await mockConnected(page, 12);
  await startSession(page, account);
  await page.goto("compute/computers", { waitUntil: "domcontentloaded" });
  await pager(page).getByRole("button", { name: "Страница 2" }).click();
  await expect(page).toHaveURL(/page=2$/);
  await expect(pager(page)).toContainText("11–12 из 12");

  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(pager(page)).toContainText("11–12 из 12");
  await expect(pager(page).getByRole("button", { name: "Страница 2" })).toHaveAttribute("aria-current", "page");

  await page.goBack();
  await expect(page).toHaveURL(/compute\/computers$/);
  await expect(pager(page)).toContainText("1–10 из 12");
  await expect(pager(page).getByRole("button", { name: "Страница 1" })).toHaveAttribute("aria-current", "page");

  await page.goForward();
  await expect(page).toHaveURL(/page=2$/);
  await expect(pager(page)).toContainText("11–12 из 12");
});

test("connected pagination stays inside a narrow viewport", async ({ page, account }) => {
  await mockConnected(page);
  await startSession(page, account);
  await page.setViewportSize({ width: 390, height: 460 });
  await page.goto("compute/computers?page=4", { waitUntil: "domcontentloaded" });

  await expect(pager(page)).toContainText("31–40 из 62");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  expect(await pager(page).evaluate((node: HTMLElement) => node.scrollWidth <= node.clientWidth)).toBe(true);
  await expect(pager(page).getByRole("button", { name: "Страница 4" })).toBeVisible();
});

test("connected pagination keeps its platform skin and active state", async ({ page, account }) => {
  await mockConnected(page);
  await startSession(page, account);
  await page.goto("compute/computers?page=4", { waitUntil: "domcontentloaded" });

  const metrics = await pager(page).evaluate((navigation: HTMLElement) => {
    const active = navigation.querySelector<HTMLElement>('[aria-current="page"]')!;
    const nav = getComputedStyle(navigation);
    const current = getComputedStyle(active);
    const probe = (property: string, value: string) => {
      const element = document.createElement("span");
      element.style.setProperty(property, value);
      document.body.append(element);
      const computed = getComputedStyle(element).getPropertyValue(property);
      element.remove();
      return computed;
    };
    return {
      display: nav.display,
      flexWrap: nav.flexWrap,
      justifyContent: nav.justifyContent,
      gap: nav.gap,
      paddingBlockStart: nav.paddingBlockStart,
      paddingInlineStart: nav.paddingInlineStart,
      background: current.backgroundColor,
      expectedBackground: probe("background-color", "var(--hot-pale)"),
      color: current.color,
      expectedColor: probe("color", "var(--active-ink)"),
      minHeight: current.minHeight,
    };
  });
  expect(metrics.display).toBe("flex");
  expect(metrics.flexWrap).toBe("wrap");
  expect(metrics.justifyContent).toBe("space-between");
  expect(metrics.gap).toBe("8px");
  expect(metrics.paddingBlockStart).toBe(
    await page.evaluate(() => matchMedia("(max-width: 540px)").matches ? "16px" : "20px"),
  );
  expect(metrics.paddingInlineStart).toBe("0px");
  expect(metrics.background).toBe(metrics.expectedBackground);
  expect(metrics.color).toBe(metrics.expectedColor);
  expect(metrics.minHeight).toBe(
    await page.evaluate(() => matchMedia("(pointer: coarse)").matches ? "44px" : "38px"),
  );
});

test("a single page still shows the range and disables both arrows", async ({ page, account }) => {
  await mockConnected(page, 10);
  await startSession(page, account);
  await page.goto("compute/computers", { waitUntil: "domcontentloaded" });

  await expect(pager(page)).toContainText("1–10 из 10");
  await expect(pageButtons(page)).toHaveCount(1);
  await expect(pageButtons(page)).toHaveText(["1"]);
  await expect(pager(page).getByRole("button", { name: "Назад" })).toBeDisabled();
  await expect(pager(page).getByRole("button", { name: "Далее" })).toBeDisabled();
});

test("an empty connected list renders no pagination", async ({ page, account }) => {
  await mockConnected(page, 0);
  await startSession(page, account);
  await page.goto("compute/computers", { waitUntil: "domcontentloaded" });

  await expect(page.getByText("Пока нет подключённых компьютеров", { exact: true })).toBeVisible();
  await expect(page.locator(".connected-pagination")).toHaveCount(0);
});

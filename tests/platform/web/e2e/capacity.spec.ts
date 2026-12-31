import { selectLanguage } from "./header-controls";
import type { Locator } from "@playwright/test";
import {
  API,
  addComputer,
  expect,
  headers,
  login,
  makeAccount,
  test,
} from "./fixtures";
import { GiB, historyNow, reserve, seedHistory, useHistoricalOrganizationCapacity, useHistoricalPersonalCapacity, expectCapacityChartColors } from "./resources";

test.use({ timezoneId: "UTC" });

async function personalMetrics(pool: Locator, values: string[], totals: string[]) {
  const overview = pool.locator(".organization-overview-metrics");
  await expect(overview.locator("dd:not(.organization-metric-detail)")).toHaveText(values);
  await expect(overview.locator(".organization-metric-detail")).toHaveText(totals);
}

/** Reserve through the public transfer contract in both pools and check that the
 * dashboard subtracts only the resources belonging to the selected owner. */
test("allocated limits minus actual reservations are correct in both pools and computer details", async ({
  page,
  request,
  account,
}) => {
  await addComputer(request, account, "Рабочая станция");
  await addComputer(request, account, "Малый узел", undefined, true, {
    cpu_millis: 500,
    memory_bytes: 1.5 * GiB,
  });
  await addComputer(request, account, "Отключён", undefined, false);
  const disabled = await addComputer(
    request,
    account,
    "Выключен пользователем",
  );
  expect(
    (
      await request.patch(`${API}/computers/${disabled.id}`, {
        headers: headers(account),
        data: { enabled: false },
      })
    ).status(),
  ).toBe(200);
  const other = await makeAccount(request, "Другой владелец");
  await addComputer(request, other, "Чужой компьютер");
  const companyResponse = await request.post(`${API}/companies`, {
    headers: headers(account),
    data: { name: "Лаборатория" },
  });
  expect(companyResponse.status()).toBe(201);
  const company = await companyResponse.json();
  await addComputer(request, account, "Сервер команды", company.id, true, {
    cpu_millis: 4000,
    memory_bytes: 12 * GiB,
  });
  await reserve(request, account, 1250, 2 * GiB);
  await reserve(request, account, 500, 3.25 * GiB, company.id);
  await login(page, account);
  await page.goto(`organizations/${company.id}`);
  const organizationOverview = page.locator(".organization-detail .organization-overview-metrics > div");
  await expect(organizationOverview.locator("dd:not(.organization-metric-detail)")).toHaveText(["1", "3,5", "8,75", "1"]);
  await expect(organizationOverview.nth(1).locator(".organization-metric-detail")).toHaveText("из 4 ядер");
  await expect(organizationOverview.nth(2).locator(".organization-metric-detail")).toHaveText("из 12 GiB");
  await page.goto("compute/pools/personal");
  const personal = page.getByRole("region", { name: "Личный пул" });
  await personalMetrics(personal, ["4", "7,25", "7,5", "2"], ["из 24,5 ядра", "из 25,5 GiB"]);
  await personal.getByRole("link", { name: "Список компьютеров" }).click();
  const inventory = page.locator(".connected-computer-row");
  const details = page.locator(".computer-details");
  await expect(inventory).toHaveCount(4);
  await inventory.getByRole("link", { name: "Малый узел", exact: true }).click();
  await expect(details.getByText("0,5 / 0,5", { exact: true })).toBeVisible();
  await expect(details.getByText("1,5 / 1,5 GiB", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: /К списку компьютеров/ }).click();
  await inventory.getByRole("link", { name: "Рабочая станция", exact: true }).click();
  await expect(details.getByText("6,75 / 8", { exact: true })).toBeVisible();
  await expect(details.getByText("6 / 8 GiB", { exact: true })).toBeVisible();
  await selectLanguage(page);
  await expect(details.getByText("6.75 / 8", { exact: true })).toBeVisible();
  await expect(details.getByText("6 / 8 GiB", { exact: true })).toBeVisible();
  await page.goto("compute/pools/personal");
  await personalMetrics(
    page.getByRole("region", { name: "Personal pool" }),
    ["4", "7.25", "7.5", "2"],
    ["of 24.5 cores", "of 25.5 GiB"],
  );
});

test("one plot overlays both resources with separate scales and a shared reading", async ({
  page,
  request,
  account,
  hasTouch,
}) => {
  const computer = await addComputer(request, account, "История");
  await seedHistory(request, computer.id);
  await useHistoricalPersonalCapacity(page, account.id);
  const requested: string[] = [];
  page.on("request", (incoming) => {
    const url = new URL(incoming.url());
    if (url.pathname.startsWith(`/v1/users/${account.id}/resources/`)) requested.push(url.pathname);
  });
  await login(page, account);
  await page.goto("compute/pools/personal");
  const pool = page.getByRole("region", { name: "Личный пул" });
  const plot = pool.getByRole("slider", { name: "Мощности и загрузка" });
  const svg = plot.locator("svg.capacity-chart");
  await expect(pool.locator(".chart-period")).toHaveText(/1[–—]8 янв\./);
  await expect(pool.getByRole("region", { name: "История CPU" })).toHaveCount(0);
  await expect(pool.getByRole("region", { name: "История ОЗУ" })).toHaveCount(0);
  await expect(page.locator(".organization-resource-chart, .organization-history-grid, .organization-chart-dialog")).toHaveCount(0);
  await expect.poll(() => requested.some((url) => url.endsWith("/resources/availability-history"))).toBe(true);
  await page.emulateMedia({ colorScheme: "light" });
  await expectCapacityChartColors(pool, "light");
  await page.emulateMedia({ colorScheme: "dark" });
  await expectCapacityChartColors(pool, "dark");
  await expect(pool.locator("svg.capacity-chart")).toHaveCount(1);
  await expect(svg.locator("path[data-series]")).toHaveCount(4);
  await expect(pool.locator("summary")).toHaveCount(0);
  await expect(svg.locator("path[data-fill]")).toHaveCount(2);
  await expect(svg.locator('[data-series="cpu_millis"]')).toHaveAttribute("d", /Q.*V.*Q/);
  await expect(svg.locator('[data-axis="cpu"] text')).toHaveText(["0", "1,5", "3", "4,5", "6"]);
  await expect(svg.locator('[data-axis="memory"] text')).toHaveText(["0", "3", "6", "9", "12"]);

  const readings = [
    ["2,5", "ядра", "0,5", "ядра", "4", "1,5"],
    ["6", "ядер", "1,5", "ядра", "12", "4"],
    ["0,5", "ядра", "0,25", "ядра", "2", "0,75"],
  ];
  await plot.focus();
  await plot.press("Home");
  await plot.dispatchEvent("pointerleave", { pointerType: "mouse" });
  await plot.dispatchEvent("pointermove", { pointerType: "mouse", clientX: 900, clientY: 250 });
  for (const [i, [cpu, cpuUnit, busyCpu, busyUnit, ram, busyRam]] of readings.entries()) {
    await expect(plot).toHaveAttribute(
      "aria-valuetext",
      new RegExp(`^${[1, 3, 5][i]} янв.*CPU · мощность ${cpu} ${cpuUnit} · CPU · занято ${busyCpu} ${busyUnit} · Память · мощность ${ram} GiB · Память · занято ${busyRam} GiB$`),
    );
    await expect(plot.locator(".chart-tooltip")).toBeVisible();
    await expect(svg.locator(".chart-cursor")).toHaveCount(1);
    await plot.press("ArrowRight");
  }
  await expect(plot).toHaveAttribute("aria-valuetext", /^8 янв/);
  await plot.press("Escape");
  await expect(plot.locator(".chart-tooltip")).toHaveCount(0);

  const toggle = pool.getByRole("button", { name: "CPU · занято", exact: true });
  const cpuReserved = pool.locator('[data-series="cpu_occupied_millis"]');
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect(cpuReserved).toHaveCount(0);
  await toggle.click();
  await expect(cpuReserved).toHaveCount(1);

  const capacity = pool.getByRole("button", { name: "CPU · мощность", exact: true });
  await capacity.click();
  await expect(svg.locator('[data-fill="cpu"]')).toHaveCount(0);
  await expect(svg.locator('[data-fill="memory"]')).toHaveCount(1);
  if (hasTouch) await plot.tap();
  else await plot.hover();
  const tooltip = plot.locator(".chart-tooltip");
  await expect(tooltip.locator('[data-reading="cpu_occupied_millis"]')).toBeVisible();
  await expect(tooltip.locator('[data-reading="memory_bytes"]')).toBeVisible();
  await expect(tooltip.locator('[data-reading="cpu_millis"]')).toHaveCount(0);
  await expect(plot).not.toHaveAttribute("aria-valuetext", /CPU · мощность/);
  if (hasTouch) await pool.getByRole("heading", { name: "Личный пул" }).tap();
  else await page.keyboard.press("Escape");
  await expect(tooltip).not.toBeVisible();

  await toggle.click();
  await expect(plot).toBeVisible();
  await expect(svg.locator("path[data-series]")).toHaveCount(2);
  await pool.getByRole("button", { name: "Память · мощность", exact: true }).click();
  await pool.getByRole("button", { name: "Память · занято", exact: true }).click();
  await expect(pool.getByText("Все линии скрыты")).toBeVisible();
  await expect(plot).toHaveCount(0);
  await capacity.click();
  await expect(plot).toBeVisible();
});

test("a temporary 429 keeps the personal chart visible with a retry", async ({ page, request, account }) => {
  const computer = await addComputer(request, account, "История");
  await seedHistory(request, computer.id);
  await useHistoricalPersonalCapacity(page, account.id);
  await login(page, account);
  await page.goto("compute/pools/personal");
  const chart = page.locator(".organization-pool-chart");
  await expect(chart.locator("svg.capacity-chart")).toBeVisible();
  const endpoint = `${API}/users/${account.id}/resources/availability-history`;
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  let started!: () => void;
  const requestStarted = new Promise<void>((resolve) => { started = resolve; });
  await page.route(endpoint, async (route) => {
    const response = await route.fetch();
    started();
    await gate;
    await route.fulfill({ response, status: 429, json: { detail: "Too many requests" } });
  });
  const failed = page.waitForResponse((response) => response.url() === endpoint && response.status() === 429);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await requestStarted;
  const plot = chart.getByRole("slider", { name: "Мощности и загрузка" });
  await plot.scrollIntoViewIfNeeded();
  const plotBox = (await plot.boundingBox())!;
  const height = (await chart.boundingBox())!.height;
  await page.mouse.move(plotBox.x + plotBox.width / 2, plotBox.y + plotBox.height / 2);
  await page.mouse.down();
  release();
  await (await failed).finished();
  await page.evaluate(() => new Promise<void>((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  await expect(chart.getByRole("alert")).toHaveCount(0);
  expect((await chart.boundingBox())!.height).toBe(height);
  await page.mouse.up();
  await expect(chart.getByRole("alert")).toBeVisible();
  await expect(chart.locator("svg.capacity-chart")).toBeVisible();
  await expect(chart).toHaveAttribute("data-stale", "true");
  await expect(chart).toHaveAttribute("aria-busy", "false");
  await page.unroute(endpoint);
  await chart.getByRole("alert").getByRole("button").click();
  await expect(chart.getByRole("alert")).toHaveCount(0);
  await expect(chart).not.toHaveAttribute("data-stale", "true");
  await expect(chart.locator("svg.capacity-chart")).toBeVisible();
});

test("a short organization session fills the plot after a long idle period", async ({
  page,
  request,
  account,
}) => {
  const response = await request.post(`${API}/companies`, {
    headers: headers(account),
    data: { name: "Лаборатория" },
  });
  expect(response.status()).toBe(201);
  const company = await response.json();
  const computer = await addComputer(request, account, "Узел", company.id);
  await seedHistory(request, computer.id, "sparse");
  await useHistoricalOrganizationCapacity(page, company.id);
  await page.clock.setFixedTime(historyNow);
  await login(page, account);
  await page.goto(`organizations/${company.id}`);

  const chart = page.locator(".organization-pool-chart");
  await expect(chart.locator(".chart-period")).toHaveText(/6 янв.*13:04.*13:59/);
  const plot = chart.getByRole("slider", { name: "Мощности и загрузка" });
  await expect(plot.locator('[data-axis="cpu"] text').last()).toHaveText("8");
  await plot.focus();
  await plot.press("Home");
  await plot.press("ArrowRight");
  await expect(plot).toHaveAttribute("aria-valuetext", /13:10:00.*CPU · мощность 5 ядер · CPU · занято 0 ядер/);
  await plot.press("ArrowRight");
  await expect(plot).toHaveAttribute("aria-valuetext", /13:22:00.*CPU · мощность 8 ядер · CPU · занято 3,5 ядра/);

  const capacity = chart.getByRole("button", { name: "CPU · мощность", exact: true });
  await capacity.click();
  const updated = await request.patch(`${API}/computers/${computer.id}`, {
    headers: headers(account),
    data: { enabled: false },
  });
  expect(updated.status()).toBe(200);
  const refreshed = page.waitForResponse((response) =>
    new URL(response.url()).pathname === `/v1/companies/${company.id}/resources/availability-history` &&
    response.status() === 200);
  const overviewRefreshed = page.waitForResponse((response) =>
    new URL(response.url()).pathname === `/v1/companies/${company.id}/resources/pool-overview` &&
    response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await Promise.all([refreshed, overviewRefreshed]);
  const overview = page.locator(".organization-overview-metrics > div");
  await expect(overview.first().locator("dd:not(.organization-metric-detail)")).toHaveText("1");
  await expect(overview.first().locator(".organization-metric-detail")).toHaveText("0 доступно");
  await expect(overview.nth(1).locator("dd:not(.organization-metric-detail)")).toHaveText("0");
  await expect(overview.nth(2).locator("dd:not(.organization-metric-detail)")).toHaveText("0");
  await expect(capacity).toHaveAttribute("aria-pressed", "false");
  await expect(chart.locator('[data-series="cpu_millis"]')).toHaveCount(0);
  await expect(chart.locator('[data-series="memory_bytes"]')).toHaveCount(1);
  await expect(chart.locator(".chart-panel:not(.chart-panel--state)")).toBeVisible();
});

test("tabbing reveals the plot below the sticky header on a narrow phone", async ({
  page,
  request,
  account,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  const computer = await addComputer(request, account, "История");
  await seedHistory(request, computer.id);
  await useHistoricalPersonalCapacity(page, account.id);
  await login(page, account);
  await page.goto("compute/pools/personal");

  const pool = page.getByRole("region", { name: "Личный пул" });
  const header = page.getByRole("banner");
  const plot = pool.getByRole("slider", { name: "Мощности и загрузка" });
  const chartGap = async () => {
    const [chart, bar] = await Promise.all([plot.boundingBox(), header.boundingBox()]);
    return chart!.y - bar!.y - bar!.height;
  };
  await expect(header).toHaveCSS("position", "sticky");
  await pool.getByRole("button", { name: "Память · занято", exact: true })
    .evaluate((button) => button.focus({ preventScroll: true }));
  await plot.evaluate((element) => {
    // The single-pool page needs extra scroll room to reproduce the overlap.
    document.body.style.paddingBottom = `${window.innerHeight}px`;
    window.scrollBy(0, element.getBoundingClientRect().top - 10);
  });
  await expect.poll(chartGap).toBeLessThan(0);
  await page.keyboard.press("Tab");
  await expect(plot).toBeFocused();
  await expect.poll(chartGap).toBeGreaterThanOrEqual(0);
});

test("tabbing reveals the organization plot below the sticky header on a narrow phone", async ({
  page,
  request,
  account,
}) => {
  await page.setViewportSize({ width: 320, height: 568 });
  const response = await request.post(`${API}/companies`, {
    headers: headers(account),
    data: { name: "Узкая организация" },
  });
  expect(response.status()).toBe(201);
  const company = await response.json();
  const computer = await addComputer(request, account, "История", company.id);
  await seedHistory(request, computer.id);
  await useHistoricalOrganizationCapacity(page, company.id);
  await login(page, account);
  await page.goto(`organizations/${company.id}`);

  const chart = page.locator(".organization-pool-chart");
  const header = page.getByRole("banner");
  const plot = chart.getByRole("slider", { name: "Мощности и загрузка" });
  const chartGap = async () => {
    const [box, bar] = await Promise.all([plot.boundingBox(), header.boundingBox()]);
    return box!.y - bar!.y - bar!.height;
  };
  await expect(header).toHaveCSS("position", "sticky");
  await chart.getByRole("button", { name: "Память · занято", exact: true })
    .evaluate((button) => button.focus({ preventScroll: true }));
  await plot.evaluate((element) => {
    document.body.style.paddingBottom = `${window.innerHeight}px`;
    window.scrollBy(0, element.getBoundingClientRect().top - 10);
  });
  await expect.poll(chartGap).toBeLessThan(0);
  await page.keyboard.press("Tab");
  await expect(plot).toBeFocused();
  await expect.poll(chartGap).toBeGreaterThanOrEqual(0);
});

test("the personal pool keeps the default inventory order and does not request online sorting", async ({
  page,
  request,
  account,
}) => {
  await addComputer(request, account, "Офлайн-станция", undefined, false);
  await addComputer(request, account, "Онлайн-станция", undefined, true);
  await login(page, account);
  const overview = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === `/v1/users/${account.id}/resources/pool-overview`;
  });
  await page.goto("compute/pools/personal");
  expect(new URL((await overview).url()).searchParams.has("sort")).toBe(false);
  const inventory = page.getByRole("region", { name: "Компьютеры", exact: true });
  const inventoryLink = inventory.getByRole("link", { name: "Список компьютеров" });
  await expect(inventoryLink).not.toHaveAttribute("href", /sort=/);
  const listed = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === "/v1/computers" && url.searchParams.get("user_id") === account.id;
  });
  await inventoryLink.click();
  expect(new URL((await listed).url()).searchParams.has("sort")).toBe(false);
});

test("empty capacity stays zero and the unknown part of history is disclosed", async ({
  page,
  account,
}) => {
  await useHistoricalPersonalCapacity(page, account.id, new Date("2026-01-04T00:00:00Z"));
  await login(page, account);
  await page.goto("compute/pools/personal");
  const pool = page.getByRole("region", { name: "Личный пул" });
  await personalMetrics(pool, ["0", "0", "0", "0"], ["из 0 ядер", "из 0 GiB"]);
  await expect(pool.getByText("В личном пуле пока нет компьютеров.")).toBeVisible();
  await expect(pool.locator(".chart-note")).toContainText("1 янв.");
  await expect(pool.getByText("За этот период не было доступных мощностей.")).toBeVisible();
  await expect(pool.getByRole("slider")).toHaveCount(0);
});

import { createHash, randomUUID } from "node:crypto";
import type { APIRequestContext, Locator, Page } from "@playwright/test";
import { API, addComputer, expect, headers, makeAccount, startSession, test, type Account } from "./fixtures";
import { actionsPeer, binding, repositoryURL } from "./actions-peer";
import { useHistoricalOrganizationCapacity } from "./resources";

const forget = "Забыть устройство";
const name = "Личный Mac";

async function createCompany(request: APIRequestContext, owner: Account): Promise<string> {
  const company = await request.post(`${API}/companies`, { headers: headers(owner), data: { name: "Общий пул" } });
  return (await company.json()).id;
}

async function addMember(request: APIRequestContext, owner: Account, companyId: string, account: Account): Promise<string> {
  const member = await request.post(`${API}/memberships`, { headers: headers(owner),
    data: { user_id: account.id, company_id: companyId, role: "admin" } });
  return (await member.json()).id;
}

async function connect(request: APIRequestContext, account: Account, companyId?: string | null, online = false, deviceName = name,
  { id = randomUUID(), key = `agt_${randomUUID()}`, revision = 0, cpu = 2000 } = {}) {
  const registered = await request.put(`${API}/computers/${id}/connection`, {
    headers: headers(account),
    data: {
      name: deviceName, protocol_version: 1, expected_revision: revision, assign_pool: companyId !== undefined,
      company_id: companyId, credential_hash: createHash("sha256").update(key).digest("hex"),
      os: "linux", architecture: "arm64", runtime: "powercell-ubuntu-arm64-v1",
      host_os: "macos", host_architecture: "arm64", isolation_modes: ["vm"],
      cpu_millis: cpu, memory_bytes: 2048, disk_bytes: 8192,
    },
  });
  expect(registered.status()).toBe(200);
  if (online) {
    const session = await request.post(new URL("/agent/v1/session", API).href, {
      headers: { Authorization: `Bearer ${key}`, "Idempotency-Key": randomUUID() },
      data: { protocol_version: 1, clean_start: true },
    });
    expect(session.status()).toBe(200);
    const capacity = await request.post(new URL("/agent/v1/capacity", API).href, {
      headers: { Authorization: `Bearer ${key}`, "X-Agent-Session": (await session.json()).session_id, "Idempotency-Key": randomUUID() },
      data: { image_families: [], revision: 0, accepting_work: true, mode: "idle", default_isolation: "vm",
        cpu_millis: 2000, memory_bytes: 2048, disk_bytes: 8192, running_commands: 0, cpu_used_millis: 0, memory_used_bytes: 0 },
    });
    expect(capacity.status()).toBe(200);
  }
  return id;
}

for (const pool of ["personal", "unassigned", "organization", "membership lost"]) {
  test(`forget a computer from the detail page only · ${pool}`, async ({ page, request, account }) => {
    const owner = await makeAccount(request, "Руководитель");
    let companyId: string | undefined;
    let membership: string | undefined;
    if (pool === "organization" || pool === "membership lost") {
      companyId = await createCompany(request, owner);
      membership = await addMember(request, owner, companyId, account);
    }
    const id = await connect(request, account, pool === "personal" ? null : companyId);
    if (membership) {
      await startSession(page, owner);
      await page.goto(`compute/computers/${id}?company_id=${companyId}`);
      await expect(page.locator(".computer-details")).toContainText(id);
      await expect(page.getByRole("button", { name: forget })).toHaveCount(0);
      if (pool === "membership lost") {
        expect((await request.delete(`${API}/memberships/${membership}`, { headers: headers(owner) })).status()).toBe(204);
      }
    }
    await startSession(page, account);
    await page.goto("compute/computers");
    const button = page.getByRole("button", { name: forget, exact: true });
    const row = page.locator(`[data-computer-id="${id}"]`);
    await expect(row).toBeVisible();
    await expect(button).toHaveCount(0);
    await row.getByRole("link", { name, exact: true }).click();
    await expect(button).toBeVisible({ timeout: 3000 });
    if (pool === "membership lost") {
      await expect(page.getByRole("alert")).toContainText("Нет доступа к данным пула");
      await expect(page.getByText("Страница не найдена", { exact: true })).toHaveCount(0);
      await expect(page.locator(".computer-details")).toHaveCount(0);
      await expect(page.locator(".benchmark-panel")).toHaveCount(0);
      const lookup = `${API}/connected-computers?computer_id=${id}`;
      const retry = page.getByRole("button", { name: /Попробовать снова/ });
      let release!: () => void;
      const pending = new Promise<void>(resolve => { release = resolve; });
      await page.route(lookup, async route => { await pending; await route.continue(); });
      try {
        const requested = page.waitForRequest(lookup);
        await retry.focus();
        await retry.press("Enter");
        await requested;
        await expect(button).toBeHidden();
        await expect(retry).toBeFocused({ timeout: 1500 });
        await expect(page.getByRole("alert")).not.toContainText("Страница не найдена");
      } finally {
        release();
      }
      await expect(button).toBeVisible();
      await expect(retry).toBeFocused();
      await page.unroute(lookup);
    }
    await button.click();
    const dialog = page.getByRole("dialog", { name: forget });
    await expect(dialog).toContainText(name);
    if (pool === "membership lost") {
      const refreshed = page.waitForResponse(`${API}/computers/${id}`);
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await (await refreshed).finished();
    }
    await dialog.getByRole("button", { name: "Отмена" }).click();
    await expect(button).toBeFocused();
    if (pool === "membership lost") {
      const refreshed = page.waitForResponse(`${API}/computers/${id}`);
      await page.evaluate(() => window.dispatchEvent(new Event("online")));
      await (await refreshed).finished();
      await expect(button).toBeFocused({ timeout: 2000 });
    }
    await button.click();
    await dialog.getByRole("textbox").fill(name);
    await dialog.getByRole("button", { name: "Подтвердить" }).click();
    await expect(page).toHaveURL(/\/compute\/computers$/);
    await expect(row).toHaveCount(0);
    expect((await request.get(`${API}/computers/${id}`, { headers: headers(account) })).status()).toBe(404);
  });
}

test("device links accepted by the API identify the owner across tabs", async ({ page, context, account, request }) => {
  const id = await connect(request, account, null);
  await startSession(page, account);
  const button = page.getByRole("button", { name: forget });
  for (const value of [id.replaceAll("-", "").toUpperCase(), `{${id}}`, `urn:uuid:${id}`]) {
    await page.goto(`compute/computers/${encodeURIComponent(value)}`);
    await expect(page.locator(".computer-details")).toContainText(id);
    await expect(button).toBeVisible({ timeout: 2000 });
  }
  await forgetInTab(await context.newPage(), id);
  await expect(button).toHaveCount(0, { timeout: 2000 });
});

test("a new confirmation uses the current revision after leaving a pool in another tab", async ({ page, request, account }) => {
  const owner = await makeAccount(request, "Руководитель");
  const companyId = await createCompany(request, owner);
  const membershipId = await addMember(request, owner, companyId, account);
  const id = await connect(request, account, companyId, true);
  await startSession(page, account);
  await page.goto(`compute/computers/${id}`);
  await expect(page.locator(".computer-details")).toContainText(id);
  const button = page.getByRole("button", { name: forget });
  await button.focus();
  expect((await request.delete(`${API}/memberships/${membershipId}`, { headers: headers(owner) })).status()).toBe(204);
  await page.evaluate(change => {
    const channel = new BroadcastChannel("tmc-organization-change");
    channel.postMessage(change);
    channel.close();
  }, { type: "removed", userId: account.id, companyId, membershipId });
  await expect(page.getByRole("alert")).toContainText("Нет доступа к данным пула");
  await expect(button).toBeFocused({ timeout: 2000 });
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox").fill(name);
  const response = page.waitForResponse(`${API}/connected-computers/${id}/forget`);
  await dialog.getByRole("button", { name: "Подтвердить" }).click();
  expect((await response).status()).toBe(204);
  await expect(page).toHaveURL(/\/compute\/computers$/);
});

for (const refresh of [false, true]) {
  test(`forget in another session closes an obsolete confirmation (refresh ${refresh})`, async ({ page, account, request }) => {
    const id = await connect(request, account, null);
    await startSession(page, account);
    await page.goto(`compute/computers/${id}`);
    const button = page.getByRole("button", { name: forget });
    await button.click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("textbox").fill(name);
    await forgetInAnotherSession(request, account, id);
    if (refresh) {
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    } else {
      const rejected = page.waitForResponse(`${API}/connected-computers/${id}/forget`);
      await dialog.getByRole("button", { name: "Подтвердить" }).click();
      expect((await rejected).status()).toBe(404);
    }
    await expect(dialog).toHaveCount(0, { timeout: 2500 });
    await expect(button).toHaveCount(0);
    await expect(page.locator(".computer-details")).toHaveCount(0);
    await expect(page.getByText("Страница не найдена", { exact: true })).toBeVisible();
    await expect(page.locator(".back-link")).toBeFocused({ timeout: 1500 });
  });
}

test("lost forget response can be retried with the same confirmation", async ({ page, request, account }) => {
  const id = await connect(request, account);
  await startSession(page, account);
  const keys: string[] = [];
  await page.route(`${API}/connected-computers/${id}/forget`, async route => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) {
      expect((await route.fetch()).status()).toBe(204);
      await route.abort();
    } else await route.continue();
  });
  await page.goto(`compute/computers/${id}`);
  await page.getByRole("button", { name: forget }).click({ timeout: 3000 });
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox").fill(name);
  const confirm = dialog.getByRole("button", { name: "Подтвердить" });
  await confirm.click();
  await expect(dialog.getByRole("alert")).toBeVisible();
  const refresh = page.waitForResponse(`${API}/computers/${id}`);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  expect((await refresh).status()).toBe(404);
  await expect(page.locator(".computer-details")).toHaveCount(0);
  await confirm.click();
  await expect(page).toHaveURL(/\/compute\/computers$/);
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
});

test("forget refreshes the other tab and never exposes a button in the roster", async ({ page, context, account, request }) => {
  const id = await connect(request, account);
  await startSession(page, account);
  await page.goto("compute/computers");
  const row = page.locator(`[data-computer-id="${id}"]`);
  await expect(row).toBeVisible();
  const detail = await context.newPage();
  try {
    await detail.goto(`compute/computers/${id}`);
    await detail.getByRole("button", { name: forget }).click();
    const dialog = detail.getByRole("dialog");
    const confirm = dialog.getByRole("button", { name: "Подтвердить" });
    await dialog.getByRole("textbox").fill("Другой Mac");
    await expect(confirm).toBeDisabled();
    await dialog.getByRole("textbox").fill(name);
    await confirm.click();
    await expect(detail).toHaveURL(/\/compute\/computers$/);
    await expect(row).toHaveCount(0);
    await expect(page.getByRole("button", { name: forget })).toHaveCount(0);
  } finally {
    await detail.close();
  }
});

async function forgetInTab(detail: Page, id: string) {
  try {
    await detail.goto(`compute/computers/${id}`);
    await detail.getByRole("button", { name: forget }).click();
    const dialog = detail.getByRole("dialog");
    await dialog.getByRole("textbox").fill(name);
    await dialog.getByRole("button", { name: "Подтвердить" }).click();
    await expect(detail).toHaveURL(/\/compute\/computers$/);
  } finally {
    await detail.close();
  }
}

for (const status of [503, 429, 0]) {
  test(`a failed chart request cannot keep a forgotten computer in the current pool metrics (${status})`, async ({ page, context, account, request }) => {
    const companyId = await createCompany(request, account);
    const id = await connect(request, account, companyId, true);
    await startSession(page, account);
    await page.goto(`organizations/${companyId}`);
    const count = page.locator(".organization-overview-metrics > div").first().locator("dd").first();
    await expect(count).toHaveText("1");
    await page.route((url) => url.pathname === `/v1/companies/${companyId}/resources/availability-history`, route =>
      status ? route.fulfill({ status, json: {} }) : route.abort());
    await forgetInTab(await context.newPage(), id);
    // A broken connection can leave the chart retrying in the background.
    if (status) await expect(page.getByRole("alert").first()).toBeVisible();
    await expect(count).toHaveText("0", { timeout: 2000 });
  });
}

async function forgetWhilePressed(page: Page, row: Locator, id: string, afterHide?: () => Promise<void>) {
  const detail = await page.context().newPage();
  let resume!: () => void;
  const release = new Promise<void>(resolve => { resume = resolve; });
  await detail.route("**/forget", async route => { await release; await route.continue(); });
  const requestSent = detail.waitForRequest("**/forget");
  const forgetting = forgetInTab(detail, id);
  await requestSent;
  await page.bringToFront();
  await row.locator("[data-computer-control=details]").hover();
  await page.mouse.down();
  resume();
  await forgetting;
  await expect(page.locator(`[data-computer-id="${id}"]`)).toBeHidden();
  await afterHide?.();
  await page.mouse.up();
}

test("a failed pool refresh restores focus after the pressed computer is forgotten", async ({ page, account, request }) => {
  const id = await connect(request, account, null);
  await connect(request, account, null);
  await startSession(page, account);
  await page.goto(`compute/computers?user_id=${account.id}&only_available=false`);
  const row = page.locator(`[data-computer-id="${id}"]`);
  await row.locator("[data-computer-control=details]").focus();
  await page.route("**/v1/computers?*", route => route.fulfill({ status: 503, json: {} }));
  await forgetWhilePressed(page, row, id, async () => {
    await expect(page.locator(".connected-computers")).toHaveAttribute("aria-busy", "false");
    await expect(row).toHaveAttribute("aria-hidden", "true");
  });
  await expect(row).toHaveCount(0);
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(page.locator("h1[tabindex]")).toBeFocused({ timeout: 1500 });
});

for (const pool of [false, true]) for (const result of ["replacement", "503", "offline while pressed"]) {
  test(`forgetting the last row checks for a replacement before correcting pagination (pool ${pool}, ${result})`, async ({ page, context, account, request }) => {
    for (let i = 0; i < 11; i++) await connect(request, account, null);
    await startSession(page, account);
    const query = pool ? `user_id=${account.id}&only_available=false&` : "";
    await page.goto(`compute/computers?${query}page=2`);
    const rows = page.locator("[data-computer-id]");
    await expect(rows).toHaveCount(1);
    const id = await rows.getAttribute("data-computer-id");
    const replaced = result === "replacement";
    const held = result === "offline while pressed";
    if (replaced) await connect(request, account, null);
    else await page.route(/\/v1\/(connected-)?computers\?.*offset=10\b/, route => held ? route.abort() : route.fulfill({ status: 503, json: {} }));
    if (held) await forgetWhilePressed(page, rows, id!);
    else await forgetInTab(await context.newPage(), id!);
    await expect(page.locator(`[data-computer-id="${id}"]`)).toHaveCount(0);
    await expect(rows).toHaveCount(replaced ? 1 : 10, { timeout: 2000 });
    await expect(page).toHaveURL(url => (url.searchParams.get("page") ?? "1") === (replaced ? "2" : "1"));
    await expect(page.getByRole("alert")).toHaveCount(0);
  });
}

for (const pool of [false, true]) {
  test(`forget outside the visible list preserves pagination focus (pool ${pool})`, async ({ page, context, account, request }) => {
    const companyId = pool ? await createCompany(request, account) : null;
    const ids = [];
    for (let i = 0; i < 12; i++) ids.push(await connect(request, account, companyId));
    await startSession(page, account);
    await page.goto("compute/computers" + (pool ? `?company_id=${companyId}&only_available=false` : ""));
    const next = page.locator(".connected-pagination").getByRole("button", { name: "Далее" });
    await expect(next).toBeEnabled();
    const shown = await page.locator("[data-computer-id]").evaluateAll(rows => rows.map(row => row.getAttribute("data-computer-id")));
    const forgotten = pool ? await connect(request, account) : ids.find(id => !shown.includes(id))!;
    await next.focus();
    const refreshed = page.waitForResponse(pool ? "**/v1/computers?*" : "**/v1/connected-computers?*");
    await forgetInTab(await context.newPage(), forgotten);
    await refreshed;
    await expect(page.locator(".connected-pagination")).toContainText(pool ? "1 из 2" : "1–10 из 11");
    await expect(next).toBeFocused({ timeout: 1500 });
  });
}

for (const pool of [false, true]) for (const offPage of [false, true]) for (const outage of ["503", "offline"]) {
  test(`forget suppresses stale pagination during an outage (pool ${pool}, off page ${offPage}, ${outage})`, async ({ page, context, account, request }) => {
    const ids = [];
    for (let i = 0; i < 11; i++) ids.push(await connect(request, account, null));
    await startSession(page, account);
    await page.goto("compute/computers" + (pool ? `?user_id=${account.id}&only_available=false` : ""));
    const rows = page.locator("[data-computer-id]");
    const pagination = page.locator(".connected-pagination");
    await expect(rows).toHaveCount(10);
    await expect(pagination).toContainText(pool ? "1 из 2" : "1–10 из 11");
    const shown = await rows.evaluateAll(items => items.map(row => row.getAttribute("data-computer-id")));
    const forgotten = ids.find(id => shown.includes(id) !== offPage)!;
    const path = pool ? "**/v1/computers?*" : "**/v1/connected-computers?*";
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    await page.route(path, async route => {
      await pending;
      return outage === "offline" ? route.abort() : route.fulfill({ status: 503, json: {} });
    });
    const next = pagination.getByRole("button", { name: "Далее" });
    await next.focus();
    try {
      await forgetInTab(await context.newPage(), forgotten);
      await expect(pagination).toContainText("Загрузка");
      if (offPage) await next.press("Enter");
      await expect(rows).toHaveCount(offPage ? 10 : 9, { timeout: 1500 });
    } finally {
      release();
    }
    await expect(page.getByRole("alert").first()).toBeVisible();
    await expect(rows).toHaveCount(offPage ? 10 : 9);
    await expect(pagination).toHaveCount(0, { timeout: 1500 });
    await expect(page.locator("h1[tabindex]")).toBeFocused({ timeout: 1500 });
    await page.unroute(path);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(rows).toHaveCount(10);
    await expect(pagination).toContainText(pool ? "1 из 1" : "1–10 из 10");
  });
}

test("a pool move waits for the replacement row before correcting the last page", async ({ page, context, account, request }) => {
  for (let i = 0; i < 11; i++) await connect(request, account, null);
  await startSession(page, account);
  await page.goto(`compute/computers?user_id=${account.id}&only_available=false&page=2`);
  const rows = page.locator("[data-computer-id]");
  await expect(rows).toHaveCount(1);
  const id = await rows.getAttribute("data-computer-id");
  const other = await context.newPage();
  await other.goto("compute/computers");
  await expect(other.locator("[data-computer-id]")).toHaveCount(10);
  const row = other.locator(`[data-computer-id="${id}"]`);
  if (!await row.count()) await other.goto("compute/computers?page=2");
  await row.getByRole("button", { name: /Сменить пул/ }).click();
  const dialog = other.getByRole("dialog");
  await dialog.getByLabel("Новый пул").selectOption({ label: "Без пула" });
  await addComputer(request, account, "Новый Mac", undefined, false);
  await dialog.getByRole("button", { name: "Сменить пул", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.locator(`[data-computer-id="${id}"]`)).toHaveCount(0);
  await expect(rows).toHaveCount(1);
  await expect(page).toHaveURL(/page=2/);
});

for (const offline of [false, true]) {
  test(`forgetting two other devices preserves a pending move across pages (offline ${offline})`, async ({ page, context, account, request }) => {
    const pool = await createCompany(request, account);
    const ids = new Set<string>();
    for (let i = 0; i < 12; i++) ids.add(await connect(request, account, null));
    await startSession(page, account);
    await page.goto("compute/computers?page=2");
    const rows = page.locator("[data-computer-id]");
    await expect(rows).toHaveCount(2);
    const [moving, last] = await rows.evaluateAll(elements => elements.map(element => element.getAttribute("data-computer-id")!));
    await rows.first().getByRole("button", { name: /Сменить пул/ }).click();
    const dialog = page.getByRole("dialog");
    const destination = dialog.getByLabel("Новый пул");
    await destination.selectOption(pool);
    await forgetInTab(await context.newPage(), [...ids].find(id => id !== moving && id !== last)!);
    await expect(rows).toHaveCount(1);
    await expect(rows).toHaveAttribute("data-computer-id", last);
    if (offline) {
      await page.route(/\/v1\/connected-computers\?.*offset=10\b/, route => route.fulfill({ status: 503, json: {} }));
    }
    await forgetInTab(await context.newPage(), last);
    await expect(page.locator(`[data-computer-id="${last}"]`)).toHaveCount(0);
    await expect(destination).toHaveValue(pool);
    await dialog.getByRole("button", { name: offline ? "Отмена" : "Сменить пул", exact: true }).click();
    await expect(page).toHaveURL(url => (url.searchParams.get("page") ?? "1") === "1");
    await expect(page.locator(`[data-computer-id="${moving}"]`)).toContainText(offline ? name : "Общий пул");
  });
}

for (const view of ["directory", "restricted organization"]) {
  test(`forget after a pool transfer invalidates counts in the ${view}`, async ({ page, context, account, request }) => {
    const owner = await makeAccount(request, "Руководитель");
    const company = await createCompany(request, owner);
    const member = await request.post(`${API}/memberships`, { headers: headers(owner),
      data: { user_id: account.id, company_id: company, role: "user", permissions: ["resources.manage"] } });
    expect(member.status()).toBe(201);
    const id = await connect(request, account, null);
    await startSession(page, account);
    const detail = await context.newPage();
    await detail.goto(`compute/computers/${id}`);
    await detail.getByRole("button", { name: forget }).click();
    const dialog = detail.getByRole("dialog");
    await dialog.getByRole("textbox").fill(name);
    const moved = await request.patch(`${API}/connected-computers/${id}/pool`, {
      headers: headers(account), data: { expected_company_id: null, company_id: company },
    });
    expect(moved.status()).toBe(200);
    const directory = view === "directory";
    await page.goto(directory ? "organizations" : `organizations/${company}`);
    const count = directory ? page.getByTestId("organization-computer-count") : page.locator(".organization-overview-metrics dd").first();
    const badge = page.locator(".organization-computers .organization-widget-count");
    await expect(count).toHaveText("1");
    if (!directory) await expect(badge).toHaveText("1");
    const path = directory ? "**/v1/organization-directory?*" : `${API}/companies/${company}`;
    await page.route(path, route => route.fulfill({ status: 503, json: {} }));
    await dialog.getByRole("button", { name: "Подтвердить" }).click();
    await expect(detail).toHaveURL(/\/compute\/computers$/);
    await detail.close();
    await expect(page.getByRole("alert").first()).toBeVisible();
    await expect(count).toHaveText("—", { timeout: 1500 });
    if (!directory) await expect(badge).toHaveCount(0);
    await page.unroute(path);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(count).toHaveText("0");
    if (!directory) await expect(badge).toHaveText("0");
  });
}

test("an unavailable search cannot restore a count cached before forgetting a computer", async ({ page, context, account, request }) => {
  const id = await connect(request, account, await createCompany(request, account));
  await startSession(page, account);
  await page.goto("organizations?q=Общий");
  const count = page.getByTestId("organization-computer-count");
  await expect(count).toHaveText("1");
  const path = "**/v1/organization-directory?*";
  await page.route(path, route => route.fulfill({ status: 503, json: {} }));
  await page.getByRole("searchbox").fill("Нет");
  await expect(page.getByRole("alert").first()).toBeVisible();
  await forgetInTab(await context.newPage(), id);
  await page.getByRole("searchbox").fill("Общий");
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(count).toHaveText("—", { timeout: 1500 });
  await page.unroute(path);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(count).toHaveText("0");
});

test("creating an organization after a filtered refresh cannot restore a forgotten computer count", async ({ page, context, account, request }) => {
  const id = await connect(request, account, await createCompany(request, account));
  await startSession(page, account);
  await page.goto("organizations");
  const count = page.locator(".organization-row").filter({ hasText: "Общий пул" }).getByTestId("organization-computer-count");
  await expect(count).toHaveText("1");
  const filtered = page.waitForResponse(response => response.url().includes("/organization-directory?") &&
    new URL(response.url()).searchParams.get("q") === "Общий");
  await page.getByRole("searchbox").fill("Общий");
  await (await filtered).finished();
  await expect(count).toHaveText("1");
  await forgetInTab(await context.newPage(), id);
  await expect(count).toHaveText("0");
  const path = "**/v1/organization-directory?*";
  await page.route(path, route => route.fulfill({ status: 503, json: {} }));
  const create = { name: "Создать организацию", exact: true };
  await page.getByRole("button", create).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Название организации").fill("Ещё один пул");
  await dialog.getByRole("button", create).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(count).toHaveText(/^(—|0)$/, { timeout: 1500 });
  await page.unroute(path);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(count).toHaveText("0");
});

for (const catalog of ["organizations", "compute/pools"]) {
  test(`forget invalidates the ${catalog} count while the catalog cannot refresh`, async ({ page, context, account, request }) => {
    const personal = catalog === "compute/pools";
    const id = await connect(request, account, personal ? null : await createCompany(request, account));
    await startSession(page, account);
    await page.goto(catalog);
    const count = page.getByTestId("organization-computer-count").first();
    await expect(count).toHaveText("1");
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    const path = personal ? "**/v1/computers?*" : "**/v1/organization-directory?*";
    await page.route(path, async route => {
      await pending;
      await route.fulfill({ status: 503, json: { detail: "Unavailable" } });
    });
    try {
      await forgetInTab(await context.newPage(), id);
      await expect(count).toHaveText("—", { timeout: 2000 });
    } finally {
      release();
    }
    await expect(page.getByRole("alert").first()).toBeVisible();
    await expect(count).toHaveText("—");
    await page.unroute(path);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(count).toHaveText("0");
  });
}

for (const pool of [false, true]) {
  const scenarios = ["removed", "displaced"];
  if (!pool) scenarios.push("same pool", "changed pool", "left pool");
  for (const scenario of scenarios) {
    test(`releasing a link during the row lookup waits for confirmation (pool ${pool}, ${scenario})`, async ({ page, account, request }) => {
      const ids = [];
      for (let i = 0; i < 12; i++) ids.push(await connect(request, account, null));
      await startSession(page, account);
      const query = pool ? `user_id=${account.id}&only_available=false&` : "";
      await page.goto(`compute/computers?${query}page=2`);
      const rows = page.locator("[data-computer-id]");
      await expect(rows).toHaveCount(2);
      const shown = await rows.evaluateAll(items => items.map(row => row.getAttribute("data-computer-id")));
      await forgetInAnotherSession(request, account, scenario === "removed" ? shown[0]! : ids.find(id => !shown.includes(id))!);
      if (scenario === "changed pool" || scenario === "left pool") {
        const company = scenario === "left pool" ? null : await createCompany(request, account);
        const move = await request.patch(`${API}/connected-computers/${shown[0]}/pool`, {
          headers: headers(account), data: { expected_company_id: null, company_id: company, assign_pool: company !== null },
        });
        expect(move.status()).toBe(200);
      }
      const lookup = `**/v1/*computers?*computer_id=${shown[0]}*`;
      const url = page.url();
      let release!: () => void;
      const pending = new Promise<void>(resolve => { release = resolve; });
      await page.route(lookup, async route => { await pending; await route.continue(); });
      const control = scenario.endsWith("pool") ? "pool" : "details";
      await rows.first().locator(`[data-computer-control=${control}]`).hover();
      await page.mouse.down();
      const checking = page.waitForRequest(lookup);
      await page.evaluate(() => window.dispatchEvent(new Event("online")));
      await checking;
      try {
        await page.mouse.up();
        expect(page.url()).toBe(url);
      } finally {
        release();
      }
      if (scenario === "same pool") {
        await expect(page).toHaveURL(/\/compute\/pools\/personal$/);
      } else if (scenario === "displaced") {
        await expect(page).toHaveURL(new RegExp(`/computers/${shown[0]}`));
      } else {
        await expect(rows).toHaveCount(1);
        await expect(page).toHaveURL(url);
      }
    });
  }

  test(`a failed pressed row lookup still applies the refreshed inventory (pool ${pool})`, async ({ page, account, request }) => {
    for (let i = 0; i < 12; i++) await connect(request, account, null);
    await startSession(page, account);
    await page.goto("compute/computers" + (pool ? `?user_id=${account.id}&only_available=false` : ""));
    const rows = page.locator("[data-computer-id]");
    await expect(rows).toHaveCount(10);
    const id = await rows.first().getAttribute("data-computer-id");
    await forgetInAnotherSession(request, account, id!);
    const lookup = `**/v1/*computers?*computer_id=${id}*`;
    await page.route(lookup, route => route.fulfill({ status: 503, json: {} }));
    await rows.first().locator("[data-computer-control=details]").hover();
    await page.mouse.down();
    const checked = page.waitForResponse(lookup);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await checked;
    await expect(page.locator(".connected-computers")).toHaveAttribute("aria-busy", "false");
    await expect(page.locator(`[data-computer-id="${id}"]`)).toBeHidden({ timeout: 1500 });
    await page.mouse.up();
    await expect(page.locator(`[data-computer-id="${id}"]`)).toHaveCount(0);
    await expect(rows).toHaveCount(10);
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test(`forget on the first page keeps a click on a device displaced from the second (pool ${pool})`, async ({ page, account, request }) => {
    const ids = [];
    for (let i = 0; i < 12; i++) ids.push(await connect(request, account, null));
    await startSession(page, account);
    const query = pool ? `user_id=${account.id}&only_available=false&` : "";
    await page.goto(`compute/computers?${query}page=2`);
    const rows = page.locator("[data-computer-id]");
    await expect(rows).toHaveCount(2);
    const shown = await rows.evaluateAll(items => items.map(row => row.getAttribute("data-computer-id")));
    const refreshed = page.waitForResponse(/\/v1\/(connected-)?computers\?.*offset=10\b/);
    await forgetWhilePressed(page, rows.first(), ids.find(id => !shown.includes(id))!, async () => {
      await refreshed;
      await expect(page.locator(".connected-computers")).toHaveAttribute("aria-busy", "false");
    });
    await expect(page).toHaveURL(new RegExp(`/computers/${shown[0]}`), { timeout: 2000 });
  });
}

for (const scope of ["account", "personal", "organization"]) {
  test(`forgetting the row above preserves a click on another device in ${scope}`, async ({ page, account, request }) => {
    const company = scope === "organization" ? await createCompany(request, account) : null;
    await connect(request, account, company);
    await connect(request, account, company);
    await startSession(page, account);
    const pool = company ? `company_id=${company}` : `user_id=${account.id}`;
    await page.goto("compute/computers" + (scope === "account" ? "" : `?${pool}&only_available=false`));
    const rows = page.locator("[data-computer-id]");
    await expect(rows).toHaveCount(2);
    const first = await rows.first().getAttribute("data-computer-id");
    const second = await rows.last().getAttribute("data-computer-id");
    await forgetWhilePressed(page, rows.last(), first!);
    await expect(page).toHaveURL(new RegExp(`/computers/${second}`), { timeout: 2000 });
  });
}

for (const late of [false, true]) {
  test(`forget clears a pool change notification for that device (late response ${late})`, async ({ page, context, account, request }) => {
    const id = await connect(request, account, null);
    await startSession(page, account);
    await page.goto("compute/computers");
    const patch = `${API}/connected-computers/${id}/pool`;
    let resume!: () => void;
    const release = new Promise<void>(resolve => { resume = resolve; });
    let applied!: () => void;
    const committed = new Promise<void>(resolve => { applied = resolve; });
    await page.route(patch, async route => {
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      applied();
      if (late) await release;
      await route.fulfill({ response });
    });
    await page.getByRole("button", { name: /Сменить пул/ }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Новый пул").selectOption({ label: "Без пула" });
    const delivered = page.waitForResponse(patch);
    await dialog.getByRole("button", { name: "Сменить пул", exact: true }).click();
    await committed;
    const message = page.locator(".success-message");
    if (!late) await expect(message).toContainText(name);
    await forgetInTab(await context.newPage(), id);
    await expect(page.locator("[data-computer-id]")).toHaveCount(0);
    resume();
    await (await delivered).finished();
    await expect.poll(() => page.evaluate(() => sessionStorage.getItem("tmc-computer-pool-moves"))).toBeNull();
    await expect(message).toHaveCount(0, { timeout: 2000 });
  });
}

async function forgetInAnotherSession(request: APIRequestContext, account: Account, id: string) {
  const reply = await request.post(`${API}/connected-computers/${id}/forget`, {
    headers: { ...headers(account), "Idempotency-Key": randomUUID() },
    data: { expected_revision: 1 },
  });
  expect(reply.status()).toBe(204);
}

for (const outage of ["ownership", "both"]) test(`a single retry restores the device page after an outage · ${outage}`, async ({ page, account, request }) => {
  const id = await connect(request, account, null);
  await startSession(page, account);
  const reads = [`${API}/connected-computers?computer_id=${id}`];
  if (outage === "both") reads.push(`${API}/computers/${id}`);
  for (const url of reads) await page.route(url, route => route.fulfill({ status: 503, json: {} }));
  const responses = reads.map(url => page.waitForResponse(url));
  await page.goto(`compute/computers/${id}`);
  for (const response of responses) await (await response).finished();
  for (const url of reads) await page.unroute(url);
  const retry = page.getByRole("button", { name: /Попробовать снова/ });
  await expect(retry).toHaveCount(1, { timeout: 1500 });
  if (outage === "ownership") await expect(page.locator(".computer-details")).toBeVisible();
  await retry.focus();
  await retry.press("Enter");
  await expect(page.locator(".computer-details")).toBeVisible();
  await expect(page.getByRole("button", { name: forget })).toBeVisible();
  await expect(retry).toHaveCount(0);
  await expect(page.locator(".back-link")).toBeFocused();
});

test("a restricted device and its confirmation fit a narrow screen with a long name", async ({ page, account, request }) => {
  const longName = "W".repeat(100);
  const id = await connect(request, account, null, false, longName);
  await startSession(page, account);
  await page.setViewportSize({ width: 320, height: 740 });
  await page.route(`${API}/computers/${id}`, route => route.fulfill({ status: 403, json: {} }));
  await page.goto(`compute/computers/${id}?from=connected`);
  await expect(page.getByText(longName, { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.getByRole("button", { name: forget }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(longName, { exact: true })).toBeVisible();
  expect(await dialog.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(1);
});

for (const failure of ["offline", "503", "503 after losing pool access"]) {
  test(`an owner can forget a device when only the detail request fails · ${failure}`, async ({ page, account, request }) => {
    const id = await connect(request, account, null);
    await startSession(page, account);
    await page.clock.install();
    let restricted = failure === "503 after losing pool access";
    await page.route(`${API}/computers/${id}`, route =>
      failure === "offline" ? route.abort() : route.fulfill({ status: restricted ? 403 : 503, json: {} }));
    const lookup = page.waitForResponse(`${API}/connected-computers?computer_id=${id}`);
    await page.goto(`compute/computers/${id}?from=connected`);
    await (await lookup).finished();
    if (restricted) {
      await expect(page.getByRole("button", { name: forget })).toBeVisible();
      restricted = false;
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    }
    if (failure === "offline") await page.clock.fastForward(20_001);
    await expect(page.getByRole("alert")).toContainText("Не удалось связаться с сервером", { timeout: 2000 });
    await expect(page.locator(".computer-details")).toHaveCount(0);
    await expect(page.getByText(id, { exact: true })).toBeVisible({ timeout: 2000 });
    await page.getByRole("button", { name: forget }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("textbox").fill(name);
    await dialog.getByRole("button", { name: "Подтвердить" }).click();
    await expect(page).toHaveURL(/\/compute\/computers$/);
    await expect(page.locator("[data-computer-id]")).toHaveCount(0);
  });
}

for (const restricted of [false, true]) {
  test(`an interrupted ownership check offers a retry (restricted pool ${restricted})`, async ({ page, account, request }) => {
    const id = await connect(request, account, null);
    const lookup = `${API}/connected-computers?computer_id=${id}`;
    await startSession(page, account);
    await page.clock.install();
    if (restricted) await page.route(`${API}/computers/${id}`, route => route.fulfill({ status: 403, json: {} }));
    await page.route(lookup, route => route.abort());
    await page.goto(`compute/computers/${id}`);
    const alert = page.getByRole("alert");
    const button = page.getByRole("button", { name: forget });
    if (restricted) await expect(alert).toContainText("Загрузка");
    else await expect(page.locator(".computer-details")).toBeVisible();
    await page.clock.fastForward(20_001);
    await expect(alert).toContainText("Не удалось связаться с сервером", { timeout: 2000 });
    await expect(button).toBeHidden();
    await page.unroute(lookup);
    await page.getByRole("button", { name: "Попробовать снова" }).click();
    await expect(button).toBeVisible();
    if (restricted) await expect(alert).toContainText("Нет доступа к данным пула");
  });
}

test("a missing device cannot fall back to ownership checked before its details", async ({ page, account, request }) => {
  const id = await connect(request, account, null);
  await startSession(page, account);
  await page.goto(`compute/computers/${id}`);
  const button = page.getByRole("button", { name: forget });
  await expect(button).toBeVisible();
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route(`${API}/computers/${id}`, async route => {
    await pending;
    await route.continue();
  });
  const owner = page.waitForResponse(`${API}/connected-computers?computer_id=${id}`);
  const details = page.waitForResponse(`${API}/computers/${id}`);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await (await owner).finished();
  await forgetInAnotherSession(request, account, id);
  release();
  expect((await details).status()).toBe(404);
  await expect(page.locator(".computer-details")).toHaveCount(0);
  await expect(button).toHaveCount(0, { timeout: 1500 });
  await expect(page.getByText(name, { exact: true })).toHaveCount(0);
});

test("a missing device cannot fall back to stale ownership while its connection is being checked", async ({ page, account, request }) => {
  const id = await connect(request, account, null);
  await startSession(page, account);
  await page.goto(`compute/computers/${id}`);
  const button = page.getByRole("button", { name: forget });
  await expect(button).toBeVisible();
  await forgetInAnotherSession(request, account, id);
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route(`${API}/connected-computers?computer_id=${id}`, async route => {
    await pending;
    await route.continue();
  });
  try {
    const refresh = page.waitForResponse(`${API}/computers/${id}`);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    expect((await refresh).status()).toBe(404);
    await expect(page.locator(".computer-details")).toHaveCount(0);
    await expect(button).toHaveCount(0, { timeout: 1500 });
    await expect(page.getByText(name, { exact: true })).toHaveCount(0);
  } finally {
    release();
  }
});

test("forget after loss of pool access removes stale Actions options on focus", async ({ page, account, request }) => {
  const owner = await makeAccount(request, "Руководитель");
  const companyId = await createCompany(request, owner);
  const membership = await addMember(request, owner, companyId, account);
  const id = await connect(request, account, companyId);
  const peer = await actionsPeer(page);
  peer.bindings = [{ ...binding, company_id: companyId, workflow_profiles: { [binding.workflow_path]: { computer_ids: [id] } } }];
  await page.unroute(`${API}/companies?*`);
  await page.unroute(`${API}/computers?*`);
  await startSession(page, account);
  await page.goto(repositoryURL);
  const options = page.locator(`select[multiple] option[value="${id}"]`);
  await expect(options.filter({ hasText: name })).toHaveCount(2);
  expect((await request.delete(`${API}/memberships/${membership}`, { headers: headers(owner) })).status()).toBe(204);
  await forgetInAnotherSession(request, account, id);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByText(/Для изменения подключения нужны права/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Отключить подключение" })).toHaveCount(0);
  await expect(options.filter({ hasText: name })).toHaveCount(0, { timeout: 1500 });
  // Preserve the saved restriction, but never list the device as a candidate.
  await expect(options).toHaveCount(1);
  await expect(options).toBeDisabled();
  await expect(page.getByRole("button", { name: "Сохранить настройки", exact: true })).toBeDisabled();
});

test("forget in another session refreshes the Actions inventory even if focus returns mid-request", async ({ page, account, request }) => {
  const id = await connect(request, account, null);
  const peer = await actionsPeer(page);
  peer.bindings = [{ ...binding, computer_ids: [id] }];
  await page.unroute(`${API}/computers?*`);
  await startSession(page, account);
  await page.goto(repositoryURL);
  const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
  await expect(save).toBeEnabled();
  let captured!: () => void, release!: () => void;
  const read = new Promise<void>(resolve => { captured = resolve; });
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route(`${API}/computers?*`, async route => {
    const response = await route.fetch();
    captured();
    await pending;
    await route.fulfill({ response });
  }, { times: 1 });
  try {
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await read;
    await expect(save).toBeDisabled();
    await forgetInAnotherSession(request, account, id);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  } finally {
    release();
  }
  await expect(page.getByText(/Некоторые выбранные компьютеры больше не доступны/)).toBeVisible({ timeout: 2500 });
  await expect(save).toBeDisabled();
  expect(peer.bindings[0].computer_ids).toEqual([id]);
});

test("forget in another session refreshes the Actions inventory on focus", async ({ page, account, request }) => {
  const id = await connect(request, account, null);
  const peer = await actionsPeer(page);
  peer.bindings = [{ ...binding, computer_ids: [id] }];
  await page.unroute(`${API}/computers?*`);
  await startSession(page, account);
  await page.goto(repositoryURL);
  const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
  await expect(save).toBeEnabled();
  await forgetInAnotherSession(request, account, id);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByText(/Некоторые выбранные компьютеры больше не доступны/)).toBeVisible();
  await expect(save).toBeDisabled();
  expect(peer.bindings[0].computer_ids).toEqual([id]);
});

for (const readable of [true, false]) {
  test(`forget refreshes open Actions settings without widening saved restrictions (inventory ${readable})`, async ({ page, context, account, request }) => {
    const companyId = readable ? null : await createCompany(request, account);
    const id = await connect(request, account, companyId);
    const peer = await actionsPeer(page);
    if (companyId) peer.companies = [{ id: companyId, name: "Общий пул", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
    peer.bindings = [{ ...binding, company_id: companyId, computer_ids: [id], workflow_profiles: { [binding.workflow_path]: { computer_ids: [id] } } }];
    await page.unroute(`${API}/computers?*`);
    await startSession(page, account);
    await page.goto(repositoryURL);
    const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
    await expect(save).toBeEnabled();
    const detail = await context.newPage();
    try {
      await detail.goto(`compute/computers/${id}`);
      await detail.getByRole("button", { name: forget }).click();
      const dialog = detail.getByRole("dialog");
      await dialog.getByRole("textbox").fill(name);
      await dialog.getByRole("button", { name: "Подтвердить" }).click();
      await expect(detail).toHaveURL(/\/compute\/computers$/);
      await expect(page.getByText(/Некоторые выбранные компьютеры больше не доступны/)).toHaveCount(2);
      await expect(save).toBeDisabled();
      await expect(page.locator(`select[multiple] option[value="${id}"]`).filter({ hasText: "Недоступен" })).toHaveCount(2);
      expect(peer.bindings[0].computer_ids).toEqual([id]);
      if (!readable) {
        await page.locator(".binding-advanced > summary").click();
        await page.locator(".binding-advanced").getByRole("button", { name: "Использовать любой компьютер" }).click();
        await expect(save).toBeDisabled();
        await page.locator(".workflow-profiles").getByRole("button", { name: "Использовать любой компьютер" }).click();
        await expect(save).toBeEnabled();
      }
    } finally {
      await detail.close();
    }
  });
}

test("a late owner response cannot authorize forgetting a connection newer than the displayed details", async ({ page, account, request }) => {
  const key = `agt_${randomUUID()}`;
  const id = await connect(request, account, null, false, name, { key });
  await startSession(page, account);
  const owner = `${API}/connected-computers?computer_id=${id}`;
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route(owner, async route => { await pending; await route.continue(); });
  try {
    await page.goto(`compute/computers/${id}`);
    await expect(page.locator(".computer-details")).toContainText("/ 2");
    const unbound = await request.post(new URL("/agent/v1/unbind", API).href, {
      headers: { Authorization: `Bearer ${key}`, "Idempotency-Key": randomUUID() },
      data: { cleanup_confirmed: true },
    });
    expect(unbound.status()).toBe(200);
    await connect(request, account, null, false, name, { id, revision: 2, cpu: 4000 });
  } finally {
    release();
  }
  await page.getByRole("button", { name: forget }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("textbox").fill(name);
  await dialog.getByRole("button", { name: "Подтвердить" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Подключение изменилось", { timeout: 2000 });
  expect((await request.get(`${API}/computers/${id}`, { headers: headers(account) })).status()).toBe(200);
});

async function openStaleConfirmation(page: Page, account: Account, id: string) {
  await startSession(page, account);
  await page.route(`${API}/connected-computers?computer_id=${id}`, async route => {
    const response = await route.fetch();
    const snapshot = await response.json();
    snapshot.items[0].connection_revision = 0;
    await route.fulfill({ response, json: snapshot });
  }, { times: 1 });
  await page.goto(`compute/computers/${id}`);
  await page.getByRole("button", { name: forget }).click();
}

test("a manual refresh after a conflict waits for the current connection revision", async ({ page, account, request }) => {
  const id = await connect(request, account, null);
  await openStaleConfirmation(page, account, id);
  const dialog = page.getByRole("dialog");
  const confirm = async () => {
    await dialog.getByRole("textbox").fill(name);
    await dialog.getByRole("button", { name: "Подтвердить" }).click();
  };
  await confirm();
  await expect(dialog.getByRole("alert")).toContainText("Подключение изменилось");
  await dialog.getByRole("button", { name: "Отмена" }).click();
  const button = page.getByRole("button", { name: forget });
  await expect(button).toBeFocused();
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route(`${API}/connected-computers?computer_id=${id}`, async route => {
    await pending;
    await route.continue();
  });
  try {
    const details = page.waitForResponse(`${API}/computers/${id}`);
    await page.getByRole("button", { name: "Обновить", exact: true }).click();
    await (await details).finished();
    await expect(page.locator(".computer-details")).toBeVisible();
    await expect(button).toBeHidden({ timeout: 1500 });
  } finally {
    release();
  }
  await button.click();
  await confirm();
  await expect(page).toHaveURL(/\/compute\/computers$/);
});

test("forget freezes the revision seen before confirmation", async ({ page, account, request }) => {
  const id = await connect(request, account);
  await openStaleConfirmation(page, account, id);
  const dialog = page.getByRole("dialog");
  const refreshed = page.waitForResponse(`${API}/connected-computers?computer_id=${id}`);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await (await refreshed).finished();
  await dialog.getByRole("textbox").fill(name);
  await dialog.getByRole("button", { name: "Подтвердить" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Подключение изменилось");
  expect((await request.get(`${API}/computers/${id}`, { headers: headers(account) })).status()).toBe(200);
  await forgetInAnotherSession(request, account, id);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(dialog).toHaveCount(0, { timeout: 2000 });
  await expect(page.getByRole("button", { name: forget })).toHaveCount(0);
  await expect(page.locator(".back-link")).toBeFocused({ timeout: 1500 });
});

test("forget keeps the chart selection and keyboard focus in a different pool", async ({ page, context, account, request }) => {
  const company = await createCompany(request, account);
  const other = await addComputer(request, account, "Стенд", company, false);
  const id = await connect(request, account);
  const sample = await request.post("http://127.0.0.1:18100/__test__/history", { data: { computer_id: other.id, pattern: "full" } });
  expect(sample.ok()).toBe(true);
  await startSession(page, account);
  await useHistoricalOrganizationCapacity(page, company);
  await page.clock.install({ time: new Date("2026-01-08T00:00:00Z") });
  await page.goto(`organizations/${company}`);
  const series = page.getByRole("button", { name: "CPU · мощность", exact: true });
  await series.focus();
  await series.press("Enter");
  await expect(series).toHaveAttribute("aria-pressed", "false");
  await forgetInTab(await context.newPage(), id);
  await expect(page.locator(".organization-pool-chart")).not.toHaveAttribute("aria-busy", "true");
  await expect(series).toHaveAttribute("aria-pressed", "false", { timeout: 2000 });
  await expect(series).toBeFocused();
});

for (const scope of ["connected", "pool", "detail", "overview", "organization overview", "compute"]) {
  test(`forget hides a cached ${scope} device even if inventory is unavailable`, async ({ page, context, account, request }) => {
    const overview = scope.endsWith("overview");
    const companyId = scope === "organization overview" ? await createCompany(request, account) : null;
    const id = await connect(request, account, companyId, overview || scope === "compute");
    await startSession(page, account);
    const list = "compute/computers";
    const target = scope === "compute" ? "compute" : companyId ? `organizations/${companyId}` : overview ? "compute/pools/personal" :
      scope === "connected" ? list : scope === "detail" ? `${list}/${id}` :
      `${list}?user_id=${account.id}&only_available=false`;
    await page.goto(target);
    const cached = scope === "compute" ? page.locator(".compute-status-summary dd").filter({ hasText: /^1$/ }).first() :
      overview ? page.locator(".organization-computer-card").filter({ hasText: name }) :
      scope === "detail" ? page.locator(".computer-details") : page.getByRole("link", { name: name, exact: true });
    await expect(cached).toBeVisible();
    const total = page.locator(".organization-overview-metrics dd").first();
    if (overview) await expect(total).toHaveText("1");
    const detail = await context.newPage();
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    try {
      await detail.goto(`${list}/${id}`);
      await detail.getByRole("button", { name: forget }).click();
      const dialog = detail.getByRole("dialog");
      await dialog.getByRole("textbox").fill(name);
      await page.route(/\/v1\/((connected-)?computers\b|(users|companies)\/.+\/resources\/pool-overview)/, async route => {
        await pending;
        await route.fulfill({ status: 503, json: {} });
      });
      await dialog.getByRole("button", { name: "Подтвердить" }).click();
      await expect(detail).toHaveURL(/\/compute\/computers$/);
      await expect(cached).toHaveCount(0, { timeout: 1500 });
      if (overview) await expect(total).not.toHaveText("1", { timeout: 1500 });
      release();
      await expect(page.getByRole("alert").first()).toBeVisible();
      await expect(cached).toHaveCount(0, { timeout: 1500 });
      if (companyId) {
        // Company metadata is still available when the pool snapshot fails.
        await expect(total).toHaveText("0", { timeout: 2000 });
        await expect(page.locator(".organization-computers .organization-widget-count")).toHaveText("0");
        await expect(page.locator(".organization-overview-metrics > div").nth(1).locator("dd").first()).toHaveText("—");
      }
      await expect(page.getByRole("button", { name: forget })).toHaveCount(0);
    } finally {
      release();
      await detail.close();
    }
  });
}

import type { APIRequestContext } from "@playwright/test";
import { API, expect, headers, makeAccount, pauseMutation, startSession, test, type Account } from "./fixtures";
import { openOrganizationSettings, openOrganizationTokens } from "./organization-controls";

async function createCompany(request: APIRequestContext, owner: Account, name: string) {
  const response = await request.post(`${API}/companies`, { headers: headers(owner), data: { name } });
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

async function addMember(
  request: APIRequestContext,
  owner: Account,
  company: string,
  account: Account,
  role: "admin" | "user",
  permissions?: string[],
) {
  const response = await request.post(`${API}/memberships`, {
    headers: headers(owner),
    data: { company_id: company, user_id: account.id, role, ...(permissions ? { permissions } : {}) },
  });
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

const cases: {
  name: string;
  role: "admin" | "user";
  permissions?: string[];
  showsGeneral: boolean;
  showsTokens: boolean;
}[] = [
  { name: "a default administrator", role: "admin", showsGeneral: true, showsTokens: true },
  { name: "a default member", role: "user", showsGeneral: false, showsTokens: false },
  { name: "a member with company.manage", role: "user", permissions: ["company.manage"], showsGeneral: true, showsTokens: false },
  {
    name: "a member with company.manage and token reading",
    role: "user",
    permissions: ["company.manage", "tokens.read"],
    showsGeneral: true,
    showsTokens: true,
  },
  {
    name: "an administrator with token rights but without company.manage",
    role: "admin",
    permissions: ["tokens.read", "tokens.manage"],
    showsGeneral: false,
    showsTokens: false,
  },
  {
    name: "an administrator with company.manage but without token rights",
    role: "admin",
    permissions: ["company.manage"],
    showsGeneral: true,
    showsTokens: false,
  },
  { name: "a member without permissions", role: "user", permissions: [], showsGeneral: false, showsTokens: false },
];

for (const entry of cases) {
  test(`organization settings expose only the permitted actions for ${entry.name}`, async ({ page, request, account }) => {
    const owner = await makeAccount(request, "Владелец настроек");
    const company = await createCompany(request, owner, `Настройки для ${entry.name}`);
    await addMember(request, owner, company, account, entry.role, entry.permissions);
    await startSession(page, account);
    await page.goto(`organizations/${company}`);

    const trigger = page.getByRole("button", { name: "Настройки организации", exact: true });
    await expect(trigger).toBeVisible();
    const dialog = await openOrganizationSettings(page);
    const tabs = dialog.getByRole("tablist", { name: "Настройки организации", exact: true });
    const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
    const remove = dialog.getByRole("button", { name: "Удалить организацию", exact: true });

    await expect(leave).toBeVisible();
    await expect(remove).toHaveCount(0);
    await expect(dialog.locator(".organization-danger-actions button")).toHaveCount(1);

    if (entry.showsGeneral) {
      await expect(tabs).toBeVisible();
      await expect(dialog.getByRole("tab", { name: "Основное", exact: true })).toHaveAttribute("aria-selected", "true");
      await expect(dialog.getByLabel("Название организации", { exact: true })).toBeEditable();
      await expect(dialog.getByLabel("Загрузить фон", { exact: true })).toBeVisible();
      await expect(dialog.getByRole("button", { name: "Сохранить", exact: true })).toHaveCount(1);
      await expect(dialog.getByRole("tabpanel")).toHaveCount(1);
    } else {
      await expect(tabs).toHaveCount(0);
      await expect(dialog.getByRole("tabpanel")).toHaveCount(0);
      await expect(dialog.getByLabel("Название организации", { exact: true })).toHaveCount(0);
      await expect(dialog.getByLabel("Загрузить фон", { exact: true })).toHaveCount(0);
      await expect(dialog.getByLabel("Загрузить аватар", { exact: true })).toHaveCount(0);
      await expect(dialog.getByRole("button", { name: "Сохранить", exact: true })).toHaveCount(0);
    }

    await expect(dialog.getByRole("tab", { name: "API-токены", exact: true })).toHaveCount(entry.showsTokens ? 1 : 0);
    if (!entry.showsTokens) await expect(dialog.getByRole("button", { name: "Создать токен", exact: true })).toHaveCount(0);
  });
}

test("losing company.manage while organization settings are open leaves only the leave action", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец прав");
  const company = await createCompany(request, owner, "Права во время настроек");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage", "tokens.read"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const tabs = dialog.getByRole("tablist", { name: "Настройки организации", exact: true });
  const name = dialog.getByLabel("Название организации", { exact: true });
  const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
  await expect(tabs).toBeVisible();
  await expect(dialog.getByRole("tab", { name: "API-токены", exact: true })).toBeVisible();
  await name.fill("Черновик во время настроек");
  await expect(name).toHaveValue("Черновик во время настроек");
  await name.focus();
  await expect(name).toBeFocused();

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["tokens.read"] },
  })).status()).toBe(200);
  const revoked = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await revoked;

  await expect(tabs).toHaveCount(0);
  await expect(dialog.getByRole("tab", { name: "API-токены", exact: true })).toHaveCount(0);
  await expect(name).toHaveCount(0);
  await expect(leave).toBeVisible();
  await expect(leave).toBeEnabled();
  await expect(leave).toBeFocused();
  await expect(dialog.locator(".organization-danger-actions button")).toHaveCount(1);

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["company.manage"] },
  })).status()).toBe(200);
  const restored = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await restored;

  await expect(tabs).toBeVisible();
  await expect(dialog.getByRole("tab", { name: "Основное", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(dialog.getByRole("tab", { name: "Основное", exact: true })).toBeFocused();
  await expect(dialog.getByRole("tab", { name: "API-токены", exact: true })).toHaveCount(0);
  await expect(name).toBeEditable();
  await expect(name).toHaveValue("Права во время настроек");
  await expect(leave).toBeVisible();
  await expect(dialog.locator(".organization-danger-actions button")).toHaveCount(1);

  await name.fill("Второй черновик во время настроек");
  await expect(name).toHaveValue("Второй черновик во время настроек");
  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["tokens.read"] },
  })).status()).toBe(200);
  const revokedAgain = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await revokedAgain;

  await expect(tabs).toHaveCount(0);
  await expect(name).toHaveCount(0);
  await expect(leave).toBeFocused();

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["company.manage"] },
  })).status()).toBe(200);
  const restoredAgain = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await restoredAgain;

  await expect(tabs).toBeVisible();
  await expect(dialog.getByRole("tab", { name: "Основное", exact: true })).toBeFocused();
  await expect(name).toBeEditable();
  await expect(name).toHaveValue("Права во время настроек");
  await expect(leave).toBeVisible();
});

test("revoking company.manage while the token tab is open removes and restores every token control", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец токенов");
  const company = await createCompany(request, owner, "Токены во время отзыва");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage", "tokens.read", "tokens.manage"]);
  const tokenName = "Ключ во время отзыва";
  expect((await request.post(`${API}/api-tokens`, {
    headers: headers(owner),
    data: { company_id: company, name: tokenName, scopes: ["read"] },
  })).status()).toBe(201);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationTokens(page);
  const token = dialog.getByRole("article", { name: tokenName, exact: true });
  await expect(token).toBeVisible();
  await token.getByRole("button", { name: "Отозвать токен", exact: true }).focus();
  await expect(token.getByRole("button", { name: "Отозвать токен", exact: true })).toBeFocused();

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["tokens.read", "tokens.manage"] },
  })).status()).toBe(200);
  const revoked = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await revoked;

  const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
  await expect(dialog.getByRole("tablist")).toHaveCount(0);
  await expect(dialog.getByRole("tab", { name: "API-токены", exact: true })).toHaveCount(0);
  await expect(dialog.locator('[id$="-panel-tokens"]')).toHaveCount(0);
  await expect(token).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "Создать токен", exact: true })).toHaveCount(0);
  await expect(leave).toBeVisible();
  await expect(leave).toBeFocused();

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["company.manage", "tokens.read", "tokens.manage"] },
  })).status()).toBe(200);
  const restored = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await restored;

  const tokens = dialog.getByRole("tab", { name: "API-токены", exact: true });
  await expect(tokens).toBeVisible();
  await tokens.click();
  await expect(dialog.getByRole("article", { name: tokenName, exact: true })).toBeVisible();
});


test("revoking company.manage during a pending rename keeps the dialog dismissible and the exit usable", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец во время сохранения");
  const company = await createCompany(request, owner, "Сохранение во время отзыва");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const name = dialog.getByLabel("Название организации", { exact: true });
  await name.fill("Название во время отзыва");
  const rename = await pauseMutation(page, endpoint, { method: "PATCH" });
  try {
    await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
    await rename.pending;
    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: [] },
    })).status()).toBe(200);
    const revoked = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await revoked;

    await expect(dialog.getByRole("tablist")).toHaveCount(0);
    const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
    await expect(leave).not.toHaveAttribute("aria-disabled", "true");
    await expect(dialog.getByRole("button", { name: "Закрыть диалог", exact: true })).toBeEnabled();
    await leave.click();
    const confirm = page.getByRole("dialog", { name: "Подтвердите выход", exact: true });
    await expect(confirm).toBeVisible();
    await confirm.getByRole("button", { name: "Отмена", exact: true }).click();
    await expect(confirm).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);

    const denied = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "PATCH");
    rename.release();
    expect((await denied).status()).toBe(403);
  } finally {
    rename.release();
  }
});

test("a denied save keeps its error while restricted and clears it when company.manage returns", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец ошибки сохранения");
  const company = await createCompany(request, owner, "Ошибка во время отзыва");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const name = dialog.getByLabel("Название организации", { exact: true });
  await name.fill("Отклонённое название");
  const rename = await pauseMutation(page, endpoint, { method: "PATCH" });
  try {
    await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
    await rename.pending;
    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: [] },
    })).status()).toBe(200);
    const revoked = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await revoked;
    await expect(dialog.getByRole("tablist")).toHaveCount(0);

    const denied = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "PATCH");
    rename.release();
    expect((await denied).status()).toBe(403);
    await expect(dialog.getByRole("alert")).toBeVisible();

    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: ["company.manage"] },
    })).status()).toBe(200);
    const restored = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await restored;

    await expect(dialog.getByRole("tablist")).toBeVisible();
    await expect(name).toBeEditable();
    await expect(name).toHaveValue("Ошибка во время отзыва");
    await expect(dialog.getByRole("alert")).toHaveCount(0);
  } finally {
    rename.release();
  }
});

test("a response that arrives after company.manage returns does not restore a stale permission error", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец позднего ответа");
  const companyName = "Поздний ответ после отзыва";
  const company = await createCompany(request, owner, companyName);
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const name = dialog.getByLabel("Название организации", { exact: true });
  await name.fill("Позднее переименование");
  const rename = await pauseMutation(page, endpoint, { method: "PATCH", pause: "both" });
  try {
    await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: [] },
    })).status()).toBe(200);
    const revoked = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await revoked;
    await expect(dialog.getByRole("tablist")).toHaveCount(0);

    rename.commit();
    await rename.pending;
    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: ["company.manage"] },
    })).status()).toBe(200);
    const restored = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await restored;
    await expect(dialog.getByRole("tablist")).toBeVisible();
    await expect(name).toHaveValue(companyName);

    const denied = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "PATCH");
    const rechecked = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    rename.release();
    expect((await denied).status()).toBe(403);
    await rechecked;
    await expect(dialog.getByRole("alert")).toHaveCount(0);
    await expect(name).toBeEditable();
    await expect(name).toHaveValue(companyName);
  } finally {
    rename.release();
  }
});

test("a failed recheck shows a retry and blocks the only exit with a visible reason", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец проверки");
  const company = await createCompany(request, owner, "Проверка во время выхода");
  const membership = await addMember(request, owner, company, account, "user");
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
  await expect(leave).not.toHaveAttribute("aria-disabled", "true");

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: [] },
  })).status()).toBe(200);
  const origin = new URL(page.url()).origin;
  await page.route(endpoint, (route) => route.request().method() === "GET"
    ? route.fulfill({
      status: 503,
      headers: { "access-control-allow-origin": origin, "access-control-allow-credentials": "true" },
      json: { detail: "Temporary outage" },
    })
    : route.continue());
  const companyFailed = page.waitForResponse((response) =>
    response.url() === endpoint && response.status() === 503);
  const membersDenied = page.waitForResponse((response) =>
    response.url().startsWith(`${API}/memberships?company_id=${company}`) && response.status() === 403);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await Promise.all([companyFailed, membersDenied]);

  await expect(dialog.getByRole("alert")).toBeVisible();
  const retry = dialog.getByRole("button", { name: /Попробовать снова/ });
  await expect(retry).toBeVisible();
  await expect(leave).toHaveAttribute("aria-disabled", "true");
  await expect(dialog.getByRole("button", { name: "Закрыть диалог", exact: true })).toBeEnabled();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(leave).toHaveCount(0);
  await openOrganizationSettings(page);
  await expect(dialog.getByRole("alert")).toBeVisible();
  await expect(leave).toHaveAttribute("aria-disabled", "true");

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: null },
  })).status()).toBe(200);
  await page.unroute(endpoint);
  const recovered = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await retry.focus();
  await expect(retry).toBeFocused();
  await retry.press("Enter");
  await recovered;

  await expect(dialog.getByRole("alert")).toHaveCount(0);
  await expect(leave).not.toHaveAttribute("aria-disabled", "true");
  await expect(leave).toBeFocused();
});

test("revoking company.manage during a pending background upload keeps the dialog dismissible", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец фона");
  const company = await createCompany(request, owner, "Фон во время отзыва");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const upload = await pauseMutation(page, `${endpoint}/images/background`, { method: "PUT" });
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII=", "base64");
  try {
    await dialog.getByLabel("Загрузить фон", { exact: true }).setInputFiles({ name: "background.png", mimeType: "image/png", buffer: png });
    await upload.pending;
    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: [] },
    })).status()).toBe(200);
    const revoked = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await revoked;

    await expect(dialog.getByRole("tablist")).toHaveCount(0);
    const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
    await expect(leave).not.toHaveAttribute("aria-disabled", "true");
    await expect(dialog.getByRole("button", { name: "Закрыть диалог", exact: true })).toBeEnabled();
    await dialog.getByRole("button", { name: "Закрыть диалог", exact: true }).click();
    await expect(dialog).toHaveCount(0);

    const denied = page.waitForResponse((response) =>
      response.url() === `${endpoint}/images/background` && response.request().method() === "PUT");
    upload.release();
    expect((await denied).status()).toBe(403);
  } finally {
    upload.release();
  }
});

test("a retry that grants settings and clears the check focuses the restored tab", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец выдачи");
  const company = await createCompany(request, owner, "Выдача во время проверки");
  const membership = await addMember(request, owner, company, account, "user");
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: [] },
  })).status()).toBe(200);
  const origin = new URL(page.url()).origin;
  await page.route(endpoint, (route) => route.request().method() === "GET"
    ? route.fulfill({
      status: 503,
      headers: { "access-control-allow-origin": origin, "access-control-allow-credentials": "true" },
      json: { detail: "Temporary outage" },
    })
    : route.continue());
  const companyFailed = page.waitForResponse((response) =>
    response.url() === endpoint && response.status() === 503);
  const membersDenied = page.waitForResponse((response) =>
    response.url().startsWith(`${API}/memberships?company_id=${company}`) && response.status() === 403);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await Promise.all([companyFailed, membersDenied]);
  const retry = dialog.getByRole("button", { name: /Попробовать снова/ });
  await expect(retry).toBeVisible();
  await retry.focus();
  await expect(retry).toBeFocused();

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["company.manage", "members.read"] },
  })).status()).toBe(200);
  await page.unroute(endpoint);
  const recovered = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await retry.press("Enter");
  await recovered;

  await expect(dialog.getByRole("tablist")).toBeVisible();
  await expect(dialog.getByRole("tab", { name: "Основное", exact: true })).toBeFocused();
  await expect(dialog.getByLabel("Название организации", { exact: true })).toBeEditable();
  await expect(dialog.getByRole("button", { name: "Выйти из организации", exact: true })).not.toBeFocused();
});

test("a real save error after company.manage returns is still shown", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец ошибки 503");
  const companyName = "Ошибка 503 после возврата";
  const company = await createCompany(request, owner, companyName);
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const name = dialog.getByLabel("Название организации", { exact: true });
  await name.fill("Название с ошибкой 503");
  let releaseResponse!: () => void;
  const responseGate = new Promise<void>((resolve) => { releaseResponse = resolve; });
  let requestSeen!: () => void;
  const requestObserved = new Promise<void>((resolve) => { requestSeen = resolve; });
  await page.route(endpoint, async (route) => {
    if (route.request().method() !== "PATCH") return route.continue();
    requestSeen();
    await responseGate;
    await route.fulfill({ status: 503, json: { detail: "Temporary outage" } });
  });
  try {
    await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
    await requestObserved;

    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: [] },
    })).status()).toBe(200);
    const revoked = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await revoked;
    await expect(dialog.getByRole("tablist")).toHaveCount(0);

    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: ["company.manage"] },
    })).status()).toBe(200);
    const restored = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await restored;
    await expect(dialog.getByRole("tablist")).toBeVisible();

    const failed = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "PATCH" && response.status() === 503);
    releaseResponse();
    await failed;
    await expect(dialog.getByRole("alert")).toBeVisible();
    await expect(name).toBeEditable();
    await expect(name).toHaveValue(companyName);
  } finally {
    releaseResponse();
    await page.unroute(endpoint);
  }
});

test("a manager cannot leave or close while a save is pending", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец менеджера");
  const company = await createCompany(request, owner, "Менеджер во время сохранения");
  await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const name = dialog.getByLabel("Название организации", { exact: true });
  await name.fill("Название менеджера");
  const rename = await pauseMutation(page, endpoint, { method: "PATCH" });
  try {
    await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
    await rename.pending;
    const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
    const close = dialog.getByRole("button", { name: "Закрыть диалог", exact: true });
    await expect(leave).toHaveAttribute("aria-disabled", "true");
    await expect(close).toBeDisabled();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeVisible();
    await expect(page.getByRole("dialog", { name: "Подтвердите выход", exact: true })).toHaveCount(0);

    const saved = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "PATCH");
    rename.release();
    expect((await saved).status()).toBe(200);
    await expect(close).toBeEnabled();
    await close.click();
    await expect(dialog).toHaveCount(0);
  } finally {
    rename.release();
  }
});

test("losing company.manage keeps focus on the close button instead of the destructive exit", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец фокуса");
  const company = await createCompany(request, owner, "Фокус на закрытии");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const close = dialog.getByRole("button", { name: "Закрыть диалог", exact: true });
  await close.focus();
  await expect(close).toBeFocused();
  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: [] },
  })).status()).toBe(200);
  const revoked = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await revoked;

  await expect(dialog.getByRole("tablist")).toHaveCount(0);
  await expect(close).toBeFocused();
  await expect(dialog.getByRole("button", { name: "Выйти из организации", exact: true })).toBeVisible();
  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["company.manage"] },
  })).status()).toBe(200);
  const restored = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await restored;

  await expect(dialog.getByRole("tablist")).toBeVisible();
  await expect(close).toBeFocused();
  await expect(dialog.getByRole("tab", { name: "Основное", exact: true })).not.toBeFocused();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("dialog", { name: "Подтвердите выход", exact: true })).toHaveCount(0);
});

test("losing company.manage from the dialog itself moves focus to the exit", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец диалога");
  const company = await createCompany(request, owner, "Фокус на диалоге");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  await dialog.evaluate((element) => element.focus());
  expect(await page.evaluate(() => document.activeElement?.tagName)).toBe("DIALOG");
  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: [] },
  })).status()).toBe(200);
  const revoked = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await revoked;

  await expect(dialog.getByRole("tablist")).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "Выйти из организации", exact: true })).toBeFocused();
});

test("a manager with a failed recheck keeps the form disabled and the dialog closable", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец неудачной проверки");
  const company = await createCompany(request, owner, "Неудачная проверка менеджера");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const name = dialog.getByLabel("Название организации", { exact: true });
  await name.fill("Название при ошибке проверки");
  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: [] },
  })).status()).toBe(200);
  const origin = new URL(page.url()).origin;
  await page.route(endpoint, (route) => route.request().method() === "GET"
    ? route.fulfill({
      status: 503,
      headers: { "access-control-allow-origin": origin, "access-control-allow-credentials": "true" },
      json: { detail: "Temporary outage" },
    })
    : route.continue());
  const denied = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "PATCH");
  const failed = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 503);
  await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
  expect((await denied).status()).toBe(403);
  await failed;

  const leave = dialog.getByRole("button", { name: "Выйти из организации", exact: true });
  const close = dialog.getByRole("button", { name: "Закрыть диалог", exact: true });
  await expect(dialog.getByRole("tablist")).toBeVisible();
  await expect(name).not.toBeEditable();
  await expect(dialog.getByRole("button", { name: "Сохранить", exact: true })).toHaveAttribute("aria-disabled", "true");
  await expect(leave).toHaveAttribute("aria-disabled", "true");
  await expect(close).toBeEnabled();
  await leave.dispatchEvent("click");
  await expect(page.getByRole("dialog", { name: "Подтвердите выход", exact: true })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);

  const reopened = await openOrganizationSettings(page);
  const reopenedName = reopened.getByLabel("Название организации", { exact: true });
  await expect(reopened.getByRole("alert")).toBeVisible();
  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: ["company.manage"] },
  })).status()).toBe(200);
  await page.unroute(endpoint);
  const recovered = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  const retry = reopened.getByRole("button", { name: /Попробовать снова/ });
  await retry.focus();
  await retry.press("Enter");
  await recovered;

  await expect(reopened.getByRole("alert")).toHaveCount(0);
  await expect(reopened.getByRole("tablist")).toBeVisible();
  await expect(reopenedName).toBeEditable();
  await expect(reopenedName).toHaveValue("Неудачная проверка менеджера");
});

test("a save error that arrives while restricted stays visible after company.manage returns", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец 503 во время отзыва");
  const companyName = "503 во время отзыва";
  const company = await createCompany(request, owner, companyName);
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  const name = dialog.getByLabel("Название организации", { exact: true });
  await name.fill("Название с ошибкой во время отзыва");
  let releaseResponse!: () => void;
  const responseGate = new Promise<void>((resolve) => { releaseResponse = resolve; });
  let requestSeen!: () => void;
  const requestObserved = new Promise<void>((resolve) => { requestSeen = resolve; });
  await page.route(endpoint, async (route) => {
    if (route.request().method() !== "PATCH") return route.continue();
    requestSeen();
    await responseGate;
    await route.fulfill({ status: 503, json: { detail: "Temporary outage" } });
  });
  try {
    await dialog.getByRole("button", { name: "Сохранить", exact: true }).click();
    await requestObserved;
    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: [] },
    })).status()).toBe(200);
    const revoked = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await revoked;
    await expect(dialog.getByRole("tablist")).toHaveCount(0);

    const failed = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "PATCH" && response.status() === 503);
    releaseResponse();
    await failed;
    await expect(dialog.getByRole("alert")).toBeVisible();

    expect((await request.patch(`${API}/memberships/${membership}`, {
      headers: headers(owner),
      data: { permissions: ["company.manage"] },
    })).status()).toBe(200);
    const restored = page.waitForResponse((response) =>
      response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await restored;

    await expect(dialog.getByRole("tablist")).toBeVisible();
    await expect(dialog.getByRole("alert")).toBeVisible();
    await expect(name).toBeEditable();
    await expect(name).toHaveValue(companyName);
  } finally {
    releaseResponse();
    await page.unroute(endpoint);
  }
});

test("losing company.manage while leave confirmation is open keeps focus in the confirmation", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец подтверждения");
  const company = await createCompany(request, owner, "Подтверждение во время отзыва");
  const membership = await addMember(request, owner, company, account, "user", ["company.manage"]);
  const endpoint = `${API}/companies/${company}`;
  await startSession(page, account);
  await page.goto(`organizations/${company}`);

  const dialog = await openOrganizationSettings(page);
  await dialog.getByRole("button", { name: "Выйти из организации", exact: true }).click();
  const confirm = page.getByRole("dialog", { name: "Подтвердите выход", exact: true });
  const phrase = confirm.getByRole("textbox");
  await phrase.focus();
  await expect(phrase).toBeFocused();

  expect((await request.patch(`${API}/memberships/${membership}`, {
    headers: headers(owner),
    data: { permissions: [] },
  })).status()).toBe(200);
  const revoked = page.waitForResponse((response) =>
    response.url() === endpoint && response.request().method() === "GET" && response.status() === 200);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await revoked;

  await expect(phrase).toBeFocused();
  await phrase.fill("Проверка фокуса");
  await expect(phrase).toHaveValue("Проверка фокуса");
  await confirm.getByRole("button", { name: "Отмена", exact: true }).click();
  await expect(confirm).toHaveCount(0);
  await expect(dialog.getByRole("tablist")).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "Выйти из организации", exact: true })).toBeVisible();
});

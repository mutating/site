import {
  test as base,
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { randomUUID } from "node:crypto";
export const API = "http://127.0.0.1:18100/v1";
export const password = "  a correct horse battery staple  ";
export type Account = {
  id: string;
  email: string;
  nickname: string;
  token: string;
  first_name: string;
};
export async function makeAccount(
  request: APIRequestContext,
  firstName = "Алиса",
): Promise<Account> {
  const nickname = "person_" + randomUUID().replaceAll("-", "");
  const email = nickname + "@example.com";
  const created = await request.post(`${API}/users`, {
    data: { email, password, first_name: firstName, nickname },
  });
  expect(created.status()).toBe(201);
  const login = await request.post(`${API}/auth/login`, {
    data: { login: email, password },
  });
  expect(login.status()).toBe(200);
  return {
    ...(await created.json()),
    token: (await login.json()).access_token,
  };
}
export const headers = (account: Account) => ({
  Authorization: `Bearer ${account.token}`,
});
/** Start a real browser-cookie session when sign-in is setup rather than the behavior under review. */
export async function startSession(page: Page, account: Account) {
  expect((await page.request.post(`${API}/auth/session`, {
    headers: { Origin: "http://127.0.0.1:18101", "X-Requested-With": "ThrongDashboard" },
    data: { login: account.email, password },
  })).status()).toBe(200);
}
export async function login(
  page: Page,
  account: Account,
  identifier = account.email,
) {
  await page.goto("");
  await page.getByLabel("Email или ник").fill(identifier);
  await page.getByLabel("Пароль", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: `Привет, ${account.first_name}` }),
  ).toBeVisible();
  await expect(page).toHaveURL("http://127.0.0.1:18101/");
}
export async function addComputer(
  request: APIRequestContext,
  account: Account,
  name: string,
  companyId?: string,
  online = true,
  inventory: {
    cpu_millis?: number;
    memory_bytes?: number;
    enabled?: boolean;
    host_os?: string;
    host_architecture?: string;
  } = {},
) {
  const created = await request.post(`${API}/computers`, {
    headers: headers(account),
    data: {
      name,
      os: "linux",
      architecture: "amd64",
      runtime: "oci",
      host_os: "linux",
      host_architecture: "x86_64",
      cpu_millis: 8000,
      memory_bytes: 8 * 1024 ** 3,
      disk_bytes: 64 * 1024 ** 3,
      ...(companyId ? { company_id: companyId } : {}),
      ...inventory,
    },
  });
  expect(created.status()).toBe(201);
  const computer = await created.json();
  if (online) await startComputerSession(request, account, computer.id);
  return computer;
}
export async function startComputerSession(
  request: APIRequestContext,
  account: Account,
  computerId: string,
) {
  const credential = await request.post(
    `${API}/computers/${computerId}/credentials`,
    { headers: headers(account) },
  );
  expect(credential.status()).toBe(201);
  const response = await request.post(
    "http://127.0.0.1:18100/agent/v1/session",
    {
      headers: {
        Authorization: `Bearer ${(await credential.json()).token}`,
        "Idempotency-Key": randomUUID(),
      },
      data: { clean_start: true },
    },
  );
  expect(response.status()).toBe(200);
}
export async function markAccountComputer(request: APIRequestContext, id: string) {
  const response = await request.post(`http://127.0.0.1:18100/__test__/connected-computer/${id}`);
  expect(response.status()).toBe(204);
}
export async function pauseMutation(
  page: Page,
  endpoint: string,
  { method = "DELETE", pause = "request" }: {
    method?: "DELETE" | "PATCH" | "POST" | "PUT";
    pause?: "request" | "response" | "both";
  } = {},
) {
  let release!: () => void;
  let commit!: () => void;
  let markSent!: () => void;
  let markPending!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const commitGate = new Promise<void>((resolve) => { commit = resolve; });
  const sent = new Promise<void>((resolve) => { markSent = resolve; });
  const pending = new Promise<void>((resolve) => { markPending = resolve; });
  await page.route(endpoint, async (route) => {
    if (route.request().method() !== method) return route.continue();
    markSent();
    if (pause === "both") await commitGate;
    const response = pause === "request" ? null : await route.fetch();
    markPending();
    await gate;
    if (response) {
      await route.fulfill({ response });
    } else {
      await route.continue();
    }
  });
  return { sent, pending, commit, release: () => { commit(); release(); } };
}

export const test = base.extend<{ account: Account }>({
  account: async ({ request }, use) => {
    await use(await makeAccount(request));
  },
});
export { expect };

/** Effective visibility includes ancestor opacity and filter-based hiding. */
export async function effectivelyVisible(locator: Locator) {
  return locator.evaluate((element) => {
    const transparent = (value: string) => {
      if (value === "transparent") return true;
      const match = /rgba?\(([^)]+)\)/.exec(value);
      if (!match) return false;
      const parts = match[1].split(",").map(Number);
      return parts.length === 4 && parts[3] === 0;
    };
    for (let node: Element | null = element; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (
        style.display === "none" ||
        style.visibility === "hidden" ||
        Number(style.opacity) === 0
      )
        return false;
      const match = /opacity\(\s*([0-9.]+)(%?)\s*\)/.exec(style.filter);
      if (match && Number(match[1]) / (match[2] ? 100 : 1) === 0)
        return false;
      if (
        transparent(style.color) ||
        transparent(style.getPropertyValue("-webkit-text-fill-color"))
      )
        return false;
      if (style.clipPath !== "none") return false;
    }
    const rect = element.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  });
}

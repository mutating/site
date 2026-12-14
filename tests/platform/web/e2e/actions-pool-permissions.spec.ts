import type { Page } from "@playwright/test";
import { test, expect, login, type Account } from "./fixtures";
import { actionsPeer, binding, repositoryURL } from "./actions-peer";

test("personal Actions can be stopped and resumed when the organization directory is unavailable", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  peer.bindings = [{ ...binding }];
  peer.failures.set("GET companies", [503]);
  await login(page, account);
  await page.goto(repositoryURL);
  await expect(page.getByRole("alert").first()).toBeVisible();
  const stop = page.getByRole("button", { name: "Отключить подключение", exact: true });
  await expect(stop).toBeEnabled();
  await stop.click();
  await expect.poll(() => peer.bindings[0].enabled).toBe(false);
  await page.getByRole("button", { name: "Включить подключение", exact: true }).click();
  await expect.poll(() => peer.bindings[0].enabled).toBe(true);
});

test("an active organization binding can still be stopped when a directory refresh fails", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
  peer.bindings = [{ ...binding, company_id: "lab", active_runs: true }];
  await login(page, account); await page.goto(repositoryURL);
  const stop = page.getByRole("button", { name: "Отключить подключение", exact: true });
  await expect(stop).toBeEnabled();
  peer.failures.set("GET companies", [503]);
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(stop).toBeEnabled({ timeout: 1500 });
  await stop.click();
  await expect.poll(() => peer.bindings[0].enabled).toBe(false);
});

test("refreshing a personal Actions draft only needs the directory for an organization destination", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  peer.bindings = [{ ...binding }];
  peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage", "resources.read"] }];
  await login(page, account); await page.goto(repositoryURL);
  const cpu = page.getByLabel("CPU", { exact: true });
  const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
  const pool = page.getByLabel("Пул компьютеров", { exact: true });
  await expect(save).toBeEnabled();
  await cpu.fill("3");
  await pool.selectOption("lab");
  await expect(save).toBeEnabled();
  peer.failures.set("GET companies", [503]);
  await page.getByRole("button", { name: "Обновить", exact: true }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(save).toBeDisabled();
  await expect(pool).toBeEnabled();
  await pool.selectOption("");
  await expect(cpu).toHaveValue("3");
  await save.click();
  await expect(page.getByText("Настройки сохранены.", { exact: true })).toBeVisible();
  expect(peer.bindings[0]).toMatchObject({ cpu_millis: 3000, company_id: null });
});

for (const removed of ["resources.read", "resources.manage", "membership"]) {
  test(`inventory refresh keeps the CI draft when the pool loses ${removed}`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    const company = { id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage", "resources.read"] };
    peer.companies = [company];
    peer.computers = ["default-cell", "profile-cell"].map(id => ({ id, company_id: "lab", runtime: "powercell-ubuntu-arm64-v1" }));
    const policy = { computer_ids: ["default-cell"], workflow_profiles: { ".github/workflows/deploy.yml": { computer_ids: ["profile-cell"] } } };
    peer.bindings = [{ ...binding, company_id: "lab", ...policy }];
    await login(page, account); await page.goto(repositoryURL);
    const cpu = page.getByLabel("CPU", { exact: true });
    const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
    await expect(save).toBeEnabled();
    await cpu.fill("3");
    const initial = peer.calls.filter(row => row.path === "companies").length;
    peer.companies = removed === "membership" ? [] : [{ ...company,
      my_permissions: company.my_permissions.filter(p => p !== "resources.read" && p !== removed) }];
    peer.failures.set("GET computers", [removed === "membership" ? 404 : 403]);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect.poll(() => peer.calls.filter(row => row.path === "companies").length).toBeGreaterThan(initial);
    if (removed === "resources.read") {
      await expect(save).toBeEnabled();
      await save.click();
      await expect(page.getByText("Настройки сохранены.", { exact: true })).toBeVisible();
      expect(peer.bindings[0]).toMatchObject({ cpu_millis: 3000, ...policy });
    } else {
      await expect(page.getByText(/Для изменения подключения нужны права/)).toBeVisible();
      await expect(save).toBeDisabled();
      await expect(page.getByRole("button", { name: "Отключить подключение" })).toHaveCount(0);
      peer.companies = [company];
      if (removed === "membership") await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      else await page.getByRole("button", { name: "Обновить", exact: true }).click();
      await expect(save).toBeEnabled();
      await expect(page.getByLabel("Конкретные компьютеры", { exact: true })).toBeEnabled();
    }
    await expect(cpu).toHaveValue("3");
  });
}

for (const revoked of ["resources.manage", "execution.read"]) {
  test(`a revoked destination pool cannot be saved but the draft can be moved back (${revoked})`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    const permissions = ["execution.read", "execution.run", "resources.manage"];
    if (revoked === "resources.manage") permissions.push("resources.read");
    peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: permissions }];
    peer.bindings = [{ ...binding }];
    await login(page, account); await page.goto(repositoryURL);
    const pool = page.getByLabel("Пул компьютеров", { exact: true });
    const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
    await pool.selectOption("lab");
    await expect(save).toBeEnabled();
    peer.companies = [{ ...peer.companies[0], my_permissions: permissions.filter(p => p !== revoked && p !== "resources.read") }];
    if (revoked === "resources.manage") peer.failures.set("GET computers", [403]);
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(pool.locator("option[value=lab]")).toHaveJSProperty("disabled", true);
    await page.getByLabel("CPU", { exact: true }).fill("3");
    await expect(save).toBeDisabled();
    await pool.selectOption("");
    await expect(save).toBeEnabled();
  });
}

for (const replacement of ["none", "last", "first", "unrelated writes", "retire during writes"]) {
  test(`a retirement between Actions inventory pages cannot displace a valid target (replacement=${replacement})`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    const selected = ["c1", replacement === "first" ? "c201" : "c200"];
    peer.bindings = [{ ...binding, computer_ids: selected }];
    const size = replacement === "retire during writes" ? 202 : 201;
    const computers = Array.from({ length: size }, (_, i) => ({ id: `c${i}`, runtime: "powercell-ubuntu-arm64-v1" }));
    let retire = false;
    let revision = 10;
    peer.custom = async (route, url) => {
      if (!url.pathname.endsWith("/computers")) return false;
      const start = Number(url.searchParams.get("offset"));
      const rows = computers.slice(start, start + 200);
      const total = computers.length;
      const checked = revision;
      if (replacement.endsWith("writes")) revision++;
      if (retire && !start && replacement !== "unrelated writes") {
        computers.shift();
        const returning = { ...computers[0], id: "c201" };
        if (replacement === "last") computers.push(returning);
        if (replacement === "first") computers.unshift(returning);
        revision++;
        retire = false;
      }
      await route.fulfill({ json: rows, headers: {
        "Access-Control-Allow-Origin": new URL(page.url()).origin, "Access-Control-Allow-Credentials": "true",
        "Access-Control-Expose-Headers": "X-Total-Count, X-Computer-Pool-Check-Revision",
        "X-Total-Count": String(total), "X-Computer-Pool-Check-Revision": String(checked),
      } });
      return true;
    };
    await login(page, account); await page.goto(repositoryURL);
    await page.locator(".binding-advanced > summary").click();
    const select = page.getByLabel("Конкретные компьютеры", { exact: true });
    await expect(select.locator("option")).toHaveCount(replacement === "first" ? size + 1 : size);
    retire = true;
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(select.locator("option[value=c0]")).toHaveCount(replacement === "unrelated writes" ? 1 : 0, { timeout: 2500 });
    await expect(select.locator("option[value=c200]")).toBeEnabled();
    await expect(select).toHaveValues(replacement === "first" ? ["c201", "c1"] : selected);
    await expect(page.getByRole("button", { name: "Убрать недоступные компьютеры" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Сохранить настройки", exact: true })).toBeEnabled();
  });
}

test("a membership change between Actions directory pages preserves the current pool", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  const pool = { id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] };
  peer.bindings = [{ ...binding, company_id: pool.id, active_runs: true }];
  const directory = [...Array.from({ length: 200 }, (_, i) => ({ ...pool, id: `org${i}` })), pool];
  let remove = false;
  peer.custom = async (_, url) => {
    if (!url.pathname.endsWith("/companies")) return false;
    const start = Number(url.searchParams.get("offset"));
    peer.companies = directory.slice(start, start + 200);
    if (remove && !start) { directory.shift(); remove = false; }
    return false;
  };
  await login(page, account); await page.goto(repositoryURL);
  const stop = page.getByRole("button", { name: "Отключить подключение", exact: true });
  await expect(stop).toBeEnabled();
  const choices = page.getByLabel("Пул компьютеров", { exact: true });
  await expect(choices.locator("option[value=org0]")).toHaveCount(1);
  remove = true;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(choices.locator("option[value=org0]")).toHaveCount(0);
  await expect(choices.locator("option[value=lab]")).toHaveText(pool.name);
  await expect(stop).toBeEnabled();
});

for (const resource of ["computers", "companies"]) {
  test(`periodic refresh lets a multi-page Actions ${resource} request finish`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    const company = { id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] };
    const restricted = resource === "companies";
    peer.companies = [company];
    peer.bindings = [{ ...binding, company_id: restricted ? "lab" : null }];
    await page.clock.install();
    await login(page, account);
    await page.goto(repositoryURL);
    const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
    await expect(save).toBeEnabled();
    const offsets: number[] = [];
    peer.custom = async (_, url) => {
      if (!url.pathname.endsWith(`/${resource}`)) return false;
      const start = Number(url.searchParams.get("offset"));
      offsets.push(start);
      if (offsets.length <= 4) await page.clock.fastForward(16_000);
      const rows = Array.from({ length: Math.min(200, 601 - start) }, (_, index) =>
        ({ id: String(start + index), runtime: "powercell-ubuntu-arm64-v1", my_permissions: [] }));
      if (restricted) peer.companies = start ? rows : [company, ...rows.slice(1)];
      else peer.computers = rows;
      return false;
    };
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await expect.poll(() => offsets.length).toBeGreaterThanOrEqual(4);
    await expect(save).toBeEnabled();
    expect(offsets).toEqual([0, 199, 398, 597]);
  });
}

for (const resource of ["computers", "companies", `github/routes/${binding.id}`]) {
  test(`a stalled Actions refresh of ${resource} offers a retry without losing the draft`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
    peer.bindings = [resource === "computers" ? binding : { ...binding, company_id: "lab", computer_ids: ["saved"] }];
    await page.clock.install();
    await login(page, account); await page.goto(repositoryURL);
    const cpu = page.getByLabel("CPU", { exact: true });
    const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
    const retry = page.getByRole("button", { name: "Попробовать снова" });
    await expect(save).toBeEnabled();
    await cpu.fill("3");
    peer.custom = async (route, url) => {
      if (!url.pathname.endsWith(`/${resource}`)) return false;
      await route.abort();
      return true;
    };
    const started = page.waitForRequest(request => new URL(request.url()).pathname.endsWith(`/${resource}`));
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await started;
    await expect(save).toBeDisabled();
    const form = page.locator(".repository-binding-form");
    await expect(form).toHaveAttribute("aria-busy", "true", { timeout: 1500 });
    await page.clock.fastForward(20_001);
    await expect(retry).toBeVisible({ timeout: 2000 });
    await expect(form).toHaveAttribute("aria-busy", "false");
    await expect(save).toBeDisabled();
    peer.custom = null;
    await retry.click();
    await expect(save).toBeEnabled();
    await expect(cpu).toHaveValue("3");
  });
}

for (const action of ["save", "resume"]) {
  test(`a focused Actions ${action} waits for refresh without losing keyboard focus`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    const resume = action === "resume";
    peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
    peer.bindings = [{ ...binding, enabled: !resume, company_id: resume ? "lab" : null }];
    await login(page, account); await page.goto(repositoryURL);
    const button = page.getByRole("button", { name: resume ? "Включить подключение" : "Сохранить настройки", exact: true });
    await expect(button).toBeEnabled();
    const advanced = page.locator(".binding-advanced");
    const timeout = advanced.locator("input[name=wait]");
    if (!resume) {
      await advanced.locator("summary").click();
      await timeout.fill("1");
      await advanced.locator("summary").click();
    }
    await button.focus();
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    peer.custom = async (_, url) => {
      if (url.pathname.endsWith(resume ? "/companies" : "/computers")) await pending;
      return false;
    };
    try {
      await page.evaluate(() => window.dispatchEvent(new Event("online")));
      await expect(button).toBeDisabled();
      await expect(button).toBeFocused({ timeout: 1500 });
      await page.keyboard.press("Enter");
      if (!resume) await expect(advanced).not.toHaveAttribute("open", "");
      expect(peer.calls.some(row => row.method === "PATCH")).toBe(false);
    } finally {
      release();
    }
    await expect(button).toBeEnabled();
    await expect(button).toBeFocused();
    if (!resume) {
      await page.keyboard.press("Enter");
      await expect(timeout).toBeFocused();
      await timeout.fill("10");
      await button.focus();
    }
    await page.keyboard.press("Enter");
    await expect.poll(() => peer.calls.filter(row => row.method === "PATCH").length).toBe(1);
  });
}

test("a returning computer survives removal while Actions is rechecking the inventory", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  const selected = ["first", "returning"];
  peer.bindings = [{ ...binding, computer_ids: selected, workflow_profiles: { [binding.workflow_path]: { computer_ids: selected } } }];
  peer.computers = [{ id: "first", runtime: "powercell-ubuntu-arm64-v1" }];
  await login(page, account); await page.goto(repositoryURL);
  await page.locator(".binding-advanced > summary").click();
  const remove = page.getByRole("button", { name: "Убрать недоступные компьютеры" });
  await expect(remove).toHaveCount(2);
  await remove.first().focus();
  peer.computers.push({ ...peer.computers[0], id: "returning" });
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  peer.custom = async (_, url) => {
    if (url.pathname.endsWith("/computers")) await pending;
    return false;
  };
  try {
    const refresh = page.waitForRequest("**/computers?*");
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await refresh;
    await page.keyboard.press("Enter");
    await expect(remove).toHaveCount(2, { timeout: 1500 });
    await expect(remove.first()).toBeFocused();
    await expect(remove.last()).toBeDisabled();
  } finally {
    release();
  }
  await expect(remove).toHaveCount(0);
  await expect(page.locator("select[multiple]").first()).toBeFocused({ timeout: 1500 });
  await expect(page.getByRole("button", { name: "Сохранить настройки", exact: true })).toBeEnabled();
  for (const select of await page.locator("select[multiple]").all()) await expect(select).toHaveValues(selected);
});

test("background permission checks keep focus on an editable CPU draft", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
  peer.bindings = [{ ...binding, company_id: "lab" }];
  await login(page, account); await page.goto(repositoryURL);
  const cpu = page.getByLabel("CPU", { exact: true });
  const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
  await expect(save).toBeEnabled();
  await cpu.fill("3");
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  peer.custom = async (_, url) => {
    if (url.pathname.endsWith("/companies")) await pending;
    return false;
  };
  try {
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await expect(save).toBeDisabled();
    await expect(cpu).toBeFocused({ timeout: 1500 });
  } finally {
    release();
  }
  await expect(save).toBeEnabled();
  await expect(cpu).toBeFocused();
  await expect(cpu).toHaveValue("3");
});

for (const scope of [".binding-advanced", ".workflow-profiles"]) {
  test(`background inventory refresh preserves keyboard focus in ${scope}`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    peer.computers = [{ id: "cell", name: "Mac", runtime: "powercell-ubuntu-arm64-v1" }];
    peer.bindings = [{ ...binding, computer_ids: ["cell"], workflow_profiles: { [binding.workflow_path]: { computer_ids: ["cell"] } } }];
    await login(page, account); await page.goto(repositoryURL);
    await page.locator(".binding-advanced > summary").click();
    const select = page.locator(`${scope} select[multiple]`);
    const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
    await expect(save).toBeEnabled();
    await select.focus();
    await expect(select).toBeFocused();
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    peer.custom = async (_, url) => {
      if (url.pathname.endsWith("/computers")) await pending;
      return false;
    };
    try {
      await page.evaluate(() => window.dispatchEvent(new Event("online")));
      await expect(save).toBeDisabled();
      await expect(select).toBeFocused({ timeout: 1500 });
    } finally {
      release();
    }
    await expect(save).toBeEnabled();
    await expect(select).toBeFocused();
    await expect(select).toHaveValues(["cell"]);

    peer.custom = null;
    peer.failures.set("GET computers", [503]);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await expect(page.getByRole("alert").first()).toBeVisible();
    await expect(save).toBeDisabled();
    await expect(select).toBeDisabled();
    await expect(select).toBeFocused({ timeout: 1500 });
    await page.keyboard.press("ArrowDown");
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await expect(save).toBeEnabled();
    await expect(select).toBeFocused();
    await expect(select).toHaveValues(["cell"]);
  });
}

test("unreadable inventory still flags unavailable saved targets after a reload and on focus", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
  peer.bindings = [{ ...binding, company_id: "lab", computer_ids: ["first"],
    workflow_profiles: { [binding.workflow_path]: { computer_ids: ["second"] } },
    unavailable_computer_ids: ["first"] }];
  await login(page, account); await page.goto(repositoryURL);
  const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
  const unavailable = page.locator("select[multiple] option").filter({ hasText: "Недоступен" });
  await expect(unavailable).toHaveCount(1, { timeout: 2000 });
  await expect(save).toBeDisabled();
  peer.bindings[0].unavailable_computer_ids.push("second");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(unavailable).toHaveCount(2);
  await page.locator(".binding-advanced > summary").click();
  await page.locator(".binding-advanced").getByRole("button", { name: "Использовать любой компьютер" }).click();
  await expect(save).toBeDisabled();
  await page.locator(".workflow-profiles").getByRole("button", { name: "Использовать любой компьютер" }).click();
  await expect(save).toBeEnabled();
  expect(peer.calls.some(row => row.path === "computers")).toBe(false);
});

async function restrictedDraft(page: Page, account: Account) {
  const peer = await actionsPeer(page);
  const permissions = ["execution.read", "execution.run", "resources.manage"];
  peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: [...permissions, "resources.read"] }];
  const target = { id: "draft", company_id: "lab", runtime: "powercell-ubuntu-arm64-v1" };
  peer.computers = [target];
  peer.bindings = [{ ...binding, company_id: "lab", computer_ids: [] }];
  await login(page, account); await page.goto(repositoryURL);
  await page.locator(".binding-advanced > summary").click();
  const select = page.getByLabel("Конкретные компьютеры", { exact: true });
  const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
  await select.selectOption("draft");
  await page.getByLabel("CPU", { exact: true }).fill("3");
  peer.computers = [];
  peer.custom = async (route, url) => {
    if (!url.pathname.endsWith("/computers")) return false;
    await route.fulfill({ json: [], headers: {
      "Access-Control-Allow-Origin": new URL(page.url()).origin, "Access-Control-Allow-Credentials": "true",
      "Access-Control-Expose-Headers": "X-Computer-Pool-Check-Revision", "X-Computer-Pool-Check-Revision": "9",
    } });
    return true;
  };
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(select.locator("option")).toContainText(["Недоступен"]);
  peer.companies[0].my_permissions = permissions;
  peer.failures.set("GET computers", [403]);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(page.locator(".workflow-profiles")).toContainText("Нет права просматривать компьютеры");
  await expect(save).toBeDisabled();
  return { select, save, peer, target };
}

test("a draft target returned from another browser can be saved after a restricted refresh", async ({ page, account }) => {
  const { select, save, peer, target } = await restrictedDraft(page, account);
  peer.computers = [target];
  const reads = () => peer.calls.filter(row => row.path === "computers").length;
  const previous = reads();
  await page.getByRole("button", { name: "Обновить", exact: true }).click();
  await expect(save).toBeEnabled({ timeout: 2500 });
  await expect(select).toHaveValues(["draft"]);
  await save.click();
  await expect(page.getByText("Настройки сохранены.", { exact: true })).toBeVisible();
  expect(peer.bindings[0]).toMatchObject({ cpu_millis: 3000, computer_ids: ["draft"] });
  expect(reads()).toBe(previous);
});

test("a verified return to a restricted pool restores a draft target without reviving forgotten devices", async ({ page, account }) => {
  const { select, save } = await restrictedDraft(page, account);
  const publish = (revision: number, action: "return" | "reconcile" | "leave" | "forget" = "return") => page.evaluate(({ userId, revision, action }) => {
    const channel = new BroadcastChannel("tmc-computer-pool-change");
    const leaving = action === "leave";
    // A reconciled PATCH confirms the organization even when its inventory
    // is restricted and X-Computer-Pool-Assigned is absent.
    const assignment = leaving ? { revision, assigned: true, companyId: null, canRead: true }
      : { revision, assigned: action === "reconcile" ? undefined : true, companyId: "lab", membershipId: "member", canRead: false };
    channel.postMessage({ userId, computerId: "draft", previousCompanyId: leaving ? "lab" : null,
      forgotten: action === "forget", assignment: action === "forget" ? undefined : assignment });
    channel.close();
  }, { userId: account.id, revision, action });
  const check = page.waitForResponse(`**/github/routes/${binding.id}`);
  await publish(8);
  await check;
  await expect(page.locator(".repository-binding-form")).toHaveAttribute("aria-busy", "false");
  await expect(select.locator("option")).toContainText(["Недоступен"]);
  await publish(10);
  await expect(save).toBeEnabled({ timeout: 2500 });
  await expect(select).toHaveValues(["draft"]);
  await page.getByRole("button", { name: "Обновить", exact: true }).click();
  await expect(save).toBeEnabled();
  await publish(11, "leave");
  await expect(select.locator("option")).toContainText(["Недоступен"], { timeout: 2500 });
  await publish(12, "reconcile");
  await expect(save).toBeEnabled({ timeout: 2500 });
  await publish(13, "forget");
  await expect(select.locator("option")).toContainText(["Недоступен"]);
  await publish(14);
  await page.getByRole("button", { name: "Обновить", exact: true }).click();
  await expect(select.locator("option")).toContainText(["Недоступен"]);
  await expect(save).toBeDisabled();
});

async function draftWithMissingComputers(page: Page, account: Account) {
  const peer = await actionsPeer(page);
  const permissions = ["execution.read", "execution.run", "resources.manage"];
  peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: [...permissions, "resources.read"] }];
  peer.computers = ["saved", "removed", "draft"].map(id => ({ id, company_id: "lab", runtime: "powercell-ubuntu-arm64-v1" }));
  peer.bindings = [{ ...binding, company_id: "lab", computer_ids: ["saved", "removed"] }];
  await login(page, account); await page.goto(repositoryURL);
  await page.locator(".binding-advanced > summary").click();
  const select = page.getByLabel("Конкретные компьютеры", { exact: true });
  await expect(select.locator("option")).toHaveCount(3);
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  peer.custom = async (_, url) => {
    if (url.pathname.endsWith("/computers")) await pending;
    return false;
  };
  peer.computers.splice(1);
  const refreshing = page.waitForRequest("**/computers?*");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await refreshing;
  await select.selectOption(["saved", "removed", "draft"]);
  release();
  const remove = page.getByRole("button", { name: "Убрать недоступные компьютеры" });
  await expect(remove).toBeVisible();
  peer.companies[0].my_permissions = permissions;
  peer.failures.set("GET computers", [403]);
  return { peer, remove, select };
}

test("loss of inventory access keeps the known missing device in an unsaved selection", async ({ page, account }) => {
  const { peer, remove, select } = await draftWithMissingComputers(page, account);
  // A second editor also removed a target from the saved route. The
  // restricted lookup can only check the targets that are still saved.
  peer.bindings[0].computer_ids = ["saved"];
  peer.bindings[0].revision++;
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(page.locator(".workflow-profiles")).toContainText("Нет права просматривать компьютеры");
  await expect(remove).toBeVisible({ timeout: 2000 });
  await remove.click();
  await expect(select).toHaveValues(["saved"]);
  await expect(page.getByRole("button", { name: "Сохранить настройки", exact: true })).toBeEnabled();
});

test("removal waits for restored inventory access before dropping a draft computer", async ({ page, account }) => {
  const { peer, remove, select } = await draftWithMissingComputers(page, account);
  const savedTarget = select.locator('option[value="removed"]');
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(savedTarget).toContainText("Выбор сохранён");
  await expect(remove).toBeEnabled();
  await remove.focus();

  // The saved binding learns of a retirement before the directory confirms
  // that we can check the returning, draft-only computer again.
  peer.bindings[0].unavailable_computer_ids = ["removed"];
  peer.computers.push({ ...peer.computers[0], id: "draft" });
  peer.companies[0].my_permissions.push("resources.read");
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  peer.custom = async (_, url) => {
    if (url.pathname.endsWith("/companies")) await pending;
    return false;
  };
  try {
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await expect(savedTarget).toContainText("Недоступен");
    await page.keyboard.press("Enter");
    await expect(remove).toBeDisabled({ timeout: 1500 });
    await expect(remove).toBeFocused();
  } finally {
    release();
  }
  await remove.click();
  await expect(select).toHaveValues(["saved", "draft"]);
});

test("an editor without inventory access can remove forgotten targets without widening either selection", async ({ page, account }) => {
  const peer = await actionsPeer(page);
  peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
  peer.bindings = [{ ...binding, company_id: "lab", computer_ids: ["retired", "first"],
    workflow_profiles: { [binding.workflow_path]: { computer_ids: ["second", "retired"] } },
    unavailable_computer_ids: ["retired"] }];
  await login(page, account); await page.goto(repositoryURL);
  const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
  await page.locator(".binding-advanced > summary").click();
  const remove = page.getByRole("button", { name: "Убрать недоступные компьютеры" });
  await expect(remove).toHaveCount(2, { timeout: 2000 });
  const lists = page.locator("select[multiple]");
  await remove.first().press("Enter");
  await expect(lists.first()).toBeFocused({ timeout: 1500 });
  await expect(save).toBeDisabled();
  await remove.press("Enter");
  await expect(lists.last()).toBeFocused({ timeout: 1500 });
  await save.click();
  await expect(page.getByText("Настройки сохранены.", { exact: true })).toBeVisible();
  expect(peer.bindings[0]).toMatchObject({ computer_ids: ["first"],
    workflow_profiles: { [binding.workflow_path]: { computer_ids: ["second"] } } });
  expect(peer.calls.some(row => row.path === "computers")).toBe(false);
});

/** Inventory visibility is a separate permission; it must not block authorized CI edits or erase saved computer restrictions. */
for (const restricted of [false, true]) {
  test(`CI pool edits without inventory permission preserve computer policy (${restricted})`, async ({ page, account }) => {
    const peer = await actionsPeer(page);
    peer.companies = [{ id: "lab", name: "Лаборатория", my_permissions: ["execution.read", "execution.run", "resources.manage"] }];
    peer.bindings = [{ ...binding, company_id: "lab", computer_ids: restricted ? ["default-cell"] : [], workflow_profiles: { ".github/workflows/deploy.yml": { computer_ids: restricted ? ["profile-cell"] : [] } } }];
    peer.failures.set("GET computers", [403]);
    if (!restricted) peer.failures.set(`GET github/routes/${binding.id}`, [503]);
    await login(page, account); await page.goto(repositoryURL);
    await page.getByLabel("CPU", { exact: true }).fill("1");
    const save = page.getByRole("button", { name: "Сохранить настройки", exact: true });
    await expect(save).toBeEnabled();
    await save.click();
    await expect(page.getByText("Настройки сохранены.", { exact: true })).toBeVisible();
    expect(peer.calls.some(row => row.path === "computers" && row.query.get("company_id") === "lab")).toBe(false);
    if (!restricted) expect(peer.calls.some(row => row.path === `github/routes/${binding.id}` && row.method === "GET")).toBe(false);
    expect(peer.bindings[0]).toMatchObject({ cpu_millis: 1000, computer_ids: restricted ? ["default-cell"] : [], workflow_profiles: { ".github/workflows/deploy.yml": { computer_ids: restricted ? ["profile-cell"] : [] } } });
    await page.locator(".binding-advanced > summary").click();
    await expect(page.getByLabel("Конкретные компьютеры", { exact: true })).toBeDisabled();
    await expect(page.locator(".workflow-profiles")).toContainText("Нет права просматривать компьютеры");
  });
}

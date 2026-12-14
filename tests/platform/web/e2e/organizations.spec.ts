import { selectLanguage } from "./header-controls";
import {
  test,
  expect,
  effectivelyVisible,
  login,
  startSession,
  API,
  headers,
  makeAccount,
  addComputer,
  type Account,
} from "./fixtures";
import type { APIRequestContext } from "@playwright/test";

async function space(
  request: APIRequestContext,
  owner: Account,
  name: string,
  computers = 0,
) {
  const response = await request.post(`${API}/companies`, {
    headers: headers(owner),
    data: { name },
  });
  expect(response.status()).toBe(201);
  const company = await response.json();
  const nodes = [];
  for (let i = 0; i < computers; i++)
    nodes.push(
      await addComputer(request, owner, `${name}-${i}`, company.id, false),
    );
  return { ...company, nodes };
}
async function invitation(
  request: APIRequestContext,
  owner: Account,
  recipient: Account,
  companyId: string,
  role = "user",
) {
  const response = await request.post(`${API}/invitations`, {
    headers: headers(owner),
    data: { company_id: companyId, identifier: recipient.email, role },
  });
  expect(response.status()).toBe(201);
  return response.json();
}
async function member(
  request: APIRequestContext,
  owner: Account,
  recipient: Account,
  companyId: string,
  role = "user",
) {
  const response = await request.post(`${API}/memberships`, {
    headers: headers(owner),
    data: { company_id: companyId, user_id: recipient.id, role },
  });
  expect(response.status()).toBe(201);
  return response.json();
}

test("one directory prioritizes pending, authored and member organizations and sorts each group by all computers", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request, "Владелец");
  const pendingAlpha = await space(request, owner, "Приглашение Alpha", 2);
  await invitation(request, owner, account, pendingAlpha.id, "user");
  const ownZero = await space(request, account, "Своя без компьютеров");
  const memberSix = await space(request, owner, "Участник шесть", 6);
  await member(request, owner, account, memberSix.id);
  const pendingZulu = await space(request, owner, "Приглашение Zulu", 2);
  await invitation(request, owner, account, pendingZulu.id, "user");
  const ownFour = await space(request, account, "Своя четыре", 4);
  expect(
    (
      await request.patch(`${API}/computers/${ownFour.nodes[0].id}`, {
        headers: headers(account),
        data: { enabled: false },
      })
    ).status(),
  ).toBe(200);
  const invitedCreator = await space(
    request,
    owner,
    "Приглашённый создатель",
    2,
  );
  await member(request, owner, account, invitedCreator.id, "creator");
  const pendingZero = await space(
    request,
    owner,
    "Приглашение без компьютеров",
  );
  await invitation(request, owner, account, pendingZero.id, "user");
  const ownOne = await space(request, account, "Своя одна", 1);
  const memberZero = await space(
    request,
    owner,
    "Администратор без компьютеров",
  );
  await member(request, owner, account, memberZero.id, "admin");
  await addComputer(request, account, "Личный компьютер", undefined, false);
  await login(page, account);
  await page.goto("organizations");
  await expect(page.locator(".organization-directory")).toHaveCount(1);
  await expect(page.locator(".organization-list")).toHaveCount(1);
  await expect(page.locator(".organization-row h3")).toHaveText([
    pendingAlpha.name,
    pendingZulu.name,
    pendingZero.name,
    ownFour.name,
    ownOne.name,
    ownZero.name,
    memberSix.name,
    invitedCreator.name,
    memberZero.name,
  ]);
  await expect(
    page.locator('[data-testid="organization-computer-count"]'),
  ).toHaveText(["2", "2", "0", "4", "1", "0", "6", "2", "0"]);
  await expect(page.getByTestId("organization-subtitle")).toHaveText([
    "Приглашение на роль: Участник",
    "Приглашение на роль: Участник",
    "Приглашение на роль: Участник",
  ]);
  await expect(page.locator(".organization-info small")).toHaveCount(3);
  await expect(
    page.locator('.organization-row[data-kind="company"] .organization-info'),
  ).toHaveText([
    ownFour.name,
    ownOne.name,
    ownZero.name,
    memberSix.name,
    invitedCreator.name,
    memberZero.name,
  ]);
  await expect(
    page.locator('.organization-row[data-kind="company"] small'),
  ).toHaveCount(0);
  expect(
    (
      await page
        .locator('.organization-row[data-kind="company"]')
        .allTextContents()
    ).join("\n"),
  ).not.toContain("Общее рабочее пространство");
  if ((page.viewportSize()?.width ?? 0) > 640) {
    const leftEdges = await page.locator(".organization-computers-metric").evaluateAll(
      (metrics) => metrics.map((metric) => metric.getBoundingClientRect().left),
    );
    expect(leftEdges).toEqual(leftEdges.map(() => leftEdges[0]));
  }
  await expect(page.locator(".organization-row")).toHaveCount(9);
  await expect(
    page.getByRole("heading", { name: "Созданные вами", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Ваши организации", exact: true }),
  ).toHaveCount(0);
  await expect(page.locator(".create-organization")).toHaveCount(0);
  await expect(page.getByLabel("Название организации")).toHaveCount(0);
});

test("membership rows omit the subtitle while invitations state the offered role", async ({
  page,
  request,
  account,
}) => {
  // Two viewport probes, a reload and five seeded organizations need headroom
  // on slow CI runners; the assertions themselves are deterministic.
  test.setTimeout(90_000);
  const owner = await makeAccount(request);
  const own = await space(request, account, "Своя лаборатория");
  const joined = await space(request, owner, "Чужая лаборатория", 2);
  await member(request, owner, account, joined.id, "admin");
  const joinedUser = await space(request, owner, "Участник лаборатории");
  await member(request, owner, account, joinedUser.id, "user");
  const offers = [
    {
      role: "creator",
      name: "Приглашение создателя",
      computers: 3,
      ru: "Приглашение на роль: Создатель",
      en: "Invitation to the Creator role",
    },
    {
      role: "admin",
      name: "Приглашение администратора",
      computers: 1,
      ru: "Приглашение на роль: Администратор",
      en: "Invitation to the Administrator role",
    },
    {
      role: "user",
      name: "Приглашение участника",
      computers: 0,
      ru: "Приглашение на роль: Участник",
      en: "Invitation to the Member role",
    },
  ] as const;
  for (const offer of offers) {
    const pending = await space(request, owner, offer.name, offer.computers);
    await invitation(request, owner, account, pending.id, offer.role);
  }
  await login(page, account);
  await page.goto("organizations");
  await expect(page.locator(".organization-row")).toHaveCount(6);
  await expect(page.getByTestId("organization-subtitle")).toHaveText(
    offers.map((offer) => offer.ru),
  );

  const memberships = [
    { name: own.name, ru: "Создатель", en: "Creator" },
    { name: joined.name, ru: "Администратор", en: "Administrator" },
    { name: joinedUser.name, ru: "Участник", en: "Member" },
  ] as const;

  for (const membership of memberships) {
    const row = page.getByRole("article", {
      name: membership.name,
      exact: true,
    });
    await expect(row.locator(".organization-info h3")).toHaveText(
      membership.name,
    );
    await expect(row.locator(".organization-info")).toHaveText(
      membership.name,
    );
    await expect(row.locator(".organization-info small")).toHaveCount(0);
    await expect(row.locator("small")).toHaveCount(0);
    expect(await row.ariaSnapshot()).not.toContain("Общее рабочее пространство");
    expect(
      await row.evaluate((article) => {
        const known = [
          ".organization-monogram",
          ".organization-info h3",
          ".organization-role",
          ".organization-members-metric",
          ".organization-computers-metric",
        ]
          .map((selector) => article.querySelector(selector)?.textContent ?? "")
          .join("")
          .replace(/\s+/g, "");
        return (article.textContent ?? "").replace(/\s+/g, "") === known;
      }),
    ).toBe(true);
    expect(await effectivelyVisible(row.locator(".organization-role"))).toBe(
      true,
    );
    await expect(row.locator(".organization-role")).toHaveText(membership.ru);
    expect(
      await row.evaluate((article) => {
        const info = article.querySelector(".organization-info")!;
        const heading = info.querySelector("h3")!;
        return [article, info, heading]
          .flatMap((element) =>
            ["::before", "::after"].map(
              (pseudo) => getComputedStyle(element, pseudo).content,
            ),
          )
          .filter(
            (content) =>
              content !== "none" &&
              content !== "normal" &&
              !/^["']\s*["']$/.test(content),
          );
      }),
    ).toEqual([]);
  }

  for (const offer of offers) {
    const row = page.getByRole("article", { name: offer.name, exact: true });
    await expect(row.getByTestId("organization-subtitle")).toHaveText(offer.ru);
    await expect(row.getByTestId("organization-subtitle")).toBeVisible();
    expect(await effectivelyVisible(row.locator(".organization-role"))).toBe(
      true,
    );
    await expect(row.locator(".organization-role")).toHaveText("Приглашение");
    await expect(row.getByTestId("organization-computer-count")).toHaveText(
      String(offer.computers),
    );
    await expect(row.locator(".organization-members-metric")).toHaveCount(1);
  }
  for (const offer of offers) {
    expect(
      await page
        .getByRole("article", { name: offer.name, exact: true })
        .ariaSnapshot(),
    ).toContain(offer.ru);
  }

  const viewport = page.viewportSize()!;
  const expectSubtitleFits = async (name: string) => {
    const invitationRow = page.getByRole("article", { name, exact: true });
    await invitationRow.evaluate(async (row) => {
      row.scrollIntoView({ block: "center", behavior: "instant" });
      await document.fonts.ready;
      await new Promise<void>((resolve) =>
        requestAnimationFrame(() =>
          requestAnimationFrame(() => resolve()),
        ),
      );
    });
    const probe = await invitationRow.evaluate((row) => {
      const violations: string[] = [];
      const small = row.querySelector<HTMLElement>(
        '[data-testid="organization-subtitle"]',
      )!;
      const range = document.createRange();
      range.selectNodeContents(small);
      const ink = range.getBoundingClientRect();
      const infoElement = row.querySelector(".organization-info")!;
      const info = infoElement.getBoundingClientRect();
      const boxes = [
        ".organization-info h3",
        ".organization-role",
        ".organization-computers-metric",
        ".invitation-actions",
      ].map((selector) => {
        const box = row.querySelector(selector)?.getBoundingClientRect();
        return box
          ? { x: box.x, y: box.y, width: box.width, height: box.height }
          : null;
      });
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1;
      const context = canvas.getContext("2d")!;
      const rgba = (value: string) => {
        context.clearRect(0, 0, 1, 1);
        context.fillStyle = "#000";
        context.fillStyle = value;
        context.fillRect(0, 0, 1, 1);
        const [r, g, b, a] = context.getImageData(0, 0, 1, 1).data;
        return { r, g, b, a: a / 255 };
      };
      const scaleOf = (value: string) => {
        if (value === "none") return 1;
        const matrix = new DOMMatrixReadOnly(value);
        return Math.min(
          Math.hypot(matrix.a, matrix.b),
          Math.hypot(matrix.c, matrix.d),
        );
      };
      const style = getComputedStyle(small);
      if (small.children.length) violations.push("child-elements");
      const heading = row.querySelector(".organization-info h3")!;      for (const pseudo of ["::before", "::after"]) {
        for (const target of [small, row, infoElement, heading]) {
          const content = getComputedStyle(target, pseudo).content;
          if (
            content !== "none" &&
            content !== "normal" &&
            !/^["']\s*["']$/.test(content)
          )
            violations.push(`pseudo-${pseudo}`);
        }
      }
      if (parseFloat(style.fontSize) < 9) violations.push("font-size");
      if (ink.height < 8) violations.push("ink-height");
      if (ink.width < 10) violations.push("ink-width");
      if (style.textIndent !== "0px") violations.push("text-indent");
      if (parseFloat(style.getPropertyValue("-webkit-text-stroke-width")) > 0)
        violations.push("text-stroke");
      const filterHides = (value: string) => {
        if (value === "none") return false;
        if (value.includes("url(")) return true;
        const amount = (name: string) => {
          const match = new RegExp(
            `${name}\\(\\s*([0-9.]+)(%?)\\s*\\)`,
          ).exec(value);
          if (!match) return null;
          return Number(match[1]) / (match[2] ? 100 : 1);
        };
        const opacity = amount("opacity");
        if (opacity !== null && opacity < 0.9) return true;
        const brightness = amount("brightness");
        if (brightness !== null && brightness < 0.9) return true;
        const contrast = amount("contrast");
        if (contrast !== null && contrast < 0.9) return true;
        const grayscale = amount("grayscale");
        if (grayscale !== null && grayscale >= 0.9) return true;
        const blur = /blur\(\s*([0-9.]+)px\s*\)/.exec(value);
        return blur !== null && Number(blur[1]) > 1;
      };
      let ancestorOpacity = 1;
      for (let node: Element | null = small; node; node = node.parentElement) {
        const current = getComputedStyle(node);
        ancestorOpacity *= Number(current.opacity);
        if (current.display === "none") violations.push("display");
        if (current.visibility !== "visible") violations.push("visibility");
        if (filterHides(current.filter)) violations.push("filter");
        if (current.mixBlendMode !== "normal") violations.push("blend");
        if (current.getPropertyValue("content-visibility") === "hidden")
          violations.push("content-visibility");
        if (current.clipPath !== "none") violations.push("clip-path");
        if (current.getPropertyValue("clip") !== "auto") violations.push("clip");
        const mask =
          current.maskImage ||
          current.getPropertyValue("-webkit-mask-image");
        if (mask && mask !== "none") violations.push("mask");
        if (scaleOf(current.transform) < 0.5) violations.push("transform");
      }
      let background = { r: 255, g: 255, b: 255, a: 1 };
      for (let node: Element | null = small; node; node = node.parentElement) {
        const candidate = rgba(getComputedStyle(node).backgroundColor);
        if (candidate.a >= 1) {
          background = candidate;
          break;
        }
      }
      const fill = rgba(
        style.getPropertyValue("-webkit-text-fill-color") || style.color,
      );
      const alpha = fill.a * ancestorOpacity;
      if (alpha < 0.1) violations.push("color-alpha");
      const composited = {
        r: fill.r * alpha + background.r * (1 - alpha),
        g: fill.g * alpha + background.g * (1 - alpha),
        b: fill.b * alpha + background.b * (1 - alpha),
      };
      const luminance = (color: { r: number; g: number; b: number }) => {
        const channel = (value: number) => {
          const normalized = value / 255;
          return normalized <= 0.04045
            ? normalized / 12.92
            : ((normalized + 0.055) / 1.055) ** 2.4;
        };
        return (
          0.2126 * channel(color.r) +
          0.7152 * channel(color.g) +
          0.0722 * channel(color.b)
        );
      };
      const lighter = Math.max(
        luminance(composited),
        luminance(background),
      );
      const darker = Math.min(luminance(composited), luminance(background));
      if ((lighter + 0.05) / (darker + 0.05) < 4.5)
        violations.push("contrast");
      const overlay = (
        [
          [0.5, 0.5],
          [0.25, 0.5],
          [0.75, 0.5],
        ] as const
      ).some(([x, y]) => {
        const px = ink.left + ink.width * x;
        const py = ink.top + ink.height * y;
        if (px < 0 || py < 0 || px >= innerWidth || py >= innerHeight)
          return false;
        const target = document.elementFromPoint(px, py);
        return !target || (target !== small && !small.contains(target));
      });
      if (overlay) violations.push("overlay");
      return {
        violations,
        ink: {
          left: ink.left,
          right: ink.right,
          top: ink.top,
          bottom: ink.bottom,
        },
        info: { x: info.x, y: info.y, width: info.width, height: info.height },
        boxes,
        overflow: small.scrollWidth - small.clientWidth,
      };
    });
    expect(probe.violations).toEqual([]);
    expect(probe.overflow).toBeLessThanOrEqual(0);
    expect(
      await effectivelyVisible(
        invitationRow.getByTestId("organization-subtitle"),
      ),
    ).toBe(true);
    expect(probe.ink.left).toBeGreaterThanOrEqual(probe.info.x - 1);
    expect(probe.ink.right).toBeLessThanOrEqual(
      probe.info.x + probe.info.width + 1,
    );
    expect(probe.ink.top).toBeGreaterThanOrEqual(probe.info.y - 4);
    expect(probe.ink.bottom).toBeLessThanOrEqual(
      probe.info.y + probe.info.height + 4,
    );
    for (const box of probe.boxes) {
      if (!box) continue;
      const overlaps =
        probe.ink.left < box.x + box.width &&
        probe.ink.right > box.x &&
        probe.ink.top < box.y + box.height &&
        probe.ink.bottom > box.y;
      expect(overlaps).toBe(false);
    }
  };
  for (const offer of offers) await expectSubtitleFits(offer.name);
  for (const width of [320, 360, 768, 1024]) {
    await page.setViewportSize({ width, height: 800 });
    for (const offer of offers) {
      await expectSubtitleFits(offer.name);
      const row = page.getByRole("article", {
        name: offer.name,
        exact: true,
      });
      expect(
        await effectivelyVisible(row.locator(".organization-role")),
      ).toBe(true);
      expect(await row.ariaSnapshot()).toContain(offer.ru);
    }
    for (const membership of memberships) {
      const row = page.getByRole("article", {
        name: membership.name,
        exact: true,
      });
      await expect(row.locator(".organization-info")).toHaveText(
        membership.name,
      );
      expect(await row.ariaSnapshot()).not.toContain(
        "Общее рабочее пространство",
      );
      expect(
        await effectivelyVisible(row.locator(".organization-role")),
      ).toBe(true);
    }
  }

  await page.setViewportSize(viewport);
  await selectLanguage(page);
  await expect(page.getByTestId("organization-subtitle")).toHaveText(
    offers.map((offer) => offer.en),
  );
  for (const offer of offers) {
    expect(
      await page
        .getByRole("article", { name: offer.name, exact: true })
        .ariaSnapshot(),
    ).toContain(offer.en);
  }
  await expect(
    page
      .getByRole("article", { name: offers[0].name, exact: true })
      .locator(".organization-role"),
  ).toHaveText("Invited");
  await expect(
    page
      .getByRole("article", { name: own.name, exact: true })
      .locator(".organization-info small"),
  ).toHaveCount(0);

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByTestId("organization-subtitle")).toHaveText(
    offers.map((offer) => offer.en),
  );
  for (const membership of memberships) {
    const row = page.getByRole("article", {
      name: membership.name,
      exact: true,
    });
    await expect(row.locator(".organization-info")).toHaveText(
      membership.name,
    );
    await expect(row.locator(".organization-info small")).toHaveCount(0);
    await expect(row.locator("small")).toHaveCount(0);
    expect(await row.ariaSnapshot()).not.toContain("Shared workspace");
    expect(
      await row.evaluate((article) => {
        const known = [
          ".organization-monogram",
          ".organization-info h3",
          ".organization-role",
          ".organization-members-metric",
          ".organization-computers-metric",
        ]
          .map((selector) => article.querySelector(selector)?.textContent ?? "")
          .join("")
          .replace(/\s+/g, "");
        return (article.textContent ?? "").replace(/\s+/g, "") === known;
      }),
    ).toBe(true);
    expect(await effectivelyVisible(row.locator(".organization-role"))).toBe(
      true,
    );
    await expect(row.locator(".organization-role")).toHaveText(membership.en);
  }
  for (const width of [320, 360, 768, 1024]) {
    await page.setViewportSize({ width, height: 800 });
    for (const offer of offers) {
      await expectSubtitleFits(offer.name);
      const row = page.getByRole("article", {
        name: offer.name,
        exact: true,
      });
      expect(
        await effectivelyVisible(row.locator(".organization-role")),
      ).toBe(true);
      expect(await row.ariaSnapshot()).toContain(offer.en);
    }
    for (const membership of memberships) {
      const row = page.getByRole("article", {
        name: membership.name,
        exact: true,
      });
      await expect(row.locator(".organization-info")).toHaveText(
        membership.name,
      );
      expect(await row.ariaSnapshot()).not.toContain("Shared workspace");
      expect(
        await effectivelyVisible(row.locator(".organization-role")),
      ).toBe(true);
    }
  }
});

test("server search matches names, preserves ordering and clears with a new request", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const mine = await space(request, account, "LAB Research", 1);
  const pending = await space(request, owner, "Lab Collective");
  await invitation(request, owner, account, pending.id);
  await space(request, account, "Квантовая лаборатория");
  await login(page, account);
  await page.goto("organizations");
  await expect(page.locator(".organization-row")).toHaveCount(3);
  const calls: string[] = [];
  page.on("request", (req) => {
    if (/\/v1\/organization-directory(?:\?|$)/.test(req.url()))
      calls.push(req.url());
  });
  const search = page.getByRole("searchbox", { name: "Найти организацию" });
  await search.fill(" lAb ");
  await expect(page.locator(".organization-row h3")).toHaveText([
    pending.name,
    mine.name,
  ]);
  await search.fill("ЛАБОРАТ");
  await expect(page.locator(".organization-row h3")).toHaveText([
    "Квантовая лаборатория",
  ]);
  await search.fill(".*");
  await expect(
    page.getByRole("heading", { name: "Организации не найдены", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".organization-row")).toHaveCount(0);
  await page.getByRole("button", { name: "Очистить поиск" }).click();
  await expect(search).toHaveValue("");
  await expect(page.locator(".organization-row")).toHaveCount(3);
  expect(calls.map((url) => new URL(url).searchParams.get("q"))).toEqual([
    "lAb",
    "ЛАБОРАТ",
    ".*",
    "",
  ]);
});

test("create button opens an accessible dialog; whitespace, cancellation, Escape and focus restoration work", async ({
  page,
  request,
  account,
}) => {
  await login(page, account);
  await page.goto("organizations");
  const trigger = page.getByRole("button", {
    name: "Создать организацию",
    exact: true,
  });
  await expect(trigger).toHaveCSS("font-size", "12px");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByLabel("Название организации")).toHaveCount(0);
  await trigger.click();
  let dialog = page.getByRole("dialog", {
    name: "Создать организацию",
    exact: true,
  });
  await expect(dialog).toBeVisible();
  const input = dialog.getByLabel("Название организации");
  await expect(input).toBeFocused();
  await expect(input).toHaveAttribute("maxlength", "200");
  const submit = dialog.getByRole("button", {
    name: "Создать организацию",
    exact: true,
  });
  await expect(submit).toBeDisabled();
  await input.fill("   ");
  await expect(submit).toBeDisabled();
  await input.fill("Черновик");
  await expect(submit).toBeEnabled();
  await dialog.getByRole("button", { name: "Отмена", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(trigger).toBeFocused();
  await page.keyboard.press("Enter");
  dialog = page.getByRole("dialog", {
    name: "Создать организацию",
    exact: true,
  });
  await expect(dialog.getByLabel("Название организации")).toHaveValue("");
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await expect(trigger).toBeFocused();
  await expect(
    page.getByRole("heading", { name: "Ваша команда начинается здесь" }),
  ).toBeVisible();
  expect(
    await (
      await request.get(`${API}/companies`, { headers: headers(account) })
    ).json(),
  ).toEqual([]);
});

test("creation and directory controls switch to English and Enter submits the dialog", async ({
  page,
  account,
}) => {
  await login(page, account);
  await page.goto("organizations");
  await selectLanguage(page);
  await expect(
    page.getByRole("searchbox", { name: "Find an organization" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "All organizations", exact: false }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Create organization", exact: true })
    .click();
  const dialog = page.getByRole("dialog", {
    name: "Create organization",
    exact: true,
  });
  await dialog.getByLabel("Organization name").fill("English Team");
  await page.keyboard.press("Enter");
  await expect(dialog).not.toBeVisible();
  await expect(
    page.getByRole("heading", { name: "English Team", exact: true }),
  ).toBeVisible();
});

test("creation inserts once and resorts immediately while the background list response is delayed", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const mine = await space(request, account, "Существующая", 1);
  const joined = await space(request, owner, "Чужая", 2);
  await member(request, owner, account, joined.id);
  const pending = await space(request, owner, "Приглашение");
  await invitation(request, owner, account, pending.id);
  await login(page, account);
  await page.goto("organizations");
  await expect(page.locator(".organization-row")).toHaveCount(3);
  let navigations = 0;
  page.on("domcontentloaded", () => {
    navigations++;
  });
  await page.getByRole("searchbox").fill(mine.name);
  await expect(page.locator(".organization-row")).toHaveCount(1);
  await page
    .getByRole("button", { name: "Создать организацию", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Название организации").fill("  Новая <Team>  ");
  let releasePost!: () => void, releaseRefresh!: () => void;
  const postGate = new Promise<void>((resolve) => {
    releasePost = resolve;
  });
  const refreshGate = new Promise<void>((resolve) => {
    releaseRefresh = resolve;
  });
  let posts = 0;
  await page.route("**/v1/companies", async (route) => {
    posts++;
    await postGate;
    await route.continue();
  });
  await page.route("**/v1/organization-directory?*", async (route) => {
    await refreshGate;
    await route.continue();
  });
  try {
    await dialog
      .getByRole("button", { name: "Создать организацию", exact: true })
      .click();
    await expect.poll(() => posts).toBe(1);
    await expect(dialog.getByLabel("Название организации")).toBeDisabled();
    await expect(
      dialog.getByRole("button", { name: "Отмена", exact: true }),
    ).toBeDisabled();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeVisible();
    await dialog.locator("form").evaluate((form) => {
      form.dispatchEvent(
        new Event("submit", { bubbles: true, cancelable: true }),
      );
      form.dispatchEvent(
        new Event("submit", { bubbles: true, cancelable: true }),
      );
    });
    releasePost();
    await expect(dialog).not.toBeVisible();
    await expect(page.getByRole("searchbox")).toHaveValue("");
    await expect(page.locator(".organization-row h3")).toHaveText([
      pending.name,
      mine.name,
      "Новая <Team>",
      joined.name,
    ]);
    await expect(page.locator(".organization-directory")).toHaveAttribute(
      "aria-busy",
      "true",
    );
    await expect(page.getByRole("status")).toContainText("Организация создана");
    expect(posts).toBe(1);
    expect(navigations).toBe(0);
  } finally {
    releasePost();
    releaseRefresh();
  }
  await expect(page.locator(".organization-directory")).toHaveAttribute(
    "aria-busy",
    "false",
  );
  await expect(page.locator(".organization-row h3")).toHaveText([
    pending.name,
    mine.name,
    "Новая <Team>",
    joined.name,
  ]);
  const createdRow = page.getByRole("article", {
    name: "Новая <Team>",
    exact: true,
  });
  await expect(createdRow.locator(".organization-info small")).toHaveCount(0);
  await expect(createdRow).not.toContainText("Общее рабочее пространство");
  const saved = await (
    await request.get(`${API}/companies`, { headers: headers(account) })
  ).json();
  expect(
    saved.filter((row: { name: string }) => row.name === "Новая <Team>"),
  ).toHaveLength(1);
});

test("a late organization creation keeps the page the user chose", async ({
  page,
  account,
}) => {
  const name = "Команда создана после возврата";
  await startSession(page, account);
  await page.goto("cloud");
  const nav = page.getByRole("navigation", { name: "Навигация кабинета" });
  const directory = nav.getByRole("link", { name: "Организации", exact: true });
  await directory.click();
  await page.getByRole("searchbox").fill("Старый поиск");
  await page.getByRole("button", { name: "Создать организацию", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Создать организацию" });
  await dialog.getByLabel("Название организации").fill(name);

  let release!: () => void;
  let started!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const pending = new Promise<void>((resolve) => { started = resolve; });
  await page.route("**/v1/companies", async (route) => {
    if (route.request().method() === "POST") {
      started();
      await gate;
    }
    await route.continue();
  });
  try {
    await dialog.getByRole("button", { name: "Создать организацию", exact: true }).click();
    await pending;
    await page.goBack();
    await expect(page).toHaveURL(/\/cloud$/);
    const created = page.waitForResponse((response) =>
      response.url() === `${API}/companies` && response.request().method() === "POST",
    );
    release();
    expect((await created).status()).toBe(201);
    await page.waitForLoadState("networkidle");
    await expect(page).toHaveURL(/\/cloud$/);
    await directory.click();
    await expect(page.getByRole("link", { name: `Открыть организацию: ${name}` })).toBeVisible();
  } finally {
    release();
  }
});

test("acceptance moves an invited creator into the membership group and updates counts without navigation", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const mine = await space(request, account, "Созданная мной");
  const joined = await space(request, owner, "Участник", 1);
  await member(request, owner, account, joined.id);
  const invited = await space(request, owner, "Приглашённый создатель", 3);
  await invitation(request, owner, account, invited.id, "creator");
  await login(page, account);
  await page.goto("organizations");
  await expect(page.locator(".organization-row h3")).toHaveText([
    invited.name,
    mine.name,
    joined.name,
  ]);
  const invitedRow = page.getByRole("article", {
    name: invited.name,
    exact: true,
  });
  await expect(invitedRow.getByTestId("organization-subtitle")).toHaveText(
    "Приглашение на роль: Создатель",
  );
  await page
    .getByRole("article", { name: invited.name, exact: true })
    .getByRole("button", { name: "Принять приглашение" })
    .click();
  await expect(page.locator(".organization-row h3")).toHaveText([
    mine.name,
    invited.name,
    joined.name,
  ]);
  const row = page.getByRole("article", { name: invited.name, exact: true });
  await expect(row).toHaveAttribute("data-group", "2");
  await expect(row.locator(".organization-role")).toHaveText("Создатель");
  await expect(row.locator(".organization-info small")).toHaveCount(0);
  await expect(row).not.toContainText("Общее рабочее пространство");
  await expect(row).not.toContainText("Приглашение на роль");
  await expect(row.locator(".organization-members-metric")).toHaveAttribute(
    "aria-label",
    "Участники: 2",
  );
  await expect(page.locator(".invitation-row")).toHaveCount(0);
  await expect(page.getByRole("status")).toHaveText(
    "Вы присоединились к организации.",
  );
  await expect(page).toHaveURL(/\/organizations$/);
});

test("declining a pending invitation removes only that row reactively", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const mine = await space(request, account, "Моя организация");
  const pending = await space(request, owner, "Не принятая");
  await invitation(request, owner, account, pending.id);
  await login(page, account);
  await page.goto("organizations");
  await page
    .getByRole("article", { name: pending.name, exact: true })
    .getByRole("button", { name: "Отклонить", exact: true })
    .click();
  await expect(page.locator(".organization-row h3")).toHaveText([mine.name]);
  await expect(page.getByRole("status")).toHaveText("Приглашение отклонено.");
});

test("keyboard invitation actions keep focus inside the directory", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const first = await space(request, owner, "Первое приглашение", 2);
  const second = await space(request, owner, "Второе приглашение", 1);
  await invitation(request, owner, account, first.id, "user");
  await invitation(request, owner, account, second.id, "admin");
  await login(page, account);
  await page.goto("organizations");
  const firstRow = page.getByRole("article", {
    name: first.name,
    exact: true,
  });
  const secondRow = page.getByRole("article", {
    name: second.name,
    exact: true,
  });
  await firstRow
    .getByRole("button", { name: "Принять приглашение" })
    .focus();
  await page.keyboard.press("Enter");
  await expect(firstRow).toHaveAttribute("data-kind", "company");
  await expect(firstRow.locator(".invitation-actions")).toHaveCount(0);
  const secondAccept = secondRow.getByRole("button", {
    name: "Принять приглашение",
  });
  await expect(secondAccept).toBeFocused();
  const secondDecline = secondRow.getByRole("button", {
    name: "Отклонить",
    exact: true,
  });
  await secondDecline.focus();
  await expect(secondDecline).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(secondRow).toHaveCount(0);
  await expect(
    page.getByRole("searchbox", { name: "Найти организацию" }),
  ).toBeFocused();
  await expect(page.getByRole("status")).toHaveText("Приглашение отклонено.");
});

test("directory refreshes after external revocation and cross-tab decline", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const revoked = await space(request, owner, "Отозванное приглашение", 1);
  const revokedInvitation = await invitation(
    request,
    owner,
    account,
    revoked.id,
  );
  const remaining = await space(request, owner, "Другое приглашение", 1);
  await invitation(request, owner, account, remaining.id, "user");
  await login(page, account);
  await page.goto("organizations");
  const revokedRow = page.getByRole("article", {
    name: revoked.name,
    exact: true,
  });
  await expect(revokedRow).toBeVisible();
  await revokedRow
    .getByRole("button", { name: "Принять приглашение" })
    .focus();
  expect(
    (
      await request.delete(`${API}/invitations/${revokedInvitation.id}`, {
        headers: headers(owner),
      })
    ).status(),
  ).toBe(204);
  await page.evaluate(() =>
    window.dispatchEvent(new Event("focus")),
  );
  await expect(revokedRow).toHaveCount(0);
  await expect(
    page.getByRole("searchbox", { name: "Найти организацию" }),
  ).toBeFocused();

  const shared = await space(request, owner, "Приглашение для вкладки", 1);
  await invitation(request, owner, account, shared.id, "admin");
  await page.evaluate(() =>
    window.dispatchEvent(new Event("focus")),
  );
  const sharedRow = page.getByRole("article", {
    name: shared.name,
    exact: true,
  });
  await expect(sharedRow).toBeVisible();

  const other = await page.context().newPage();
  await other.goto("organizations");
  const otherRow = other.getByRole("article", {
    name: shared.name,
    exact: true,
  });
  await expect(otherRow).toBeVisible();
  await otherRow
    .getByRole("button", { name: "Отклонить", exact: true })
    .click();
  await expect(otherRow).toHaveCount(0);
  await expect(sharedRow).toHaveCount(0);
  await other.close();
});

test("a stale invitation disappears when its action fails", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const stale = await space(request, owner, "Отозвано до клика", 1);
  const staleInvitation = await invitation(
    request,
    owner,
    account,
    stale.id,
  );
  await login(page, account);
  const directoryCalls: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/v1/organization-directory?"))
      directoryCalls.push(req.url());
  });
  await page.goto("organizations");
  const row = page.getByRole("article", {
    name: stale.name,
    exact: true,
  });
  await expect(row).toBeVisible();
  expect(
    (
      await request.delete(`${API}/invitations/${staleInvitation.id}`, {
        headers: headers(owner),
      })
    ).status(),
  ).toBe(204);
  const accept = row.getByRole("button", {
    name: "Принять приглашение",
  });
  await accept.focus();
  await accept.press("Enter");
  await expect(row).toHaveCount(0);
  await expect(page.getByRole("alert")).toContainText("уже использовано");
  await expect(
    page.locator(".organization-directory"),
  ).toHaveAttribute("aria-busy", "false");
  await expect.poll(() => directoryCalls.length).toBeGreaterThanOrEqual(2);
  await expect(
    page.getByRole("searchbox", { name: "Найти организацию" }),
  ).toBeFocused();
});

test("declining a replacement invitation in search also updates the cached directory", async ({ page, request, account }) => {
  const owner = await makeAccount(request);
  const company = await space(request, owner, "Внешний пул");
  const first = await invitation(request, owner, account, company.id);
  await login(page, account);
  await page.goto("organizations");
  const row = page.getByRole("article", { name: company.name, exact: true });
  await expect(row).toHaveAttribute("data-invitation-id", first.id);
  expect((await request.delete(`${API}/invitations/${first.id}`, { headers: headers(owner) })).status()).toBe(204);
  const second = await invitation(request, owner, account, company.id);
  await page.getByRole("searchbox").fill(company.name);
  await expect(row).toHaveAttribute("data-invitation-id", second.id);
  await row.getByRole("button", { name: "Отклонить", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Приглашение отклонено.");
  await page.route("**/v1/organization-directory?*", route => route.fulfill({ status: 503, json: {} }));
  const create = { name: "Создать организацию", exact: true };
  await page.getByRole("button", create).click();
  const dialog = page.getByRole("dialog", create);
  await dialog.getByLabel("Название организации").fill("Новая команда");
  await dialog.getByRole("button", create).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(page.locator(".organization-row h3")).toHaveText(["Новая команда"], { timeout: 1500 });
});

test("a delayed invitation response keeps the confirmed membership in a new search", async ({ page, request, account }) => {
  const owner = await makeAccount(request);
  const company = await space(request, owner, "Исследования");
  await invitation(request, owner, account, company.id);
  await login(page, account);
  await page.goto("organizations");
  let applied!: () => void, release!: () => void;
  const accepted = new Promise<void>(resolve => { applied = resolve; });
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/v1/invitations/*/accept", async route => {
    const response = await route.fetch();
    applied();
    await pending;
    await route.fulfill({ response });
  });
  const row = page.getByRole("article", { name: company.name, exact: true });
  try {
    await row.getByRole("button", { name: "Принять приглашение" }).click();
    await accepted;
    await page.getByRole("searchbox").fill(company.name);
    await expect(row.locator("a").first()).toBeVisible();
    await page.route("**/v1/organization-directory?*", route => route.fulfill({ status: 503, json: {} }));
  } finally {
    release();
  }
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(row.locator("a").first()).toBeVisible({ timeout: 1500 });
});

test("a missing invitation shows the invitation copy", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const pending = await space(request, owner, "Пропавшее приглашение");
  await invitation(request, owner, account, pending.id);
  await login(page, account);
  await page.goto("organizations");
  const row = page.getByRole("article", {
    name: pending.name,
    exact: true,
  });
  await page.route("**/v1/invitations/*/accept", (route) =>
    route.fulfill({ status: 404, json: { detail: "Invitation not found" } }),
  );
  await row.getByRole("button", { name: "Принять приглашение" }).click();
  await expect(page.getByRole("alert")).toContainText("уже использовано");
  await expect(page.getByRole("alert")).not.toContainText(
    "Страница не найдена",
  );
});

test("a failed invitation action returns focus to its button", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const pending = await space(request, owner, "Ошибка принятия");
  await invitation(request, owner, account, pending.id);
  await login(page, account);
  await page.goto("organizations");
  const row = page.getByRole("article", {
    name: pending.name,
    exact: true,
  });
  const accept = row.getByRole("button", { name: "Принять приглашение" });
  await page.route("**/v1/invitations/*/accept", (route) =>
    route.fulfill({ status: 500, json: { detail: "Server error" } }),
  );
  await accept.focus();
  await accept.press("Enter");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(accept).toBeFocused();
  await expect(row).toHaveAttribute("data-kind", "invitation");
  await page.unroute("**/v1/invitations/*/accept");
  await accept.press("Enter");
  await expect(row).toHaveAttribute("data-kind", "company");
  await expect(row.locator(".invitation-actions")).toHaveCount(0);
});

test("an invitation for an existing member becomes a membership row", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const pending = await space(request, owner, "Уже участник");
  await invitation(request, owner, account, pending.id);
  await login(page, account);
  await page.goto("organizations");
  const row = page.getByRole("article", {
    name: pending.name,
    exact: true,
  });
  await expect(row).toBeVisible();
  await member(request, owner, account, pending.id, "user");
  const accept = row.getByRole("button", { name: "Принять приглашение" });
  await accept.focus();
  await accept.press("Enter");
  await expect(row).toHaveAttribute("data-kind", "company");
  await expect(row.locator(".invitation-actions")).toHaveCount(0);
  await expect(page.getByRole("alert")).toContainText("уже состоит");
  await expect(
    page.getByRole("searchbox", { name: "Найти организацию" }),
  ).toBeFocused();
});

test("out-of-contract roles degrade without undefined text", async ({
  page,
  request,
  account,
}) => {
  const owner = await makeAccount(request);
  const membership = await space(request, owner, "Неизвестная роль участника");
  await member(request, owner, account, membership.id, "user");
  const pending = await space(request, owner, "Неизвестная роль приглашения");
  await invitation(request, owner, account, pending.id, "user");
  await login(page, account);
  await page.route("**/v1/organization-directory?*", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    for (const item of body.items) {
      if (item.kind === "company") item.company.my_role = "owner";
      else item.invitation.role = "owner";
    }
    await route.fulfill({ response, json: body });
  });
  await page.goto("organizations");
  const invitationRow = page.getByRole("article", {
    name: pending.name,
    exact: true,
  });
  await expect(
    invitationRow.getByTestId("organization-subtitle"),
  ).toHaveText("Приглашение на роль: owner");
  await expect(invitationRow).not.toContainText("undefined");
  const membershipRow = page.getByRole("article", {
    name: membership.name,
    exact: true,
  });
  await expect(membershipRow.locator(".organization-role")).toHaveText(
    "owner",
  );
  await expect(membershipRow).not.toContainText("undefined");
});

test("failed directory load retries automatically without fabricating an empty list", async ({
  page,
  request,
  account,
}) => {
  await space(request, account, "Команда после повтора");
  await login(page, account);
  let attempts = 0;
  await page.route("**/v1/organization-directory?*", (route) => {
    ++attempts;
    return route.abort("failed");
  });
  await page.goto("organizations");
  await expect.poll(() => attempts).toBeGreaterThan(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.locator(".directory-count")).toHaveText("—");
  await expect(
    page.getByRole("heading", { name: "Ваша команда начинается здесь" }),
  ).toHaveCount(0);
  await page.unroute("**/v1/organization-directory?*");
  await expect(page.locator(".organization-row h3")).toHaveText([
    "Команда после повтора",
  ]);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

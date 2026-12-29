import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium, firefox, webkit } from "playwright";

const base = process.env.TEAM_PREVIEW_URL ?? "http://localhost:18784/team.html";
const engines = { chromium, firefox, webkit };

async function withPage(engine, size, run) {
  const browser = await engines[engine].launch();
  try {
    const page = await browser.newPage({ viewport: size });
    await run(page);
  } finally {
    await browser.close();
  }
}

const team = (page) => page.getByRole("region", { name: "Команда", exact: true });
const choice = (page) => page.getByRole("combobox", { name: "Вариант виджета" });

async function choose(page, number) {
  await choice(page).selectOption(String(number));
  await team(page).and(page.locator(`[data-variant="${number}"]`)).waitFor();
}

async function activeControlIsVisible(page, locator) {
  await page.waitForFunction((selector) => {
    const control = document.activeElement;
    if (!control?.matches(selector)) return false;
    const bounds = control.getBoundingClientRect();
    const toolbar = document.querySelector(".team-preview-toolbar");
    const top = toolbar.contains(control) ? 0 : toolbar.getBoundingClientRect().bottom;
    return bounds.height > 0 && bounds.top >= top - 1 && bounds.bottom <= innerHeight + 1;
  }, locator);
}

function brokenWords(locator) {
  return locator.evaluateAll((elements) => elements.flatMap((element) => {
    const node = element.firstChild;
    if (!(node instanceof Text) || !element.getClientRects().length) return [];
    return [...node.data.matchAll(/[\p{L}]+/gu)].flatMap(({ 0: word, index }) => {
      const range = document.createRange();
      range.setStart(node, index);
      range.setEnd(node, index + word.length);
      return range.getClientRects().length > 1 ? [word] : [];
    });
  }));
}

test("the comparison gallery opens twenty team designs in the same organization", async () => {
  await withPage("chromium", { width: 1440, height: 1000 }, async (page) => {
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(`${base}#all`);
    const gallery = page.locator(".team-gallery-card");
    await gallery.last().waitFor();
    assert.equal(await gallery.count(), 20);
    await page.getByRole("button", { name: "Приглашения", exact: true }).click();
    const visibleInvites = page.locator(".team-gallery-card .team-invite-action:visible");
    await visibleInvites.nth(19).waitFor();
    assert.equal(await visibleInvites.count(), 20);
    await page.getByRole("button", { name: "Участники", exact: true }).click();
    await gallery.first().getByRole("link").click();
    await page.locator(".organization-hero").waitFor();
    const layout = page.locator(".organization-hero, .organization-overview, .organization-computers, .organization-pool-chart");
    const context = await layout.allTextContents();
    assert.equal(context.length, 4);
    const chart = page.locator(".organization-pool-chart");
    await chart.locator("svg.capacity-chart").waitFor();
    assert.equal(await chart.locator("path[data-series]").count(), 4);
    const geometry = await page.evaluate(() => {
      const box = (selector) => {
        const rect = document.querySelector(selector).getBoundingClientRect();
        return { x: rect.x, y: rect.y, width: rect.width, right: rect.right, bottom: rect.bottom };
      };
      return { computers: box(".organization-computers"), team: box("#team-widget"), chart: box(".organization-pool-chart") };
    });
    assert.ok(Math.abs(geometry.chart.x - geometry.computers.x) <= 1);
    assert.ok(Math.abs(geometry.chart.width - geometry.computers.width) <= 1);
    assert.ok(Math.abs(geometry.chart.y - geometry.computers.bottom - 17) <= 2);
    assert.ok(geometry.team.x > geometry.computers.right + 10);
    assert.ok(Math.abs(geometry.team.y - geometry.computers.y) <= 1);
    assert.equal(await page.locator(".organization-history-grid, .organization-resource-chart, .load-bars").count(), 0);
    const cpuStroke = () => chart.locator('path[data-series="cpu_millis"]').evaluate((path) => getComputedStyle(path).stroke);
    assert.equal(await cpuStroke(), "rgb(200, 35, 112)");
    await page.getByRole("button", { name: "Тёмная тема" }).click();
    await page.waitForFunction(() => document.documentElement.dataset.theme === "dark");
    assert.equal(await cpuStroke(), "rgb(255, 112, 176)");
    await page.getByRole("button", { name: "Тёмная тема" }).click();
    await page.waitForFunction(() => document.documentElement.dataset.theme === "light");
    for (let number = 61; number <= 80; number++) {
      await choose(page, number);
      assert.deepEqual(await layout.allTextContents(), context);
      assert.equal(await team(page).count(), 1);
    }
    await page.getByRole("link", { name: "Все 20" }).click();
    await activeControlIsVisible(page, '.team-gallery a[href="#61"]');
    assert.deepEqual(errors, []);
  });
});

test("the organization design gallery renders capacity charts in local themes without overflow", async () => {
  await withPage("chromium", { width: 1440, height: 1000 }, async (page) => {
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const palette = {
      light: {
        cpu: "rgb(200, 35, 112)",
        reservedCpu: "rgb(134, 35, 78)",
        memory: "rgb(117, 70, 181)",
        reservedMemory: "rgb(80, 39, 133)",
      },
      dark: {
        cpu: "rgb(255, 112, 176)",
        reservedCpu: "rgb(255, 209, 230)",
        memory: "rgb(196, 164, 251)",
        reservedMemory: "rgb(211, 198, 255)",
      },
    };
    const expectedThemes = { 1: { light: 2, dark: 2 }, 2: { light: 0, dark: 5 }, 3: { light: 3, dark: 0 } };
    for (const round of [1, 2, 3]) {
      await page.goto(new URL(`index.html#round-${round}`, base).href);
      await page.waitForFunction((number) =>
        document.querySelector(".gallery-page")?.dataset.round === String(number), round);
      const cards = page.locator(".variant-card");
      assert.equal(await cards.count(), 20, `round ${round}`);
      assert.equal(await page.locator(".load-bars, .organization-history-grid, .organization-resource-chart").count(), 0);
      const panels = page.locator(".load-panel");
      assert.ok(await panels.count() > 0, `round ${round} charts`);
      assert.equal(await panels.evaluateAll((nodes) =>
        nodes.filter((panel) => !panel.querySelector("svg.capacity-chart")).length), 0, `round ${round}`);
      assert.ok(await page.locator(".load-panel:not(.load-compact) > .work-action").count() > 0);
      assert.equal(await page.locator(".load-panel .chart-header h3").first()
        .evaluate((element) => getComputedStyle(element).marginTop), "0px");
      assert.ok((await page.locator(".load-panel .chart-tick").first()
        .evaluate((element) => getComputedStyle(element).fontFamily)).includes("Geist Cyrillic"));
      const compactPanel = page.locator(".variant-card:has(.load-compact .capacity-chart)").first().locator(".load-panel");
      const panelBox = await compactPanel.boundingBox();
      for (const selector of [".chart-legend", ".chart-axis-captions"]) {
        const element = compactPanel.locator(selector);
        assert.equal(await element.isVisible(), true, selector);
        const box = await element.boundingBox();
        assert.ok(box && box.width > 0 && box.height > 0, selector);
        assert.ok(box.x >= panelBox.x - 1 && box.y >= panelBox.y - 1 &&
          box.x + box.width <= panelBox.x + panelBox.width + 1 &&
          box.y + box.height <= panelBox.y + panelBox.height + 1, selector);
      }
      const chartCards = page.locator(".variant-card:has(.capacity-chart)");
      assert.equal(await chartCards.count(),
        expectedThemes[round].light + expectedThemes[round].dark, `round ${round} chart cards`);
      const themes = { light: 0, dark: 0 };
      for (let index = 0; index < await chartCards.count(); index++) {
        const card = chartCards.nth(index);
        const details = await card.evaluate((element) => {
          const theme = element.querySelector(".work-design")?.dataset.theme;
          const panel = element.querySelector(".load-panel");
          const chartPanel = panel.querySelector(".chart-panel");
          const chart = panel.querySelector("svg.capacity-chart");
          const style = (node) => getComputedStyle(node);
          const group = (code) => {
            const legend = panel.querySelector(`.chart-legend-group.chart-series--${code}`);
            const swatches = [...legend.querySelectorAll("button .chart-swatch")].map(style);
            return {
              label: style(legend.querySelector(":scope > span")).color,
              capacity: swatches[0].backgroundColor,
              reserved: swatches[1].backgroundImage,
            };
          };
          const stroke = (field) => style(chart.querySelector(`path[data-series="${field}"]`)).stroke;
          const caption = (code) => style(panel.querySelector(`.chart-axis-captions .chart-series--${code}`)).color;
          return {
            theme,
            background: [
              style(panel).backgroundColor,
              style(panel).backgroundImage,
              style(chartPanel).backgroundColor,
              style(chartPanel).backgroundImage,
            ],
            strokes: {
              cpu: stroke("cpu_millis"),
              reservedCpu: stroke("cpu_occupied_millis"),
              memory: stroke("memory_bytes"),
              reservedMemory: stroke("memory_occupied_bytes"),
            },
            legends: { cpu: group("cpu"), memory: group("memory") },
            captions: { cpu: caption("cpu"), memory: caption("memory") },
          };
        });
        assert.ok(details.theme === "light" || details.theme === "dark", `round ${round} card ${index} theme`);
        themes[details.theme]++;
        const expected = palette[details.theme];
        const context = `round ${round} card ${index} ${details.theme}`;
        assert.deepEqual(details.strokes, expected, `${context} lines`);
        assert.equal(details.legends.cpu.label, expected.cpu, `${context} CPU legend label`);
        assert.equal(details.legends.cpu.capacity, expected.cpu, `${context} CPU capacity swatch`);
        assert.equal(details.legends.memory.label, expected.memory, `${context} memory legend label`);
        assert.equal(details.legends.memory.capacity, expected.memory, `${context} memory capacity swatch`);
        assert.ok(details.legends.cpu.reserved.includes(expected.reservedCpu), `${context} CPU reserved swatch`);
        assert.ok(details.legends.memory.reserved.includes(expected.reservedMemory), `${context} memory reserved swatch`);
        assert.deepEqual(details.captions, { cpu: expected.cpu, memory: expected.memory }, `${context} captions`);
        const backgroundColors = details.background.flatMap((value) =>
          value.match(/rgba?\([^)]+\)|color\(srgb\s+[^)]+\)/g) ?? []).flatMap((color) => {
            const rgb = color.match(/^rgba?\(([^)]+)\)$/);
            if (rgb) {
              const [red, green, blue, alpha = 1] = rgb[1].split(/[,\s/]+/).filter(Boolean).map(Number);
              return alpha > 0 ? [{ color, red, green, blue }] : [];
            }
            const srgb = color.match(/^color\(srgb\s+([^)]+)\)$/);
            if (!srgb) return [];
            const [red, green, blue, alpha = 1] = srgb[1].split(/[\s/]+/).filter(Boolean).map(Number);
            return alpha > 0 ? [{ color, red: red * 255, green: green * 255, blue: blue * 255 }] : [];
          });
        assert.ok(backgroundColors.length > 0, `${context} opaque background color`);
        for (const { color, red, green, blue } of backgroundColors) {
          const brightness = 0.2126 * red + 0.7152 * green + 0.0722 * blue;
          if (details.theme === "light") assert.ok(brightness > 200, `${context} light background ${color}`);
          else assert.ok(brightness < 60, `${context} dark background ${color}`);
        }
      }
      assert.deepEqual(themes, expectedThemes[round], `round ${round} theme counts`);
      for (const width of [1440, 320]) {
        await page.setViewportSize({ width, height: 800 });
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true,
          `round ${round} at ${width}`);
      }
      await page.setViewportSize({ width: 1440, height: 1000 });
    }
    assert.deepEqual(errors, []);
  });
});

for (const engine of ["chromium", "firefox", "webkit"]) {
  test(`${engine} keeps the mobile labels readable and the whole page on-theme`, async () => {
    await withPage(engine, { width: 320, height: 568 }, async (page) => {
      await page.goto(`${base}#61`);
      const geometry = await page.evaluate(() => {
        const box = (selector) => {
          const rect = document.querySelector(selector).getBoundingClientRect();
          return { y: rect.y, bottom: rect.bottom };
        };
        return { computers: box(".organization-computers"), team: box("#team-widget"), chart: box(".organization-pool-chart") };
      });
      assert.ok(Math.abs(geometry.team.y - geometry.computers.bottom - 17) <= 2);
      assert.ok(Math.abs(geometry.chart.y - geometry.team.bottom - 17) <= 2);
      for (const [number, selector] of [
        [63, ".team-widget [role=tab]"],
        [68, ".team-person-name strong, .team-person .team-role"],
        [71, ".team-person .team-role"],
        [72, ".team-person-name strong, .team-person .team-role"],
      ]) {
        await choose(page, number);
        await page.evaluate(() => document.fonts.ready);
        assert.deepEqual(await brokenWords(page.locator(selector)), [], `Variant ${number}`);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
      }
      assert.equal(await page.evaluate(() => document.documentElement.scrollHeight - document.querySelector(".team-showcase").scrollHeight <= 1), true);
      await page.getByRole("link", { name: "Все 20" }).click();
      await page.locator(".team-gallery-card").last().waitFor();
      const labels = page.locator(".team-gallery-sample :is(.section-tabs button, .team-person-name strong, .team-role)");
      for (const width of [280, 320, 365, 1140, 1280, 1440]) {
        await page.setViewportSize({ width, height: 800 });
        for (const pane of ["Участники", "Приглашения"]) {
          const switcher = page.getByRole("button", { name: pane, exact: true });
          await switcher.click();
          await switcher.and(page.locator('[aria-pressed="true"]')).waitFor();
          assert.deepEqual(await brokenWords(labels), [], `${pane} at ${width}px`);
          if (pane === "Приглашения") {
            const outOfRow = await page.locator(".team-gallery-sample .team-invite > summary").evaluateAll((rows) => rows.flatMap((row) => {
              const bounds = row.getBoundingClientRect();
              const icon = row.querySelector(".team-disclosure-icon").getBoundingClientRect();
              return icon.top >= bounds.top - 1 && icon.bottom <= bounds.bottom + 1 &&
                icon.left >= bounds.left - 1 && icon.right <= bounds.right + 1 ? [] : [row.closest(".team-widget").dataset.variant];
            }));
            assert.deepEqual(outOfRow, [], `Invitation disclosure icons at ${width}px`);
          }
        }
      }
    });
  });
}

test("keyboard keeps focus and scroll position in the pinned design picker", async () => {
  await withPage("firefox", { width: 320, height: 568 }, async (page) => {
    await page.goto(`${base}#79`);
    await page.getByRole("button", { name: "К виджету" }).click();
    const next = page.locator(".team-design-picker a:last-child");
    await next.press("Enter");
    await team(page).and(page.locator('[data-variant="80"]')).waitFor();
    await activeControlIsVisible(page, ".team-design-picker a:last-child");
    await choice(page).evaluate((control) => control.focus({ preventScroll: true }));
    const scroll = await page.evaluate(() => window.scrollY);
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    assert.ok(Math.abs(await page.evaluate(() => window.scrollY) - scroll) <= 1);
    await next.press("Enter");
    await team(page).and(page.locator('[data-variant="61"]')).waitFor();
    await activeControlIsVisible(page, ".team-design-picker a:last-child");
  });
});

test("keyboard reaches the panel from the bottom tabs and Back dismisses the demo dialog", async () => {
  await withPage("chromium", { width: 320, height: 568 }, async (page) => {
    await page.goto(`${base}#all`);
    await page.locator('.team-gallery-caption a[href="#78"]').click();
    await team(page).getByRole("tab", { name: /^Участники/ }).press("ArrowRight");
    await page.keyboard.press("Tab");
    await activeControlIsVisible(page, ".team-invite-action");
    await page.keyboard.press("Enter");
    await page.getByRole("dialog", { name: "Доступ к организации" }).waitFor();
    await page.goBack();
    await page.locator(".team-gallery-card").last().waitFor();
    assert.equal(await page.getByRole("dialog").count(), 0);
    await activeControlIsVisible(page, '.team-gallery a[href="#78"]');
  });
});

test("editing a role, revoking an invitation and resetting demo data leave visible focus", async () => {
  await withPage("chromium", { width: 320, height: 568 }, async (page) => {
    await page.goto(`${base}#69`);
    const danil = team(page).locator('summary[data-member="danil"]');
    await danil.press("Enter");
    await team(page).locator(".team-person[open]").getByRole("button", { name: "Изменить права" }).press("Enter");
    await page.getByRole("dialog").getByRole("combobox", { name: "Роль", exact: true }).selectOption("Администратор");
    await page.getByRole("dialog").getByRole("button", { name: "Сохранить", exact: true }).press("Enter");
    await activeControlIsVisible(page, 'summary[data-member="danil"]');
    await page.locator('[data-group="admin"] summary[data-member="danil"]').waitFor();
    await choose(page, 61);
    await team(page).getByRole("tab", { name: /^Приглашения/ }).click();
    await team(page).locator(".team-invite > summary").last().press("Enter");
    await team(page).getByRole("button", { name: "Отозвать приглашение" }).press("Enter");
    await page.getByRole("dialog").getByRole("button", { name: "Отозвать", exact: true }).press("Enter");
    await activeControlIsVisible(page, ".team-invite-action");
    assert.equal(await team(page).locator(".team-invite").count(), 2);
    await page.getByRole("button", { name: "Сбросить демоданные" }).press("Enter");
    await activeControlIsVisible(page, ".team-preview-toolbar :is(a, select)");
    assert.equal(await team(page).locator(".team-invite").count(), 3);
  });
});

test("success notice leaves the focused add-member button visible and clickable", async () => {
  await withPage("chromium", { width: 1440, height: 930 }, async (page) => {
    await page.goto(`${base}#77`);
    const invitations = team(page).locator(".team-section-disclosures > details").nth(1);
    await invitations.locator(":scope > summary").press("Enter");
    const add = team(page).getByRole("button", { name: "Добавить участника", exact: true });
    await add.press("Enter");
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Способ предоставления доступа" }).selectOption("add");
    await dialog.getByRole("textbox", { name: "Почта или ник" }).fill("@preview_test");
    await dialog.getByRole("button", { name: "Добавить участника", exact: true }).press("Enter");
    await team(page).getByText("@preview_test", { exact: true }).waitFor();
    await page.getByRole("status").filter({ hasText: "Участник добавлен" }).waitFor();
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await add.evaluate((button) => {
      const notice = document.querySelector(".preview-notice")?.getBoundingClientRect();
      if (!notice || button !== document.activeElement) return false;
      const rect = button.getBoundingClientRect();
      const overlaps = rect.right > notice.left && rect.left < notice.right && rect.bottom > notice.top && rect.top < notice.bottom;
      return !overlaps && button.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2));
    }), true);
  });
});

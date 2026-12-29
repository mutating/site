import { expect, test, type Locator, type Page } from "@playwright/test";

// Capture the entire surface before sampling. Cropping the screenshot to a
// single row can discard pixels Chromium needs to compute the backdrop.
async function brightness(surface: Locator, row?: number) {
  const png = await surface.screenshot({ scale: "css" });
  return surface.page().evaluate(async ({ url, row }) => {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const ctx = canvas.getContext("2d")!;
    ctx.drawImage(image, 0, 0);
    const pixels = row === undefined
      ? ctx.getImageData(10, 10, image.width - 20, image.height - 20).data
      : ctx.getImageData(image.width / 2 - 16, row < 0 ? image.height + row : row, 32, 1).data;
    const green = pixels.filter((_, i) => i % 4 === 1);
    return { min: Math.min(...green), max: Math.max(...green) };
  }, { url: `data:image/png;base64,${png.toString("base64")}`, row });
}

async function disabledButtons(page: Page) {
  await page.setViewportSize({ width: 1280, height: 700 });
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/.runtime/hugo/");
  await page.addStyleTag({ content: ".tmc-square-button { font: bold 20px Arial }" });
  const standalone = page.locator("main button.tmc-square-button:disabled");
  await standalone.evaluate(el => {
    document.documentElement.dataset.theme = "light";
    document.querySelector(".tmc-platform-link")!.replaceWith(el.cloneNode(true));
  });
  return { standalone, adjacent: page.locator("header button.tmc-square-button:disabled") };
}

// Sample a horizontal strip away from the label. Alternating black and white
// bands expose gaps in the blur even when the computed filter looks correct.
async function stripeContrast(surface: Locator, row: number) {
  const page = surface.page();
  await page.addStyleTag({ content: `body::before {
    content: ""; position: fixed; inset: 0; z-index: 1; pointer-events: none;
    background: repeating-linear-gradient(90deg, black 0 5px, white 5px 10px);
  }` });
  const { min, max } = await brightness(surface, row);
  return max - min;
}

/** Blur must reach the inner edge of the compact frame so scrolling text cannot flash through a one-pixel gap. */
test("compact header blurs the first row inside its border", async ({ page }) => {
  await page.setViewportSize({ width: 480, height: 700 });
  await page.goto("/.runtime/hugo/");
  expect(await stripeContrast(page.getByRole("banner"), 1)).toBeLessThan(5);
});

/** Each disabled control needs its own translucent blur, even when another button follows it. */
test("disabled header buttons keep separate partially blurred backgrounds", async ({ page }) => {
  const { adjacent } = await disabledButtons(page);
  await adjacent.evaluate(button => button.after(button.cloneNode(true)));
  await expect(adjacent).toHaveCount(2);
  // Consumers may replace their inline styles without changing the disabled state.
  await adjacent.first().evaluate(button => { button.style.cssText = "font-weight: bold"; });
  for (const button of await adjacent.all()) {
    const contrast = await stripeContrast(button, 14);
    expect(contrast).toBeGreaterThan(50);
    expect(contrast).toBeLessThan(100);
  }
});

/** The blur must scroll and fade with its group, never widening the page or leaving a patch behind. */
test("a scrollable button group clips its backgrounds", async ({ page }) => {
  const { adjacent } = await disabledButtons(page);
  await adjacent.evaluate(button => {
    const group = document.createElement("div");
    group.style.cssText = "display:flex; width:74px; gap:10px; overflow:auto";
    button.replaceWith(group);
    group.append(button, button.cloneNode(true));
  });
  const group = adjacent.first().locator("..");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(1280);
  await group.evaluate(el => { el.style.opacity = "0"; });
  expect(await stripeContrast(group, 14)).toBeGreaterThan(245);
});

/** Disabling a whole form must dim the button and keep its blur even when the fieldset is outside the header. */
test("the header follows disabled state inherited from a fieldset", async ({ page }) => {
  const { adjacent } = await disabledButtons(page);
  await adjacent.evaluate(button => {
    const shell = button.closest("header")!;
    const fieldset = document.createElement("fieldset");
    shell.before(fieldset);
    fieldset.append(shell);
    button.removeAttribute("disabled");
  });
  const button = page.locator("header button.tmc-square-button");
  expect(await stripeContrast(button, 14)).toBeLessThan(5);
  await page.locator("fieldset").evaluate(group => group.setAttribute("disabled", ""));
  await expect(button).toBeDisabled();
  const contrast = await stripeContrast(button, 14);
  expect(contrast).toBeGreaterThan(50);
  expect(contrast).toBeLessThan(100);
});

/** Disabled labels must stay dim even when their content supplies its own filters or opacity. */
test("disabled header labels stay dim beside icons and in forced colors", async ({ page }) => {
  const { standalone, adjacent } = await disabledButtons(page);
  for (const [forcedColors, label] of [
    ["none", "<svg></svg>OK"],
    ["none", '<span style="opacity:.2">OK</span>'],
    ["none", '<span style="filter:grayscale(1)">OK</span>'],
    ["none", '<span style="position:relative;z-index:2">OK</span>'],
    ["active", "OK"],
  ] as const) {
    await page.emulateMedia({ forcedColors });
    for (const control of [standalone, adjacent]) {
      await control.evaluate((el, html) => { el.innerHTML = html; }, label);
    }
    const reference = await brightness(standalone);
    const actual = await brightness(adjacent);
    expect(Math.abs(actual.min - reference.min), label).toBeLessThan(6);
  }
});

/** Text must stay visible when the sticky disabled control passes over a photo as dark as its own ink. */
test("disabled label remains legible above a contrasting page", async ({ page }) => {
  const { adjacent } = await disabledButtons(page);
  await page.addStyleTag({ content: `
    body::before { content: ""; position: fixed; inset: 0; z-index: 1; background: black }
  ` });
  await adjacent.evaluate(el => { el.textContent = "OK"; });
  const { min, max } = await brightness(adjacent);
  expect(max - min).toBeGreaterThan(75);
});

/** Open navigation must stay out of the page's blur pass so background animation cannot invalidate the links. */
test("open header navigation keeps its controls separate from the backdrop", async ({ page, isMobile }) => {
  await page.goto("/.runtime/hugo/nav-menu/");
  const menu = page.locator(isMobile ? ".tmc-mobile-menu" : ".tmc-nav .tmc-nav-menu");
  await menu.locator(":scope > summary").click();
  const panel = menu.locator(isMobile ? ":scope > nav" : ":scope > .tmc-nav-menu__panel");
  await expect(panel).toBeVisible();
  expect(await stripeContrast(panel, -5)).toBeGreaterThan(10);
});

/** The language list should only tint the page, even when the header has no navigation and the list opens on touch. */
test("language choices do not add a second blur below the header", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/.runtime/hugo/language-only/");
  const language = page.locator(".tmc-language-switcher");
  await language.locator("summary").press("Enter");
  const list = language.locator(".tmc-language-switcher__list");
  await expect(list).toBeVisible();
  expect(await stripeContrast(list, -5)).toBeGreaterThan(20);
});

/** When an adjacent action wraps below the menu toggle, it must not intercept taps intended for the language list. */
test("mobile navigation receives taps above a wrapped account link", async ({ page }) => {
  await page.setViewportSize({ width: 280, height: 640 });
  await page.goto("/.runtime/hugo/");
  await page.locator(".tmc-platform-link").evaluate(link => { link.textContent = "Long account name"; });
  // The viewport clamp shifts a wide menu over the wrapped link.
  await page.locator(".tmc-mobile-menu > nav").evaluate(nav => { nav.style.width = "100vw"; });
  await page.locator(".tmc-mobile-menu > summary").click();
  const language = page.locator(".tmc-language-switcher--mobile");
  await language.locator("summary").click();
  await expect(language).toHaveAttribute("open", "");
});

/** A wrapper around an adjacent menu must not change which background it samples when the header merges. */
test("compact adjacent controls keep the same tint inside wrappers", async ({ page }) => {
  await page.setViewportSize({ width: 480, height: 700 });
  await page.goto("/react.html?language-only");
  await page.evaluate(() => {
    const shell = document.querySelector("header")!;
    const wrapper = document.createElement("div");
    wrapper.append(document.querySelector(".tmc-dropdown")!);
    shell.append(wrapper, shell.querySelector(".tmc-language-switcher")!);
  });
  for (const trigger of [".tmc-dropdown > button", ".tmc-language-switcher > summary"]) {
    await page.locator("header").locator(trigger).press("Enter");
    const panel = page.locator("header :is(.tmc-dropdown-panel, .tmc-language-switcher__list):visible");
    await expect(panel).toBeVisible();
    expect(await stripeContrast(panel, -5)).toBeGreaterThan(10);
    await page.keyboard.press("Escape");
  }
});

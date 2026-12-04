import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const tokens = await readFile(resolve(import.meta.dirname, "../../packages/ui/src/styles/tokens.css"), "utf8");
const pagination = await readFile(resolve(import.meta.dirname, "../../packages/ui/src/styles/pagination.css"), "utf8");

const markup = `
  <nav class="tmc-pagination" aria-label="Test pagination">
    <a class="tmc-pagination__direction" href="/page/1/">← Newer</a>
    <div class="tmc-pagination__pages">
      <a class="tmc-pagination__page" href="/">1</a>
      <a class="tmc-pagination__page is-current" href="/page/2/" aria-current="page">2</a>
      <a class="tmc-pagination__page" href="/page/3/">3</a>
    </div>
    <a class="tmc-pagination__direction" href="/page/3/">Older →</a>
  </nav>
`;

async function loadStandalone(page: Page) {
  await page.setContent(
    `<!doctype html><html lang="en"><head><meta charset="utf-8"><style>${tokens}</style><style>${pagination}</style></head><body>${markup}</body></html>`,
    { waitUntil: "load" },
  );
  await page.waitForFunction(
    () => getComputedStyle(document.querySelector(".tmc-pagination__page")!).boxSizing === "border-box",
  );
}

test("standalone pagination keeps the documented geometry and link styles", async ({ page }) => {
  await loadStandalone(page);
  const metrics = await page.evaluate(() => {
    const link = document.querySelector(".tmc-pagination__page")!;
    const nav = document.querySelector(".tmc-pagination")!;
    const style = getComputedStyle(link);
    const box = link.getBoundingClientRect();
    return {
      width: box.width,
      height: box.height,
      color: style.color,
      navColor: getComputedStyle(nav).color,
      decoration: style.textDecorationLine,
    };
  });
  expect(metrics.width).toBe(42);
  expect(metrics.height).toBe(42);
  expect(metrics.color).toBe(metrics.navColor);
  expect(metrics.decoration).toBe("none");
});

test("standalone pagination honors reduced motion and the shared focus outline", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await loadStandalone(page);
  const duration = await page
    .locator(".tmc-pagination__page")
    .first()
    .evaluate((node) => parseFloat(getComputedStyle(node).transitionDuration));
  expect(duration).toBeLessThan(0.001);

  await page.keyboard.press("Tab");
  const link = page.locator(".tmc-pagination__page").first();
  await link.focus();
  expect(await link.evaluate((node) => node.matches(":focus-visible"))).toBe(true);
  const outline = await link.evaluate((node) => {
    const style = getComputedStyle(node);
    return { style: style.outlineStyle, width: style.outlineWidth, offset: style.outlineOffset };
  });
  expect(outline.style).toBe("solid");
  expect(outline.width).toBe("3px");
  expect(outline.offset).toBe("3px");
});

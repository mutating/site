import assert from 'node:assert/strict';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium, firefox, webkit } from 'playwright';

const dir = resolve(process.argv[2] || join(import.meta.dirname, 'dist'));
const url = pathToFileURL(join(dir, 'index.html')).href;

for (const engine of [chromium, webkit, firefox]) {
  const browser = await engine.launch();
  try {
    const page = await browser.newPage({ reducedMotion: 'reduce' });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
      if (request.url().startsWith('http')) errors.push(request.url());
    });
    page.setDefaultTimeout(5000);
    await page.goto(url);
    await page.evaluate(() => document.fonts.ready);
    const kinds = await page.locator('#tiles .pool-art').evaluateAll(layers => layers.map(el => el.dataset.kind));
    assert.equal(new Set(kinds).size, 10);
    const checkWidth = async width => {
      await page.setViewportSize({ width, height: 840 });
      await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))));
      const overflow = await page.evaluate(() => Math.max(
        document.documentElement.scrollWidth - innerWidth,
        ...Array.from(document.querySelectorAll('.controls > *, .tile, #calculator .pool-art'), item => {
          const rect = item.getBoundingClientRect();
          return Math.max(rect.right - innerWidth, -rect.left);
        }),
      ));
      assert.ok(overflow <= 1, `${width}px: horizontal overflow ${overflow}`);
    };
    for (const width of [320, 360, 390, 565, 566, 768, 901, 1280]) await checkWidth(width);
    await page.click('[data-count="7"]');
    assert.equal(await page.locator('#tiles span.is-lit').count(), 70);
    await page.locator('.tile').first().click();
    await page.waitForSelector('#calculator');
    assert.equal(await page.locator('[data-fee-total]').innerText(), '$4');
    for (const width of [320, 390, 768, 1280]) {
      await checkWidth(width);
      await page.click('#theme');
      const geometry = () => page.locator('#calculator .compute-ledger__seeds, #calculator p:last-child, .compute-receipt')
        .evaluateAll(elements => elements.map(el => el.getBoundingClientRect().toJSON()));
      const baseline = await geometry();
      for (const [i, kind] of kinds.entries()) {
        await page.selectOption('#variant', String(i));
        await page.waitForSelector(`#calculator [data-kind="${kind}"]`);
        const states = await page.evaluate(() => {
          const layer = document.querySelector('#calculator .pool-art');
          return [...document.querySelectorAll('[data-devices]')].map(button => {
            button.click();
            const active = layer.dataset.kind === 'branch' ? [layer] : [...layer.querySelectorAll('.is-lit')];
            const drawn = active.every(el => {
              const style = getComputedStyle(el);
              return el.clientWidth > 0 && style.visibility === 'visible' && style.backgroundImage !== 'none';
            });
            return [layer.dataset.quantity, layer.querySelectorAll('.is-lit').length,
                    document.querySelector('[data-fee-total]').textContent, drawn];
          });
        });
        assert.deepEqual(states, [['2', 2, '$0', true], ['7', 7, '$4', true], ['12', 12, '$7,50', true]]);
        assert.deepEqual(await geometry(), baseline, `${kind} shifted the calculator at ${width}px`);
      }
    }
    await page.keyboard.press('ArrowRight');
    await page.waitForSelector('#calculator [data-kind="desktop"]');
    await page.click('#prev');
    await page.waitForSelector('#calculator [data-kind="mark"]');
    await page.keyboard.press('Escape');
    await page.waitForSelector('#overview');
    assert.equal(await page.locator('#tiles span.is-lit').count(), 120);
    assert.deepEqual(errors, []);
    console.log(engine.name(), 'OK');
  } finally {
    await browser.close();
  }
}

// Run against the self-contained file rather than a dev server.
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
import { chromium, firefox, webkit } from 'playwright';

const url = pathToFileURL(resolve(process.argv[2] || import.meta.dirname + '/dist/index.html')).href;
for (const engine of [chromium, webkit, firefox]) {
  const browser = await engine.launch();
  const errors = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1366, height: 900 }, reducedMotion: 'reduce' });
    page.setDefaultTimeout(5600);
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => { if (/^https?:/.test(request.url())) errors.push(request.url()); });
    const checkWidth = async width => {
      await page.setViewportSize({width, height: 900});
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      assert.ok(extra <= 1, `${engine.name()} at ${width}px: ${extra}px overflow${await page.url()}`);
    };
    await page.goto(url);
    await page.evaluate(() => document.fonts.ready);
    const thumbs = page.locator('.cards img');
    assert.equal(await thumbs.count(), 80);
    const distinct = await thumbs.evaluateAll(async imgs => {
      await Promise.all(imgs.map(img => img.decode()));
      return new Set(imgs.map(img => img.src)).size;
    });
    assert.equal(distinct, 80);
    const cards = page.locator('.tile:visible');
    assert.equal(await cards.count(), 20);
    assert.equal(await cards.first().getAttribute('data-number'), '21');
    assert.equal(await cards.last().getAttribute('data-number'), '40');
    const sizes = [320,360,390,520,521,768,790,1024,1440];
    for (const width of sizes) {
      await checkWidth(width);
      assert.ok(await cards.evaluateAll(tiles => tiles.every(tile => {
        const inside = part => tile.querySelector(part).getBoundingClientRect();
        return inside('.legend').top >= inside('.pair').bottom && inside('.name').right < inside('.fave').left;
      })));
    }
    await cards.nth(12).locator('.fave').click();
    await page.click('#first');
    assert.equal(await cards.first().getAttribute('data-number'), '1');
    await cards.nth(2).locator('.fave').click();
    await page.click('#picks');
    assert.equal(await page.locator('.tile:visible').count(), 2);
    assert.deepEqual(await cards.evaluateAll(nodes => nodes.map(n => n.dataset.number)), ['3','33']);
    await cards.first().locator('.inspect').click();
    assert.equal(await page.inputValue('#choice'), '3');
    await page.click('#original');
    assert.ok(await page.isDisabled('#save'));
    await page.click('#original');
    await page.click('#theme');
    await page.click('#phone');
    assert.ok((await page.locator('#resources').boundingBox()).width <= 366);
    await page.click('#phone');
    for (const width of sizes) await checkWidth(width);
    await page.click('#zoom');
    assert.ok(await page.isVisible('#full'));
    await page.keyboard.press('Escape');
    await page.click('.refs summary');
    assert.equal(await page.locator('.refs img:visible').count(), 3);
    for (let i = 1; i <= 40; ++i) {
      await page.selectOption('#choice',String(i));
      assert.ok(await page.locator('#resources').evaluate(async (section,index) => {
        const images = [...section.querySelectorAll('img')];
        const tile = document.querySelector('[data-number="'+index+'"]');
        const [work, idle] = tile.querySelectorAll('img');
        await Promise.all(images.map(img => img.decode()));
        const desks = () => [...section.querySelectorAll('img')];
        const numbers = () => [...section.querySelectorAll('figcaption b')].map(el => el.textContent).join(',');
        const same = images[0].src === work.src && images[1].src === idle.src;
        section.querySelector('[data-demo-controls]').click();
        const back = desks()[0] === images[1] && numbers() === '4 ядра,1 ядро';
        section.querySelector('[data-demo-controls]').click();
        return same && back && desks()[0] === images[0] && numbers() === '1 ядро,4 ядра';
      },i));
    }
    await page.keyboard.press('ArrowRight');
    assert.equal(await page.inputValue('#choice'),'21');
    await page.keyboard.press('ArrowLeft');
    assert.equal(await page.inputValue('#choice'),'40');
    await page.keyboard.press('Escape');
    assert.ok(await page.isVisible('#gallery'));
    for (const id of [17, 31, 40]) {
      await page.goto(url+'#desk-'+id);
      await page.reload();
      assert.equal(await page.inputValue('#choice'), String(id));
      await page.keyboard.press('Escape');
      assert.equal(await cards.count(), 20);
      assert.ok(await page.locator('[data-number="'+id+'"]').isVisible());
    }
    assert.deepEqual(errors, []);
    console.log(engine.name(), '40 pairs, 80 distinct images, both states and all gallery controls passed');
  } finally {
    await browser.close();
  }
}

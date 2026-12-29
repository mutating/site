// Browser checks for the preview. No client application or external site needed.
import { chromium, webkit } from 'playwright';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const url = process.argv[2] || 'http://127.0.0.1:18376';
const engine = process.argv[3] === 'webkit' ? webkit : chromium;
const browser = await engine.launch();
const failures = [];
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  const el = (s) => page.locator(s);
  page.setDefaultTimeout(10500);
  page.on('pageerror', (error) => failures.push(error.message));
  page.on('response', (res) => {
    if (res.status() >= 400) failures.push(res.status() + ' ' + res.url());
  });
  const select = (value) => el('[data-select="' + value + '"]').click();
  const read = async (selector, expected) => {
    const text = (await el(selector).first().innerText()).replace(/\s+/g, ' ');
    assert.ok(text.includes(expected), page.url() + ' Expected ' + expected + ' in ' + text);
  };
  const checkImages = () =>
    page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(
        Array.from(document.querySelectorAll('.nd-live img,.id-grid img,.id-pair img'), (im) => {
          im.loading = 'eager';
          return im.decode();
        }),
      );
    });
  const overflow = async () =>
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
      page.url() + ' overflow',
    );
  for (let i = 61; i <= 80; i++) {
    await page.goto(url + '/idle/?v=' + i);
    await el('#control-title').waitFor();
    await checkImages();
    await overflow();
    await el('.nd-help').click();
    await el('.nd-modal[open]').waitFor();
    if (i % 2) await page.keyboard.press('Escape');
    else await el('.nd-modal form button').click();
    assert(!(await el('.nd-modal').isVisible()));
    const modes = () => el('.dc-tile').evaluateAll((tiles) => tiles.map((t) => t.dataset.mode));
    const first = await modes();
    if ([62, 67, 70].includes(i)) {
      await select(i === 70 ? 0 : 1);
      assert.deepEqual(await modes(), first.slice().reverse());
      await select(i === 70 ? 1 : 0);
      assert.deepEqual(await modes(), first);
    } else if (i === 71) {
      const input = el('.dc-type input');
      await input.fill('Слово');
      await input.press('ArrowLeft');
      await input.press('x');
      assert.equal(await input.inputValue(), 'Словxо');
      assert.equal(await el('.ds-art').getAttribute('data-typed'), 'true');
      await el('[data-clear]').click();
      assert.equal(await input.inputValue(), '');
      assert.equal(await el('.ds-art').getAttribute('data-typed'), 'false');
    } else if (i === 73) {
      await select(1);
      await read('.ds-art', '12,5%');
      await read('.ds-art', '50%');
      await select(0);
      await read('.ds-art', '4 ядра');
    } else if (i === 76) {
      await select(1);
      await read('.ds-art', '8 ГиБ');
      await read('.ds-art', '1 ГиБ');
      await select(0);
      await read('.ds-art', '4 ядра');
    } else if (i === 77) {
      assert.deepEqual(first, ['work', 'mixed']);
      await select(1);
      assert.deepEqual(await modes(), ['work', 'idle']);
      await read('.ds-art', 'По 4 ядра');
      await select(0);
    } else if (i === 78) {
      await el('.dc-clock input').fill('4');
      assert.deepEqual(await modes(), ['work', 'wait']);
      await read('.dc-tile:last-child', '1 ядро');
      await el('.dc-clock input').press('ArrowRight');
      await read('.dc-tile:last-child', '4 ядра');
      assert.deepEqual(await modes(), ['work', 'idle']);
    } else {
      await el('.dc-reverse').click();
      assert.deepEqual(await modes(), first.slice().reverse());
      await el('.dc-reverse').click();
      assert.deepEqual(await modes(), first);
    }
    await checkImages();
    await overflow();
  }
  console.log(engine.name(), '20 interactions, help dialogs and mobile layouts passed');
  await page.goto(url + '/idle/?view=blind');
  await checkImages();
  assert.equal(await el('article').count(), 20);
  await el('article a').first().click();
  for (let i = 61; i <= 80; i++) {
    await el('.nd-' + i + ' .ds-art').waitFor();
    assert.equal((await el('.nd-live').innerText()).trim(), '');
    await checkImages();
    await overflow();
    if (i < 80) await page.keyboard.press('ArrowRight');
  }
  await el('.id-reveal').click();
  await el('.nd-80 #control-title').waitFor();
  await el('.id-compare').click();
  await el('.id-pair').waitFor();
  await checkImages();
  await read('.id-pair', '№ 42');
  await page.keyboard.press('ArrowRight');
  await el('.id-pair a figcaption').filter({ hasText: '№ 61' }).waitFor();
  await el('.id-reveal').click();
  await el('.id-pair').waitFor();
  await checkImages();
  assert.ok((await el('.id-pair img').first().getAttribute('src')).includes('blind'));
  await el('.id-compare').click();
  await el('.nd-61.nd-blind').waitFor();
  await page.goto(url + '/idle/');
  await checkImages();
  await overflow();
  assert.equal(await el('article').count(), 20);
  for (const num of [62, 71]) await el('[data-heart="' + num + '"]').click();
  await el('.id-filter a[href*="view=saved"]').click();
  await el('#id-results article').first().waitFor();
  assert.equal(await el('article').count(), 2);
  await el('article a').first().click();
  await el('.nd-62').waitFor();
  await page.keyboard.press('ArrowRight');
  await el('.nd-71').waitFor();
  await page.keyboard.press('ArrowRight');
  await el('.nd-62').waitFor();
  for (const view of ['words', 'scores']) {
    await page.goto(url + '/idle/?view=' + view);
    assert.equal(await el('#id-results article, tbody tr').count(), 20);
    await overflow();
  }
  for (const [lang, theme, width] of [
    ['ru', 'light', 1370],
    ['en', 'dark', 390],
  ]) {
    await page.setViewportSize({ width, height: 880 });
    await page.goto(url + '/idle/?lang=' + lang + '&theme=' + theme);
    await checkImages();
    for (let i = 61; i <= 80; i++) {
      await page.goto(url + '/idle/?lang=' + lang + '&theme=' + theme + '&v=' + i);
      await el('.id-live').click();
      await el('#resources.nd-' + i + ' .nd-live').waitFor();
      await checkImages();
      assert.equal(await el('#control-title').count(), 1);
      assert.equal(await el('html').getAttribute('lang'), lang);
      assert.equal(await el('html').getAttribute('data-theme'), theme);
      const box = await el('#resources').boundingBox();
      assert(box.y > -2 && box.y < 240, 'position ' + box.y + ' ' + page.url());
      await overflow();
    }
    console.log(engine.name(), lang, '20 landing page links passed');
  }
  if (process.argv[4]) {
    await page.goto(pathToFileURL(process.argv[4]).href);
    await checkImages();
    assert.equal(await el('article').count(), 20);
    await el('article a').first().click();
    await el('.nd-61.nd-blind').waitFor();
    await el('.id-reveal').click();
    await el('#control-title').waitFor();
    await checkImages();
    await el('.dc-reverse').click();
    await read('.dc-tile:last-child', 'Вы вернулись');
    await el('a[data-dir="1"]').click();
    await el('.nd-62').waitFor();
    assert.equal(await el('.id-live').count(), 0);
    console.log(engine.name(), 'Offline file passed');
  }
  assert.deepEqual(failures, []);
} finally {
  await browser.close();
}

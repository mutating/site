// Browser checks for the preview. No client application or external site needed.
import { chromium, webkit } from 'playwright';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const url = process.argv[2] || 'http://127.0.0.1:18375';
const engine = process.argv[3] === 'webkit' ? webkit : chromium;
const browser = await engine.launch();
const failures = [];
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  const el = (s) => page.locator(s);
  page.setDefaultTimeout(6000);
  page.on('pageerror', (error) => failures.push(error.message));
  page.on('response', (res) => {
    if (res.status() >= 400) failures.push(res.status() + ' ' + res.url());
  });
  const click = (key, value) => el(`.nd-live [data-do="${key}"][data-val="${value}"]`).first().click();
  const read = async (selector, expected) => {
    const text = (await el(selector).first().innerText()).replace(/\s+/g, ' ');
    assert.ok(text.includes(expected), page.url() + ' Expected ' + expected + ' in ' + text);
  };
  const checkImages = () =>
    page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(
        Array.from(document.querySelectorAll('.nd-live img,.id-grid img'), (im) => {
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
  for (let i = 41; i <= 60; i++) {
    await page.goto(url + '/idle/?v=' + i);
    await el('#control-title').waitFor();
    await checkImages();
    await overflow();
    await el('.nd-help').click();
    await el('.nd-modal[open]').waitFor();
    if (i % 2) await page.keyboard.press('Escape');
    else await el('.nd-modal form button').click();
    assert(!(await el('.nd-modal').isVisible()));
    switch (i) {
      case 41:
      case 44:
      case 49:
        await click('strict', 1);
        await read('.ds-art', 'Новые задачи отключены');
        await click('strict', 0);
        await read('.ds-art', '1 ядро');
        break;
      case 42:
      case 43:
      case 50:
      case 55:
        await click('reverse', 1);
        await read('.ds-caption', i === 50 ? '5 минут блокировки' : 'После 5 минут простоя');
        await click('reverse', 0);
        await read('.ds-caption', i === 50 ? 'Экран разблокирован' : 'Вы работаете');
        break;
      case 45:
        await click('metric', 1);
        await read('.ds-pov', '1 ГиБ');
        assert.equal(await el('.ds-led i').count(), 32);
        break;
      case 46:
        await click('reverse', 1);
        await read('.ds-caption', '1 ядро');
        await click('reverse', 0);
        await read('.ds-caption', '4 ядра');
        break;
      case 47:
        await click('strict', 0);
        await read('.ds-day', '4 ядра');
        break;
      case 48:
        for (const k of [0, 2]) {
          await click('seat', k);
          await read('.ds-home[aria-pressed=true]', 'Принял задачу');
          assert.equal(await el('.ds-home[aria-pressed=true]').getAttribute('data-val'), String(k));
        }
        break;
      case 51:
      case 53:
        await el('[data-which=count]').fill(i === 51 ? '0' : '2');
        await read('.ds-caption', i === 51 ? 'Новые задачи отключены' : '2 ядра');
        break;
      case 52: {
        const input = el('.ds-type-test input');
        await input.fill('слово');
        await input.press('ArrowLeft');
        await input.press('x');
        assert.equal(await input.inputValue(), 'словxо');
        assert.equal(await el('.ds-type').getAttribute('data-writing'), '1');
        await click('typed', 0);
        assert.equal(await input.inputValue(), '');
        assert.equal(await el('.ds-type').getAttribute('data-writing'), '0');
        break;
      }
      case 54:
        await click('seat', 0);
        await read('.ds-where[aria-pressed=true]', 'Домашний ПК');
        await el('.ds-hop').click();
        await read('.ds-where[aria-pressed=true]', 'Офисный ПК');
        break;
      case 56:
        await click('preset', 2);
        assert.equal(await el('.ds-silicon i.on').count(), 9);
        break;
      case 57:
        await el('[data-which=away]').fill('3');
        await read('.ds-delay', 'Короткая пауза 1 ядро');
        await el('[data-which=away]').fill('7');
        await read('.ds-delay', '4 ядра');
        break;
      case 58:
        await click('grace', 1);
        await read('.ds-stop-case', 'Ещё до 5 минут');
        break;
      case 59:
        await click('detect', 1);
        await read('.ds-sensors', '5 минут блокировки');
        await click('detect', 2);
        await read('.ds-sensors', '5 минут ниже 20%');
        break;
      case 60:
        await click('phase', 2);
        await read('.ds-phase[aria-pressed=true]', 'Вы вернулись');
        await read('.ds-summary', 'Стоит сдвинуть мышь');
        break;
    }
    await checkImages();
    await overflow();
  }
  console.log(engine.name(), '20 interactions, help dialogs and mobile layouts passed');
  await page.goto(url + '/idle/?view=blind');
  await checkImages();
  assert.equal(await el('article').count(), 20);
  await el('article a').first().click();
  for (let i = 41; i <= 60; i++) {
    await el('.nd-' + i + ' .ds-art').waitFor();
    assert.equal((await el('.nd-live').innerText()).trim(), '');
    await checkImages();
    await overflow();
    if (i < 60) await page.keyboard.press('ArrowRight');
  }
  await el('.id-reveal').click();
  await el('.nd-60 #control-title').waitFor();
  await page.goto(url + '/idle/');
  await checkImages();
  await overflow();
  assert.equal(await el('article').count(), 20);
  for (const num of [42, 51]) await el('[data-heart="' + num + '"]').click();
  await el('.id-filter a[href*="view=saved"]').click();
  await el('#id-results article').first().waitFor();
  assert.equal(await el('article').count(), 2);
  await el('article a').first().click();
  await el('.nd-42').waitFor();
  await page.keyboard.press('ArrowRight');
  await el('.nd-51').waitFor();
  await page.keyboard.press('ArrowRight');
  await el('.nd-42').waitFor();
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
    for (let i = 41; i <= 60; i++) {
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
    await el('.nd-41.nd-blind').waitFor();
    await el('.id-reveal').click();
    await el('#control-title').waitFor();
    await checkImages();
    await click('strict', 1);
    await read('.ds-film', 'Новые задачи отключены');
    await el('a[data-dir="1"]').click();
    await el('.nd-42').waitFor();
    assert.equal(await el('.id-live').count(), 0);
    console.log(engine.name(), 'Offline file passed');
  }
  assert.deepEqual(failures, []);
} finally {
  await browser.close();
}

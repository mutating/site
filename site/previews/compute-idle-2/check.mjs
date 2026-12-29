// Browser checks for the preview. No client application or external site needed.
import { chromium, webkit } from 'playwright';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const url = process.argv[2] || 'http://127.0.0.1:18374';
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
  const click = (key, value) => el(`.nd-live [data-prop="${key}"][data-val="${value}"]`).click();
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
  for (let i = 21; i <= 40; i++) {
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
      case 21:
        await click('idleOnly', 1);
        await read('.nd-die', 'Без новых задач');
        await click('idleOnly', 0);
        await read('.nd-die', 'До 1 ядра');
        break;
      case 22:
        await click('here', 1);
        await read('.nd-click span', 'Лимит снижен');
        break;
      case 23:
        await click('idleOnly', 0);
        await read('.nd-computers b', 'До 1 ядра');
        break;
      case 24:
        await click('profile', 3);
        assert.equal(await el('.nd-spec-compare .nd-on').count(), 17);
        break;
      case 25:
        await click('metric', 1);
        await read('.nd-band:last-of-type, .nd-band b', '1 ГиБ');
        break;
      case 26: {
        const field = el('textarea');
        await field.fill('Первая строка');
        await page.keyboard.press('ArrowLeft');
        await page.keyboard.press('x');
        await read('.nd-editor-budget b', 'До 1 ядра');
        assert.equal(await field.inputValue(), 'Первая строкxа');
        await click('typed', 0);
        await read('.nd-editor-budget b', 'До 4 ядер');
        assert.equal(await field.inputValue(), '');
        break;
      }
      case 27:
        await click('need', 1);
        assert.equal(await el('.nd-fits').count(), 2);
        for (let v = 2; v <= 5; v++) await click('need', v);
        assert.equal(await el('.nd-fits').count(), 0);
        break;
      case 28:
        await click('lock', 1);
        await read('.nd-padlock b', 'Задачи разрешены');
        await click('lock', 0);
        await read('.nd-padlock b', 'Новые задачи не запускаются');
        break;
      case 29:
        await read('.nd-metric strong', 'До 1 ядра');
        await click('elapsed', 2);
        await read('.nd-metric strong', 'До 4 ядер');
        break;
      case 30:
        await click('activeCPU', 0);
        await read('.nd-tuner', 'Нулевой лимит');
        await click('idleRAM', 9);
        await click('default', 1);
        await read('.nd-tuner', '8 ГиБ');
        break;
      case 31:
        await click('place', 4);
        await read('.nd-desk[aria-pressed=true]', 'ПК 5');
        await read('.nd-desk[aria-pressed=true]', 'До 1 ядра');
        break;
      case 32:
        await click('seat', 2);
        await click('sent', 1);
        await read('.nd-candidate[aria-pressed=true]', 'Тесты запущены');
        await click('seat', 0);
        await read('.nd-candidate[aria-pressed=true]', 'Готов принять');
        break;
      case 33:
        await click('example', 0);
        assert.equal(await el('.nd-has').count(), 4);
        break;
      case 34:
        await el('[data-range=load]').fill('19');
        await read('.nd-load .nd-kv', 'До 4 ядер');
        await el('[data-range=load]').press('ArrowRight');
        await read('.nd-load .nd-kv', 'До 1 ядра');
        break;
      case 35:
        await click('signal', 0);
        await read('.nd-readtest', 'Лимит повышается');
        break;
      case 36:
        await click('finish', 1);
        await read('.nd-outcomes', 'Ещё до 5 минут');
        await click('finish', 2);
        await read('.nd-outcomes', 'До завершения');
        break;
      case 37:
        await click('submit', 1);
        await read('.nd-notice', 'Нужно подождать');
        break;
      case 38:
        await click('memory', 1);
        await read('.nd-stick strong', '8 ГиБ');
        break;
      case 39:
        await click('method', 1);
        await read('.nd-transfer', '5 минут блокировки');
        await click('method', 2);
        await read('.nd-transfer', '5 минут ниже 20%');
        break;
      case 40:
        await click('faq', 1);
        await read('.nd-scenarios p:visible', 'половины ядер');
        await click('faq', 2);
        await read('.nd-scenarios p:visible', 'движении мыши');
        break;
    }
    await checkImages();
    await overflow();
  }
  console.log(engine.name(), '20 interactions, help dialogs and mobile layouts passed');
  await page.goto(url + '/idle/');
  await checkImages();
  await overflow();
  assert.equal(await el('article').count(), 20);
  for (const num of [22, 31]) await el('[data-heart="' + num + '"]').click();
  await el('.id-filter a[href*="view=saved"]').click();
  await el('#id-results article').first().waitFor();
  assert.equal(await el('article').count(), 2);
  await el('article a').first().click();
  await el('.nd-22').waitFor();
  await page.keyboard.press('ArrowRight');
  await el('.nd-31').waitFor();
  await page.keyboard.press('ArrowRight');
  await el('.nd-22').waitFor();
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
    for (let i = 21; i <= 40; i++) {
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
    await el('.nd-21').waitFor();
    await checkImages();
    await click('idleOnly', 1);
    await read('.nd-die', 'Без новых задач');
    await el('a[data-dir="1"]').click();
    await el('.nd-22').waitFor();
    assert.equal(await el('.id-live').count(), 0);
    console.log(engine.name(), 'Offline file passed');
  }
  assert.deepEqual(failures, []);
} finally {
  await browser.close();
}

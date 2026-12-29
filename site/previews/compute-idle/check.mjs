// Browser smoke test of the local gallery. Usage: node check.mjs [url] [chromium|webkit]
import { chromium, webkit } from 'playwright';
import assert from 'node:assert/strict';
const url = process.argv[2] || 'http://127.0.0.1:18373';
const engine = process.argv[3] === 'webkit' ? webkit : chromium;
const browser = await engine.launch();
const failures = [];
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
  page.setDefaultTimeout(5000);
  page.on('pageerror', (err) => failures.push(err.message));
  const el = (s) => page.locator(s);
  const set = (key, n) =>
    el(`.ix-stage [data-set="${key}"]${n == null ? '' : '[data-n="' + n + '"]'}`)
      .first()
      .click();
  async function change(key, value) {
    const r = el('[data-range="' + key + '"]');
    if (await r.evaluate((e) => e.tagName === 'SELECT')) await r.selectOption(String(value));
    else await r.fill(String(value));
    assert.equal(await r.inputValue(), String(value));
  }
  async function has(text) {
    const str = await el('.ix-stage').innerText();
    assert(str.includes(text), JSON.stringify({ expect: text, actual: str }));
  }
  for (let i = 1; i <= 20; i++) {
    await page.goto(url + '/idle/?v=' + i);
    assert.equal(await el('#control-title').count(), 1);
    const g = el('.ix-guide');
    await el('.ix-help').click();
    await g.waitFor();
    for (let j = 0; j < 4; j++) {
      await el('[data-method="' + j + '"]').click();
      assert.equal(await el('.ix-methods [aria-pressed=true]').count(), 1);
    }
    assert((await el('.ix-explain').textContent()).includes('20%'));
    await el('.ix-guide form button').click();
    assert(!(await g.isVisible()));
    switch (i) {
      case 1:
        await set('stage', 2);
        await has('движение мыши');
        await set('stage', 0);
        await has('печатаете');
        break;
      case 2:
        await el('.ix-space').focus();
        await page.keyboard.press('Space');
        await has('До 1 ядра');
        await set('busy');
        await has('Без новых задач');
        break;
      case 3:
        await set('away');
        await change('busy', 0);
        await has('Без новых задач');
        break;
      case 4:
        await set('device', 1);
        await set('busy');
        await has('Без новых задач');
        await set('device', 3);
        assert.equal(await el('.ix-host [class="is-lit"]').count(), 12);
        break;
      case 5:
        await set('busy');
        await has('новых задач');
        break;
      case 6:
        await change('pause', 3);
        await has('Всё время');
        await change('wait', 1);
        await has('2 мин с повышенным');
        break;
      case 7:
        await change('idle', 6);
        await has('До 6 ядер');
        await change('mode', 3);
        await has('20%');
        await set('away', 0);
        await change('busy', 0);
        await has('Без новых задач');
        break;
      case 8:
        await change('wait', 10);
        await set('away');
        await set('busy');
        await has('Без новых задач');
        await set('away');
        await has('10 мин');
        break;
      case 9:
        await set('idle', 7);
        await has('До 7 ядер');
        await set('busy', 0);
        await has('Без новых задач');
        await set('reset');
        await has('До 1 ядра');
        break;
      case 10:
        await change('pause', 3);
        assert.equal(await el('.ix-ring b').textContent(), '0 мин');
        await change('wait', 2);
        assert.equal(await el('.ix-ring b').textContent(), '1 мин');
        break;
      case 11:
        await set('method', 3);
        await has('До 1 ядра');
        await set('method', 0);
        await has('До 4 ядер');
        break;
      case 12:
        await set('compared', 1);
        await has('До 1 ядра');
        await set('scene', 2);
        await has('До 4 ядер');
        break;
      case 13:
        await set('busy');
        assert.equal(
          await el('.ix-film strong')
            .allTextContents()
            .then((a) => a.filter((x) => x === 'Без новых задач').length),
          2,
        );
        break;
      case 14:
        await change('time', 1);
        await has('До 12 ядер');
        await change('time', 13);
        await set('busy');
        await has('До 8 ядер');
        break;
      case 15:
        await set('finish', 1);
        await has('12:15');
        await set('finish', 2);
        await has('12:18');
        break;
      case 16:
        await change('idle', 8);
        await has('До 8 ядер');
        await set('away', 0);
        await change('busy', 2);
        await has('До 2 ядер');
        break;
      case 17:
        await set('scene', 1);
        await has('До 1 ядра');
        await set('protect');
        await has('До 4 ядер');
        await set('scene', 2);
        await has('До 4 ядер');
        break;
      case 18:
        await set('card');
        assert.equal(await el('.ix-ticket[data-place="0"] strong').textContent(), 'До 4 ядер');
        await set('card');
        await set('busy');
        assert.equal(await el('.ix-ticket[data-place="0"] strong').textContent(), 'Без новых задач');
        break;
      case 19:
        await set('away');
        await change('busy', 2);
        assert.equal(await el('.ix-cells i.inside').count(), 2);
        await change('busy', 0);
        await has('0 ядер');
        break;
      case 20:
        await set('room', 1);
        assert.equal(await el('.ix-side[aria-pressed=true]').count(), 1);
        await set('room', 2);
        assert.equal(await el('.ix-side[aria-pressed=true]').count(), 0);
        break;
    }
    const width = await page.evaluate(() => document.getElementById('resources').getBoundingClientRect().width);
    assert(width <= 390);
    console.log('OK', i);
  }
  await el('[data-star]').click();
  await page.goto(url + '/idle/?view=saved');
  assert.equal(await el('.id-grid article').count(), 1);
  await el('.id-grid a').click();
  await el('.id-tools a[href*="/products/compute/"]').click();
  await el('.ix-20').waitFor();
  await el('.id-dock [aria-label="Следующий"]').click();
  await el('.ix-1').waitFor();
  await el('.id-dock a').last().click();
  await el('.id-tools').waitFor();
  await page.goto(url + '/idle/?view=rank');
  assert.equal(await el('tbody tr').count(), 24);
  assert.equal(await el('tbody a').count(), 20);
  assert.deepEqual(failures, []);
  console.log('PASS', engine.name());
} finally {
  await browser.close();
}

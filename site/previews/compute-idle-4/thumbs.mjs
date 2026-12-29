// Capture each prototype in both languages and themes. The website build does not use these images.
import { chromium } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
const out = join(process.argv[2], 'idle/thumbs');
const base = process.argv[3] || 'http://127.0.0.1:18376';
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
try {
  const p = await browser.newPage({ viewport: { width: 1480, height: 1060 }, reducedMotion: 'reduce' });
  const devtools = await p.context().newCDPSession(p);
  for (const lang of ['blind', 'ru', 'en'])
    for (const theme of ['light', 'dark']) {
      for (let i = 61; i <= 80; i++) {
        const blind = lang === 'blind';
        await p.goto(`${base}/idle/?v=${i}&lang=${lang}&theme=${theme}${blind ? '&view=blind' : ''}`);
        await p.locator('.ds-art').waitFor();
        await p.evaluate(async (blind) => {
          const nav = document.getElementById('id-nav');
          nav.hidden = true;
          const frame = document.querySelector('#resources');
          frame.style.width = '1320px';
          frame.style.padding = '0';
          frame.style.maxWidth = 'none';
          frame.style.display = 'grid';
          frame.style.alignContent = 'center';
          frame.style.minHeight = '840px';
          window.scrollTo({ top: 0, behavior: 'instant' });
          await document.fonts.ready;
          await Promise.all(Array.from(frame.querySelectorAll('img'), (im) => im.decode()));
          if (blind && frame.innerText.trim()) throw Error('Unexpected text: ' + frame.innerText);
        }, blind);
        const height = Math.ceil((await p.locator('#resources').boundingBox()).height);
        if (height > 840) throw Error('Height for ' + lang + ' ' + i + ' is ' + height);
        // Trim wide outside margins around the standalone artwork.
        const area = await p.locator('.ds-art').boundingBox();
        if (
          blind &&
          (Math.abs(area.x + area.width / 2 - 740) > 2 ||
            Math.abs(area.y + area.height / 2 - 420) > 2 ||
            area.width < 900)
        )
          throw Error('Off-center art for #' + i + ' ' + JSON.stringify(area));
        const ratio = 2.04;
        const width = Math.min(1480, Math.max(area.width + 68, (area.height + 50) * ratio));
        const result = await devtools.send('Page.captureScreenshot', {
          format: 'webp',
          quality: 91,
          clip: blind
            ? {
                x: (1480 - width) / 2,
                y: (840 - width / ratio) / 2,
                width,
                height: width / ratio,
                scale: 1184 / width,
              }
            : { x: 0, y: 0, width: 1480, height: 840, scale: 0.8 },
        });
        writeFileSync(join(out, `${lang}-${theme}-${i}.webp`), Buffer.from(result.data, 'base64'));
      }
      console.log('20 previews', lang, theme);
    }
} finally {
  await browser.close();
}

// Capture each prototype in both languages and themes. The website build does not use these images.
import { chromium } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
const out = join(process.argv[2], 'idle/thumbs');
const base = process.argv[3] || 'http://127.0.0.1:18373';
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
try {
  const p = await browser.newPage({ viewport: { width: 1480, height: 1060 }, reducedMotion: 'reduce' });
  const devtools = await p.context().newCDPSession(p);
  for (const lang of ['ru', 'en'])
    for (const theme of ['light', 'dark']) {
      for (let i = 1; i <= 20; i++) {
        await p.goto(`${base}/idle/?v=${i}&lang=${lang}&theme=${theme}`);
        await p.locator('.ix-stage h2').waitFor();
        await p.evaluate(async () => {
          const nav = document.getElementById('id-nav');
          nav.hidden = true;
          const frame = document.querySelector('#resources');
          frame.style.width = '1320px';
          frame.style.padding = '0';
          frame.style.display = 'grid';
          frame.style.alignContent = 'center';
          frame.style.minHeight = '840px';
          window.scrollTo({ top: 0, behavior: 'instant' });
          await document.fonts.ready;
          await Promise.all(Array.from(frame.querySelectorAll('img'), (im) => im.decode()));
        });
        const height = Math.ceil((await p.locator('#resources').boundingBox()).height);
        if (height > 840) throw Error('Height for ' + lang + ' ' + i + ' is ' + height);
        const result = await devtools.send('Page.captureScreenshot', {
          format: 'webp',
          quality: 91,
          clip: { x: 0, y: 0, width: 1480, height: 840, scale: 0.8 },
        });
        writeFileSync(join(out, `${lang}-${theme}-${i}.webp`), Buffer.from(result.data, 'base64'));
      }
      console.log('20 previews', lang, theme);
    }
} finally {
  await browser.close();
}

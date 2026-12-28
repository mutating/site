// Review thumbnails from a local build. node studio/shots.mjs [--mobile] <preview directory>
import {designs} from '../designs.mjs';
import {createRequire} from 'node:module';
const {chromium}=createRequire(process.cwd()+'/package.json')('playwright');
import {execFileSync} from 'node:child_process';
import {mkdirSync} from 'node:fs';
import {join} from 'node:path';
const args=process.argv.slice(2),out=args.pop();
const mobile=args.includes('--mobile');
const browser=await chromium.launch();
const only=args.filter(n=>+n);
const base=process.env.FLOW_URL||'http://127.0.0.1:18372/flow/';
const tiles=join(out,'mini');
const tmp='/tmp/mcflow-3d';
mkdirSync(tiles,{recursive:true});mkdirSync(tmp,{recursive:true});
try{
 for(const mode of (args.includes('--both')?['dark','light']:[args.includes('--light')?'light':'dark'])){
  const page=await browser.newPage({viewport:mobile?{width:390,height:750}:{width:1395,height:900},deviceScaleFactor:mobile?1:0.66666667,locale:'ru-RU',reducedMotion:'reduce'});
  page.on('pageerror',e=>console.log('page error',e.message));page.on('response',r=>{if(r.status()>399)console.log(r.status(),r.url())});
  for(let i=1;i<=designs.length;i++){
    if(only.length&&!only.map(Number).includes(i))continue;
    const n=String(i).padStart(2,'0');
    await page.goto(base+n+'.html?theme='+mode);
    const size=await page.evaluate(async()=>{
      await document.fonts.ready;
      await Promise.all([...document.images].map(i=>i.decode()));
      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      const flow=document.querySelector('.f-flow');
      return {w:document.documentElement.scrollWidth,h:document.documentElement.scrollHeight,box:Math.round(flow.getBoundingClientRect().height)};
    });
    console.log(mode,n,JSON.stringify(size));
    const fname=mode+'-'+n;
    const tmpfile=join(tmp,(mobile?'m-':'')+fname+'.png');
    await page.screenshot({path:tmpfile,fullPage:true,animations:'disabled'});
    if(!mobile)execFileSync('cwebp',['-quiet','-q','89',tmpfile,'-o',join(tiles,fname+'.webp')]);
  }
  await page.close();
 }
}finally{await browser.close()}

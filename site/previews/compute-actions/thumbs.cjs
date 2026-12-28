// node thumbs.cjs http://127.0.0.1:18372/actions/ <gallery directory> [first] [last]
const {chromium}=require('playwright');
const {join}=require('node:path');
const {mkdirSync,mkdtempSync,unlinkSync,rmdirSync}=require('node:fs');
const {execFileSync}=require('node:child_process');
const {tmpdir}=require('node:os');
const [url,out,first=1,last=10,pool='personal']=process.argv.slice(2);
const dir=join(out,'thumb'),work=mkdtempSync(join(tmpdir(),'actions-previews-'));
mkdirSync(dir,{recursive:true});
(async()=>{
 const b=await chromium.launch();
 try{
  await Promise.all(['ru','en'].map(async lang=>{
    const p=await b.newPage({viewport:{width:1400,height:1420},deviceScaleFactor:1.48,reducedMotion:'reduce'});
    p.setDefaultTimeout(30000);
    p.on('pageerror',e=>console.error('page',e.message));
    p.on('response',r=>{if(r.status()>=400)console.error(r.url(),r.status())});
    for(let i=Number(first);i<=Number(last);i++){
     const slug=lang+'-'+String(i).padStart(2,'0');
     await p.goto(url+slug+'.html');
     if(pool==='org')await p.locator('[data-mode=pool][data-value=org]').first().evaluate(button=>button.click());
     await p.addStyleTag({content:'.compute-network__panel{border-radius:0}'});
     await p.evaluate(async()=>{
      await document.fonts.ready;
      await Promise.all([...document.querySelectorAll('.ac img')].map(i=>i.decode()));
      await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
     });
     const box=p.locator('.ac'),png=join(work,slug+'.png');
     const h=await box.evaluate(e=>e.offsetHeight);
     console.log(slug,h);
     await box.screenshot({path:png,animations:'disabled'});
     execFileSync('cwebp',['-quiet','-q','94','-m','4','-sharp_yuv',png,'-o',join(dir,(pool==='org'?'org-':'')+slug+'.webp')]);unlinkSync(png);
    }
  }));
  rmdirSync(work);
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

// node thumbs.cjs <local gallery URL> <output directory> [first] [last]
const {chromium}=require('playwright');
const {join}=require('node:path');
const {mkdirSync}=require('node:fs');
const url=process.argv[2],out=join(process.argv[3],'thumb');
const first=Number(process.argv[4]||1),last=Number(process.argv[5]||20);
mkdirSync(out,{recursive:true});
(async()=>{
  const browser=await chromium.launch();
  let count=0;
  try{
    const page=await browser.newPage({viewport:{width:1280,height:1400},deviceScaleFactor:1.8,reducedMotion:'reduce'});
    for(const width of [390,1280]){
      await page.setViewportSize({width,height:1400});
      for(const lang of ['en','ru'])for(let i=first;i<=last;i++){
        const n=String(i).padStart(2,'0'),name=lang+'-'+width+'-'+n;
        await page.goto(url+lang+'-'+n+'.html',{waitUntil:'load'});
        await page.addStyleTag({content:'.compute-network__panel{border-radius:0}.s-route i:before{animation:none!important}'});
        await page.evaluate(async()=>{
          await document.fonts.ready;
          await Promise.all([...document.querySelectorAll('#network-python img')].map(el=>el.decode()));
          await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
        });
        const card=page.locator('#network-python');
        if(!await card.isVisible())throw Error(name+' did not open');
        const snap=async suffix=>{
          await card.screenshot({type:'jpeg',quality:95,path:join(out,name+suffix+'.jpg'),animations:'disabled'});
          count++;
        };
        await snap('');
        if(i>10){
          await card.locator('[data-place="local"]').click();
          await snap('-local');
        }
      }
    }
    console.log(count+' previews in '+out);
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

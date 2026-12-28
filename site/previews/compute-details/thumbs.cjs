// NODE_PATH=<path-to-node_modules> node thumbs.cjs <local gallery URL> <output>
const {chromium}=require('playwright');
const {join}=require('node:path'),fs=require('node:fs');
const url=process.argv[2],out=join(process.argv[3],'thumb');
fs.mkdirSync(out,{recursive:true});
(async()=>{
  const b=await chromium.launch();
  try{
    const tasks=[];
    for(const theme of ['dark','light'])for(const topic of ['ci','python','pytest'])for(let n=1;n<=10;n++)tasks.push([theme,topic,String(n).padStart(2,'0')]);
    await Promise.all([1,2,3].map(async()=>{
      const p=await b.newPage({viewport:{width:1360,height:1990},deviceScaleFactor:.76,reducedMotion:'reduce'});
      p.on('pageerror',e=>console.error(e));
      while(tasks.length){
        const [theme,topic,n]=tasks.shift();
        const name=theme+'-'+n+'-'+topic;
        await p.goto(url+n+'.html?theme='+theme+'&open='+topic+'&thumb=1',{waitUntil:'load'});
        await p.evaluate(async()=>{await document.fonts.ready; await Promise.all([...document.querySelectorAll('#network img')].map(el=>el.decode()));await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))});
        const section=p.locator('#network');
        if(await section.getAttribute('data-open')!==topic)throw Error('Missing detail '+name);
        const box=await ([3,5,8,9].includes(+n)?p.locator('.e-detail'):section).boundingBox();
        const clip={x:0,y:Math.max(0,box.y-16),width:1360,height:Math.ceil(box.height)+32};
        await p.screenshot({type:'jpeg',quality:90,path:join(out,name+'.jpg'),clip,animations:'disabled'});
      }
    }));
    console.log(tasks.length+' remaining · '+out);
  }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

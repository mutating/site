import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
const {chromium,webkit} = createRequire(process.cwd()+'/package.json')('playwright');
const base=process.env.FLOW_URL||'http://127.0.0.1:18372/flow/';
const engine=process.argv.includes('--webkit')?webkit:chromium;
const browser=await engine.launch();
const issues=[];
const p=await browser.newPage({locale:'ru-RU',viewport:{width:1440,height:920},reducedMotion:'reduce'});
p.setDefaultTimeout(4500);
p.on('pageerror',e=>issues.push(e.message));
p.on('response',r=>{if(r.status()>399)issues.push([r.status(),r.url()])});
const results=[];
const $=s=>p.locator(s);
try {
  for(let i=1;i<=60;i++){
    const n=String(i).padStart(2,'0');
    await p.goto(base+n+'.html?theme=dark');
    await p.evaluate(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(el=>el.decode()))});
    for(const width of [320,390,480,530,610,735,754,768,850,902,998,960,1120,1280,1440,1920]){
      await p.setViewportSize({width,height:900});
      const errors=await p.evaluate(()=>{
        const main=document.querySelector('.f-flow'),errs=[];
        if(document.documentElement.scrollWidth>innerWidth+1)errs.push('document x overflow');
        const walker=document.createTreeWalker(main,NodeFilter.SHOW_TEXT);
        while(walker.nextNode()){
          const node=walker.currentNode;
          if(!node.textContent.trim()||node.parentElement.closest('svg,[hidden]'))continue;
          const range=document.createRange();
          range.selectNodeContents(node);
          for(const r of range.getClientRects()){
            if(r.width&&r.height&&(r.left<-1||r.right>innerWidth+1||r.bottom>main.getBoundingClientRect().bottom+2))
              errs.push([node.textContent.trim().slice(0,22),r.left|0,r.right|0,r.bottom|0,main.getBoundingClientRect().bottom|0]);
          }
        }
        return errs;
      });
      if(errors.length)issues.push([i,width,errors.slice(0,3)]);
    }
    await p.setViewportSize({width:390,height:844});
    if([1,2,4,9].includes(i)){
      for(const j of [1,2,0]){
        const btn=$('[data-source="'+j+'"]');
        await btn.click();
        assert.equal(await btn.getAttribute('aria-pressed'),'true');
        if(i===1)assert((await $('[data-explain]').textContent()).length>40);
        if(i===2)assert.equal(await $('.f-host.is-target').count(),j===2?2:1);
        if(i===4){await $('[data-execute]').click();await $('.f-process .done').waitFor()}
        if(i===9)assert.equal(await $('[data-channel]').innerText().then(s=>s.toLowerCase()),['github actions','python','pytest'][j]);
      }
    }
    if(i===3||i===10){
      const count=i===3?3:4;
      for(let j=1;j<=count;j++){
        await $(i===3?'[data-advance]':'[data-story]').click();
        const key=i===3?'data-step':'data-scene';
        assert.equal(await $('['+key+']').getAttribute(key),String(j%count));
      }
    }
    if(i===5) {await $('[data-cycle]').click();assert((await $('[data-cycle]').innerText()).includes('Python'))}
    if(i===6){
      for(let j=0;j<2;j++)await $('[data-more]').click();
      assert(await $('[data-more]').isDisabled());assert.equal(await $('[data-sat]:not(.off)').count(),6);
      for(let j=0;j<5;j++)await $('[data-less]').click();
      assert(await $('[data-less]').isDisabled());assert.equal(await $('[data-sat]:not(.off)').count(),1);
    }
    if(i===9){
      const knob=$('[data-knob]');await knob.click();assert.equal(await $('[data-source="1"]').getAttribute('aria-pressed'),'true');
      const box=await knob.boundingBox();
      await p.mouse.move(box.x+box.width*.5,box.y+box.height*.15);await p.mouse.down();await p.mouse.move(box.x+box.width*.93,box.y+box.height*.5,{steps:8});await p.mouse.up();
      assert.equal(await $('[data-source="2"]').getAttribute('aria-pressed'),'true');
    }
    if([11,13,14].includes(i)){
      for(const j of i===11?[1,2,0]:[1,0]){
        const btn=$('[data-via="'+j+'"]');
        await btn.click();
        assert.equal(await btn.getAttribute('aria-pressed'),'true');
        if(i===11)assert((await $('[data-action]').textContent()).includes(['собирает','обрабатывает','запускает'][j]));
        if(i===13)assert.deepEqual(await $('[data-load]').allTextContents(),Array(2).fill(j?'Расчёт':'Сборка'));
        if(i===14){
          await $('[data-pc="1"]').click();
          assert(await $('[data-send]').isDisabled());
          await $('[data-pc="0"]').click();
          assert((await $('[data-total]').textContent()).startsWith('0 '));
          await $('[data-pc="2"]').click();
          assert((await $('[data-chosen]').textContent()).startsWith('Mac mini'));
          await $('[data-send]').click();await p.getByText(/Готово · свободен/).waitFor();
          for(const k of [0,1,2])await $('[data-pc="'+k+'"]').click();
        }
      }
    }
    if(i===15)for(const j of [1,2,3,4]){
      await $('[data-nodes="'+j+'"]').click();
      assert.equal(await $('.x-testrow').count(),j);
      assert.equal(await $('.x-testrow').first().locator('span').count(),12/j);
      assert.deepEqual(await $('.x-testrow span').allTextContents(),Array.from({length:12},(_,a)=>String(a+1)));
    }
    if(i===16){
      await $('[data-sit="1"]').click();
      assert((await $('.x-pal').first().innerText()).includes('Беру сборку'));
    }
    if(i===17){
      for(const phase of [0,1,2]){
        await $('[data-phase="'+phase+'"]').click();assert.equal(await $('[data-vm]').getAttribute('data-at'),String(phase));
      }
      await $('[data-replay]').click();assert.equal(await $('[data-vm]').getAttribute('data-at'),'0');
      await $('[data-replay]').click();
    }
    if(i===20){
      for(const j of [1,2,0]){
        await $('[data-case="'+j+'"]').click();
        assert.equal(await $('.x-active').count(),j===2?2:1);
        assert((await $('[data-verdict]').textContent()).includes(['GitHub','скрипту','pytest'][j]));
      }
    }
    if([23,24,25,26].includes(i))for(const k of [1,2,0]){
      const key=$('[data-jobtype="'+k+'"]');
      await key.click();assert.equal(await key.getAttribute('aria-pressed'),'true');
      assert((await $('[data-feedback]').innerText()).includes(['GitHub','Mac mini','pytest'][k]));
      if(i===24||i===25)assert.equal(await $('.lit').count(),k===2?2:1);
    }
    if(i===28)for(const k of [2,1,0]){
      await $('[data-kit="'+k+'"]').click();
      assert.equal(await $('.z-arrange img.shown').count(),1);
      assert.equal(await $('.z-arrange img.shown').getAttribute('src'),'art/'+['cabletray','workstation','homeset'][k]+'.webp');
    }
    if(i>=31&&i<=40){
      for(const key of [1,2,0]){
        await $('[data-action="'+key+'"]').click();
        assert.equal(await $('[data-action="'+key+'"]').getAttribute('aria-pressed'),'true');
        const expected=key===2?2:1;
        if(i===33)assert.equal(await $('[data-indicator][data-active]').count(),expected);
        if(![33,36,40].includes(i))assert.equal(await $('[data-host-id][data-active]').count(),expected);
        if(i!==40)assert((await $('[data-outcome]').textContent()).includes(['GitHub','Mac mini','pytest'][key]));
        if(i===34)assert.equal(await $('.m-current').count(),expected);
        if(i===36)assert.equal(await $('.m-pair [data-active]').count(),expected);
        if(i===40){
          for(const phase of [1,2,0]){
            await $('[data-phase="'+phase+'"]').click();
            assert.equal(await $('.m-story').getAttribute('data-phase'),String(phase));
          }
        }
      }
      if(i===37){
        await $('[data-seam]').focus();
        await p.keyboard.press('ArrowRight');
        assert.equal(await $('[data-seam]').inputValue(),'40');
      }
      if(i===38){
        await $('[data-occupied]').click();
        assert.equal(await $('[data-host-id][data-active]').getAttribute('data-host-id'),'2');
        await $('[data-action="2"]').click();
        assert.equal(await $('[data-host-id][data-active]').count(),1);
        await $('[data-occupied]').click();
        assert.equal(await $('[data-host-id][data-active]').count(),2);
      }
      if(i===39){
        await $('.m-turn').click();assert.equal(await $('.m-selector').getAttribute('data-mode'),'1');
      }
    }
    if(i>=41&&i<=50){
      for(const key of [1,2,0]){
        const button=$('[data-intent="'+key+'"]');
        await button.click();
        assert.equal(await button.getAttribute('aria-pressed'),'true');
        assert.equal(await $('.q-study').getAttribute('data-job'),String(key));
        if(i!==43)assert((await $('[data-update]').innerText()).includes(key===2?'pytest':key===0?'GitHub':(i===44||i===46)?'Скрипт':'Mac mini'));
        if(i===41||i===47)assert.equal(await $('.q-box[data-lit]').count(),key===2?2:1);
        if(i===43||i===50)assert.equal(await $('.q-drawn>[data-lit]').count(),key===2?2:1);
        if(i===45)assert.equal(await $('.q-selected').count(),key===2?3:2);
        if(i===44&&key===2){
          for(const expected of [2,1]){
            await $('[data-expand]').click();
            assert.equal(await $('.q-pool>div[data-lit]').count(),expected);
          }
        }
      }
      if(i===50){
        await $('[data-next]').click();assert.equal(await $('.q-study').getAttribute('data-job'),'1');
      }
    }
    if(i>50){
      for(const key of [1,2,0]){
        const btn=$('[data-launch="'+key+'"]');
        await btn.click();
        assert.equal(await btn.getAttribute('aria-pressed'),'true');
        assert.equal(await $('.w-work').getAttribute('data-task'),String(key));
        assert.equal(await $('[data-launch][aria-pressed=true]').count(),1);
        const active=key===2&&i!==59?2:1;
        if(i===56){
          assert.equal(await $('[data-delivery]').innerText(),['GitHub Actions','Python','pytest'][key]);
          assert.equal(await $('.w-ticket .w-sketch>span[data-running]').count(),active);
        }else assert.match(await $('[data-message]').innerText(),[/GitHub/,/Python|скрипт/,/pytest/][key]);
        if(i===51)assert.equal(await $('.w-layers [data-active]').getAttribute('data-case-art'),String(key));
        if(i===52)assert.equal(await $('.w-portals [aria-pressed=true] .w-paint').count(),1);
        if(i===53)assert.equal(await $('.w-details small:visible').count(),1);
        if(i===54)assert.equal(await $('.w-pair [data-running]').count(),active);
        if(i===55)assert.equal(await $('.w-facade [data-running]').count(),active);
        if(i===57)assert.equal(await $('.w-steps [aria-pressed=true]').getAttribute('data-step-key'),'2');
        if(i===58)assert.equal(await $('.w-cables [data-running]').count(),1+active);
        if(i===60)assert.equal(await $('.w-lamps [data-running]').count(),active);
      }
      if(i===54){
        await $('[data-user="1"]').click();
        assert.equal(await $('.w-pair [data-running]').getAttribute('data-computer'),'2');
        await $('[data-user="2"]').click();
        assert.equal(await $('.w-pair [data-running]').count(),0);
        assert.match(await $('[data-message]').textContent(),/заняты/);
        await $('[data-user="1"]').click();
        assert.equal(await $('.w-pair [data-running]').getAttribute('data-computer'),'1');
      }
      if(i===57)for(const s of [0,1,2]){
        await $('[data-step-key="'+s+'"]').click();
        assert.equal(await $('.w-sequence').getAttribute('data-current-step'),String(s));
        assert((await $('[data-sample]').innerText()).length>20);
      }
      if(i===59){
        await $('[data-launch="2"]').click();
        await $('#w-clock').press('Home');
        assert.equal(await $('.w-roompair [data-running]').getAttribute('data-computer'),'2');
        await $('#w-clock').press('End');
        assert.equal(await $('[data-moment]').textContent(),'21:00');
        assert.equal(await $('.w-roompair [data-running]').count(),2);
      }
    }
    results.push(n);
  }
  await p.setViewportSize({width:1420,height:920});
  // A previous series can still be cached and the main site may be set to English.
  // This isolated browser context must retain that setting throughout the review.
  await p.evaluate(()=>localStorage.setItem('tmc-language','en'));
  p.on('request',r=>{
    const url=new URL(r.url());
    if(url.href.startsWith(base)&&/\/(flow|review|tokens)\.(css|js)$/.test(url.pathname)&&!url.searchParams.get('v'))
      issues.push(['unversioned asset',url.pathname]);
  });
  await p.goto(base+'#all');
  assert.equal(await $('[data-thumb]').count(),60);
  await p.evaluate(()=>Promise.all([...document.images].map(x=>x.decode())));
  await $('.r-filter a[href="#new"]').click();await p.waitForURL('**/#new');
  await p.waitForSelector('.r-filter [href="#new"][aria-current=page]');
  assert.equal(await $('.r-tiles a:visible').count(),10);
  await $('[data-context]').click();
  await p.frameLocator('iframe').locator('#network.f-v11').waitFor();
  await p.frameLocator('iframe').locator('#security').waitFor({state:'attached'});
  await $('[data-all]').click();
  await $('.r-tiles').waitFor();
  for(const width of [320,390,520,740,960,1012,1201,1380]){
    await p.setViewportSize({width,height:920});
    const overflow=await p.evaluate(()=>document.querySelector('.r-nav').scrollWidth>innerWidth+1);
    if(overflow)issues.push(['navigation overflow',width]);
  }
  for(let j=11;j<=20;j++){
    await $('.r-tiles a[href="#'+j+'"]').click();
    const view=p.frameLocator('iframe');
    await view.locator('#network.f-v'+j).waitFor();
    const layout=await view.locator('#network').evaluate(async el=>{
      await document.fonts.ready;
      await Promise.all([...el.querySelectorAll('img')].map(img=>img.decode()));
      return {height:el.offsetHeight,width:el.offsetWidth};
    });
    assert(layout.height>300&&layout.height<layout.width,'Unexpected layout for '+j+' '+JSON.stringify(layout));
    if(j!==20){await $('[data-all]').click();await $('.r-tiles').waitFor()}
  }
  assert.match(await p.frameLocator('iframe').locator('[data-verdict]').innerText(),/GitHub/);
  await $('[data-context]').click();
  await p.frameLocator('iframe').locator('#security').waitFor({state:'attached'});
  for(let j=11;j<=20;j++){
    await $('[data-n="'+j+'"]').click();
    await p.frameLocator('iframe').locator('#network.f-v'+j).waitFor();
    await p.frameLocator('iframe').locator('#security').waitFor({state:'attached'});
    const f=p.frames()[1];
    assert.equal(new URL(f.url()).pathname,new URL(j+'-page.html',base).pathname);
    assert.equal(await f.evaluate(()=>localStorage.getItem('tmc-language')),'en');
    const flow=await f.evaluate(async()=>{
      await document.fonts.ready;const v=document.querySelector('.f-flow');
      await Promise.all([...v.querySelectorAll('img')].map(el=>el.decode()));
      const box=v.getBoundingClientRect();return {width:box.width,x:box.x,height:box.height};
    });
    if(flow.width<300||flow.height<260||flow.x<0)issues.push(['context',j,flow]);
  }
  await $('[data-context]').click(); await p.frames()[1].waitForURL('**/20.html?theme=dark&v=*');
  await p.keyboard.press('ArrowRight');await p.frameLocator('iframe').locator('.z-studio').waitFor();
  await $('[data-reference]').click();
  await p.frameLocator('iframe').locator('.x-manual').waitFor();
  await $('[data-reference]').click();
  await p.frameLocator('iframe').locator('.z-studio').waitFor();
  await $('[data-all]').click();
  await $('.r-filter [href="#refine"][aria-current=page]').waitFor();
  assert.equal(await $('.r-tiles a:visible').count(),10);
  for(const width of [320,375,390,520,740,900,901,960,1011,1201,1450]){
    await p.setViewportSize({width,height:920});
    if(await p.evaluate(()=>document.querySelector('.r-nav').scrollWidth>innerWidth+1||document.querySelector('.r-overview').scrollWidth>innerWidth+1))
      issues.push(['review overflow',width]);
  }
  for(let j=21;j<=30;j++){
    await $('.r-tiles a[href="#'+j+'"]').click();
    await p.frameLocator('iframe').locator('.f-v'+j).waitFor();
    const frame=p.frames()[1];
    const h=await frame.evaluate(async()=>{
      await document.fonts.ready;await Promise.all([...document.images].map(el=>el.decode()));
      return document.querySelector('#network').offsetHeight;
    });
    assert(h>300 && h<1220, 'Unexpected height for '+j+': '+h);
    await $('[data-context]').click();
    await p.frameLocator('iframe').locator('#security').waitFor({state:'attached'});
    await p.frameLocator('iframe').locator('#network.f-v'+j).waitFor();
    assert.equal(await frame.evaluate(()=>localStorage.getItem('tmc-language')),'en');
    assert.equal(new URL(frame.url()).pathname,new URL(j+'-page.html',base).pathname);
    if([24,25,29].includes(j)){
      const size=await frame.locator('#network svg:not(.f-symbol)').first().boundingBox();
      assert(size.width>300&&size.height>140,'Full-size illustration expected in '+j);
    }
    await $('[data-reference]').click();
    await p.frameLocator('iframe').locator('.f-v18').waitFor();
    assert.equal(new URL(frame.url()).pathname,new URL('18-page.html',base).pathname);
    await $('[data-reference]').click();
    await p.frameLocator('iframe').locator('#network.f-v'+j).waitFor();
    if(j!==30){await $('[data-all]').click();await $('.r-tiles').waitFor()}
  }
  await $('[data-context]').click();await p.frames()[1].waitForURL('**/30.html?theme=dark&v=*');
  await p.keyboard.press('ArrowRight');await p.frameLocator('iframe').locator('.m-duet').waitFor();
  await $('[data-all]').click();await $('.r-filter [href="#mix"][aria-current=page]').waitFor();
  assert.equal(await $('.r-tiles a:visible').count(),10);
  for(let j=31;j<=60;j++){
    if(j===51){
      await $('.r-filter [href="#works"]').click();await $('.r-tiles a[href="#51"]').waitFor();
    }
    if(j===41){
      await $('.r-filter [href="#lofts"]').click();await $('.r-tiles a[href="#41"]').waitFor();
    }
    await $('.r-tiles [href="#'+j+'"]').click();
    await p.frameLocator('iframe').locator('.f-v'+j).waitFor();
    await $('[data-context]').click();
    await p.frameLocator('iframe').locator('#security').waitFor({state:'attached'});
    const f=p.frames()[1];
    assert.equal(new URL(f.url()).pathname,new URL(j+'-page.html',base).pathname);
    assert.equal(await f.evaluate(()=>localStorage.getItem('tmc-language')),'en');
    const current=j>=41;
    if(j>=51){
      await f.locator('[data-launch="1"]').click();
      assert.equal(await f.locator('.w-work').getAttribute('data-task'),'1');
      assert.equal(await f.locator('.w-work .f-agent-link').getAttribute('href'),'#download');
      const drawings=await f.locator('.w-work svg:not(.f-symbol)').evaluateAll(nodes=>nodes.map(el=>el.getBoundingClientRect().width));
      assert(drawings.every(w=>w>40),'Illustration inherited icon dimensions in '+j+' '+drawings);
      if(j===52)assert((await f.locator('.w-rail').boundingBox()).width>1000);
      if(j===58)assert((await f.locator('.w-cables').boundingBox()).height>200);
    }else{
    await f.locator(current?'#network [data-intent="1"]':'#network [data-action="1"]').click();
    assert.equal(await f.locator(current?'.q-study':'.m-mix').getAttribute(current?'data-job':'data-mode'),'1');
    }
    const refs=j>=51 ? [[21,21],[49,49],[25,25],[49,49],[49,j]] : [[21,21],[25,25],[25,j]];
    for(const [ref,n] of refs){
      await $('[data-compare="'+ref+'"]').click();
      await p.frameLocator('iframe').locator('#network.f-v'+n).waitFor();
      assert.equal(new URL(f.url()).pathname,new URL(n+'-page.html',base).pathname);
    }
    if(j!==60){await $('[data-all]').click();await $('.r-tiles').waitFor()}
  }
  await $('[data-context]').click();
  await p.frames()[1].waitForURL('**/60.html?theme=dark&v=*');
  await p.keyboard.press('ArrowRight');await p.frameLocator('iframe').locator('.f-pilot').waitFor();
  await p.keyboard.press('Escape');await $('.r-tiles').waitFor();
  await $('.r-filter a[href="#old"]').click();await p.waitForURL('**/#old');
  await $('.r-tiles a[href="#02"]').click();await p.frameLocator('iframe').locator('.f-signal').waitFor();
  await p.keyboard.press('ArrowRight');await p.frameLocator('iframe').locator('.f-unbox').waitFor();
  await $('[data-theme-switch]').click();
  assert.equal(await p.frames()[1].locator('html').getAttribute('data-theme'),'light');
  await $('[data-context]').click();
  await p.frameLocator('iframe').locator('#security').waitFor({state:'attached'});
  await p.frameLocator('iframe').locator('#network.f-v3').waitFor();
  await $('[data-n="08"]').click();
  await p.frameLocator('iframe').locator('#network.f-v8').waitFor();
  await $('[data-context]').click();
  await p.frames()[1].waitForURL('**/08.html?theme=light&v=*');
  await p.keyboard.press('Escape');await $('.r-tiles').waitFor();
}finally{
  console.log(engine.name(),results,JSON.stringify(issues.slice(0,18)));
  await browser.close();
}
assert.deepEqual(issues,[]);

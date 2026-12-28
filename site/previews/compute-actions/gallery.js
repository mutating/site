(()=>{
 const $=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s));
 const frame=$('iframe'),catalog=$('.g-overview'),grid=$('[data-grid]'),page=$('[data-page]');
 const themeButton=$('button[data-theme]'),language=$('[data-lang]');
 const tabs=all('[data-variant]'),cards=all('.g-card');
 const version=new URL(document.currentScript.src).searchParams.get('v');
 const local=location.protocol==='file:';
 const pad=n=>String(n).padStart(2,'0');
 const first=Number(document.body.dataset.first)||1,count=tabs.length,last=first+count-1;
 let selected=first,context=false,theme=document.documentElement.dataset.theme;
 let lang=new URL(location.href).searchParams.get('lang')==='en'?'en':'ru';
 const pools=all('[data-pool-preview]');
 // A fresh gallery always starts with personal pricing. A deliberate
 // selection in this tab follows the reader across examples and languages.
 let pool='personal';
 let sample=null;
 if(pools.length&&!local){
   const url=new URL(location.href);
   if(url.searchParams.has('pool')){url.searchParams.delete('pool');history.replaceState(null,'',url)}
 }
 const hash=(n=selected,full=context)=>'#'+pad(n)+(full?'-page':'');
 const set=(name,value)=>{if(local)return;const u=new URL(location.href);u.searchParams.set(name,value);history.replaceState(null,'',u)};
 function draw(){
   const found=location.hash.match(/^#(\d{1,2})(-page)?$/);
   const match=found&&Number(found[1])>=first&&Number(found[1])<=last?found:null;
   const wasOpen=!frame.hidden;
   if(match)selected=Number(match[1]);
   context=!local&&!!match?.[2];
   tabs.forEach((tab,i)=>{
      tab.setAttribute('aria-current',match&&selected===i+first?'page':'false');
      tab.href=hash(i+first);
   });
   $('#g-name').textContent=match?tabs[selected-first].title:'Mutating Compute';
   document.title=(match?pad(selected)+' · '+tabs[selected-first].title:count+' вариантов')+' · GitHub Actions';
   grid.setAttribute('aria-pressed',String(!match));page.hidden=local;
   page.setAttribute('aria-pressed',String(context));page.title=context?'Только секция':'На лендинге';
   page.setAttribute('aria-label',page.title);
   page.querySelector('span').textContent=page.title;
   language.textContent=lang.toUpperCase();
   language.title=lang==='ru'?'English':'Русский';
   all('[data-preview]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.preview===lang)));
   pools.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.poolPreview===pool)));
   frame.hidden=!match;catalog.hidden=!!match;
   if(match){
      const next=lang+'-'+pad(selected)+(context?'-page':'')+'.html?theme='+theme+'&v='+version+(pools.length?'&previewPool='+pool:'');
      frame.title=tabs[selected-first].title;
      if(local)frame.src=next;else frame.contentWindow.location.replace(next);
   }else{
      if(wasOpen){
        if(local)frame.src='about:blank';else frame.contentWindow.location.replace('about:blank');
        cards[selected-first].focus({preventScroll:true});
        cards[selected-first].scrollIntoView({behavior:'instant',block:'nearest'});
      }
      all('[data-shot]').forEach(img=>{img.src='thumb/'+(pool==='org'?'org-':'')+lang+'-'+img.dataset.shot+'.webp?v='+version});
   }
 }
 function move(key){
   if(key==='Escape'&&!frame.hidden)location.hash='all';
   if(!['ArrowRight','ArrowLeft'].includes(key))return;
   const d=key==='ArrowRight'?1:-1;
   location.hash=hash(frame.hidden?(d===1?first:last):first+(selected-first+d+count)%count);
 }
 addEventListener('keydown',e=>{
   if(e.altKey||e.metaKey||e.ctrlKey||!['ArrowLeft','ArrowRight','Escape'].includes(e.key))return;
   e.preventDefault();move(e.key);
 });
 addEventListener('message',e=>{
    if(e.source!==frame.contentWindow||frame.hidden)return;
    if(e.origin!==location.origin&&!(local&&e.origin==='null'))return;
    if(e.data?.key)move(e.data.key);
    if(first===31){
      // Keep the same scenario while switching designs or viewing the full page.
      if(e.data?.sample)sample=e.data.sample;
      if(e.data?.requestSample&&sample)
        frame.contentWindow.postMessage({sample},local?'*':location.origin);
    }
    if(pools.length&&['personal','org'].includes(e.data?.pool)){
      pool=e.data.pool;
    }
 });
 pools.forEach(btn=>btn.onclick=()=>{pool=btn.dataset.poolPreview;draw()});
 function changeLang(next){if(lang!==next){lang=next;set('lang',lang);draw()}}
 language.onclick=()=>changeLang(lang==='en'?'ru':'en');
 all('[data-preview]').forEach(btn=>btn.onclick=()=>changeLang(btn.dataset.preview));
 themeButton.onclick=()=>{
   theme=theme==='dark'?'light':'dark';
   document.documentElement.dataset.theme=theme;set('theme',theme);
   if(!frame.hidden)frame.contentWindow.postMessage({theme},local?'*':location.origin);
 };
 grid.onclick=()=>location.hash=frame.hidden?hash():'all';
 page.onclick=()=>location.hash=hash(selected,!context);
 addEventListener('hashchange',draw);draw();
})();

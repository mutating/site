(()=>{
  const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
  const frame=$('iframe'),overview=$('.g-overview'),page=$('[data-page]'),grid=$('[data-grid]');
  const tabs=$$('[data-variant]'),cards=$$('.g-card'),language=$('button[data-lang]');
  const small=matchMedia('(max-width: 495px), (min-width: 806px) and (max-width: 1040px), (min-width: 1401px) and (max-width: 1510px)');
  const version=new URL(document.currentScript.src).searchParams.get('v');
  let n=1,context=false,theme=document.documentElement.dataset.theme,mode='cluster';
  let lang=new URL(location.href).searchParams.get('lang')==='en'?'en':'ru';
  const number=n=>String(n).padStart(2,'0');
  const suffix=()=>mode==='local'?'-local':'';
  const hash=(num=n,full=context)=>'#'+number(num)+(full?'-page':'')+suffix();
  const home=()=>'#all'+suffix();
  const url=()=>lang+'-'+number(n)+(context?'-page':'')+'.html?theme='+theme+'&mode='+mode+'&v='+version;
  function update(){
    tabs.forEach((tab,i)=>{
      tab.setAttribute('aria-current',!frame.hidden&&i+1===n?'page':'false');
      tab.href=hash(i+1,!frame.hidden&&context);
      cards[i].href=hash(i+1,false);
    });
    const name=frame.hidden?'Mutating Compute':tabs[n-1].title;
    $('#g-name').textContent=name;
    grid.setAttribute('aria-pressed',frame.hidden);
    page.setAttribute('aria-pressed',context&&!frame.hidden);
    page.title=context&&!frame.hidden?'Только секция':'На лендинге';
    page.setAttribute('aria-label',page.title);
    page.querySelector('span').textContent=page.title;
    language.textContent=lang.toUpperCase();
    language.title=lang==='en'?'Переключить на русский':'Переключить на английский';
    document.title=(frame.hidden?'10 вариантов':n+' · '+name)+' — pytest × throngtest';
    if(!frame.hidden)return;
    $$('[data-preview]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.preview===lang));
    $$('[data-where]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.where===mode));
    $$('.g-card:not([hidden]) [data-shot]').forEach(img=>{
      const src='thumb/'+lang+'-'+(small.matches?390:1280)+'-'+img.dataset.shot+suffix()+'.jpg?v='+version;
      if(img.getAttribute('src')!==src)img.src=src;
    });
  }
  function navigate(){
    const found=location.hash.match(/^#(0?[1-9]|10)(-page)?(-local)?$/);
    const prev=frame.hidden;
    frame.hidden=!found;overview.hidden=!!found;
    mode=location.hash.endsWith('-local')?'local':'cluster';
    if(found){
      n=Number(found[1]);context=Boolean(found[2]);
      frame.contentWindow.location.replace(url());
    }else{
      context=false;
      if(!prev)frame.contentWindow.location.replace('about:blank');
    }
    update();
    if(frame.hidden){
      if(!prev)cards[n-1].scrollIntoView({block:'nearest',behavior:'instant'});
    }
  }
  function param(key,value){
    const u=new URL(location.href);
    u.searchParams.set(key,value);history.replaceState(null,'',u);
  }
  function change(key){
    if(key==='Escape'&&!frame.hidden)location.hash=home();
    if(key==='ArrowLeft'||key==='ArrowRight'){
      const delta=key==='ArrowRight'?1:-1;
      const next=frame.hidden?(delta===1?0:9):(n-1+delta+10)%10;
      location.hash=hash(1+next);
    }
  }
  addEventListener('keydown',e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||!['Escape','ArrowRight','ArrowLeft'].includes(e.key))return;
    e.preventDefault();change(e.key);
  });
  addEventListener('message',e=>{
    if(e.source!==frame.contentWindow||e.origin!==location.origin||frame.hidden)return;
    if(e.data?.galleryKey)change(e.data.galleryKey);
    if(['local','cluster'].includes(e.data?.testMode)){
      mode=e.data.testMode;
      history.replaceState(null,'',hash());
      update();
    }
  });
  function setLang(value){lang=value;param('lang',lang);navigate()}
  $$('[data-preview]').forEach(b=>b.onclick=()=>setLang(b.dataset.preview));
  $$('[data-where]').forEach(b=>b.onclick=()=>{
    mode=b.dataset.where;
    history.replaceState(null,'',home());
    update();
  });
  language.onclick=()=>setLang(lang==='ru'?'en':'ru');
  page.onclick=()=>{location.hash=hash(n,frame.hidden||!context)};
  grid.onclick=()=>{location.hash=frame.hidden?hash():home()};
  $('[data-theme-btn]').onclick=()=>{
    theme=theme==='dark'?'light':'dark';
    document.documentElement.dataset.theme=theme;
    param('theme',theme);update();
    if(!frame.hidden)frame.contentWindow.postMessage({galleryTheme:theme},location.origin);
  };
  small.addEventListener('change',update);
  addEventListener('hashchange',navigate);
  navigate();
})();

(()=>{
  const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
  const frame=$('iframe'),overview=$('.g-overview'),page=$('[data-page]'),grid=$('[data-grid]');
  const tabs=$$('[data-variant]'),cards=$$('.g-card'),language=$('button[data-lang]');
  const small=matchMedia('(max-width: 495px), (min-width: 806px) and (max-width: 1040px), (min-width: 1401px) and (max-width: 1510px)');
  const version=new URL(document.currentScript.src).searchParams.get('v');
  let n=11,context=false,theme=document.documentElement.dataset.theme,mode='cluster';
  let lang=new URL(location.href).searchParams.get('lang')==='ru'?'ru':'en';
  const first=()=>n>10?11:1;
  const number=n=>String(n).padStart(2,'0');
  const suffix=()=>mode==='local'?'-local':'';
  const hash=(num=n,full=context)=>'#'+number(num)+(full?'-page':'')+(num>10?suffix():'');
  const home=()=>n>10?'#sdk'+suffix():'#all';
  const url=()=>lang+'-'+number(n)+(context?'-page':'')+'.html?theme='+theme+'&mode='+mode+'&v='+version;
  function update(){
    const sdk=n>10;
    tabs.forEach((tab,i)=>{
      tab.hidden=cards[i].hidden=(i>=10)!==sdk;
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
    const heading=sdk?'Python SDK':'Python commands';
    document.title=(frame.hidden?'10 вариантов':n+' · '+name)+' — '+heading;
    if(!frame.hidden)return;
    $('#g-title').textContent=heading;
    $('#g-round').textContent=sdk?'11–20':'01–10';
    $('#g-description').textContent=sdk?'Откройте вариант и переключите место запуска. Листайте стрелками ← и →, чтобы сравнить варианты с теми же настройками.':'Откройте вариант, чтобы скопировать код или увидеть его на лендинге. Листайте варианты стрелками ← и →.';
    $('[data-modes]').hidden=!sdk;
    $('[data-original]').hidden=!sdk;
    $$('[data-set]').forEach(a=>a.setAttribute('aria-current',a.dataset.set===(sdk?'sdk':'first')?'page':'false'));
    $$('[data-preview]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.preview===lang));
    $$('[data-where]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.where===mode));
    $$('.g-card:not([hidden]) [data-shot]').forEach(img=>{
      const src='thumb/'+lang+'-'+(small.matches?390:1280)+'-'+img.dataset.shot+(sdk?suffix():'')+'.jpg?v='+version;
      if(img.getAttribute('src')!==src)img.src=src;
    });
  }
  function navigate(){
    const found=location.hash.match(/^#(0?[1-9]|1\d|20)(-page)?(-local)?$/);
    const prev=frame.hidden,oldFirst=first();
    frame.hidden=!found;overview.hidden=!!found;
    mode=location.hash.endsWith('-local')?'local':'cluster';
    if(found){
      n=Number(found[1]);context=Boolean(found[2]);
      frame.contentWindow.location.replace(url());
    }else{
      if(location.hash==='#all'){if(n>10)n=1}
      else if(n<=10)n=11;
      context=false;
      if(!prev)frame.contentWindow.location.replace('about:blank');
    }
    update();
    if(frame.hidden){
      if(prev&&oldFirst!==first())overview.scrollTop=0;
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
      const next=frame.hidden?(delta===1?0:9):(n-first()+delta+10)%10;
      location.hash=hash(first()+next);
    }
  }
  addEventListener('keydown',e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||!['Escape','ArrowRight','ArrowLeft'].includes(e.key))return;
    e.preventDefault();change(e.key);
  });
  addEventListener('message',e=>{
    if(e.source!==frame.contentWindow||e.origin!==location.origin||frame.hidden)return;
    if(e.data?.galleryKey)change(e.data.galleryKey);
    if(n>10&&['local','cluster'].includes(e.data?.sdkMode)){
      mode=e.data.sdkMode;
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

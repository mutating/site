(() => {
  const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
  const frame=$('iframe'),overview=$('.g-overview'),reset=$('[data-reset]'),live=$('[data-page]'),grid=$('[data-grid]');
  const tabs=$$('[data-variant]'), topics=['ci','python','pytest'];
  const version=new URL(document.currentScript.src).searchParams.get('v');
  let n=1, topic='', preview=0, inPage=false, theme=document.documentElement.dataset.theme;
  function link(num=n,context=inPage,method=topic){
    return '#'+String(num).padStart(2,'0')+(context?'-page':'')+(method?'-'+method:'');
  }
  function previewCards(){
    $$('[data-preview]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.preview)===preview));
    $$('[data-shot]').forEach(img=>{img.src='thumb/'+theme+'-'+img.dataset.shot+'-'+topics[preview]+'.jpg?v='+version});
  }
  function update(){
    reset.hidden=frame.hidden||!topic;
    tabs.forEach((tab,i)=>{
      tab.setAttribute('aria-current',!frame.hidden&&i+1===n?'page':'false');
      tab.href=link(i+1,!frame.hidden&&inPage,frame.hidden?'':topic);
    });
    const name=frame.hidden?'Mutating Compute':tabs[n-1].title;
    $('#g-name').textContent=name;
    grid.setAttribute('aria-pressed',frame.hidden);
    live.setAttribute('aria-pressed',inPage&&!frame.hidden);
    live.title=inPage&&!frame.hidden?'Только секция':'На лендинге';
    document.title=(frame.hidden?'10 раскрытий':n+' · '+name)+' — Mutating Compute';
  }
  function route(){
    const found=location.hash.match(/^#(0?[1-9]|10)(-page)?(?:-(ci|python|pytest))?$/);
    if(!found){
      if(topic)preview=topics.indexOf(topic);
      frame.hidden=true;overview.hidden=false;
      frame.src='about:blank';previewCards();
    }else{
      const [,num,full,method]=found;
      n=Number(num);topic=method||'';inPage=Boolean(full);
      overview.hidden=true;frame.hidden=false;
      frame.src=String(n).padStart(2,'0')+(inPage?'-page':'')+'.html?theme='+theme+'&v='+version+(topic?'&open='+topic:'');
    }
    update();
  }
  const send=data=>frame.contentWindow.postMessage(data,location.origin);
  function change(key){
    if(key==='Escape'){
      if(topic&&!frame.hidden)send({closeDetails:true});
      else location.hash=frame.hidden?link():'#all';
    }else if(key==='ArrowLeft'||key==='ArrowRight'){
      const delta=key==='ArrowRight'?1:-1;
      location.hash=link(frame.hidden?(delta===1?1:10):(n+delta+9)%10+1);
    }
  }
  window.addEventListener('keydown',e=>{
    if(e.altKey||e.ctrlKey||e.metaKey||!['Escape','ArrowRight','ArrowLeft'].includes(e.key))return;
    e.preventDefault();change(e.key);
  });
  window.addEventListener('message',e=>{
    if(e.source!==frame.contentWindow||e.origin!==location.origin||frame.hidden)return;
    if(e.data?.detailsKey)change(e.data.detailsKey);
    if(e.data?.details&&e.data.mode===n){
      topic=e.data.topic;
      history.replaceState(null,'',link());
      update();
    }
  });
  $$('[data-preview]').forEach(b=>b.onclick=()=>{preview=+b.dataset.preview;previewCards()});
  reset.onclick=()=>send({closeDetails:true});
  live.onclick=()=>{location.hash=link(n,frame.hidden||!inPage,frame.hidden?'':topic)};
  grid.onclick=()=>{location.hash=frame.hidden?link():'#all'};
  $('[data-theme-btn]').onclick=()=>{
    theme=theme==='dark'?'light':'dark';
    document.documentElement.dataset.theme=theme;
    const url=new URL(location.href);
    url.searchParams.set('theme',theme);history.replaceState(null,'',url);
    if(frame.hidden)previewCards();else send({detailsTheme:theme});
  };
  addEventListener('hashchange',route);
  route();
})();

(() => {
  const $=s=>document.querySelector(s);
  const tabs=[...document.querySelectorAll('[data-n]')];
  const frame=$('iframe'), overview=$('.r-overview'), all=$('[data-all]'), live=$('[data-context]');
  const standalone=location.protocol==='file:' || document.body.hasAttribute('data-standalone');
  const version=new URL(document.currentScript.src).searchParams.get('v');
  live.hidden=standalone;
  const series=$('[data-series]'),origin=$('[data-reference]');
  const grids=['old','new','refine','mix','lofts','works'];
  const compare=[...document.querySelectorAll('[data-compare]')];
  let lastMix=51,comparing=false;
  const group=n=>Math.floor((n-1)/10);
  let previous=21;
  let at=51, inline=false, theme=new URLSearchParams(location.search).get('theme')==='light'?'light':'dark';
  let collection='works',grid=false;
  function show(){
    const hash=location.hash.slice(1)||'works';
    grid=grids.includes(hash)||hash==='all';
    if(grid){
      collection=hash;
      if(hash!=='all'&&hash!==grids[group(at)])at=grids.indexOf(hash)*10+1;
    }else{
      at=Math.min(tabs.length,Math.max(parseInt(hash,10)||51,1));
      inline=!standalone&&hash.endsWith('-page');
      if(collection!=='all')collection=grids[group(at)];
    }
    const tab=tabs[at-1];
    if(grid||!compare.some(btn=>+btn.dataset.compare===at))comparing=false;
    if(!comparing&&at>=31)lastMix=at;
    if(at>=21&&at<=30)previous=at;
    compare.forEach(btn=>{
      const design=+btn.dataset.compare;
      const returning=comparing&&at===design;
      const match=returning?lastMix:design;
      btn.hidden=grid||(!comparing&&at<31)||(design===49&&lastMix<51);
      btn.textContent=(returning?'↩ ':'')+'№'+match;
      btn.title=(returning?'Вернуться к варианту ':'Сравнить с вариантом ')+match;
      btn.onclick=()=>{comparing=!returning;location.hash=match+(inline?'-page':'')};
    });
    if(comparing&&collection!=='all')collection=grids[group(lastMix)];
    const peer=at===18?previous:18;
    origin.hidden=grid||comparing||at>=31||at!==18&&at<=20;
    origin.querySelector('b').textContent='№'+peer;
    origin.title=at===18?'Вернуться к варианту '+peer:'Сравнить с оригиналом №18';
    origin.onclick=()=>{location.hash=peer+(inline&&!grid?'-page':'')};
    series.value=String(group(at));
    document.documentElement.dataset.theme=theme;
    const title=grid?({works:'Варианты 51–60',lofts:'Варианты 41–50',mix:'Варианты 31–40',refine:'Варианты 21–30',new:'Варианты 11–20',old:'Варианты 01–10',all:'Все варианты'})[hash]:tab.dataset.title;
    $('[data-label]').textContent=title;
    document.title=(grid?title:tab.dataset.n+' · '+title)+' — Mutating Compute';
    tabs.forEach((a,i)=>{
      a.setAttribute('aria-current',!grid&&i===at-1?'page':'false');
      a.href='#'+a.dataset.n+(inline&&!grid?'-page':'');
      a.hidden=group(i+1)!==group(at);
    });
    all.setAttribute('aria-pressed',grid);
    live.setAttribute('aria-pressed',inline&&!grid);
    live.title=grid?'Открыть вариант '+tab.dataset.n+' на лендинге':inline?'Показать только секцию':'Посмотреть между другими секциями';
    frame.hidden=grid;overview.hidden=!grid;
    if(grid){
      frame.src='about:blank';
      let count=0;
      for(const t of document.querySelectorAll('[data-thumb]')){
        const visible=hash==='all'||group(+t.dataset.thumb)===grids.indexOf(hash);
        t.closest('a').hidden=!visible;
        t.src='mini/'+theme+'-'+t.dataset.thumb+'.webp'+(version?'?v='+version:'');
        if(visible)count++;
      }
      $('[data-count]').textContent=count+' вариантов секции';
      document.querySelectorAll('.r-filter a').forEach(el=>el.setAttribute('aria-current',el.hash==='#'+hash?'page':'false'));
      overview.scrollTop=0;
    }else{
      frame.src=tab.dataset.n+(inline?'-page':'')+'.html?theme='+theme+(version?'&v='+version:'')+(inline?'#network':'');
    }
  }
  series.onchange=()=>{
    comparing=false;
    const next=Number(series.value);
    location.hash=grid?grids[next]:tabs[next*10].dataset.n+(inline?'-page':'');
  };
  function go(delta=0,inPage=inline){
    location.hash=tabs[(at-1+delta+tabs.length)%tabs.length].dataset.n+(inPage?'-page':'');
  }
  function switchMode(){if(grid)go();else location.hash=collection}
  function arrow(key){
    if(key==='Escape')switchMode();
    else if(key==='ArrowRight'||key==='ArrowLeft')go(key==='ArrowRight'?1:-1);
  }
  all.onclick=switchMode; live.onclick=()=>go(0,grid||!inline);
  $('[data-theme-switch]').onclick=()=>{
    theme=theme==='dark'?'light':'dark';
    if(location.protocol!=='file:')history.replaceState(null,'',location.pathname+'?theme='+theme+location.hash);
    document.documentElement.dataset.theme=theme;
    try{if(overview.hidden&&frame.contentDocument)frame.contentDocument.documentElement.dataset.theme=theme;else show()}catch {show()}
  };
  window.addEventListener('keydown',e=>{if(!e.altKey&&!e.metaKey&&!e.ctrlKey)arrow(e.key)});
  window.addEventListener('message',e=>{if(e.source===frame.contentWindow)arrow(e.data?.flowAxis)});
  tabs.forEach(tab=>tab.addEventListener('click',()=>{comparing=false;if(location.hash===tab.hash)show()}));
  window.addEventListener('hashchange',show);show();
})();

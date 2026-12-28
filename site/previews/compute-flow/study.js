// All examples in the study run locally in the browser.
(() => {
  const el=document.querySelector('[data-design]');
  if(!el || Number(el.dataset.design)<21)return;
  const number=+el.dataset.design;
  const $=s=>el.querySelector(s);
  const $$=s=>[...el.querySelectorAll(s)];
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  function choose(attr,apply){
    const buttons=$$('['+attr+']');
    function update(k){
      buttons.forEach((item,n)=>item.setAttribute('aria-pressed',String(k===n)));
      apply(k);
    }
    buttons.forEach((btn,j)=>btn.onclick=()=>update(j));
    if(buttons.length)update(0);
  }
  choose('data-kit',k=>{
    $$('.z-arrange img').forEach((pic,j)=>pic.classList.toggle('shown',j===k));
    $('[data-kitlabel]').textContent=['Ноутбук, ПК и Mac mini','Смартфон на Android, ПК и Mac mini','Четыре устройства в одном пуле'][k];
  });
  if(![23,24,25,26].includes(number))return;
  const captions=[
    'ПК собирает проект. Результат появится в GitHub Actions.',
    'Mac mini обрабатывает данные и возвращает их скрипту.',
    'ПК и Mac mini запускают тесты параллельно. Отчёт появится в pytest.'
  ];
  const active=[[1],[2],[1,2]];
  let mode=0;
  const layer=$('.z-fibres');
  function diagram(){
    if(!layer)return;
    const box=layer.getBoundingClientRect();
    if(box.width<1)return;
    const hub=$('.z-hub img').getBoundingClientRect();
    const x=hub.x+hub.width*.5-box.x,y=hub.y+hub.height*.5-box.y;
    const vertical=$('.z-pick').getBoundingClientRect().bottom<=$('.z-computers').getBoundingClientRect().top;
    let svg='';
    function line(start,end,on,dimmed=false){
      const mid=start[0]*.5+end[0]*.5;
      const middle=(start[1]+end[1])/2;
      const path='M'+start+' C'+(vertical?[start[0],middle,end[0],middle,...end]:[mid,start[1],mid,end[1],...end]);
      svg+='<path class="'+(on?'hot':dimmed?'muted':'')+'" d="'+path+'"/>';
      if(on)svg+='<path d="'+path+'" pathLength="100" class="z-flicker"/>';
    }
    $$('[data-jobtype]').forEach((target,j)=>{
      const rect=target.getBoundingClientRect();
      line(vertical?[rect.x+rect.width/2-box.x,rect.bottom-box.y]:[rect.x-box.x,rect.y+rect.height/2-box.y],[x,y],mode===j);
    });
    $$('[data-device]').forEach((target,j)=>{
      const rect=target.getBoundingClientRect();
      line([x,y],vertical?[rect.x+rect.width/2-box.x,rect.top-box.y]:[rect.right-box.x,rect.y+rect.height/2-box.y],active[mode].includes(j),j===0);
    });
    layer.innerHTML=svg;
  }
  choose('data-jobtype',k=>{
    mode=k;
    el.dataset.example=String(k);
    const out=$('[data-feedback]');
    out.textContent=captions[k];
    if(!reduced.matches)out.animate([{opacity:.12,translate:'0 5px'},{opacity:1,translate:'none'}],{duration:245,easing:'ease-out'});
    const states=[['Собирает проект','Свободен'],['Свободен','Считает данные'],['Тесты · часть 1','Тесты · часть 2']][k];
    $$('[data-device]').forEach((d,j)=>{
      d.classList.toggle('lit',active[k].includes(j));
      d.querySelector('small').textContent=j===0?'Вы работаете':states[j-1];
    });
    $$('[data-terminal]').forEach((d,j)=>d.classList.toggle('lit',active[k].includes(j+1)));
    $$('[data-runstate]').forEach((d,j)=>d.textContent=states[j]);
    diagram();
  });
  if(layer){
    const observer=new ResizeObserver(diagram);
    [layer,$('.z-hub img'),...$$('[data-device], [data-jobtype]')].forEach(d=>observer.observe(d));
    document.fonts.ready.then(diagram);
  }
})();

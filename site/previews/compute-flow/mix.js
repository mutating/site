// A small, self-contained simulation. It never sends a command.
(() => {
  const root=document.querySelector('.m-mix');
  if(!root)return;
  const $=s=>root.querySelector(s), $$=s=>[...root.querySelectorAll(s)];
  const id=Number(root.closest('[data-design]').dataset.design);
  const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  const btns=$$('[data-action]');
  const cam=$('.m-car'), jack=$('.m-cables'), toggle=$('[data-occupied]');
  const phases=$$('[data-phase]'), replay=$('[data-replay]');
  const seam=$('[data-seam]'), dial=$('.m-turn');
  let job=0, targets=[],occupied=false,waiting=[],animations=[],turn=0,visible=false;
  const prompts=[
    'После push GitHub Actions отправляет сборку в ваш пул.',
    'Python-скрипт описывает задачу в throng и передаёт её через mutacomp.',
    'Плагин throngtest передаёт долгие тесты из pytest в пул.'
  ];
  const dispatch=['Домашний ПК свободен и берёт сборку.','Свободный Mac mini обрабатывает данные.','ПК и Mac mini делят тесты и выполняют их параллельно.'];
  const complete=['Отчёт о сборке появится в GitHub Actions.','Готовые данные вернутся в ваш скрипт.','pytest покажет общий отчёт о тестах.'];
  const update=(s,txt)=>$$(s).forEach(x=>x.textContent=txt);
  function later(fn,time){waiting.push(setTimeout(fn,time))}
  function reset(){
    waiting.forEach(clearTimeout);waiting=[];
    animations.forEach(a=>a.cancel());animations=[];
  }
  function move(node,frames,opts){
    if(!node||reduce.matches)return;
    animations.push(node.animate(frames,{easing:'ease-in-out',...opts}));
  }
  function position(host){
    if(!cam)return;
    const places=id===36?[-22,22]:cam.parentNode.classList.contains('is-ink')?[0,33]:[-1.6,27];
    cam.style.transform='translateX('+places[host-1]+'%)';
  }
  function assign(host,delay){
    if(!cam)return;
    position(host);
    move($('.m-arm'),[{transform:'translateY(0)'},{transform:'translateY(9%)',offset:.58},{transform:'translateY(0)'}],{delay,duration:460});
    move($('.m-payload'),[{transform:'translateY(0) scale(1)'},{transform:'translateY(12%) scale(1.09)',offset:.25},{transform:'translateY(102%) scale(.48)',opacity:0,offset:.7},{transform:'translateY(0) scale(.4)',opacity:0,offset:.74},{transform:'translateY(0) scale(1)',opacity:1}],{duration:770,delay});
    const lamp=$('[data-indicator="'+host+'"] .m-spark')||$('.m-pilot[data-active]')||$('.m-pod[data-active]');
    move(lamp,[{scale:1},{scale:1.32},{scale:1}],{duration:360,delay:delay+387});
  }
  function demo(){
    if(!visible||reduce.matches||!cam)return;
    assign(targets[0],430);
    if(targets.length===2)later(()=>assign(targets[1],470),1120);
  }
  function wires(){
    if(!jack)return;
    const r=jack.getBoundingClientRect(), w=r.width;
    if(!w)return;
    const a=$('.m-send').getBoundingClientRect(), b=$('.m-receive').getBoundingClientRect();
    const vertical=b.top>=a.bottom-1;
    const radius=vertical?w*.0175:w*.0112;
    const edge=(node,side)=>{
      const box=node.getBoundingClientRect();
      return vertical?[box.x+box.width/2-r.x,side==='out'?a.bottom-r.y-w*.102:b.top-r.y+w*.102]:
        [side==='out'?box.right-r.x+w*.0243:box.left-r.x-w*.0243,box.y+box.height/2-r.y];
    };
    const [x,y]=edge(btns[job],'out');
    jack.innerHTML=targets.map((slot,j)=>{
      const [u,v]=edge($('[data-host-id="'+slot+'"]'),'in');
      const h=Math.abs(v-y)<1?w*.052:0;
      const mid=(u+x)/2,d=h?-.027:.067;
      const path=vertical?'M'+x+' '+y+' C'+x+' '+(y+w*.133)+' '+u+' '+(v-w*.133)+' '+u+' '+v:
        'M'+x+' '+y+' C'+(mid+w*d)+' '+(y+h)+' '+(mid-w*d)+' '+(v+h)+' '+u+' '+v;
      const c=radius*.8;
      return '<g fill="none" stroke-linecap="round"><path d="'+path+'" stroke="#670d3e" stroke-width="'+c*1.45+'"/>'+
        '<path d="'+path+'" stroke="#ff1b78" stroke-width="'+c+'"/><path d="'+path+'" stroke="#ffa2c3" stroke-width="'+c*.28+'" transform="translate(0 -1)"/>'+
        '<path d="'+path+'" pathLength="100" class="m-current" stroke="#fff8d8" stroke-width="'+c*.42+'" style="animation-delay:-'+j*.37+'s"/>'+
        [[x,y],[u,v]].map(p=>'<circle cx="'+p[0]+'" cy="'+p[1]+'" r="'+c*.69+'" fill="#ff217c" stroke="#fff0c6" stroke-width="'+c*.32+'"/>').join('')+'</g>';
    }).join('');
  }
  function phase(n,play=false){
    root.dataset.phase=n;
    phases.forEach((button,index)=>button.setAttribute('aria-pressed',String(index===n)));
    if(n===1)demo();
    update('.m-replay strong',play?'Сначала':n===2?'Повторить запуск':'Показать запуск');
  }
  function play(){
    reset();phase(0,true);
    later(()=>phase(1,true),1320);
    later(()=>phase(2),3950);
  }
  function choose(n,initial=false){
    reset();
    const previous=job;
    job=n;
    root.dataset.mode=String(n);
    targets=occupied||n===1?[2]:n===2?[1,2]:[1];
    btns.forEach((btn,j)=>btn.setAttribute('aria-pressed',String(n===j)));
    const status=occupied?['Занят','Вы работаете',['Сборка','Расчёт','Все тесты'][n]]:
      ['Вы работаете',['Сборка','Свободен','Часть тестов'][n],['Свободен','Расчёт','Часть тестов'][n]];
    $$('[data-host-id]').forEach(node=>{
      const j=Number(node.dataset.hostId);
      node.toggleAttribute('data-active',targets.includes(j));
      node.querySelector('[data-busy]').textContent=status[j];
    });
    $$('[data-indicator]').forEach(node=>node.toggleAttribute('data-active',targets.includes(+node.dataset.indicator)));
    if(toggle)$('[data-indicator="1"]').toggleAttribute('data-unavailable',occupied);
    const brief=occupied?['Сборку подхватывает Mac mini. Домашний ПК остаётся в вашем распоряжении.','Расчёт идёт на Mac mini. Домашний ПК занят вашей работой.','Тесты получает только Mac mini. Домашний ПК занят вашей работой.'][n]:
      ['Домашний ПК собирает проект. Отчёт появится в GitHub Actions.','Mac mini обрабатывает данные и возвращает их скрипту.','ПК и Mac mini делят тесты между собой. Общий отчёт покажет pytest.'][n];
    update('[data-outcome]',brief);
    update('[data-explanation]',prompts[n]);
    update('[data-report]',['ПК собирает проект','Mac mini обрабатывает данные','Две машины запускают тесты'][n]);
    update('[data-job-name]',['Сборка проекта','Обработка данных','Запуск тестов'][n]);
    $$('[data-card]').forEach((card,j)=>card.toggleAttribute('data-chosen',j===n));
    if(dial){
      turn+=((n-previous+4)%3-1)*120;
      dial.querySelector('img').style.rotate=turn+'deg';
    }
    position(targets[0]);wires();
    if(!initial){
      move($('[data-outcome]')||$('[data-explanation]'),[{opacity:.25,transform:'translateY(4px)'},{opacity:1,transform:'none'}],{duration:275});
      if(!replay)demo();
    }
    if(replay){
      $$('[data-story-copy]').forEach((p,j)=>p.textContent=[prompts[n],dispatch[n],complete[n]][j]);
      if(initial||reduce.matches)phase(0);else play();
    }
  }
  btns.forEach((btn,j)=>btn.addEventListener('click',()=>choose(j)));
  if(toggle)toggle.addEventListener('click',()=>{
    occupied=!occupied;
    toggle.setAttribute('aria-checked',String(occupied));choose(job);
  });
  if(dial)dial.addEventListener('click',()=>choose((job+1)%3));
  if(seam)seam.addEventListener('input',()=>{
    seam.parentNode.style.setProperty('--seam',seam.value+'%');
    seam.setAttribute('aria-valuetext',seam.value+'% чертежа');
  });
  if(replay){
    replay.addEventListener('click',play);
    phases.forEach((btn,j)=>btn.addEventListener('click',()=>{reset();phase(j)}));
  }
  choose(0,true);
  if(jack){
    const resize=new ResizeObserver(wires);
    [jack,...btns,...$$('[data-host-id]')].forEach(el=>resize.observe(el));
    document.fonts.ready.then(wires);
  }
  if(cam){
    const io=new IntersectionObserver(entries=>{
      visible=entries[0].isIntersecting;
      if(visible&&!replay){reset();demo()}
      else if(!visible&&!replay)reset();
    });
    io.observe(cam.parentElement);
  }
})();

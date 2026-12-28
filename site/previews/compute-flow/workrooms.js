// These walkthroughs never submit real commands. Occupancy is a property of
// the example pool, independent of the selected tool.
(() => {
 const root=document.querySelector('.w-work');
 if(!root)return;
 const id=+root.closest('[data-design]').dataset.design;
 const get=s=>root.querySelector(s), all=s=>[...root.querySelectorAll(s)];
 const put=(s,v)=>all(s).forEach(el=>el.textContent=v);
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const launch=all('[data-launch]'),stage=all('[data-step-key]');
 const users=all('[data-user]'),clock=get('#w-clock');
 const routes=get('.w-cables');
 const tools=['GitHub Actions','Python','pytest'];
 const animations=new Set();
 let task=clock?2:0;
 const pressed=(node,on)=>node.setAttribute('aria-pressed',String(on));
 function animate(node,frames,duration=460,delay=0){
   if(!node||reduced.matches)return;
   const a=node.animate(frames,{duration,delay,easing:'cubic-bezier(.23,.7,.24,1)',fill:'backwards'});
   animations.add(a);
   a.onfinish=()=>animations.delete(a);
 }
 function wiring(){
   if(!routes)return;
   const box=routes.getBoundingClientRect();
   if(!box.width)return;
   const pivot=get('.w-pivot img').getBoundingClientRect();
   const x=pivot.left-box.left+pivot.width*.5,y=pivot.top-box.top+pivot.height*.5;
   const vertical=get('.w-methods').getBoundingClientRect().bottom<=pivot.top;
   const end=all('.w-destinations>div');
   const draw=(a,b,c,d,on)=>{
     const mx=(a+c)/2,my=(b+d)/2;
     const data='M'+a+' '+b+' C'+(vertical?[a,my,c,my,c,d]:[mx,b,mx,d,c,d]).join(' ');
     return '<g '+(on?'data-running':'')+'><path d="'+data+'"/><path class="w-ray" pathLength="100" d="'+data+'"/><circle cx="'+a+'" cy="'+b+'" r="4" fill="currentColor"/><circle cx="'+c+'" cy="'+d+'" r="4" fill="currentColor"/></g>';
   };
   routes.innerHTML=launch.map((el,j)=>{
     const r=el.getBoundingClientRect();
     return draw(r.right-box.left-(vertical?r.width/2:0),r.bottom-box.top-(vertical?0:r.height/2),x,y,j===task);
   }).join('')+end.map(el=>{
     const r=el.getBoundingClientRect();
     return draw(x,y,r.left-box.left+(vertical?r.width/2:0),r.top-box.top+(vertical?0:r.height/2),el.hasAttribute('data-running'));
   }).join('');
 }
 function progress(k){
   root.dataset.currentStep=k;
   stage.forEach((btn,n)=>pressed(btn,k===n));
   const sample=[
    'Агент связывает каждый компьютер с вашим аккаунтом.',
    'Здесь ноутбук занят, а домашний ПК и Mac mini свободны.',
    ['После push сборка поступает из GitHub Actions.','Скрипт отправляет задачу через throng и mutacomp.','Плагин throngtest делит тесты на две части.'][task]
   ];
   put('[data-sample]',sample[k]);
 }
 function timeAt(t){
   const p=(t-9)/12;
   root.classList.toggle('is-night',t>=18);
   const point='translate('+(20+520*p)+'px,'+(135-480*p*(1-p))+'px)';
   for(const star of all('.w-sun,.w-moon'))star.style.transform=point;
   put('[data-moment]',t+':00');
   clock.setAttribute('aria-valuetext',t+':00');
   clock.style.setProperty('--fill',p*100+'%');
 }
 function show(j,init=false){
   animations.forEach(a=>a.cancel());animations.clear();
   task=j;
   const t=clock?+clock.value:0;
   const busy=clock?[true,t<13,t>=13&&t<18]:[true,...users.map(btn=>btn.getAttribute('aria-pressed')==='true')];
   if(clock)timeAt(t);
   const available=[1,2].filter(k=>!busy[k]);
   const used=j===2?available:available.length?[available.includes(j+1)?j+1:available[0]]:[];
   const host=used[0]===2?'Mac mini':'Домашний ПК';
   const status=k=>k===0||busy[k]?'Вы работаете':!used.includes(k)?'Свободен':
     ['Собирает проект','Выполняет скрипт',used.length===2?'Часть тестов':'Все тесты'][j];
   const summary=[
    host+' собирает проект. Отчёт появится в GitHub Actions.',
    host+(id===53?' сжимает фотографии. Результат получит скрипт.':' обрабатывает данные и возвращает результат в Python.'),
    used.length===2?'ПК и Mac mini делят тесты. Общий отчёт появится в pytest.':host+' запускает все тесты. Отчёт появится в pytest.'
   ];
   root.dataset.task=j;
   launch.forEach((v,k)=>pressed(v,k===j));
   all('[data-computer]').forEach(node=>node.toggleAttribute('data-running',used.includes(+node.dataset.computer)));
   all('[data-load]').forEach(node=>node.textContent=status(+node.dataset.load));
   all('[data-case-art]').forEach(node=>node.toggleAttribute('data-active',+node.dataset.caseArt===j));
   put('[data-message]',used.length?summary[j]:'Оба компьютера заняты. Освободите один, чтобы он принял задачу.');
   if(stage.length)progress(init?0:2);
   if(id===56){
     put('[data-print-title]',['Сборка готова','Данные готовы','Тесты пройдены'][j]);
     put('[data-delivery]',tools[j]);
     put('[data-recipient]',['Домашний ПК','Mac mini','ПК и Mac mini'][j]);
     put('[data-report]',['Успешно','128 файлов','48 из 48'][j]);
     put('[data-return]',['Отчёт в GitHub Actions','Ответ в скрипте Python','Отчёт в pytest'][j]);
   }
   if(id===55)put('.w-ground h2 em',['Сборку — пулу.','Расчёты — пулу.','Тесты — пулу.'][j]);
   wiring();
   if(init)return;
   animate(get('[data-message]'),[{opacity:.15,translate:'0 4px'},{opacity:1,translate:'0 0'}],320);
   animate(get('.w-ticket'),[{transform:'translateY(-98%)'},{transform:'translateY(0)'}],770);
   animate(get('.w-drop'),[{translate:'0 0',opacity:1},{translate:'0 36px',opacity:0},{translate:'0 0',opacity:0},{translate:'0 0',opacity:1}],610,350);
   animate(get('.w-pivot img'),[{scale:1},{scale:1.1},{scale:1}],530,90);
   animate(get('.w-layers [data-active] .w-ink'),[{opacity:1},{opacity:.94,offset:.7},{opacity:0}],650);
   animate(get('.w-layers [data-active] .w-paint'),[{clipPath:'inset(0 100% 0 0)'},{clipPath:'inset(0)'}],560,80);
   all('[data-running] .w-ray').forEach(p=>p.getAnimations().forEach(a=>a.currentTime=0));
 }
 launch.forEach((node,i)=>node.addEventListener('click',()=>show(i)));
 stage.forEach((node,i)=>node.addEventListener('click',()=>progress(i)));
 users.forEach(node=>node.addEventListener('click',()=>{
   pressed(node,node.getAttribute('aria-pressed')!=='true');show(task);
 }));
 if(clock)clock.addEventListener('input',()=>show(task));
 show(task,true);
 if(routes){
   const resize=new ResizeObserver(wiring);
   [routes,get('.w-pivot img'),...launch,...all('.w-destinations>div')].forEach(node=>resize.observe(node));
   document.fonts.ready.then(wiring);
 }
})();

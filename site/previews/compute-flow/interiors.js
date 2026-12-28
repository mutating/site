// Local examples only. Animations are interrupted as a unit on each new input.
(() => {
 const root=document.querySelector('.q-study');
 if(!root)return;
 const $=sel=>root.querySelector(sel),$$=sel=>[...root.querySelectorAll(sel)];
 const id=Number(root.closest('[data-design]').dataset.design);
 const expand=$('[data-expand]'),leads=$('.q-connect');
 const choices=$$('[data-intent]');
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const services=['GitHub Actions','Python','pytest'];
 const feedback=[
   'Домашний ПК собирает проект. Отчёт появится в GitHub Actions.',
   'Mac mini обрабатывает данные и возвращает результат скрипту.',
   'Домашний ПК и Mac mini выполняют тесты параллельно. Весь отчёт — в pytest.'
 ];
 const personal=[
   'Сборка после push выполняется на домашнем ПК. Отчёт появится в GitHub Actions.',
   'Скрипт с throng и mutacomp отправит команду на домашний ПК и получит результат.',
   'Плагин throngtest передаст долгие тесты домашнему ПК. Отчёт появится в pytest.'
 ];
 let intent=expand?2:0, active=[], animations=[];
 const set=(key,value)=>$$(key).forEach(node=>node.textContent=value);
 function run(node,frames,duration=380,delay=0){
   if(!node||reduced.matches)return;
   const anim=node.animate(frames,{duration,easing:'cubic-bezier(.23,.67,.34,1)',delay,fill:'backwards'});
   animations.push(anim);
 }
 function wire(){
   if(!leads)return;
   const area=leads.getBoundingClientRect(),globe=$('.q-core img').getBoundingClientRect();
   if(!area.width)return;
   const col=$('.q-buttons').getBoundingClientRect().bottom<=$('.q-endpoints').getBoundingClientRect().top;
   const x=globe.x-area.x+globe.width*.5,y=globe.y-area.y+globe.height*.5;
   const path=(u,v,a,b,hot)=>{
     const midX=(u+a)/2,midY=(v+b)/2;
     const d='M'+u+' '+v+' C'+(col?[u,midY,a,midY,a,b]:[midX,v,midX,b,a,b]).join(' ');
     return '<g class="'+(hot?'q-selected':'q-dim')+'"><path d="'+d+'"/>'+
       (hot?'<path d="'+d+'" pathLength="100" class="q-sweep"/>':'')+
       '<circle cx="'+u+'" cy="'+v+'" r="3.7"/><circle cx="'+a+'" cy="'+b+'" r="3.7"/></g>';
   };
   leads.innerHTML=choices.map((btn,j)=>{
     const b=btn.getBoundingClientRect();
     const start=col?[b.x-area.x+b.width*.5,b.bottom-area.y]:[b.right-area.x,b.top-area.y+b.height*.5];
     return path(...start,x,y,j===intent);
   }).join('')+$$('.q-endpoints>div').map((device,j)=>{
     const b=device.getBoundingClientRect();
     const end=col?[b.x-area.x+b.width*.5,b.top-area.y]:[b.left-area.x,b.top-area.y+b.height*.5];
     return path(x,y,...end,active.includes(j));
   }).join('');
 }
 function show(j,init=false){
   animations.forEach(a=>a.cancel());animations=[];
   const attached=!expand||expand.getAttribute('aria-pressed')==='true';
   const one=id===46||!attached;
   intent=j;
   active=(one||j===0)?[1]:j===1?[2]:[1,2];
   const state=['Вы работаете',j===0?'Сборка':j===1?(one?'Расчёт':'Свободен'):one?'Все тесты':'Тесты',j===0?'Свободен':j===1?'Расчёт':'Тесты'];
   root.dataset.job=j;
   choices.forEach((btn,k)=>btn.setAttribute('aria-pressed',String(k===j)));
   $$('[data-state]').forEach(el=>el.textContent=state[Number(el.dataset.state)]);
   $$('[data-channel]').forEach(el=>{
     const lit=active.includes(Number(el.dataset.channel));
     el.toggleAttribute('data-lit',lit);
   });
   set('[data-update]',one?personal[j]:feedback[j]);
   set('[data-program]',services[j]);
   set('[data-line]',['git push','throng + mutacomp','pytest + throngtest'][j]);
   if(expand){
     root.toggleAttribute('data-attached',attached);
     set('[data-count-pcs]',attached?'Три устройства':'Два устройства');
     set('[data-expand] span',attached?'Отключить Mac mini':'Подключить Mac mini');
   }
   const elevator=$('.q-shaft>div');
   if(elevator)elevator.style.top=active[0]===2?'83.333%':'50%';
   wire();
   if(init)return;
   const appear=[{opacity:.3,transform:'translateY(4px)'},{opacity:1,transform:'none'}];
   run($('[data-update]'),appear);run($('[data-line]'),appear);
   run($('.q-core img'),[{scale:1},{scale:1.076},{scale:1}],530);
   run($('.q-face'),[{opacity:.2,scale:.7},{opacity:1,scale:1}]);
   $$('.q-on').forEach(pic=>{
     if(pic.parentElement.hasAttribute('data-lit'))run(pic,[{filter:'brightness(1)'},{filter:'brightness(1.18)'},{filter:'brightness(1)'}],600,190);
   });
   $$('.q-drawn [data-lit] .q-host,.q-pool [data-lit]>img').forEach(node=>run(node,[{translate:'0 0'},{translate:'0 -6%'},{translate:'0 0'}],560,190));
   if(id===46)run($('.q-wire img'),[{scale:1},{scale:1.16,rotate:'15deg'},{scale:1}],520);
   if(id===50)run($('.q-rotate'),[{scale:.9},{scale:1}],270);
   $$('.q-sweep').forEach(x=>x.getAnimations().forEach(a=>a.currentTime=0));
 }
 choices.forEach((button,j)=>button.addEventListener('click',()=>show(j)));
 if(expand)expand.addEventListener('click',()=>{
   expand.setAttribute('aria-pressed',String(expand.getAttribute('aria-pressed')!=='true'));
   show(intent);
 });
 const next=$('[data-next]');
 if(next)next.addEventListener('click',()=>show((intent+1)%3));
 show(intent,true);
 if(leads){
   const resize=new ResizeObserver(wire);
   [leads,$('.q-core img'),...choices,...$$('.q-endpoints>div')].forEach(x=>resize.observe(x));
   document.fonts.ready.then(wire);
 }
})();

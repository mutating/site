document.addEventListener('DOMContentLoaded',()=>{
 const root=document.querySelector('.fc'), pop=root.querySelector('dialog');
 const all=s=>[...root.querySelectorAll(s)];
 const fields=all('[data-input]'),modes=all('[data-mode]'),labels=all('[data-v]');
 const pages=all('[data-view]'), banks=all('[data-bank]'), bars=all('[data-bar]'), curves=all('[data-line]');
 const ru=document.documentElement.lang==='ru',t=(a,b)=>ru?a:b;
 const locale=ru?'ru-RU':'en-US';
 const number=new Intl.NumberFormat(locale,{maximumFractionDigits:4});
 const exact=new Intl.NumberFormat(locale,{minimumFractionDigits:2,maximumFractionDigits:2});
 const num=n=>number.format(n);
 const cash=n=>n===null?'—':'$'+(Number.isInteger(n)?num(n):exact.format(n));
 const unit=n=>'$'+num(n);
 const plural=(n,one,few,many=one)=>ru?(n%100>=11&&n%100<=14?many:n%10===1?one:n%10>=2&&n%10<=4?few:many):n===1?one:few;
 const defaults={...initial,against:'buy'};
 const state={...defaults};
 const search=new URLSearchParams(location.search);
 if(parent!==window&&search.get('previewPool')==='org')state.pool='org';
 const local=location.protocol==='file:';
 const send=data=>{if(parent!==window)parent.postMessage(data,local?'*':location.origin)};
 function change(origin){
   render(origin);
   const {pool,...sample}=state;
   send({pool,sample});
 }
 addEventListener('message',e=>{
   if(e.source!==parent||(!local&&e.origin!==location.origin)||!e.data?.sample)return;
   const sample=e.data.sample;
   for(const key of Object.keys(defaults)){
     if(key==='pool'||!(key in sample))continue;
     const value=sample[key];
     if(key==='off'&&typeof value==='boolean')state.off=value;
     if(key==='kwh'&&value===null)state.kwh=null;
     if(modes.some(b=>b.dataset.mode===key&&b.dataset.value===String(value)))
       state[key]=typeof defaults[key]==='number'?Number(value):value;
     const field=fields.find(el=>el.type!=='checkbox'&&el.type!=='select-one'&&el.dataset.input===key);
     if(!field||!Number.isFinite(value))continue;
     if(value>=Number(field.min)&&value<=Number(field.max))state[key]=value;
   }
   state.idle=Math.min(state.idle,state.watts);
   render();
 });
 document.body.append(pop);
 const back=pop.querySelector('[data-back]'),scroller=pop.querySelector('.fc-scroll');
 const stack=[];
 function show(page,goBack=false){
    if(!goBack&&stack.at(-1)!==page)stack.push(page);
    for(const section of pages)section.hidden=section.dataset.view!==page;
    pop.querySelector('[data-open="all"]').hidden=page==='all';
    back.hidden=stack.length<2;
    if(!pop.open)pop.showModal();
    scroller.scrollTop=0;
    scroller.focus({preventScroll:true});
    pop.setAttribute('aria-label',pop.querySelector('section:not([hidden]) h4').textContent);
 }
 function chart(m){
   const max=Math.max(1,...Object.values(m.total));
   const y=n=>138-132*n/max;
   for(const g of curves){
     const k=g.dataset.line;
     g.style.display=m.total[k]===null?'none':'';
     g.querySelector('path').setAttribute('d','M3 '+y(m.through(k,0))+' L474 '+y(m.total[k]));
     g.querySelector('circle').setAttribute('cx',474);
     g.querySelector('circle').setAttribute('cy',y(m.total[k]));
   }
 }
 function render(origin=null){
   const s=state,m=estimate(s),{org,devices:n,available,fits,count,cost,total}=m;
   const term=num(s.months)+t(' мес.',' mo'),period=t('За ','Over ')+term;
   const dev=fits?num(n)+' '+(ru?plural(n,'устройство','устройства','устройств'):plural(n,'device','devices')):t('Недоступно','Unavailable');
   const vm=count+' '+t('ВМ',count===1?'VM':'VMs');
   const pc=count+' '+t('ПК',count===1?'PC':'PCs');
   const slots=count+' '+(ru?plural(count,'раннер','раннера','раннеров'):plural(count,'runner','runners'));
   const runnerText=slots+' 24/7',poolText=fits?dev+' Compute':t('Нет простоя','No idle time');
   const load=num(s.minutes),percent=s.availability+'%';
   const {plan:bundle}=m;
   const priceBasis=!s.minutes?t('Нет подключений','No devices required'):!fits?t('Пул недоступен','Pool unavailable'):org?dev+' × $3':
     (bundle.size===2?t('2 бесплатно','2 free'):t('Пакет на ','Bundle of ')+bundle.size+' ('+cash(bundle.price)+')')+
     (bundle.extra?' + '+num(bundle.extra)+' × $1':'');
   const delta=(k,full=false)=>m.saving(k,full?total:cost);
   const difference=(k,full=false)=>fits?cash(Math.abs(delta(k,full))):'—';
   const diffText=(k,full=false)=>!fits?t('Не хватает времени','Not enough time'):
     delta(k,full)===0?t('Одинаковая цена','Same price'):delta(k,full)>0?t('Экономия','Savings'):t('Доплата','Extra cost');
   const gap=k=>!fits?'—':delta(k)===0?t('Как Compute','Same as Compute'):
     t('На ',delta(k)>0?'+':'−')+difference(k)+(delta(k)>0?t(' дороже',' vs Compute'):t(' дешевле',' vs Compute'));
   const plan=s.plan==='free'?'Free':s.plan==='team'?'Pro / Team':t('Без скидки','No credit');
   const perMinute=unit(reference.hostedRate);
   const costBasis={
     git:load+t(' мин · ',' min · ')+plan,
     rent:vm+' × '+cash(s.rent),
     buy:pc+' · '+term,
     compute:fits?t('Пул ','Pool ')+cash(m.monthly)+t(' + свет ',' + power ')+cash(m.electricity):t('Мало времени','Short on time')
   };
   const fact={
     git:load+t(' мин',' min'),
     rent:vm+(s.rent===reference.rent?' · AWS':' · Linux'),
     buy:pc+' · '+term,
     compute:dev
   };
   const against={git:'GitHub',rent:t('Аренда','Rental'),buy:t('Покупка','Purchase')}[s.against];
   // The explanation always refers to the published rate, even if the visitor
   // has substituted a local power price in the actual invoice.
   const atBonaire=m.rate===bonaireRate?m:estimate({...s,kwh:null});
   const saved=atBonaire.saving('git');
   const bonaireComparison=!fits||!s.minutes?
     t('Так можно проверить, насколько выгоден Compute даже при высокой цене за кВт·ч.','This lets you check how Compute compares even with expensive power.'):
     saved>0?
       t(`Даже здесь при такой нагрузке Compute обходится на ${cash(saved)} в месяц дешевле раннеров GitHub.`,
         `Even here, Compute saves ${cash(saved)} a month compared with GitHub-hosted runners for this workload.`):
     saved<0?
       t(`При выбранной нагрузке по тарифу Бонайре раннеры GitHub дешевле на ${cash(-saved)} в месяц.`,
         `At the Bonaire rate, GitHub-hosted runners cost ${cash(-saved)} less per month for this workload.`):
       t('При выбранной нагрузке по этому тарифу Compute и раннеры GitHub стоят одинаково.','At this rate, Compute and GitHub-hosted runners cost the same for this workload.');
   pop.querySelector('[data-restore-rate]').hidden=m.rate===bonaireRate;
   const values={
     deviceText:dev,minutes:load,percent,runnerText,poolText,
     runnerMinutes:num(runnerMinutes),perDevice:num(m.perDevice),
     poolFormula:!s.minutes?t('Нет заданий','No jobs'):fits?load+' ÷ '+num(m.perDevice):t('Нет свободного времени','No idle time'),
     loadResult:!fits?t('При 0% простоя устройства не могут выполнять CI. Увеличьте долю свободного времени.','No device time is available at 0%. Increase idle time to run CI.'):
       !s.minutes?t('Заданий нет, подключать устройства для CI не нужно.','No CI jobs require a device.'):
       dev+' × '+num(m.perDevice)+' = '+num(available)+t(' мин в месяц.',' min/month.'),
     pc,vm,months:s.months,period,plan,pcQuote:pc+' × '+cash(s.buy),
     gross:cash(m.gross),credit:cash(m.credit),unitMinute:perMinute,
     buyUnit:cash(s.buy),rentUnit:cash(s.rent),hardware:cash(m.hardware),amortized:cash(m.amortized),
     pcPeriod:t('ПК оплачиваем сразу, цену делим на ','Spread the up-front PC price over ')+term,
     hours:num(m.hours),extra:num(m.extra),watts:num(s.watts),idle:num(s.idle),rate:unit(m.rate),
     idleHours:num(m.idleHours),kwh:num(m.kwh),pcKwh:num(m.pcKwh),pcPower:cash(m.pcPower),
     power:cash(m.electricity),powerQuote:fits?cash(m.electricity):'—',
     powerRule:s.off?t('Берём всю мощность при выполнении заданий.','Count full power draw during jobs.'):
       t('Устройства уже включены. Учитываем только разницу между нагрузкой и простоем. ','Devices are already on. Only the extra power above idle counts. ')+
       num(s.watts)+' − '+num(s.idle)+' = '+num(m.extra)+t(' Вт.',' W.'),
     bonairePrice:unit(bonaireRate),bonaireComparison,
     bundle:priceBasis,
     monthly:cash(m.monthly),poolSplit:fits?t('Пул ','Pool ')+cash(m.monthly)+t(' + свет ',' + power ')+cash(m.electricity):t('Мало времени для CI','Insufficient capacity'),
     offer:org?t('До 500 сотрудников — $3 за устройство в месяц. Для более крупных организаций цена по запросу.','Up to 500 employees, $3 per device per month. Larger organizations get a custom quote.'):
       t('Первые два устройства бесплатны. Пакеты на 7 и 12 устройств стоят $4 и $7,50 в месяц. Сверх пакета — $1 за устройство. Выбираем самый дешёвый вариант.','Two devices are free. Bundles of seven and twelve cost $4 and $7.50 a month. Each extra device costs $1. We select the cheapest option.'),
     gitMath:load+' × '+perMinute+' − '+cash(m.credit)+' = '+cash(cost.git),
     rentMath:costBasis.rent+' = '+cash(cost.rent),
     buyMath:cash(m.hardware)+' ÷ '+s.months+' + '+cash(m.pcPower)+' = '+cash(cost.buy),
     computeMath:fits?t('Пул ','Pool ')+cash(m.monthly)+t(' + свет ',' + power ')+cash(m.electricity)+t(' · без платы за минуты',' · no minute fees'):t('Не хватает свободного времени','Not enough idle time'),
     buyPhrase:diffText('buy',true)+t(' с Compute',' with Compute'),
     buyDiff:difference('buy',true),
     againstName:against,against:cash(cost[s.against]),againstBasis:costBasis[s.against],
     winText:diffText(s.against)+t(' в месяц',' per month'),winDiff:difference(s.against),
     status:load+t(' мин CI',' CI min')+' · '+runnerText+' · '+poolText+' · '+cash(cost.compute)
   };
   for(const k of Object.keys(cost)){
     values[k]=cash(cost[k]);values[k+'Total']=cash(total[k]);values[k+'Basis']=costBasis[k];values[k+'Fact']=fact[k];
     values[k+'Gap']=gap(k);
     values[k+'Benefit']=fits?diffText(k)+t(' с Compute в месяц',' with Compute per month'):t('В пуле не хватает минут','Not enough pool time');
     values[k+'Saving']=difference(k);
     values[k+'Delta']=fits?(delta(k)===0?t('Столько же, сколько на GitHub','Same price as GitHub'):t('На ','Compute is ')+difference(k)+(delta(k)>0?t(' меньше, чем на GitHub',' less than GitHub'):t(' больше, чем на GitHub',' more than GitHub'))):values.loadResult;
   }
   for(const span of labels)span.textContent=values[span.dataset.v];
   for(const button of modes)button.setAttribute('aria-pressed',String(String(s[button.dataset.mode])===button.dataset.value));
   for(const field of fields){
     const k=field.dataset.input;
     if(k==='idle')field.max=s.watts;
     if(field!==origin){
       if(k==='off')field.checked=s.off;
       else field.value=k==='kwh'?m.rate:s[k];
     }
     if(field.type==='range'){
       field.style.setProperty('--pos',100*s[k]/Number(field.max)+'%');
       field.setAttribute('aria-valuetext',k==='minutes'?values.status:percent+' · '+poolText);
     }
   }
   for(const bank of banks){
     const amount=bank.dataset.bank==='self'?count:(n??0);
     const shown=Math.min(bank.querySelectorAll('i').length,amount);
     const extra=bank.querySelector('small');
     extra.textContent=amount>shown?'+'+num(amount-shown):amount?'':'—';
     extra.hidden=shown===amount&&amount!==0;
     bank.querySelectorAll('i').forEach((node,i)=>node.hidden=i>=shown);
   }
   if(origin&&['availability','minutes'].includes(origin.dataset.input)&&!matchMedia('(prefers-reduced-motion:reduce)').matches){
     const blink=selector=>all(selector).forEach(el=>el.animate([{opacity:.42},{opacity:1}],{duration:200,easing:'ease-out'}));
     if(root.dataset.count!==String(count))blink('.fc-cap [data-v=runnerText],.fc-rent .fc-price,.fc-buy .fc-price,.fc-invoice .fc-price');
     if(root.dataset.devices!==String(n))blink('.fc-cap [data-v=poolText],.fc-compute .fc-price');
   }
   root.dataset.count=count;
   root.dataset.devices=n;
   const max=Math.max(1,...Object.values(cost));
   for(const bar of bars)bar.style.width=(100*cost[bar.dataset.bar]/max)+'%';
   if(curves.length)chart(m);
 }
 fields.forEach(field=>{
   const k=field.dataset.input;
   const update=()=>{
     if(k==='off')state.off=field.checked;
     else {
       if(!field.value||!field.validity.valid)return;
       state[k]=field.valueAsNumber;
       if(k==='watts')state.idle=Math.min(state.watts,state.idle);
     }
     change(field);
   };
   if(field.type==='number'&&k==='minutes'){
     field.addEventListener('focus',()=>field.select());
     field.addEventListener('keydown',e=>{
       if(e.key==='Enter'){
         if(field.validity.valid&&field.value)field.blur();
         else field.reportValidity();
       }
     });
   }
   field.addEventListener('input',update);
   field.addEventListener('change',()=>{update();render()});
   field.addEventListener('blur',()=>render());
 });
 function action(e){
   const b=e.target.closest('button');
   if(!b)return;
   const {open,fold,mode,value}=b.dataset;
   if(open)show(open==='against'?state.against:open);
   else if(b.hasAttribute('data-close'))pop.close();
   else if(b.hasAttribute('data-back')){stack.pop();show(stack.at(-1),true)}
   else if(fold){
     const expanded=b.getAttribute('aria-expanded')==='true';
     for(const other of all('[data-fold]')){
       const active=other===b&&!expanded;
       other.setAttribute('aria-expanded',String(active));
       document.getElementById(other.getAttribute('aria-controls')).hidden=!active;
     }
   }
   else if(mode){
     state[mode]=typeof state[mode]==='number'?Number(value):value;
     change();
   }else if(b.hasAttribute('data-restore-rate')){
     state.kwh=null;change();
   }else if(b.hasAttribute('data-reset')){
     Object.assign(state,defaults);change();
   }
 }
 root.addEventListener('click',action);
 pop.addEventListener('click',e=>{
   if(e.target===pop){
     const r=pop.getBoundingClientRect();
     if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)pop.close();
   }else action(e);
 });
 pop.addEventListener('close',()=>{stack.length=0});
 pop.addEventListener('keydown',e=>e.stopPropagation());
 render();
 send({requestSample:true});
});

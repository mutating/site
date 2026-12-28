document.addEventListener('DOMContentLoaded',()=>{
  const el=document.querySelector('.nx'), id=Number(el.dataset.design);
  const ru=document.documentElement.lang==='ru',t=(a,b)=>ru?a:b;
  const $=s=>el.querySelector(s),all=s=>[...el.querySelectorAll(s)];
  const fields=all('[data-field]'),outputs=all('[data-cost]'),modes=all('[data-mode]');
  const modal=$('dialog'),panes=all('[data-view]'),idle=$('[data-idle]');
  const state={...defaults,time:'20',route:'2',job:'tests',diff:'r'};
  if(parent!==window&&new URLSearchParams(location.search).get('previewPool')==='org')state.pool='org';
  const shortage=all('[data-shortage]'),fitButtons=all('[data-fit]');
  document.body.append(modal);
  const sendPool=()=>{
    if(parent!==window)parent.postMessage({pool:state.pool},location.protocol==='file:'?'*':location.origin);
  };

  function chart({minutes,charge,servers,pool,perMinute,credit,publicRepo,capacity:limit}){
    const capacity=Math.max(1,minutes,limit);
    const top=Math.max(charge(capacity),servers(capacity)*state.rent,pool+capacity*perMinute,1);
    const x=m=>480*m/capacity,y=cost=>154-144*cost/top;
    const cut=Math.min(capacity,credit/reference.hostedRate);
    const path=publicRepo?'M0 154H480':`M0 154H${x(cut)}L480 ${y(charge(capacity))}`;
    const set=(key,d)=>$('.n16-chart .'+key).setAttribute('d',d);
    set('hosted',path);
    set('area',path+'V154H0Z');
    let lease='M0 '+y(state.rent);
    for(let m=serverMinutes;m<capacity;m+=serverMinutes)lease+='H'+x(m)+'V'+y(servers(m+1)*state.rent);
    set('self',lease+'H480');
    set('compute',`M0 ${y(pool)}L${x(limit)} ${y(pool+limit*perMinute)}`);
    set('cursor','M'+x(minutes)+' 0V160');
    $('.n16-chart circle').setAttribute('cx',x(minutes));
    $('.n16-chart circle').setAttribute('cy',y(charge(minutes)));
  }

  function render(origin=null){
    const model=runnerEstimate(state,id,ru);
    const {vals,hosted,self,compute,minutes,publicRepo,sh,gh,capacity,fits,billed}=model;
    el.dataset.pool=modal.dataset.pool=state.pool;
    idle.checked=state.off;
    shortage.forEach(n=>n.hidden=fits);
    modal.querySelectorAll('[data-estimated]').forEach(n=>n.hidden=billed||publicRepo);
    modal.querySelector('[data-billed]').hidden=!billed;
    modal.querySelector('[data-full]').disabled=minutes===capacity;
    modal.querySelector('[data-field=idle]').disabled=state.off&&id!==28;
    el.style.setProperty('--available',state.availability+'%');
    for(const out of outputs){
      const k=out.dataset.cost;
      out.textContent=vals[k];
      if(['vsHost','vsRent','vsBuy'].includes(k)){
        const diff=k==='vsHost'?gh:k==='vsBuy'?model.ownership-compute*state.years*12:sh;
        out.dataset.balance=!fits||Math.abs(diff)<.005?'zero':diff>0?'save':'extra';
      }
    }
    for(const f of fields){
      const key=f.dataset.field;
      if(key==='runs')f.max=Math.min(5400,Math.floor(fleetMinutes/state.duration));
      if(key==='duration')f.max=Math.min(60,Math.floor(fleetMinutes/Math.max(1,state.runs)));
      if(key==='minutes'&&f.type==='range')f.max=Math.max(capacity,minutes,1);
      if(key==='idle')f.max=state.watts;
      if(f!==origin)f.value=key==='kwh'?model.tariff:key==='actual'?hosted:state[key];
      if(f.type==='range'){
        f.style.setProperty('--pct',(f.valueAsNumber-Number(f.min))/(Number(f.max)-Number(f.min))*100+'%');
        f.setAttribute('aria-valuetext',vals[key]);
      }
    }
    for(const b of modes)b.setAttribute('aria-pressed',String(String(state[b.dataset.mode])===b.dataset.value));
    modal.querySelector('.nx-cap u').style.width=Math.min(100,100*minutes/Math.max(1,capacity))+'%';
    if(id===11){
      const max=Math.max(.01,hosted,self,fits?compute:0);
      all('[data-bar]').forEach(bar=>bar.style.width=(bar.dataset.bar==='compute'&&!fits?0:100*model[bar.dataset.bar]/max)+'%');
    }
    if(id===13)all('[data-diff]').forEach(node=>node.hidden=node.dataset.diff!==state.diff);
    if(id===16)chart(model);
    if(id===20){
      const n={'9':11,'13':23,'16':6,'20':28}[state.time];
      $('[data-available]').textContent=n;
      all('.n20-windows i').forEach((win,i)=>win.classList.toggle('lit',(i*23+7)%36<n));
    }
    if(id===22){
      $('.n22-ring').style.setProperty('--filled',(publicRepo?0:Math.min(100,100*hosted/Math.max(.001,minutes*reference.hostedRate)))+'%');
      $('[data-verdict]').textContent=publicRepo?t('GitHub не берёт плату за стандартный раннер.','Standard GitHub runners are free.'):t('Сверх тарифа · ','Beyond the allowance · ')+vals.over+t(' мин',' min');
    }
    if(id===24)$('[data-job-name]').textContent=state.job;
    if(id===25){
      const org=state.pool==='org';
      all('.n25-nodes i').forEach((dot,i)=>dot.classList.toggle('on',org||i>=2));
      $('[data-plan-text]').textContent=org?t('7 × $3 за устройство','7 × $3 per device'):t('2 бесплатно + 5 в пакете','2 free + 5 in a bundle');
    }
    if(id===27)all('[data-pane]').forEach(node=>node.setAttribute('aria-hidden',String(node.dataset.pane!==state.route)));
    el.classList.toggle('nx-amount',[vals.bigRent,vals.hosted,vals.compute,vals.self].some(v=>v.length>7));
    el.classList.toggle('nx-long',Math.max(vals.vsHost.length,vals.vsRent.length)>18);
  }
  for(const f of fields){
    const apply=commit=>{
      const key=f.dataset.field;
      if(f.type==='number'&&!f.validity.valid&&!commit)return;
      let value=f.value;
      if(f.tagName==='INPUT'){
        if(!f.value){if(commit)render();return;}
        const unit=Number(f.step)||1;
        value=Math.min(Number(f.max),Math.max(Number(f.min),Math.round(f.valueAsNumber/unit)*unit));
        value=Number(value.toFixed(4));
      }
      if(key==='kwh'&&value===runnerEstimate(state,id,ru).tariff&&state.kwh==null)return;
      if(key==='actual'&&state.actual===null&&value===runnerEstimate(state,id,ru).hosted)return;
      if(key==='watts'&&value<state.idle)state.idle=value;
      state[key]=value;
      render(commit?null:f);
    };
    f.addEventListener('input',()=>apply(false));
    f.addEventListener('change',()=>apply(true));
    if(f.type==='number')f.addEventListener('blur',()=>{if(!f.validity.valid)apply(true)});
  }
  modes.forEach(btn=>btn.onclick=()=>{
    state[btn.dataset.mode]=btn.dataset.value;
    if(btn.dataset.mode==='pool')sendPool();
    render();
  });
  idle.onchange=()=>{state.off=idle.checked;render()};
  fitButtons.forEach(btn=>btn.onclick=()=>{
    state.availability=Math.ceil(runnerEstimate(state,id,ru).minutes/fleetMinutes*100);
    render();
  });
  modal.querySelector('[data-full]').onclick=()=>{
    const capacity=availableMinutes(state.availability);
    if(id===30)Object.assign(state,fullSchedule(capacity,state.duration));
    else state.minutes=capacity;
    render();
  };
  let fromCompare=false;
  function show(view){
    fromCompare=modal.open&&view!=='compare'&&(modal.dataset.view==='compare'||fromCompare);
    modal.dataset.view=view;
    panes.forEach(section=>{
      section.hidden=section.dataset.view!==view;
      if(!section.hidden)modal.querySelector('#nx-title').textContent=section.dataset.title;
    });
    modal.querySelector('[data-details]').hidden=view==='compare';
    modal.querySelector('[data-details]').textContent=fromCompare?t('К расчёту','Back to costs'):t('Весь расчёт','Full breakdown');
    if(!modal.open)modal.showModal();
    modal.querySelector('.nx-body').scrollTop=0;
    modal.querySelector('[data-back]').focus({preventScroll:true});
  }
  $('[data-calc]').onclick=()=>show('compare');
  [...all('[data-info]'),...modal.querySelectorAll('[data-info]')].forEach(btn=>btn.onclick=()=>show(btn.dataset.info));
  modal.querySelector('[data-details]').onclick=()=>show('compare');
  modal.querySelectorAll('[data-back]').forEach(btn=>btn.onclick=()=>modal.close());
  modal.querySelectorAll('form').forEach(f=>f.onsubmit=e=>{e.preventDefault();modal.close()});
  modal.querySelector('[data-reset]').onclick=()=>{
    if(modal.dataset.view==='power')Object.assign(state,{watts:defaults.watts,idle:defaults.idle,off:false,kwh:null});
    else if(modal.dataset.view==='server')Object.assign(state,{buy:defaults.buy,rent:defaults.rent,upkeep:0});
    else if(modal.dataset.view==='github')Object.assign(state,{actual:null,plan:defaults.plan});
    else {Object.assign(state,defaults);sendPool()}
    render();
  };
  modal.addEventListener('click',e=>{
    if(e.target!==modal)return;
    const r=modal.getBoundingClientRect();
    if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close();
  });
  if(id===15){
    const key=$('[data-run]'),steps=all('.n15-steps>span');
    const labels=ru?['Отправка…','Поиск устройства…','Проверка…','Повторить запуск']:['Pushing…','Finding a device…','Running checks…','Run again'];
    key.onclick=()=>{
      if(key.hasAttribute('aria-disabled'))return;
      key.setAttribute('aria-disabled','true');
      function run(i){
        key.querySelector('strong').textContent=labels[i];
        steps.forEach((step,j)=>step.classList.toggle('done',j<i));
        if(i===3)key.removeAttribute('aria-disabled');else setTimeout(()=>run(i+1),i===2?950:570);
      }
      run(matchMedia('(prefers-reduced-motion:reduce)').matches?3:0);
    };
  }
  render();
});

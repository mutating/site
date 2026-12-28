document.addEventListener('DOMContentLoaded',()=>{
  const network=document.getElementById('network');
  const root=network.querySelector('.pt-card');
  const $=s=>root.querySelector(s),all=s=>[...root.querySelectorAll(s)];
  const ru=document.documentElement.lang.startsWith('ru');
  const solo=document.body.classList.contains('p-isolated');
  const faces=network.querySelector('.compute-network__faces');
  const toggle=network.querySelector('button[aria-controls="network-pytest"]');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  if(!toggle.disabled&&toggle.getAttribute('aria-expanded')!=='true')toggle.click();
  delete faces.dataset.switched;

  let touched=false;
  const align=()=>{
    if(touched||location.hash)return;
    if(solo)scrollTo({top:0,behavior:'instant'});
    else network.scrollIntoView({block:'start',behavior:'instant'});
  };
  for(const type of ['wheel','touchstart','keydown','pointerdown'])addEventListener(type,()=>{touched=true},{once:true,passive:true});
  const header=document.querySelector('.tmc-header-shell');
  if(header){
    const measure=()=>{
      const inset=header.offsetHeight+(parseFloat(getComputedStyle(header).top)||0)+13;
      network.style.scrollMarginTop=faces.style.scrollMarginTop=Math.max(112,inset)+'px';
      align();
    };
    new ResizeObserver(measure).observe(header);
    measure();
  }
  align();
  document.fonts.ready.then(align);
  addEventListener('load',align,{once:true});
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
    align();
    document.documentElement.classList.remove('pt-boot');
  }));
  addEventListener('message',event=>{
    if(event.source!==parent||event.origin!==location.origin)return;
    if(['dark','light'].includes(event.data?.galleryTheme))document.documentElement.dataset.theme=event.data.galleryTheme;
  });
  addEventListener('keydown',event=>{
    if(event.defaultPrevented||event.ctrlKey||event.metaKey||event.altKey||event.target.closest('input,textarea,select,[contenteditable]'))return;
    if(event.key==='Escape'&&network.contains(event.target))return;
    if(parent!==window&&['ArrowLeft','ArrowRight','Escape'].includes(event.key)){
      event.preventDefault();parent.postMessage({galleryKey:event.key},location.origin);
    }
  });

  const variant=Number(root.dataset.design);
  const el=(tag,cls='',str='')=>{
    const e=document.createElement(tag);
    if(cls)e.className=cls;
    e.textContent=str;
    return e;
  };
  const press=(group,val)=>all('[data-'+group+']').forEach(b=>b.setAttribute('aria-pressed',String(b.getAttribute('data-'+group)===String(val))));
  const choose=(group,fn)=>all('[data-'+group+']').forEach(b=>b.addEventListener('click',()=>fn(b.getAttribute('data-'+group))));
  let size=2,batch=3,copyTimer,animationTimers=[];
  const local=()=>root.dataset.mode==='local';
  const run=$('[data-code=run]'),install=$('[data-code=install]'),config=$('[data-code=config]');
  const clearFeedback=()=>{
    clearTimeout(copyTimer);
    $('.pt-sr').textContent='';
    for(const b of all('[data-copy]')){
      delete b.dataset.state;
      b.dataset.tip=ru?'Копировать':'Copy';
    }
  };
  all('[data-copy]').forEach(button=>button.addEventListener('click',async()=>{
    const c=button.closest('.pt-code').querySelector('code'),value=c.textContent;
    let done=false;
    try{
      await navigator.clipboard.writeText(value);
      done=true;
    }catch{
      const field=el('textarea','pt-sr');
      field.value=value;
      root.appendChild(field);
      field.select();
      try{done=document.execCommand('copy')}catch{}
      field.remove();
      button.focus({preventScroll:true});
    }
    if(c.textContent!==value)return;
    if(!done)window.getSelection().selectAllChildren(c);
    clearFeedback();
    button.dataset.state=done?'done':'manual';
    button.dataset.tip=done?(ru?'Скопировано':'Copied'):(ru?'Нажмите Cmd/Ctrl + C':'Press Cmd/Ctrl + C');
    $('.pt-sr').textContent=button.dataset.tip;
    copyTimer=setTimeout(clearFeedback,1650);
  }));
  function explain(key){
    const field=variant===1?'step':'scene';
    press(field,key);
    all('[data-note]').forEach(e=>e.setAttribute('aria-hidden',String(e.dataset.note!==key)));
    all('[data-explain]').forEach(e=>e.classList.toggle('is-marked',e.dataset.explain===key));
  }
  function command(){
    clearFeedback();
    const remote=!local();
    install.replaceChildren(el('b','','pip'),' install throngtest');
    if(remote)install.append(' mutacomp\n',el('b','','mutacomp'),' init');
    if(config){
      config.replaceChildren(el('b','','[tool.throngtest]'),'\nbackend = ',el('s','',remote?'"mutacomp"':'"directories"'));
      if(remote)config.append('\npython = ',el('s','','"python3"'));
      config.append('\nisolates = ',el('i','','2'));
    }
    const arg=(flag,detail,role)=>{
      const e=el('span','pt-arg');
      e.append(el('i','',flag),el('s','',detail));
      if(role&&variant===1)e.dataset.explain=role;
      run.append(' ',e);
    };
    const py=el('b','','pytest');
    run.replaceChildren(py);
    if(variant===1)py.dataset.explain=remote?'output':'target';
    if(variant===4)run.append(' ',el('s','','test_total.py'));
    if(variant===7||variant===10)arg('-q','');
    if(!config){
      arg('--backend=','mutacomp','target');
      arg('--python=','python3','target');
    }
    if([1,2,3,6,9,10].includes(variant))arg('--isolates=',String(variant===10?4:size),'size');
    if(variant===6)arg('--tests-per-shard=',String(batch));
    // Reserve the same wrapped lines for the short local command.
    run.closest('pre').dataset.measure=run.textContent.replace(/\S/g,'0');
    if(!remote&&!config){
      for(const flag of [...run.querySelectorAll('.pt-arg')]){
        if(/^--(backend|python)=/.test(flag.textContent)){
          flag.previousSibling.remove();
          flag.remove();
        }
      }
    }
    if(variant===1){
      explain('target');
      run.onclick=e=>{
        const token=e.target.closest('[data-explain]');
        if(token&&window.getSelection().isCollapsed)explain(token.dataset.explain);
      };
    }
  }
  function setCount(value){
    size=Number(value);press('count-option',value);
    $('[data-count]').textContent=value;
    root.style.setProperty('--turn',(size-1)*73-110+'deg');
    const boxes=$('.pt-packs');
    boxes.replaceChildren();
    for(let i=0;i<size;i++){
      const row=el('div');
      for(let j=0;j<12/size;j++)row.append(el('i'));
      boxes.append(row);
    }
    $('.pt-equation').textContent=ru?['','Одна группа · все 12 тестов','2 группы по 6 тестов','3 группы по 4 теста','4 группы по 3 теста'][size]:(size===1?'One group · all 12 tests':size+' groups of '+12/size+' tests');
    command();
  }
  function setBatch(value){
    batch=Number(value);press('batch',value);
    const chunks=$('.pt-chunks');
    chunks.replaceChildren();
    for(let j=0;j<12/batch;j++){
      const box=el('div');
      box.append(el('small','','0'+(j+1)));
      for(let i=0;i<batch;i++)box.append(el('i'));
      chunks.append(box);
    }
    const count=12/batch;
    $('.pt-summary').textContent=ru?
     (count===6?'6 групп':count+' группы')+' · до двух одновременно':
     count+' groups · up to two at a time';
    command();
  }
  function stop(){
    animationTimers.forEach(clearTimeout);animationTimers=[];
    root.removeAttribute('data-playing');
    if($('[data-phase]'))$('[data-phase]').textContent='12 passed';
  }
  function play(){
    stop();void root.offsetWidth;
    root.dataset.playing=reduced.matches?'still':'run';
    const phase=$('[data-phase]');
    if(phase){
      phase.textContent='collected 12 items';
      animationTimers.push(setTimeout(()=>{phase.textContent=local()?'directories':'mutacomp'},520));
      animationTimers.push(setTimeout(()=>{phase.textContent='12 passed'},1460));
    }
    $('.pt-sr').textContent=ru?'Пример отчёта. 12 тестов пройдено.':'Sample report. 12 tests passed.';
    animationTimers.push(setTimeout(stop,reduced.matches&&!phase?500:2150));
  }
  function setMode(mode,notify){
    if(notify&&mode===root.dataset.mode)return;
    stop();root.dataset.mode=mode;
    press('place',mode);
    command();
    if(notify&&parent!==window)parent.postMessage({testMode:mode},location.origin);
    if(notify&&!reduced.matches){
      for(const c of all('pre code'))c.animate([{opacity:.57},{opacity:1}],{duration:240,easing:'ease-out'});
    }
  }
  choose('place',mode=>setMode(mode,true));
  choose('step',explain);
  choose('scene',explain);
  choose('case',val=>{press('case',val);root.dataset.status=val});
  choose('count-option',setCount);
  $('.pt-dial')?.addEventListener('click',()=>setCount(size%4+1));
  choose('batch',setBatch);
  if(variant===3)setCount('2');
  if(variant===6)setBatch('3');
  $('[data-play]')?.addEventListener('click',play);
  setMode(new URL(location.href).searchParams.get('mode')==='local'?'local':'cluster',false);
});

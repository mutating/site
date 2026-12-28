document.addEventListener('DOMContentLoaded',()=>{
  const network=document.getElementById('network');
  const root=network.querySelector('.py-layout');
  const $=s=>root.querySelector(s),all=s=>[...root.querySelectorAll(s)];
  const ru=document.documentElement.lang.startsWith('ru');
  const solo=document.body.classList.contains('p-isolated');
  const faces=network.querySelector('.compute-network__faces');
  const toggle=network.querySelector('button[aria-controls="network-python"]');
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
  align();
  document.fonts.ready.then(align);
  addEventListener('load',align,{once:true});
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
    align();
    document.documentElement.classList.remove('py-boot');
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

  async function copy(text,button){
    try{
      await navigator.clipboard.writeText(text);
    }catch{
      const field=document.createElement('textarea');
      field.style.cssText='position:fixed;left:0;top:0;opacity:0';
      field.value=text;document.body.append(field);field.select();
      const ok=document.execCommand('copy');
      field.remove();button.focus({preventScroll:true});
      return ok;
    }
    return true;
  }
  all('[data-copy]').forEach(b=>{
    let timer;
    b.onclick=async()=>{
      const code=$(`[data-lang="${b.dataset.copy}"] code`);
      const ok=await copy(code.textContent,b);
      if(!ok){
        const range=document.createRange();range.selectNodeContents(code);
        const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
      }
      b.dataset.state=ok?'ok':'manual';
      b.title=ok?b.dataset.done:(ru?'Нажмите Ctrl/Cmd + C':'Press Ctrl/Cmd + C');
      $('.py-feedback').textContent=b.title;
      clearTimeout(timer);
      timer=setTimeout(()=>{delete b.dataset.state;b.title=b.dataset.hint;$('.py-feedback').textContent=''},1700);
    };
  });

  if(root.hasAttribute('data-sdk'))return;

  function onSelect(key,callback){
    const buttons=all('[data-'+key+']');
    const choose=i=>{
      buttons.forEach((b,j)=>b.setAttribute('aria-pressed',i===j));
      root.dataset[key]=i;callback(i);
    };
    buttons.forEach((b,i)=>{b.onclick=()=>choose(i)});
    if(buttons.length)choose(buttons.findIndex(b=>b.getAttribute('aria-pressed')==='true'));
    return choose;
  }
  const remote=$('.py-hint')?.textContent;
  const folder=$('.py-folder span');
  const remoteTip=folder.textContent;
  const localTip=ru?'При локальном запуске файлы остаются на вашем устройстве.':'Local runs keep your files on this device.';
  onSelect('runner',i=>{
    $('[data-backend]').textContent=i?'"mutacomp"':'"directories"';
    $('.py-hint').textContent=i?remote:$('.py-hint').dataset.local;
    folder.textContent=i?remoteTip:localTip;
  });
  onSelect('probe',i=>{
    $('[data-command]').textContent=['"uname -sm"','"uname -m"','"python3 -V"'][i];
    $('.py-answer samp').textContent=['Linux aarch64','aarch64','Python 3.12.3'][i];
  });
  const tourSteps=all('.py-tour [data-backend], .py-tour [data-command], .py-tour .py-stdout');
  const explain=onSelect('explain',i=>{
    all('.py-notes p').forEach((p,j)=>p.hidden=i!==j);
    tourSteps.forEach((step,j)=>step.classList.toggle('is-read',i===j));
  });
  all('.py-tour .pl').forEach(line=>line.onclick=event=>{
    if(!getSelection().isCollapsed)return;
    if(line.querySelector('[data-command]')){
      explain(event.target.closest('.py-tail, i:first-child')?2:1);
    }else if(line.textContent)explain(0);
  });
  const demo=$('.py-demo-play');
  if(demo){
    const messages=ru?['Скрипт передаёт uname -sm в Compute.','Свободная машина запускает команду в изоляте.','Пример ответа в stdout — Linux aarch64.']
      :['The script sends uname -sm to Compute.','An idle machine runs it inside an isolate.','Example response in stdout — Linux aarch64.'];
    let timer;
    function step(i){
      root.dataset.phase=i;
      $('[data-status]').textContent=messages[i];
      if(i<2)timer=setTimeout(()=>step(i+1),1500);
    }
    demo.onclick=()=>{clearTimeout(timer);step(reduced.matches?2:0)};
  }
});

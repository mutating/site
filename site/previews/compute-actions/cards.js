document.addEventListener('DOMContentLoaded',()=>{
  const panel=document.getElementById('network');
  const box=panel.querySelector('.ac');
  const variant=Number(box.dataset.design);
  const ru=document.documentElement.lang==='ru';
  const where=s=>box.querySelector(s),all=s=>Array.from(box.querySelectorAll(s));
  const faces=panel.querySelector('.compute-network__faces');
  const select=panel.querySelector('[aria-controls="network-github"]');
  const local=location.protocol==='file:';
  const solo=document.body.classList.contains('ci-solo');
  if(local)panel.querySelectorAll('a[href^="/"]').forEach(a=>{
    a.href=new URL(a.getAttribute('href'),'https://mutating.tech/').href;
  });
  const reduce=matchMedia('(prefers-reduced-motion:reduce)');
  if(!select.disabled&&select.getAttribute('aria-expanded')!=='true')select.click();
  delete faces.dataset.switched;
  let touched=false;
  const align=()=>{
    if(touched||location.hash)return;
    if(solo)scrollTo({top:0,behavior:'instant'});
    else panel.scrollIntoView({block:'start',behavior:'instant'});
  };
  for(const ev of ['touchstart','wheel','keydown','pointerdown'])addEventListener(ev,()=>{touched=true},{once:true,passive:true});
  const header=document.querySelector('.tmc-header-shell');
  if(header){
    const pos=()=>{
      const gap=header.offsetHeight+(parseFloat(getComputedStyle(header).top)||0)+12;
      panel.style.scrollMarginTop=faces.style.scrollMarginTop=Math.max(112,gap)+'px';
      align();
    };
    new ResizeObserver(pos).observe(header);
    pos();
  }
  align(); document.fonts.ready.then(align);
  addEventListener('load',align,{once:true});
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
    align();document.documentElement.classList.remove('ci-boot');
  }));
  addEventListener('message',e=>{
    if(e.source!==parent||(e.origin!==location.origin&&!(local&&e.origin==='null')))return;
    if(['dark','light'].includes(e.data?.theme))document.documentElement.dataset.theme=e.data.theme;
  });
  addEventListener('keydown',e=>{
    if(document.querySelector("dialog[open]")||e.defaultPrevented||e.altKey||e.metaKey||e.ctrlKey||e.target.closest('input,select,textarea,[contenteditable]'))return;
    if(e.key==='Escape'&&panel.contains(e.target)&&panel.querySelector('[aria-expanded="true"].compute-network__toggle'))return;
    if(window!==parent&&['ArrowLeft','ArrowRight'].includes(e.key)){
       e.preventDefault();parent.postMessage({key:e.key},local?'*':location.origin);
    }
  });
  if(variant>=31)return;
  const flash=elem=>{
    if(!reduce.matches)elem.animate([{opacity:.5,transform:'translateY(4px)'},{opacity:1,transform:'none'}],{duration:230,easing:'ease-out'});
  };
  const options=all('[data-set]');
  options.forEach((tab,i)=>tab.onclick=()=>{
    if(tab.getAttribute('aria-pressed')==='true')return;
    options.forEach((b,k)=>b.setAttribute('aria-pressed',String(k===i)));
    all('[data-pane]').forEach((p,k)=>{
      p.setAttribute('aria-hidden',String(i!==k));if(i===k)flash(p);
    });
    if(variant===7){
      const sum=['$0','$4',ru?'$7,50':'$7.50'][i];
      where('[data-base]').textContent=sum;
      where('[data-bill]').textContent=sum;
      where('[data-plan]').textContent=ru?['2 личных устройства','7 личных устройств','12 личных устройств'][i]:[2,7,12][i]+' personal devices';
      flash(where('[data-bill]'));
    }
  });
  const log=where('[data-log]');
  if(log)log.onclick=()=>{
    const element=where('#ac-example-log');
    element.hidden=!element.hidden;
    log.setAttribute('aria-expanded',String(!element.hidden));
    if(!element.hidden)flash(element);
  };
  const minutes=where('#ac-min');
  if(minutes){
    const fmt=new Intl.NumberFormat(ru?'ru-RU':'en-US');
    const adjust=()=>{
      const qty=fmt.format(minutes.valueAsNumber);
      minutes.style.setProperty('--percentage',((minutes.value-minutes.min)/(minutes.max-minutes.min))*100+'%');
      minutes.setAttribute('aria-valuetext',qty+(ru?' минут, $0':' minutes, $0'));
      where('output').textContent=qty;
    };
    minutes.oninput=adjust;adjust();
  }
  if(variant===4){
    let count=3;
    function refresh(){
      all('[data-step]').forEach(b=>b.disabled=(count===1&&b.dataset.step==='-1')||(count===4&&b.dataset.step==='1'));
      where('[data-count]').textContent=count;
      all('.ac-unit').forEach((el,i)=>{
        el.dataset.on=i<count;
        const title=el.querySelector('b');title.textContent=i<count?title.dataset.job:'—';
      });
      all('.ac-gauge i').forEach((el,i)=>el.classList.toggle('lit',i<count*5));
      where('[data-total]').textContent=ru?(count===1?'Одно задание':count+' задания одновременно'):(count===1?'One job':count+' jobs in parallel');
    }
    all('[data-step]').forEach(b=>b.onclick=()=>{
      count=Math.max(1,Math.min(4,count+Number(b.dataset.step)));refresh();
    });refresh();
  }
  const steps=all('[data-open]');
  steps.forEach((b,i)=>b.onclick=()=>{
    const opening=b.getAttribute('aria-expanded')!=='true';
    steps.forEach((btn,j)=>{
      const detail=where('#ac-step-'+j);
      const active=i===j&&opening;btn.setAttribute('aria-expanded',String(active));detail.hidden=!active;
      if(active)flash(detail);
    });
  });
  const push=where('[data-push]');
  if(push){
    const term=where('.ac-term');
    const status=where('[data-announce]');
    const messages=ru?['Отправка…','Поиск устройства…','Идёт сборка…','Повторить запуск']:['Pushing…','Finding a device…','Building…','Run again'];
    const play=i=>{
      term.dataset.phase=i;where('[data-button]').textContent=messages[i];
      all('.ac-log>div').forEach((row,j)=>{row.dataset.done=j<i;if(j<i&&j===i-1)flash(row)});
      if(i===3){
        push.removeAttribute('aria-disabled');
        status.textContent=ru?'Демо завершено. Сборка прошла.':'Demo complete. Build passed.';
      }else setTimeout(()=>play(i+1),i===2?980:580);
    };
    push.onclick=()=>{
      if(push.hasAttribute('aria-disabled'))return;
      push.setAttribute('aria-disabled','true');status.textContent='';play(reduce.matches?3:0);
    };
    all('.ac-log>div').forEach(row=>row.dataset.done='false');
  }
});

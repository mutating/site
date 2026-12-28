(() => {
  const root=document.querySelector('#network[data-design]'), mode=Number(root.dataset.design);
  const $=selector=>root.querySelector(selector), $$=selector=>[...root.querySelectorAll(selector)];
  const panel=$('.compute-network__panel'), setup=$('.compute-network__setup'), guide=$('.compute-network__guide');
  const hits=$$('.e-hit'), rows=$$('.e-row');
  const attrs=new URLSearchParams(location.search), solo=document.body.classList.contains('e-single');
  const prefersReduced=matchMedia('(prefers-reduced-motion: reduce)');
  const narrow=matchMedia('(max-width: 712px)');
  const paths={
    close:'M6 6l12 12M18 6 6 18', plus:'M5 12h14M12 5v14', down:'M5 9l7 7 7-7',
    left:'M20 12H4m7-7-7 7 7 7',right:'M4 12h16m-7-7 7 7-7 7',
    replay:'M4 11a8 8 0 1 1 2.3 6.6M4 5v6h6', back:'M12 5 5 12l7 7', forward:'M9 5l7 7-7 7',
    check:'m5 12 5 5 9-10',go:'M6 18 18 6M7 6h11v11',play:'M7 4 20 12 7 20Z',
    print:'M7 8V3h10v5m0 9h3a1 1 0 0 0 1-1v-6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v6a1 1 0 0 0 1 1h3m0-4h10v8H7zM17 11h1',
    flip:'M3 11a9 9 0 1 1 2 7m-2-7 5-5m-5 5L1 6', code:'m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
    chat:'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-7l-6 4v-4H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm3 7h.1m3.9 0h.1m3.9 0h.1'
  };
  const icon=name=>`<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
  const art=(name,cl='')=>`<img class="e-art ${cl}" src="art/${name}.webp" alt="" draggable="false" decoding="async">`;
  const close=(label='Свернуть подробности')=>`<button type="button" class="e-x" data-close aria-label="${label}" title="${label}">${icon('close')}</button>`;
  const label=text=>`<span class="e-label">${text}</span>`;
  const headline=t=>`<h3 class="e-heading">${t.headline}<br><em>${t.accent}</em></h3>`;
  const controls=()=>`<div class="e-switch" role="group" aria-label="Способ запуска">${stories.map((t,i)=>`<button type="button" data-topic="${i}" aria-pressed="${i===active}">${t.short}</button>`).join('')}</div>`;
  const top=(name,switcher=true)=>`<div class="e-top">${label(name)}${switcher?controls():''}${close()}</div>`;
  const replay=text=>`<button type="button" data-repeat class="e-repeat">${icon('replay')} ${text}</button>`;
  const two=n=>String(n).padStart(2,'0');
  const slots=['','plus','flip','down','forward','code','play','left','down','print','chat'];
  let active=-1,step=0,question=-1,free=[true,false,true],lastFocus;
  let motion,scrollFrame,popFrame,labTimer,loaded=false,interacted=false;
  const host=document.createElement('div');
  host.id='method-detail'; host.hidden=true; host.className='e-detail';
  host.setAttribute('role','region'); host.tabIndex=-1;
  const innerMode=[2,4,7].includes(mode), swapMode=[6,10].includes(mode), extend=[3,5,8,9].includes(mode);
  if(innerMode)panel.append(host);else root.append(host);
  hits.forEach((button,i)=>{
    button.setAttribute('aria-controls','method-detail');
    button.closest('article').querySelector('.e-mark').innerHTML=icon(slots[mode]);
    button.addEventListener('click',()=>show(i===active?-1:i));
  });
  function announce() {
    if(parent!==window)parent.postMessage({details:true,mode,topic:active<0?'':stories[active].id},location.origin);
  }
  function animate(el,frames,duration=420,delay=0) {
    if(!prefersReduced.matches && loaded)
      return el.animate(frames,{duration,delay,easing:'cubic-bezier(.21,.78,.2,1)',fill:'backwards'});
  }
  function reveal(el,how='nearest',instant=false){
    cancelAnimationFrame(scrollFrame);
    scrollFrame=requestAnimationFrame(()=>{
      if(!el?.isConnected)return;
      const box=el.getBoundingClientRect();
      const top=solo?16:Math.max(105,parseFloat(getComputedStyle(root).scrollMarginTop)||0);
      const room=innerHeight-top-16;
      if(box.top>=top-2&&box.bottom<=innerHeight-14&&how!=='start')return;
      let dy=box.top-top;
      if(how==='nearest'&&box.height<room&&box.top>top)dy=box.bottom-innerHeight+16;
      if(Math.abs(dy)<3)return;
      scrollBy({top:dy,behavior:instant||prefersReduced.matches?'instant':'smooth'});
    });
  }
  const list=(items,kind)=>`<ol class="e-list ${kind}">${items.map((e,i)=>`<li><b>${two(i+1)}</b><div>${e}</div></li>`).join('')}</ol>`;
  function drawRoute(t){
    const link=`<div class="e-wire" aria-hidden="true"><svg viewBox="0 0 120 40" preserveAspectRatio="none"><path d="M0 20 Q24 20 30 12 T60 20 T90 28 T120 20"/><path d="M0 20 Q24 20 30 12 T60 20 T90 28 T120 20" pathLength="100"/></svg></div>`;
    return `${top('Путь задачи')}<div class="e-route">${t.route.map((pic,j)=>`<div class="e-station" style="--i:${j}">
      <div class="e-halo">${art(pic)}${j<2?link:''}</div>
      <h4>${t.nodes[j]}</h4><p>${t.path[j]}</p></div>`).join('')}</div>${replay('Повторить маршрут')}`;
  }
  function terminal(t){
    const example=t.sample.split('\n').map(line=>line
      .replace(/('[^']*')/g,'<i>$1</i>')
      .replace(/\b(from|import|with|as|print|pip|pytest|git)\b/g,'<b>$1</b>')).join('\n');
    return `${top('Пример запуска')}<div class="e-console">
      <div>${headline(t)}<p>${t.consoleNote}</p>${replay('Показать запуск ещё раз')}</div>
      <div class="e-window"><div class="e-bar"><i></i><i></i><i></i>${t.terminal}</div>
      <pre>${example}</pre><div class="e-log">${t.lines.map((line,j)=>`<span style="--i:${j}">${line}</span>`).join('')}</div></div>
    </div>`;
  }
  function slide(t){
    const part=t.chapters[step];
    return `${top('По шагам')}<div class="e-film" data-frame="${step}">
      <div class="e-film-copy">${label(`Кадр ${two(step+1)} / 03`)}
        <h3 class="e-heading">${part[0]}<br><em>${part[1]}</em></h3><p>${[t.setup,t.run,t.result][step]}</p>
      </div>
      <div class="e-film-art" aria-hidden="true"><div></div>${art(t.pictures[step])}</div>
    </div><div class="e-scrub">
      <div class="e-frames" aria-label="Кадры">${t.names.map((name,j)=>`<button data-step="${j}" aria-label="${name}" aria-pressed="${step===j}"><b>${two(j+1)}</b><span>${name}</span></button>`).join('')}</div>
      <div class="e-prev-next"><button class="e-x" data-step="${step-1}" ${step===0?'disabled':''} aria-label="Назад">${icon('left')}</button>
      <button class="e-action" ${step===2?'data-close':`data-step="${step+1}"`}>${step===2?'К списку':'Дальше'} ${icon(step===2?'check':'right')}</button></div></div>`;
  }
  const computers=[['Mac mini','baymini'],['MacBook Pro','baybook'],['Mac Studio','baypc']];
  function lab(t){
    return `${top('Пример пула')}<div class="e-lab">
      <div class="e-lab-lead"><h3 class="e-heading">Кто возьмёт<br><em>задачу?</em></h3><p>${t.lab}</p></div>
      <div class="e-bench"><div class="e-bench-label">Нажмите на компьютер, чтобы изменить его статус</div>
      <div class="e-hosts">${computers.map(([name,pic],i)=>`<button data-host="${i}" aria-pressed="${free[i]}">
        <span class="e-meter"></span>${art(pic)}<strong>${name}</strong><span class="e-chip">${free[i]?'Свободен':'Занят'}</span></button>`).join('')}</div>
      </div>
    </div><div class="e-lab-footer"><button class="e-action" data-launch>${icon('play')} ${t.action}</button>
      <p role="status" class="e-lab-result"></p></div>`;
  }
  function updateLab(run=false) {
    clearTimeout(labTimer);
    const t=stories[active], count=free.filter(Boolean).length;
    const status=$('.e-lab-result'),launch=$('[data-launch]');
    const selected=free.findIndex(Boolean);
    const buttons=$$('[data-host]');
    const prefix=active===2?`По ${12/count} ${count===3?'теста':'тестов'} на каждую машину.`:`Задание возьмёт ${computers[selected]?.[0]}.`;
    buttons.forEach((b,i)=>{
      b.setAttribute('aria-pressed',String(free[i]));
      b.querySelector('.e-chip').textContent=free[i]?'Свободен':'Занят';
      b.querySelector('.e-meter').textContent=free[i]&&(active===2||selected===i)?(active===2?`${12/count} ${count===3?'теста':'тестов'}`:t.artifact):'';
      b.dataset.used=free[i]&&(active===2||selected===i);
      b.classList.toggle('is-running',run&&b.dataset.used==='true');
    });
    launch.disabled=count===0||run;
    if(count===0){status.textContent=active===0?'Все заняты. Сборка завершится ошибкой. Освободите Mac и повторите запуск.':'Все заняты. Освободите хотя бы один компьютер для примера.';return}
    if(!run){status.textContent=prefix+' Запустите пример, чтобы увидеть результат.';return}
    status.textContent=prefix+' Выполняем задачу…';
    labTimer=setTimeout(()=>{
      status.innerHTML=`<strong>${icon('check')} ${t.shortResult}</strong> ${t.applied}`;
      launch.disabled=false;
      buttons.forEach(b=>b.classList.remove('is-running'));
    },prefersReduced.matches?0:1200);
  }
  function receipt(t){
    return `${top('Пример выполнения')}<div class="e-print">
      <div class="e-brief">${headline(t)}<p>${t.setup}</p><p>${t.run}</p>${replay('Напечатать ещё раз')}</div>
      <div class="e-printer">${art('feedunit')}<div class="e-out"><div class="e-ticket">
      <div class="e-ticket-title">Mutating Compute <span>№ 00${active+1}</span></div><h4>${t.short}</h4>
      <dl>${t.receipt.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>
      <strong>${t.total}</strong><div class="e-barcode"></div></div></div></div>
    </div>`;
  }
  function conversation(t){
    return `<div class="e-keys"><div class="e-top">${label('Способ запуска')}${close('Вернуться к списку')}</div>
      <div class="e-keylist">${stories.map((topic,i)=>`<button data-topic="${i}" aria-pressed="${active===i}">${art(topic.icon)}<span>${topic.short}</span></button>`).join('')}</div>
    </div><div class="e-talk"><div class="e-top">${label(t.title)}${close()}</div>
      <div class="e-speech" aria-live="polite"><div class="e-ask">${question<0?t.ask:t.faq[question][0]}</div>
      <div class="e-answer">${art('anemone')}<div>${question<0?t.intro:t.faq[question][1]}</div></div></div>
      <div class="e-questions" role="group" aria-label="Подробнее">${t.faq.map(([q],j)=>`<button data-question="${j}" aria-pressed="${question===j}">${q}</button>`).join('')}</div>
    </div>`;
  }
  function template(t){
    switch(mode){
      case 1: return list(t.inline,'e-accordion');
      case 2: return `<div class="e-face">${top(t.short,false)}${headline(t)}<p>${t.setup}</p><p>${t.path[1]} ${t.inline[2]}</p>${art(t.poster)}</div>`;
      case 3: return drawRoute(t);
      case 4: return `<button class="e-back" data-close>${icon('left')} Все способы</button>
        <div class="e-column">${label(t.short)}${headline(t)}
        <p>${t.setup}</p><p>${t.run}</p><aside>${icon('check')}<p>${t.result}</p></aside></div>
        <div class="e-bottom"><span class="e-dots">${stories.map((s,i)=>`<button data-topic="${i}" aria-label="${s.short}" aria-pressed="${active===i}"></button>`).join('')}</span>
        <button class="e-next" data-topic="${(active+1)%3}">${stories[(active+1)%3].short} ${icon('right')}</button></div>`;
      case 5: return terminal(t);
      case 6: return slide(t);
      case 7: return `<div class="e-pop">${close()}<div class="e-pop-title">${art(t.route[0])}<h3>${t.short}</h3></div>
        <div class="e-pop-body">${['Что настроить','Что произойдёт','Где результат'].map((name,j)=>`<div><b>${name}</b><p>${t.inline[j]}</p></div>`).join('')}</div></div>`;
      case 8: return lab(t);
      case 9: return receipt(t);
      case 10: return conversation(t);
    }
  }
  function actionMotion() {
    if(mode===3 || mode===5) {
      const parent=mode===3?$('.e-route'):$('.e-log');
      parent.getAnimations({subtree:true}).forEach(a=>{a.cancel();a.play()});
    }
    if(mode===9)animate($('.e-ticket'),[{transform:'translateY(-98%)'},{transform:'translateY(0)'}],950);
  }
  function anchorPop(){
    if(mode!==7||active<0)return;
    if(narrow.matches){
      if(host.parentNode!==rows[active])rows[active].append(host);
    }else{
      if(host.parentNode!==panel)panel.append(host);
      const row=rows[active].getBoundingClientRect(),box=panel.getBoundingClientRect();
      const center=row.top+row.height/2-box.top;
      const y=Math.max(12,Math.min(center-host.offsetHeight/2,box.height-host.offsetHeight-14));
      host.style.top=y+'px';
      host.style.setProperty('--pointer',Math.max(22,Math.min(host.offsetHeight-22,center-y))+'px');
    }
  }
  function redraw(which,dir=1) {
    host.innerHTML=template(stories[active]);
    if(which)host.querySelector(which)?.focus({preventScroll:true});
    if(mode===6)animate($('.e-film'),[{opacity:.3,transform:`translateX(${dir*3}%)`},{opacity:1,transform:'none'}]);
    if(mode===10)animate($('.e-answer'),[{opacity:0,transform:'translateY(12px)'},{opacity:1,transform:'none'}],320,90);
    if(mode===8)updateLab();
    if(mode===9)actionMotion();
    if(mode===7)anchorPop();
  }
  function show(index,initial=false){
    if(index===active)return;
    if(!initial)interacted=true;
    const previous=active, opening=index>=0;
    clearTimeout(labTimer);cancelAnimationFrame(popFrame);cancelAnimationFrame(scrollFrame);
    if(motion)motion.cancel();
    active=index;step=0;question=-1;
    const nextButton=hits[active];
    hits.forEach((b,i)=>{
      b.setAttribute('aria-expanded',String(active===i));
      rows[i].classList.toggle('is-selected',active===i);
    });
    if(!opening){
      if(previous<0)return;
      const finish=()=>{
        if(active>=0)return;
        root.removeAttribute('data-open');
        host.hidden=true;host.innerHTML='';
        guide.hidden=false;panel.hidden=false;setup.inert=false;
        if(mode===1||mode===7)root.append(host);
        if(swapMode||mode===4)animate(swapMode?panel:guide,[{opacity:.1,transform:'translateX(-3%)'},{opacity:1,transform:'none'}],350);
        if(mode===2)animate(setup,[{transform:'perspective(950px) rotateY(75deg)'},{transform:'none'}],480);
        if(lastFocus){lastFocus.focus({preventScroll:true});reveal(rows[previous]);}
      };
      if(!prefersReduced.matches&&loaded&&!swapMode&&mode!==4&&mode!==2) {
        const frames=mode===7?[{opacity:1,scale:1},{opacity:0,scale:.95}]:
          [{height:host.offsetHeight+'px',opacity:1},{height:'0px',opacity:0,paddingBlock:'0px',marginTop:'0px'}];
        motion=host.animate(frames,{duration:mode===7?140:270,easing:'cubic-bezier(.5,0,.25,1)'});
        motion.onfinish=finish;
      }else finish();
      announce();return;
    }
    lastFocus=nextButton;
    root.dataset.open=stories[active].id;
    if(mode===1)rows[active].append(host);
    if(mode===2||mode===7)setup.inert=true;
    if(mode===4)guide.hidden=true;
    if(swapMode)panel.hidden=true;
    host.setAttribute('aria-label',stories[active].title);
    host.hidden=false;
    redraw();
    if(!initial){
      const rise=[{opacity:0,transform:'translateY(18px)'},{opacity:1,transform:'none'}];
      if(mode===1){
        motion=animate(host,[{height:0,opacity:.2},{height:host.offsetHeight+'px',opacity:1}],370);
        if(motion)motion.onfinish=()=>{if(active===index)reveal(rows[index])};
      }
      if(mode===2)motion=animate(host,[{transform:'perspective(1150px) rotateY(-89deg)'},{transform:'none'}],550);
      if(mode===4)motion=animate(host,[{opacity:.1,transform:'translateX(18%)'},{opacity:1,transform:'none'}]);
      if(mode===7)motion=animate(host,[{opacity:0,scale:.9},{opacity:1,scale:1}],280);
      if(extend)motion=animate(host,previous<0?[{clipPath:'inset(0 0 100% 0)',opacity:0,transform:'translateY(-16px)'},{clipPath:'inset(0)',opacity:1,transform:'none'}]:rise,500);
      if(swapMode)motion=animate(host,rise);
    }
    if(mode===4||swapMode||extend||mode===2&&narrow.matches)host.focus({preventScroll:true});
    announce();
    if(initial)return;
    const scrollTarget=mode===1?rows[active]:mode===7&&narrow.matches?rows[active]:host;
    reveal(scrollTarget,extend?'start':'nearest',initial);
  }
  root.addEventListener('click',event=>{
    const b=event.target.closest('button');
    if(!b||b.classList.contains('e-hit'))return;
    if(b.hasAttribute('data-close'))show(-1);
    else if(b.hasAttribute('data-topic')){
      const next=Number(b.dataset.topic);
      if(next===active)return;
      show(next);
      if(!b.matches('.e-next'))host.querySelector(`[data-topic="${active}"]`)?.focus({preventScroll:true});
    }else if(b.hasAttribute('data-step')){
      const to=Number(b.dataset.step),dir=Math.sign(to-step);
      if(!dir||to<0||to>2)return;
      step=to;
      redraw(b.closest('.e-frames')?`.e-frames [data-step="${step}"]`:dir<0&&step>0?'.e-prev-next button':'.e-prev-next .e-action',dir);
      reveal(host);
    }else if(b.hasAttribute('data-question')){
      const q=Number(b.dataset.question);
      question=question===q?-1:q;
      redraw(`[data-question="${q}"]`);reveal($('.e-speech'));
    }else if(b.hasAttribute('data-host')){
      const i=Number(b.dataset.host);free[i]=!free[i];updateLab();
    }else if(b.hasAttribute('data-launch'))updateLab(true);
    else if(b.hasAttribute('data-repeat'))actionMotion();
  });
  if(mode===7){
    new ResizeObserver(()=>{cancelAnimationFrame(popFrame);popFrame=requestAnimationFrame(anchorPop)}).observe(panel);
    narrow.addEventListener('change',anchorPop);
    document.addEventListener('click',e=>{
      if(active>=0&&!host.contains(e.target)&&!e.target.closest('.e-row article'))show(-1);
    });
  }
  addEventListener('message',e=>{
    if(e.source!==parent||e.origin!==location.origin)return;
    if(e.data?.closeDetails)show(-1);
    if(e.data?.detailsTheme)document.documentElement.dataset.theme=e.data.detailsTheme;
  });
  addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.ctrlKey||e.metaKey||e.altKey||e.target.closest('input,textarea,select,[contenteditable]'))return;
    if(e.key==='Escape'&&active>=0){show(-1);e.preventDefault();return}
    if(parent!==window&&['ArrowLeft','ArrowRight','Escape'].includes(e.key)){
      e.preventDefault();parent.postMessage({detailsKey:e.key},location.origin);
    }
  });
  const start=stories.findIndex(t=>t.id===attrs.get('open'));
  if(start>=0)show(start,true);
  loaded=true;
  if(!attrs.has('thumb')){
    // Keep the selected example in view when entering the landing-page preview.
    // The site's hash aligner is responsible for real links inside the page.
    const align=()=>{
      if(interacted||location.hash||solo&&active<0)return;
      const el=active<0?root:mode===1?rows[active]:mode===7&&narrow.matches?rows[active]:host;
      reveal(el,solo&&!extend?'nearest':'start',true);
    };
    align();
    document.fonts.ready.then(align);
    addEventListener('load',align,{once:true});
    for(const type of ['wheel','touchstart','keydown','pointerdown'])addEventListener(type,()=>{interacted=true},{once:true,passive:true});
  }
})();

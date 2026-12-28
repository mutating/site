// Demo state for the second series. No connections or commands leave this page.
(() => {
  const root=document.querySelector('[data-design]');
  if(!root || +root.dataset.design<11)return;
  const id=+root.dataset.design;
  const $=s=>root.querySelector(s), $$=s=>[...root.querySelectorAll(s)];
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const text=(sel,content)=>$$(sel).forEach(el=>el.textContent=content);
  function choose(attr,cb,initial=0) {
    const buttons=$$('[data-'+attr+']');
    function apply(idx){
      buttons.forEach((button,i)=>button.setAttribute('aria-pressed',String(i===idx)));
      cb(idx);
    }
    buttons.forEach((b,i)=>b.onclick=()=>apply(i));
    apply(initial);
    return apply;
  }
  function lightUp(el) {
    if(!reduced.matches)el.animate([{opacity:.52,transform:'translateY(5px)'},{opacity:1,transform:'none'}],{duration:360,easing:'ease-out'});
  }
  if(id===11){
    const variants=[
      ['Домашний ПК собирает проект.','Вы отправляете код в GitHub','Собрать проект','Агент запускает сборку','Результат в GitHub'],
      ['Домашний ПК обрабатывает данные.','Вы запускаете скрипт с throng и mutacomp','Обработать данные','Агент выполняет команду','Данные в скрипте'],
      ['Домашний ПК запускает тесты.','Вы запускаете pytest с throngtest','Проверить код','Агент выполняет тесты','Отчёт в pytest']
    ];
    choose('via',k=>{
      ['action','from','request','to','answer'].forEach((a,j)=>text('[data-'+a+']',variants[k][j]));
      lightUp($('.x-transfer'));
    });
  }
  if(id===13)choose('via',k=>{
    text('[data-local]',k?'обрабатываете данные':'собираете проект');
    text('[data-tasktitle]',k?'Обработка данных':'Сборка проекта');
    text('[data-load]',k?'Расчёт':'Сборка');
    text('[data-summary]',k?'Скрипт на Python через throng и mutacomp передаёт расчёт на ПК. На ноутбуке остаётся ваш редактор.':'После отправки кода в GitHub сборка из GitHub Actions идёт на ПК. На ноутбуке остаётся ваш редактор.');
    lightUp($('.x-load.after strong'));
  });
  if(id===14){
    const pcs=$$('[data-pc]'),states=$$('[data-state]'),go=$('[data-send]');
    let mode=0,phase=0,timer;
    const online=[true,true,false];
    const tasks=['сборку','расчёт'];
    function draw(){
      const count=online.filter(Boolean).length;
      const host=online.findIndex((on,i)=>i>0&&on);
      const name=['Ноутбук','Домашний ПК','Mac mini'][host];
      text('[data-total]',count+(count===1?' устройство':count?' устройства':' устройств'));
      pcs.forEach((pc,i)=>{
        const selected=i===host;
        pc.setAttribute('aria-checked',String(online[i]));
        pc.classList.toggle('x-ready',selected);
        pc.classList.toggle('x-processing',phase===1&&selected);
        states[i].textContent=!online[i]?'Не подключён':!i?'Вы работаете':!selected?'Свободен':phase===2?'Готово · свободен':phase===1?(mode?'Ведёт расчёт':'Собирает проект'):'Свободен';
      });
      const empty=count?'Ноутбук занят. Включите агент на ПК или Mac mini.':'Включите хотя бы один агент на свободном компьютере.';
      text('[data-chosen]',host<0?empty:phase===2?(mode?'Результат расчёта вернулся в Python.':'Результат сборки вернулся в GitHub.'):(phase===1?name+' выполняет '+tasks[mode]+'.':name+' свободен и получит '+tasks[mode]+'.'));
      go.disabled=host<0||phase===1;
      go.firstChild.nodeValue=phase===1?'Выполняется…':phase===2?'Ещё раз':'Запустить '+tasks[mode];
    }
    function reset(){clearTimeout(timer);phase=0;draw()}
    choose('via',k=>{mode=k;reset()});
    pcs.forEach((pc,i)=>pc.onclick=()=>{online[i]=!online[i];reset()});
    go.onclick=()=>{
      phase=1;draw();
      timer=setTimeout(()=>{phase=2;draw()},reduced.matches?50:1550);
    };
  }
  if(id===15){
    const stations=[['station','ПК'],['mini','Mac mini'],['codebook','Ноутбук'],['workpc','Моноблок']];
    choose('nodes',i=>{
      const n=i+1,per=12/n;
      const rows=stations.slice(0,n);
      $('.x-tasks').innerHTML=rows.map(([src,title],k)=>'<div class="x-testrow"><img alt="" src="art/'+src+'.webp"><strong>'+title+'</strong><div>'+Array.from({length:per},(_,j)=>'<span style="--j:'+j+'">'+(k*per+j+1)+'</span>').join('')+'</div></div>').join('');
      const r=17;
      $('[data-traces]').innerHTML=rows.map((_,k)=>{
        const y=360*(k+.5)/n;
        const d='M0 180 C86 180 68 '+y+' 147 '+y;
        return '<path d="'+d+'"/><path class="trail" pathLength="100" d="'+d+'"/><path d="M144 '+(y-r*.54)+' l11 '+(r*.54)+' -11 '+(r*.54)+'"/>';
      }).join('');
      text('[data-split]',n===1?'Все 12 тестов на одном ПК.':(n===2?'По 6 тестов на каждом ПК.':'По '+per+' теста на каждом ПК.'));
    },2);
  }
  if(id===16){
    const pals=$$('.x-pal');
    choose('sit',k=>{
      $('.x-dialogue').classList.toggle('x-other',!!k);
      pals.forEach((pc,num)=>{
        const busy=num===k;
        pc.classList.toggle('x-at-work',busy);
        pc.querySelector('.x-balloon span').textContent=busy?'На мне работают. Пропускаю!':'Я свободен. Беру сборку!';
        lightUp(pc.querySelector('.x-balloon'));
      });
      text('[data-next]',k?'Следующая сборка пойдёт на свободный ноутбук. Результат появится в GitHub.':'Следующая сборка пойдёт на свободный ПК. Результат появится в GitHub.');
    });
  }
  if(id===17){
    let timers=[];
    const btn=$('[data-replay]');
    const scene=$('[data-vm]');
    function stop(){timers.forEach(clearTimeout);timers=[];btn.firstChild.nodeValue='Показать весь процесс'}
    const step=choose('phase',k=>{
      scene.dataset.at=k;
      scene.innerHTML=[
        '<strong>ПК свободен</strong><span>Получена задача на сборку</span>',
        '<b>Одноразовая виртуальная машина</b><strong>Сборка проекта</strong><div class="x-vm-progress"></div>',
        '<strong>Сборка готова ✓</strong><span>Виртуальная машина удалена</span>'
      ][k];
      text('[data-monitor]',['Задача получена','Выполняется','Результат отправлен'][k]);
      lightUp(scene);
    },1);
    $$('[data-phase]').forEach(b=>b.addEventListener('click',stop));
    btn.onclick=()=>{
      if(timers.length){stop();return}
      step(0);btn.firstChild.nodeValue='Остановить показ';
      timers=[setTimeout(()=>step(1),1500),setTimeout(()=>{step(2);stop()},3650)];
    };
  }
  if(id===20){
    const wires=$('.x-wires'),cases=$$('[data-case]'),pcs=$$('[data-node]');
    const target=[[1],[2],[1,2]];
    let current=0;
    function redraw(){
      const box=wires.getBoundingClientRect();
      if(!box.width)return;
      const start=cases[current].getBoundingClientRect();
      const x=start.right-box.x+1,y=start.top-box.y+start.height*.5;
      wires.innerHTML=target[current].map(idx=>{
        const target=pcs[idx].getBoundingClientRect();
        const u=target.left-box.x-6,v=target.top-box.y+target.height/2;
        const mid=(u+x)/2;
        return '<path pathLength="100" d="M '+x+' '+y+' C '+mid+' '+y+' '+mid+' '+v+' '+u+' '+v+'"/><circle cx="'+u+'" cy="'+v+'" r="4"/>';
      }).join('');
    }
    choose('case',k=>{
      current=k;
      const state=[['Собирает проект','Свободен'],['Свободен','Обрабатывает данные'],['Тесты · часть 1','Тесты · часть 2']][k];
      pcs.forEach((pc,j)=>{
        pc.classList.toggle('x-active',target[k].includes(j));
        pc.querySelector('small').textContent=j?state[j-1]:'Вы работаете';
      });
      text('[data-verdict]',[
        'Домашний ПК выполнит сборку. Результат появится в GitHub Actions.',
        'Свободный Mac mini выполнит команду и вернёт данные вашему скрипту.',
        'ПК и Mac mini запустят тесты параллельно. Оба результата появятся в pytest.'
      ][k]);
      redraw();
    });
    const observer=new ResizeObserver(redraw);
    [$('.x-diagram'),...cases,...pcs].forEach(el=>observer.observe(el));
    document.fonts.ready.then(redraw);
  }
})();

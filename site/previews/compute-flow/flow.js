// All activity is local to the illustration. No jobs are submitted.
(() => {
const page = document.querySelector('[data-design]');
if(!page) return;
const $ = q=>page.querySelector(q);
const $$ = q=>[...page.querySelectorAll(q)];
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const index=Number(page.dataset.design);
const names = ['GitHub Actions','Python','pytest'];
const explain = [
  'Отправьте изменения в GitHub. Подключённый workflow запустит сборку на одном из ваших компьютеров.',
  'Опишите команды в Python с помощью throng. Плагин mutacomp передаст их в Compute.',
  'Подключите throngtest, чтобы распределить долгие Python-тесты между свободными устройствами.'
];
const demo=[
  'После push в GitHub сборку подхватывает Mac mini. Ноутбук остаётся в вашем распоряжении.',
  'Скрипт на Python через throng и mutacomp передаёт обработку данных свободному Mac Studio.',
  'Плагин throngtest распределяет тесты между Mac mini и Mac Studio. Ноутбук занят вашей работой.'
];
const snippets=[
  'GitHub Actions  →  build.yml',
  'Python  →  throng + mutacomp',
  'pytest  →  throngtest'
];
function activate(buttons,at){buttons.forEach((b,i)=>b.setAttribute('aria-pressed',i===at))}
function fade(el){if(!motion.matches && el)el.animate([{opacity:.12,translate:'0 4px'},{opacity:1,translate:'none'}],{duration:330,easing:'ease-out'})}
let source=0, run;
const pick=$$('[data-source]');
function change(s) {
  source=s; activate(pick,s);
  if(index===1){
    $('[data-explain]').textContent=explain[s];
    $('[data-job]').textContent=['build.yml','process.py','pytest'][s];
    fade($('.f-receipt'));fade($('[data-explain]'));
  }
  if(index===2){
    $('[data-result]').textContent=demo[s];fade($('[data-result]'));
    $$('[data-host]').forEach((el,n)=>{
      const active=n>0&&(s===2||s+1===n);
      el.classList.toggle('is-target',active);
      el.querySelector('small').textContent=!n?'Вы работаете':active?['Собирает проект','Считает данные','Запускает тесты'][s]:'Свободен';
    });
  }
  if(index===4){
    clearTimeout(run); $('[data-prompt]').textContent=snippets[s];
    $('[data-output]').classList.remove('done'); $('[data-output]').textContent=['Сборка проекта после push в GitHub.','Обработка данных из Python-скрипта.','Параллельный прогон Python-тестов.'][s];
    $$('[data-mac]').slice(1).forEach(x=>{x.textContent='Свободен';x.classList.remove('is-working')});
    $('[data-execute]').disabled=false;
  }
  if(index===9){
    $('.f-radio').style.setProperty('--channel',s);
    $('[data-channel]').textContent=names[s];$('[data-screen]').textContent=explain[s];
    fade($('[data-screen]'));
    $$('.f-spectrum i').forEach((b,j)=>b.style.setProperty('--amp',(9+81*Math.abs(Math.sin(j*.18+source*1.5)*(.4+.6*Math.cos(j*.46+source))))+'%'));
  }
}
pick.forEach((b,i)=>b.addEventListener('click',()=>change(i)));
if(index===2){
  const canvas=$('[data-filaments]'),ctx=canvas.getContext('2d');
  const origin=$('.f-origin'),hosts=$$('.f-host');
  let W,H,id,visible=false,vertical=false,begins=[],ends=[];
  function size(){
    const {width,height,x,y}=canvas.getBoundingClientRect();
    const ratio=Math.min(devicePixelRatio,2);
    W=width;H=height; canvas.width=Math.round(W*ratio);canvas.height=Math.round(H*ratio);
    ctx.setTransform(ratio,0,0,ratio,0,0);
    vertical=origin.getBoundingClientRect().bottom<=y+5;
    const coord=el=>{const r=el.getBoundingClientRect();return vertical?(r.x-x+r.width/2):(r.y-y+r.height/2)};
    begins=pick.map(coord);ends=hosts.map(coord);
    draw(0);
  }
  function draw(ms){
    if(!W||!H)return;
    ctx.clearRect(0,0,W,H);ctx.save();
    const w=vertical?H:W,h=vertical?W:H,t=ms*.00055;
    if(vertical)ctx.transform(0,1,1,0,0,0);
    const shades=['#ff277d','#f7419d','#f373b3','#ff9872','#b161f1'];
    for(let j=0;j<6;j++){
      const first=j<3,src=j%3,selected=first?source===src:(src&&(source===2||src===source+1));
      const edge=first?begins[src]:ends[src];
      const count=selected?64:21;
      for(let i=0;i<count;i++){
        const f=i/(count-1)-.5;
        const delta=h*f*(vertical?.22:.296);
        const wobble=h*(Math.sin(t*1.8+src+f*5)*.095);
        const y0=edge+delta*.126;
        const y1=edge+delta*.64+wobble;
        const y2=h*.55+delta*1.18-wobble*.93;
        const y3=h*.51+delta*.55;
        ctx.beginPath();ctx.moveTo(first?-1:w+1,y0);
        ctx.bezierCurveTo(w*(first?.213:.787),y1,w*(first?.218:.782),y2,w*.5,y3);
        ctx.strokeStyle=shades[Math.floor((f+.5)*4)];
        ctx.globalAlpha=selected?.52:.185;ctx.lineWidth=selected?.91:.75;ctx.stroke();
        if(selected && i%6===2){
          const u=(t*.69+(first?.5:0)+i*.021)%1,v=1-u;
          const q=first?u:v,r=1-q;
          const a=(.213*3*r*r*q+.218*3*r*q*q+.5*q*q*q);
          const y=r*r*r*y0+3*r*r*q*y1+3*r*q*q*y2+q*q*q*y3;
          ctx.fillStyle='#ff5d9e';ctx.globalAlpha=.9;ctx.beginPath();ctx.arc(w*(first?a:1-a),y,1.91,0,Math.PI*2);ctx.fill();
        }
      }
    }
    ctx.restore();
  }
  function loop(ms){draw(ms);if(visible&&!motion.matches)id=requestAnimationFrame(loop)}
  function play(){cancelAnimationFrame(id);if(visible)loop(0)}
  new ResizeObserver(size).observe(canvas);
  new IntersectionObserver(e=>{visible=e[0].isIntersecting;play()}).observe(canvas);
  motion.addEventListener('change',play);
  pick.forEach(b=>b.addEventListener('click',()=>{if(motion.matches)draw(0)}));
  document.fonts.ready.then(size);size();
}
if(index===3){
  const steps=$$('[data-chapter]');let current=0;
  function choose(n){
    current=n; $('.f-unbox').dataset.step=n;
    activate(steps,n);
    $$('.f-kits>div').forEach((el,j)=>el.hidden=j!==n);
    $('[data-advance]').firstChild.nodeValue=['К сети','К запуску','Сначала'][n];
  }
  steps.forEach((el,i)=>el.onclick=()=>choose(i));$('[data-advance]').onclick=()=>choose((current+1)%3);choose(0);
}
if(index===4){
  const ribbon=$('[data-ribbon]');
  for(let i=0;i<130;i++){
    const f=i/129;
    const el=document.createElementNS('http://www.w3.org/2000/svg','path');
    el.setAttribute('d',`M-35 ${560-275*f}C283 ${463+f*330} 373 ${21-440*f} 697 ${290*f+172}S1160 ${637-f*124} 1460 ${-427+1022*f}`);
    el.setAttribute('opacity',.32+.62*f);ribbon.append(el);
  }
  $('[data-execute]').onclick=()=>{
    const log=$('[data-output]'),button=$('[data-execute]');button.disabled=true;
    const nodes=$$('[data-mac]').filter((e,j)=>j>0&&(j===source+1||source===2));
    nodes.forEach(e=>{e.textContent='В работе';e.classList.add('is-working')});
    const machines=['Mac mini','Mac Studio','Mac mini + Mac Studio'][source];
    log.textContent='→ '+machines+'\n'+['Собираем проект…','Обрабатываем данные…','Выполняем тесты…'][source];log.classList.remove('done');
    run=setTimeout(()=>{
      log.textContent='✓ '+machines+'\n'+['Сборка завершена. Результат в GitHub.','Данные обработаны. Результат в Python.','Все тесты пройдены. Результат в pytest.'][source];
      log.classList.add('done');button.disabled=false;
      nodes.forEach(e=>{e.textContent='Свободен';e.classList.remove('is-working')});
    },motion.matches?450:2100);
  };
}
if(index===5){
  const btn=$('[data-cycle]');
  $('[data-note]').textContent='С Mutating Compute Agent можно запускать задачи из GitHub Actions, Python или pytest.';
  btn.onclick=()=>{
    source=(source+1)%3;btn.firstChild.nodeValue=['GitHub Actions ','Python ','pytest '][source];
    $('[data-note]').textContent=explain[source];fade(btn);
  };
}
if(index===6){
  let count=4;
  const set=n=>{
    count=n;
    $('[data-more]').disabled=n>=6;$('[data-less]').disabled=n<=1;
    $('.f-count output').textContent=n+' '+(n===1?'устройство':n<5?'устройства':'устройств');
    $$('[data-sat]').forEach((el,i)=>el.classList.toggle('off',i>=n));
  };
  $('[data-more]').onclick=()=>set(Math.min(6,count+1));$('[data-less]').onclick=()=>set(Math.max(1,count-1));set(4);
}
if(index===9){
  const knob=$('[data-knob]');
  let start=null, dragged=false;
  knob.onpointerdown=e=>{
    if(!e.isPrimary||e.button!==0)return;
    dragged=false;start=[e.clientX,e.clientY];knob.setPointerCapture(e.pointerId);
  };
  knob.onpointermove=e=>{
    if(!start||!e.isPrimary)return;
    if(!dragged&&Math.hypot(e.clientX-start[0],e.clientY-start[1])<5)return;
    dragged=true;
    const r=knob.getBoundingClientRect();
    const x=e.clientX-r.x-r.width/2,y=r.y+r.height/2-e.clientY;
    if(Math.hypot(x,y)<r.width*.12)return;
    const angle=Math.atan2(x,y)*180/Math.PI;
    const channel=angle<-40?0:angle>40?2:1;
    if(channel!==source)change(channel);
  };
  knob.onlostpointercapture=()=>{start=null};
  knob.onclick=e=>{if(!dragged||e.detail===0)change((source+1)%3);dragged=false};
  knob.onkeydown=e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();change((source+(e.key==='ArrowLeft'?2:1))%3)}};
  for(let i=0;i<71;i++){
    const line=document.createElement('i');line.style.setProperty('--delay',((Math.sin(i*.147)+1)*.52).toFixed(2)+'s');$('.f-spectrum').append(line);
  }
}
if(index===10){
  for(let i=0;i<104;i++){
    const star=document.createElement('i'),s= i%9===0?2.8:1.46;
    star.style.cssText=`left:${((i*79.3343)%100)}%;top:${50+49*Math.sin(i*1.084)}%;width:${s}px;height:${s}px;animation-delay:-${(i*.392)%5}s`;
    $('.f-night-sky').append(star);
  }
  let time=0;
  const buttons=$$('[data-time]');
  function at(n){
    time=n;$('.f-afterhours').dataset.scene=n;
    activate(buttons,n);
    $$('.f-after-visual img').forEach((image,j)=>image.classList.toggle('is-lit',j===n));
    $('[data-clock]').textContent=['21:00','21:01','21:02','21:08'][n];
    $('[data-status]').textContent=['Пример работы','Команда отправлена','Выполняется','Готово'][n];
    $$('.f-story-lines>div').forEach((el,j)=>el.hidden=j!==n);
    $('[data-story]').firstChild.nodeValue=['Показать пример','Где запустится?','К результату','Сначала'][n];
  }
  buttons.forEach((el,j)=>el.onclick=()=>at(j));$('[data-story]').onclick=()=>at((time+1)%4);at(0);
}
if(pick.length)change(0);
})();

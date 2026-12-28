document.addEventListener('DOMContentLoaded',()=>{
  const root=document.querySelector('#network-python [data-sdk]');
  if(!root)return;
  const one=s=>root.querySelector(s), all=s=>[...root.querySelectorAll(s)];
  const ru=document.documentElement.lang.startsWith('ru');
  const pressed=(buttons,current)=>buttons.forEach(button=>button.setAttribute('aria-pressed',button===current));
  const modeButtons=all('[data-place]');
  const shell=one('pre[data-lang=shell] code');
  const backend=one('[data-backend]');
  const reduce=matchMedia('(prefers-reduced-motion: reduce)');
  const dispatch=one('.s-dispatch');
  let assignment=0;

  function schedule(){
    if(!dispatch)return;
    const local=root.dataset.mode==='local';
    const who=local?0:1+assignment%2;
    const status=one('.s-dispatch-status');
    dispatch.dataset.active=who;
    one('[data-assign]').disabled=local;
    status.textContent=local
      ? (ru?'Команда выполняется локально.':'The command runs on this computer.')
      : (ru?`Команда №${assignment+1} → устройство ${who+1}.`:`Device ${who+1} runs command ${assignment+1}.`);
  }
  one('[data-assign]')?.addEventListener('click',()=>{assignment++;schedule()});

  const steps=all('[data-step]');
  if(steps.length){
    const marks=[backend,one('[data-command]'),one('.py-stdout')];
    function showStep(i){
      pressed(steps,steps[i]);
      all('[data-help]').forEach((el,j)=>el.hidden=i!==j);
      marks.forEach((el,j)=>el.classList.toggle('s-active',j===i));
    }
    steps.forEach((b,i)=>b.onclick=()=>showStep(i));
    all('.s-python .pl').forEach(line=>line.onclick=e=>{
      if(!getSelection().isCollapsed||!line.textContent)return;
      if(e.target.closest('[data-print],.py-stdout'))showStep(2);
      else showStep(line.querySelector('[data-command]')?1:0);
    });
    showStep(0);
  }

  const files=all('[data-file]');
  if(files.length){
    const copy=one('[data-copy=python]');
    const caller=one('pre[data-lang=python]'),script=one('.s-sample-pane');
    files.forEach(b=>b.onclick=()=>{
      pressed(files,b);
      caller.hidden=b.dataset.file!=='python';
      script.hidden=!caller.hidden;
      copy.dataset.copy=b.dataset.file;
      copy.setAttribute('aria-label',(ru?'Скопировать ':'Copy ')+b.textContent);
      delete copy.dataset.state;
    });
  }

  const trace=one('[data-trace]');
  let replay=0;
  if(trace){
    trace.onclick=()=>{
      clearTimeout(replay);
      root.removeAttribute('data-replay');
      void root.offsetWidth;
      root.dataset.replay=reduce.matches?'still':'start';
      replay=setTimeout(()=>root.removeAttribute('data-replay'),reduce.matches?650:2200);
    };
  }
  function setMode(mode,notify=false) {
    if(notify&&root.dataset.mode===mode)return;
    root.dataset.mode=mode;
    root.removeAttribute('data-replay');
    const local=mode==='local';
    pressed(modeButtons,modeButtons.find(b=>b.dataset.place===mode));
    backend.textContent=local?'"directories"':'"mutacomp"';
    shell.replaceChildren(one(`template[data-setup="${mode}"]`).content.cloneNode(true));
    all('[data-copy]').forEach(b=>{delete b.dataset.state;b.title=b.dataset.hint});
    if(steps.length)steps[0].click();
    assignment=0;
    schedule();
    if(notify&&parent!==window)parent.postMessage({sdkMode:mode},location.origin);
    if(notify&&!reduce.matches){
      backend.animate([{opacity:.52},{opacity:1}],{duration:280,easing:'ease-out'});
    }
  }
  modeButtons.forEach(button=>button.onclick=()=>setMode(button.dataset.place,true));
  setMode(new URL(location.href).searchParams.get('mode')==='local'?'local':'cluster');
});

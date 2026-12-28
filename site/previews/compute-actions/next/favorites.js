(()=>{
 const root=document, one=s=>root.querySelector(s), many=s=>Array.from(root.querySelectorAll(s));
 const key=root.body.dataset.first==='31'?'mutating-actions-focus:stars':'mutating-actions-next:stars', stars=many('[data-like]'),bar=one('[data-star]'),choices=many('[data-scope]'),links=many('[data-variant]');
 let list=new Set(),scope='all';
 try{list=new Set(JSON.parse(localStorage.getItem(key)||'[]'))}catch{}
 function paint(){
   const current=Number(location.hash.slice(1).split('-')[0])||0;
   const active=links.find(tab=>tab.getAttribute('aria-current')==='page');
   if(active){
     const parent=active.parentNode;
     parent.scrollLeft=active.offsetLeft-parent.offsetLeft-(parent.clientWidth-active.offsetWidth)/2;
   }
   const label=list.has(current)?'Убрать из избранного':'В избранное';
   bar.hidden=!active;bar.title=label;bar.setAttribute('aria-label',label);
   bar.setAttribute('aria-pressed',String(list.has(current)));
   let count=0;
   stars.forEach((button,i)=>{
     const on=list.has(Number(button.dataset.like)),item=button.closest('.g-item');
     button.setAttribute('aria-pressed',String(on));
     button.title=on?'Убрать из избранного':'В избранное';
     button.setAttribute('aria-label',button.title+' · '+links[i].title);
     links[i].classList.toggle('liked',on);
     item.hidden=scope==='liked'?!on:scope!=='all'&&scope!==item.dataset.kind;
     if(!item.hidden)count++;
   });
   choices.forEach(c=>c.setAttribute('aria-pressed',String(c.dataset.scope===scope)));
   one('[data-scope=liked] b').textContent=list.size;
   one('.g-empty').hidden=!!count;
 }
 function toggle(n){
   if(!stars.some(button=>Number(button.dataset.like)===n))return;
   list.has(n)?list.delete(n):list.add(n);
   try{localStorage.setItem(key,JSON.stringify([...list]))}catch{}
   paint();
 }
 bar.onclick=()=>toggle(Number(location.hash.slice(1).split('-')[0]));
 stars.forEach(btn=>btn.onclick=()=>toggle(Number(btn.dataset.like)));
 choices.forEach(btn=>btn.onclick=()=>{scope=btn.dataset.scope;paint()});
 addEventListener('hashchange',paint);
 addEventListener('resize',paint);paint();
})();

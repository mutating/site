// Four front views share a viewBox and the same light source.
const shell='fill="url(#ci-casing)" stroke="#f5bc8e" stroke-width="1"';
const screen='fill="url(#ci-glass)" stroke="#8d4d42" stroke-width="1.5"';
const led=(x,y)=>`<circle cx="${x}" cy="${y}" r="3.1" fill="#341e27"/><circle cx="${x}" cy="${y}" r="2.2" fill="#baff7e" style="filter:drop-shadow(0 0 2px #a0ff6c)"/>`;
const vents=(x,y,n,h)=>Array.from({length:n},(_,i)=>`<rect x="${x+i*4.5}" y="${y}" width="2.4" height="${h}" rx="1.2" fill="#62313a"/>`).join('');
const terminal=(x,y)=>`<path d="M${x} ${y}l7 6 -7 6m12 0h10" stroke="#ffb591" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>`;
const laptop=`<rect x="12" y="13" width="76" height="54" rx="8" fill="#743743"/>
 <rect x="12" y="11" width="76" height="53" rx="7" ${shell}/>
 <rect x="16" y="15" width="68" height="45" rx="4.5" ${screen}/>
 ${terminal(39,32)}
 <path d="M12 62H88L97 69Q98 75 92 75H8Q2 75 3 69Z" fill="#a3554c"/>
 <path d="M12 62H88L97 69Q97 72 92 72H8Q3 72 3 69Z" ${shell}/>
 <path d="M40 68H60L62 70H38Z" fill="#995548"/>
 <path d="M17 64H83L86 66H14Z" fill="#6f323a"/>
 ${led(86,70)}`;
const phone=`<rect x="27.5" y="4" width="45" height="73" rx="10.5" fill="#883749"/>
 <rect x="27.5" y="2" width="45" height="72" rx="10.5" ${shell}/>
 <rect x="31" y="5.5" width="38" height="65" rx="8" ${screen}/>
 <rect x="43" y="8" width="14" height="3" rx="1.5" fill="#100d1c"/>
 <path d="M39 38l7 7 14-15" fill="none" stroke="#bafa91" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/>
 <path d="M44 66h12" stroke="#fee8be" stroke-width="1.6" stroke-linecap="round"/>`;
const desktop=`<rect x="22" y="60" width="56" height="16" rx="5" fill="#985148"/>
 <rect x="22" y="59" width="56" height="14" rx="5" ${shell}/>
 <rect x="14" y="4" width="72" height="60" rx="13" fill="#9f5748"/>
 <rect x="14" y="2" width="72" height="58" rx="13" ${shell}/>
 <rect x="20" y="8" width="60" height="41" rx="10" ${screen}/>
 <path d="M33 20H53 M33 28H46 M33 36H49" stroke-linecap="round" stroke="#ffbc92" stroke-width="3"/>
 <path d="M61 20H66 M54 28H61 M57 36H67" stroke-linecap="round" stroke="#ff77a1" stroke-width="3"/>
 ${vents(24,52,5,5)}${led(73,55)}
 <path d="M50 67H69" stroke="#633239" stroke-width="3.5" stroke-linecap="round"/>`;
const mini=`<rect x="8" y="13" width="84" height="63" rx="13" fill="#96463f"/>
 <rect x="8" y="10" width="84" height="62" rx="13" ${shell}/>
 <rect x="14" y="16" width="72" height="33" rx="6" fill="#cb7f64"/>
 ${vents(17.5,19,15,27)}
 <rect x="55" y="57" width="12" height="6" rx="2" fill="#592536"/><rect x="70" y="57" width="12" height="6" rx="2" fill="#592536"/>
 ${led(21,60)}`;
const defs=`<defs>
 <linearGradient id="ci-casing" x2="0%" y2="100%"><stop stop-color="#fff2d8"/><stop offset=".11" stop-color="#ffdcb4"/><stop offset=".72" stop-color="#efad80"/><stop offset="1" stop-color="#b56753"/></linearGradient>
 <linearGradient id="ci-glass" x2=".65" y2=".98"><stop stop-color="#412039"/><stop offset=".35" stop-color="#281224"/><stop offset="1" stop-color="#531f35"/></linearGradient>
 </defs>`;
export function rack(ru){
  const nodes=[['Ноутбук','Laptop',laptop,'build'],['Телефон','Phone',phone,'test-1'],['ПК','Desktop',desktop,'test-2'],['Мини-ПК','Mini PC',mini,'lint']];
  return nodes.map(([name,en,device,job],i)=>`<div class="ac-unit" data-on="${i<3}">
    <svg class="ac-box" viewBox="0 0 100 80" aria-hidden="true">${i===0?defs:''}${device}</svg>
    <span>${ru?name:en}</span><b data-job="${job}">${i<3?job:'—'}</b>
   </div>`).join('');
}

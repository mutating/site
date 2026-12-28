import {readFileSync} from 'node:fs';
import {mark as github} from '../../compute-python/cards.mjs';
import {icon} from '../designs.mjs';
import {maxMinutes} from './price.mjs';
import {open,v,modal,modes,term} from './compare.mjs';

export const designs=[
 ['Четыре способа','Что нужно для запуска и сколько стоит месяц CI.','table'],
 ['Куда уйдёт задание','Четыре ветки одного workflow. У каждой свой расчёт.','routes'],
 ['Цена покупки','Покупка отдельного ПК и расходы за выбранный срок.','budget'],
 ['Сколько машин','Один объём работы на выделенных ПК и в вашем пуле.','routes'],
 ['Шкала расходов','Сравните счета за один и тот же объём CI.','budget'],
 ['Расходы со временем','Как меняется сумма с первого дня до конца срока.','budget'],
 ['Кто за что платит','Минуты, аренда, железо и электричество по столбцам.','table'],
 ['Один на один','Выберите, с каким способом сравнить свой пул.','budget'],
 ['Внутри workflow','Раскройте формулу прямо в ветке задания.','routes'],
 ['Разница в счёте','Что останется в бюджете при переходе на Compute.','table']
];
const keys=['git','rent','buy','compute'];
const glyph={git:'cloud',rent:'server',buy:'pc',compute:'cubes'};
const logo=readFileSync(new URL('../mark.svg',import.meta.url),'utf8').replace(/^<svg[^>]*>/,'<svg aria-hidden="true" viewBox="0 0 18 18">').replace('fill="black"','fill="currentColor"');
const marker=key=>`<i class="fc-glyph">${key==='compute'?logo:icon(glyph[key])}</i>`;
const caret=icon('next');
const price=(key,suffix='')=>`<strong class="fc-price">${v(key+suffix)}</strong>`;
const head=(title,desc='')=>`<div class="fc-title"><h3>${title}</h3>${desc?`<p>${desc}</p>`:''}</div>`;
const compact=(id,t)=>{
  const label=t('Минут CI в месяц','CI minutes per month');
  const minutes=`<div class="fc-range fc-load">
    ${open('load',label+'<span aria-hidden="true">?</span>','fc-help')}
    <input type="range" min="0" max="${maxMinutes}" data-input="minutes" aria-label="${label}">
    <label class="fc-amount"><b>${v('minutes')}</b><input type="number" step="1" inputmode="numeric" min="0" max="${maxMinutes}" data-input="minutes" aria-label="${t('Указать точное число минут CI','Enter exact CI minutes')}"></label>
  </div>`;
  const avail=`<label class="fc-range fc-idle">${t('Время простоя','Idle time')}<input type="range" min="0" max="100" step="1" data-input="availability" aria-label="${t('Доля свободного времени устройств','Share of time idle')}"><b>${v('percent')}</b></label>`;
  const machines=type=>`<span class="fc-pool-art" data-bank="${type}" aria-hidden="true">${Array.from({length:7},()=>'<i><b></b></i>').join('')}<small></small></span>`;
  const capacity=open('capacity',`<span>${id===34?machines('self'):''}${v('runnerText')}</span>
    <span class="fc-or">${t('или','or')}</span>
    <strong>${id===34?machines('pool'):''}${v('poolText')} ${caret}</strong>`,`fc-cap${id===34?' fc-machines':''}`);
  return `<div class="fc-control">${minutes}${avail}${capacity}</div>`;
};
const meter=(key)=>`<span class="fc-meter" aria-hidden="true"><i data-bar="${key}"></i></span>`;
const chart=()=>`<svg class="fc-chart" viewBox="0 0 480 144" aria-hidden="true" preserveAspectRatio="none">
  <path d="M2 6H474M2 50H474M2 94H474M2 138H474M2 6V138M120 6V138M238 6V138M356 6V138M474 6V138" fill="none" stroke="currentColor" opacity=".14" stroke-dasharray="3 5"/>
  ${keys.map(k=>`<g class="fc-${k}" data-line="${k}"><path/><circle r="4.2"/></g>`).join('')}
</svg>`;
const matrix=(t)=>{
  const features=[t('Где идёт CI','Run on'),t('За минуты','Minute fee'),t('Покупка','Up front'),t('Аренда','Rental'),t('Свет','Power')];
  const labels=[['GitHub','Linux',t('По плану','By plan'),'—','—','—'],
   [t('Аренда','Rent'),v('vm'),'$0','—',v('rent'),t('В цене','Included')],
   [t('Покупка','Buy'),v('pc'),'$0',v('hardware'),'—',v('pcPower')],
   ['Compute',t('Свой пул','Your pool'),'$0','—','—',v('powerQuote')]];
  return `<div class="fc-matrix">
    <div class="fc-column fc-axis">${icon('branch')}${features.map(f=>`<span>${f}</span>`).join('')}<b>${t('За месяц','Monthly')}</b></div>
    ${keys.map((k,i)=>open(k,`<b>${labels[i][0]}</b>${labels[i].slice(1).map(item=>`<span>${item}</span>`).join('')}${price(k)}${caret}`,`fc-column fc-${k}`)).join('')}
   </div>`;
};
export function render(id,lang,close){
 const ru=lang==='ru', t=(a,b)=>ru?a:b;
 const mo=t('мес.','mo'), monthly=t('За месяц','Monthly'),per=t('/мес.','/mo');
 const controls=compact(id,t);
 const label={git:'GitHub-hosted',rent:t('Арендовать ВМ','Rent VMs'),buy:t('Купить ПК','Buy PCs'),compute:'Mutating Compute'};
 const short={git:'GitHub',rent:t('Аренда','Rent'),buy:t('Покупка','Buy'),compute:'Compute'};
 const basis={git:v('gitBasis'),rent:v('rentBasis'),buy:v('buyBasis'),compute:v('computeBasis')};
 const fact={git:v('gitFact'),rent:v('rentFact'),buy:v('buyFact'),compute:v('computeFact')};
 const names=(k,main=label[k],sub=basis[k])=>`<span class="fc-name"><b>${main}</b><small>${sub}</small></span>`;
 const rows=(content,arr=keys)=>arr.map(k=>open(k,content(k),`fc-item fc-${k}`)).join('');
 const cap=(a,b)=>`<div class="fc-stripe"><span>${a}</span><span>${b}</span></div>`;
 const segment=modes('pool',[['personal',t('Личный','Personal')],['org',t('Организация','Organization')]],t('Тип пула','Pool type'),'fc-type');
 const method=open('all',t('Как считали','The math')+caret,'fc-method');
 const foot=(line='')=>`<div class="fc-foot">${line?`<div class="fc-footnote">${line}</div>`:''}<div class="fc-meta">${segment}${method}</div></div>`;

 const loss=k=>open(k,`<span>${v(k+'Delta')}</span>${caret}`,'fc-delta');
 const totalCompare=ks=>rows(k=>`${names(k,short[k],fact[k])}${price(k,'Total')}${caret}`,ks);
 const modeDuration=`<div class="fc-duration">${t('Срок','Period')}${term(t)}</div>`;
 let content;
 switch(id){
 case 31:
   content=`${head(t('Где запускать CI?','Where to run CI?'))}${controls}
     <div class="fc-table">
       <div class="fc-table-head"><span>${t('Вариант','Option')}</span><span>${t('Ресурсы','Resources')}</span><span>${monthly}</span></div>
       ${rows(k=>`<b>${short[k]}</b><span>${fact[k]}</span>${price(k)}${caret}`)}
     </div>
     ${foot(t('В Compute задания выполняются во время простоя. В цену входят подписка и электричество.','Compute runs jobs on your idle devices. The price includes your subscription and electricity.'))}`;
   break;
 case 32:
   content=`${head(t('Кто подхватит <em>задание?</em>','Who takes <em>the job?</em>'))}${controls}
     <div class="fc-tree">
      <div class="fc-root">${icon('branch')}<b>workflow.yml</b><span>Linux x64</span><span>${monthly}</span></div>
      <div class="fc-branches">${rows(k=>`${marker(k)}${names(k)}${price(k)}${caret}`)}</div>
     </div>${foot()}`;
   break;
 case 33:
   content=`${head(t('Покупать ли ПК для CI?','Buy PCs just for CI?'))}
   <div class="fc-bill">
    ${modeDuration}
    ${open('buy',`${names('buy',v('pcQuote'),t('Разовый платёж','Up-front purchase'))}${price('hardware')}${caret}`,'fc-invoice')}
    ${cap(t('Включая электричество','Power included'),v('period'))}
    ${totalCompare(['buy','compute'])}
    <div class="fc-stub">${open('buy',`<span>${v('buyPhrase')}</span>${price('buyDiff')}${caret}`)}</div>
   </div>
   <div class="fc-also">${rows(k=>`<span>${short[k]} · ${v(k+'Total')}</span>${caret}`,['git','rent'])}</div>${controls}
   ${foot()}`;
   break;
 case 34:
   content=`${head(t('Сколько машин <em>нужно для CI?</em>','How many machines <em>for CI?</em>'))}${controls}
    <div class="fc-tiles">${cap(t('Четыре способа запустить CI','Four ways to run CI'),monthly)}
    ${rows(k=>`<span>${short[k]}${caret}</span>${price(k)}<small>${basis[k]}</small>`)}
    </div>${foot()}`;
   break;
 case 35:
   content=`${head(t('Сколько стоит CI?','How much is CI?'))}
   <div class="fc-bars">${cap(t('Одинаковая нагрузка','Same workload'),monthly)}
     ${rows(k=>`<b>${short[k]}</b>${price(k)}${caret}${meter(k)}<small>${basis[k]}</small>`,['rent','git','buy','compute'])}
   </div>${controls}${foot(loss('git'))}`;
   break;
 case 36:
   content=`${head(t('Бюджет на CI','Your CI budget'))}${controls}
    <div class="fc-graph">${modeDuration}${chart()}
      ${cap(t('Старт','Start'),v('period'))}
    </div>
    <div class="fc-ledger">${rows(k=>`<i></i>${names(k,short[k],fact[k])}${price(k,'Total')}${caret}`)}</div>
    ${foot()}`;
   break;
 case 37:
   content=`${head(t('За что платите?','What do you pay for?'))}${matrix(t)}${controls}
    ${foot(open('buy',v('pcPeriod')+caret,'fc-hint')+open('compute',v('poolSplit')+caret,'fc-hint'))}`;
   break;
 case 38:
   content=`${head(t('Свои устройства <em>или отдельные?</em>','Use your devices <em>or dedicated ones?</em>'))}${controls}
    <div class="fc-versus">
     <div class="fc-versus-top">${t('С чем сравнить Compute','Compare Compute with')}</div>
     ${modes('against',[['git','GitHub'],['rent',t('Аренда ВМ','Rent VMs')],['buy',t('Покупка ПК','Buy PCs')]],t('Сравнить с','Compare with'),'fc-alternatives')}
     <div class="fc-duel">
     ${open('against',`${v('againstName')}${price('against')}<small>${v('againstBasis')}</small>${caret}`)}
     ${open('compute',`Compute${price('compute')}<small>${basis.compute}</small>${caret}`)}
     </div>
     <div class="fc-win"><b>${v('winText')}</b>${price('winDiff')}</div>
    </div>${foot()}`;
   break;
 case 39:
   content=`${head(t('Один workflow.<br><em>Четыре пути.</em>','One workflow.<br><em>Four paths.</em>'))}
    <div class="fc-pipeline">
     <div class="fc-trigger">${icon('branch')}<b>git push</b><span>tests · build · release</span></div>
     ${controls}
     <div class="fc-accordion">${keys.map(k=>`<div class="fc-branch fc-${k}">
      <button type="button" aria-expanded="${k==='compute'}" data-fold="${k}" aria-controls="fc-row-${k}">${marker(k)}<span>${label[k]}</span>${price(k)}${per}${icon('more')}</button>
      <div id="fc-row-${k}" ${k==='compute'?'':'hidden'}>${open(k,`<span>${v(k+'Math')}</span>${caret}`)}</div>
     </div>`).join('')}</div>
    </div>${foot()}`;
   break;
 case 40:
   content=`${head(t('Ваш счёт за CI','Your CI bill'))}
    ${open('compute',`<span>Mutating Compute · ${monthly.toLowerCase()}${caret}</span>${price('compute')}<span>${v('poolSplit')}</span>`,'fc-poster')}
    ${controls}
    <div class="fc-summary">
    ${cap(t('Другие варианты','Other options'),t('Счёт в месяц','Monthly bill'))}
    ${rows(k=>`${names(k,label[k],fact[k])}<span>${price(k)}<small>${v(k+'Gap')}</small></span>${caret}`,['git','rent','buy'])}</div>
    ${foot()}`;
 }
 return `<div class="ac fc ac-${id} ${[32,34,36,40].includes(id)?'fc-dark':''}" data-design="${id}">
   <div class="ac-bar"><span>${github}GitHub Actions</span>${close}</div>${content}
   <span class="ac-sr" role="status" data-v="status"></span>
   ${modal(t)}</div>`;
}

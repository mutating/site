import {icon} from '../designs.mjs';
import {fleetMinutes,reference} from './price.js';

export const fill=k=>`<span data-cost="${k}"></span>`;
export const priced=id=>[11,14,16,19,21,22,25,27,28,30].includes(id);
const specs='https://www.cnx-software.com/2026/12/01/geekom-a5-2027-edition-review-part-3-ubuntu-26-04-on-an-amd-ryzen-7-7730u-mini-pc/';
const energy='https://www.eia.gov/electricity/annual/html/epa_02_10.html';
const pricing='https://aws.amazon.com/lightsail/pricing/';
const rate='https://docs.github.com/en/billing/reference/actions-runner-pricing';
const plans='https://docs.github.com/en/billing/reference/product-usage-included';
const rules='https://docs.github.com/en/billing/concepts/product-billing/github-actions';
const hostedSpec='https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-private-repositories';
const external=(href,text)=>`<a target="_blank" rel="noopener" href="${href}">${text} ↗</a>`;
const open=(name,text)=>`<button type="button" class="nx-link" data-info="${name}" aria-haspopup="dialog">${text}${icon('out')}</button>`;

export function availability(t){
  return `<label class="nx-free"><span>${t('Свободное время','Idle time')}</span>
   <input type="range" data-field="availability" min="0" max="100" step="1" aria-label="${t('Доля свободного времени каждого устройства','Share of time each device is idle')}">
   <b>${fill('availability')}</b></label>`;
}
export function switcher(t){
  const month=t('/мес.','/mo');
  return `<div class="nx-plan">
    <div class="nx-plans" role="group" aria-label="${t('Пул из семи устройств','Seven-device pool')}">
      <button type="button" data-mode="pool" data-value="personal" aria-pressed="true">${t('Личный','Personal')} <b>$${reference.personal}${month}</b></button>
      <button type="button" data-mode="pool" data-value="org" aria-pressed="false">${t('Организация','Organization')} <b>$${reference.devices*reference.perDevice}${month}</b></button>
    </div>
    ${availability(t)}
    <div class="nx-term">${fill('poolText')} · ${t('до ','up to ')}${fill('capacity')} ${t('мин CI в месяц','CI min/month')}</div>
    <div class="nx-shortage" data-shortage role="status" hidden>${t('Не хватает ','Short by ')}${fill('shortfall')} ${t('мин. Нужно хотя бы ','min. Set at least ')}<button type="button" data-fit>${fill('minShare')}${icon('arrow')}</button></div>
  </div>`;
}
export function details(t,id){
  if(!priced(id))return `<button type="button" class="nx-calc" data-calc aria-haspopup="dialog">${t('Рассчитать экономию','Compare costs')}${icon('arrow')}</button>`;
  const source=(view,label,price)=>`<button type="button" class="nx-source" data-info="${view}" aria-haspopup="dialog">
   <span>${label}${icon('out')}</span><b>${price}</b></button>`;
  return `<div class="nx-tools">
   ${[14,28].includes(id)?'':source('github',fill('ghSource'),fill('ghRate'))}
   ${id===28?source('server',fill('hardwareSource'),fill('unitBuy')+t(' за ПК',' per PC')):source('server',fill('rental'),fill('rentRate'))}
   ${source('power',t('Энергия','Power'),fill('powerRate'))}
   <button type="button" class="nx-calc" data-calc aria-haspopup="dialog">${t('Расчёт','Details')}${icon('arrow')}</button>
  </div>`;
}

export function compare(t,id){
 const input=(name,label,min,max,step=1)=>`<label>${label}<input data-field="${name}" type="number" min="${min}" max="${max}" step="${step}" inputmode="${step===1?'numeric':'decimal'}" required></label>`;
 const row=(title,k,desc,amount)=>`<div><span>${title}<small>${desc}</small></span><b>${fill(k)}</b>${amount?`<strong>${fill(amount)}</strong>`:''}</div>`;
 const calc=(label,value)=>`<div class="nx-eq"><span>${label}</span><strong>${value}</strong></div>`;
 const hosted=id===21?input('actual',t('Ваш счёт GitHub, $/мес.','Your GitHub bill, $/mo'),0,9999,.01):
   `<label>${t('Включено в GitHub','GitHub allowance')}<select data-field="plan">
     <option value="free">Free · $${reference.allowance.free}</option>
     <option value="team">Pro / Team · $${reference.allowance.team}</option>
     ${id===22?'':`<option value="used">${t('Остаток $0','No credit left')}</option>`}
     <option value="public">${t('Публичный','Public repo')}</option>
   </select></label>`;
 const minutes=id===30 ?
    input('runs',t('Заданий в месяц','Jobs per month'),0,5400)+input('duration',t('Минут на задание','Minutes per job'),1,60):
    input('minutes',t('Минут CI за месяц','CI minutes per month'),0,fleetMinutes);
 const heading=t('Расходы за месяц','Monthly costs');
 const sourcePC=external(specs,'CNX Software');
 const deviceCount=calc(t('Минут на машине за 30 дней','Minutes per machine in 30 days'),t('30 × 24 × 60 = 43 200','30 × 24 × 60 = 43,200'))+
   calc(fill('minutes')+t(' мин ÷ 43 200, округляем вверх',' min ÷ 43,200, rounded up'),fill('count')+t(' шт.',' reserved'));
 const reservation=t('В примере одна машина выполняет одно задание за раз. Держим минимум одну машину весь месяц. Если минут больше, округляем число машин вверх.','Each machine runs one job at a time. We keep at least one machine for the month and round up for higher demand.');
 return `<dialog class="nx-modal" aria-labelledby="nx-title">
 <div class="nx-hd"><h2 id="nx-title">${heading}</h2><button type="button" data-back aria-label="${t('Закрыть','Close')}">×</button></div>
 <div class="nx-body">
 <section data-view="compare" data-title="${heading}">
 ${switcher(t)}
 <div class="nx-bill" aria-live="polite">
  <div class="nx-bill-h"><strong>${t('Вариант','Runner')}</strong><strong>${t('За месяц','Monthly')}</strong><strong>${t('С Compute','With Compute')}</strong></div>
  ${row('GitHub-hosted','hosted',fill('hostedFormula'),'vsHost')}
  ${row('Self-hosted','self',id===28?fill('buyFormula'):fill('rentalTotal'),'vsRent')}
  ${row('Mutating Compute','compute',t('Подписка и энергия · ','Pool and power · ')+fill('computeFormula'))}
 </div>
 <div class="nx-shortcuts">
   ${open('github',t('Минуты GitHub','GitHub minutes'))}
   ${open('server',id===28?t('Покупка ПК','Hardware'):t('Аренда Linux','Linux rental'))}
   ${open('power',t('Электричество','Electricity'))}
 </div>
 <form class="nx-fields">${minutes}${hosted}</form>
 <div class="nx-cap"><div><span>${fill('minutes')} ${t('из','of')} ${fill('capacity')} ${t('мин','min')}</span><button data-full type="button">${t('Занять весь пул','Use full pool')}${icon('arrow')}</button></div><i><u></u></i></div>
 <p>${t('За 30 дней при одном задании на устройство получается до ','One job at a time per device over 30 days gives up to ')}<strong>7 × 30 × 24 × 60 × ${fill('availability')} = ${fill('capacity')} ${t('минут','minutes')}</strong>.</p>
 <p>${id===30?t('Умножаем число заданий на их среднюю длительность.','We multiply the job count by average duration.'):t('Для примера взяли 600 заданий по 20 минут. Укажите свой объём CI.','The example starts with 600 jobs of 20 minutes each. Enter your own usage above.')} ${t('Сравниваем стоимость одинакового числа минут. Скорость на разных машинах может отличаться.','We compare equal minutes. Actual job times can differ by device.')}</p>
 <details class="nx-assumptions"><summary>${t('Тарифы Compute и условия сравнения','Compute pricing and assumptions')}</summary>
 <p>${t('Помесячная подписка Mutating Compute на 7 личных устройств стоит $4. В пакет входят 2 бесплатных устройства и 5 платных. Для организаций до 500 человек считаем 7 × $3 = $21 в месяц, для более крупных цена по запросу.','The $4 monthly Mutating Compute personal plan includes 2 free devices and 5 paid ones. Organizations with up to 500 people pay 7 × $3 = $21/month. Larger organizations get a custom quote.')}</p>
 <p>${t('Облако отключено. Суммы в долларах США без налогов, хранения артефактов и оплаты труда. Пиковые нагрузки и очереди не моделируем.','Cloud capacity is off. All prices are USD before tax. We exclude artifact storage and staff time, and do not model peak loads or queues.')}</p>
 </details>
 <div class="nx-sources">${external(rate,t('Цены GitHub','GitHub rates'))}${external(id===28?specs:pricing,id===28?'GEEKOM A5':'AWS Lightsail')}${external(energy,t('Энергия · EIA','Power · EIA'))}</div>
 </section>
 <section data-view="github" data-title="${t('Раннеры GitHub','GitHub-hosted runners')}" hidden>
    <div class="nx-total"><b>${fill('hosted')}</b><span>${t('за месяц CI','per month of CI')}</span></div>
    <p data-estimated>${external(hostedSpec,'GitHub Actions')} · ${t('Для приватного репозитория берём стандартный раннер Linux x64 с 2 ядрами и 8 ГБ памяти.','For a private repository we use the standard Linux x64 runner with 2 cores and 8 GB of memory.')}</p>
    <div class="nx-math" data-estimated>
      ${calc(fill('minutes')+t(' мин × ',' min × ')+fill('normalRate'),fill('ghGross'))}
      ${calc(fill('plan')+t(' · доступно',' · allowance'),fill('credit'))}
      ${calc(t('Покрыто тарифом','Used from allowance'),fill('usedCredit'))}
      ${calc(t('Сверх включённой суммы','After the allowance'),fill('hosted'))}
    </div>
    <p data-billed hidden>${t('Вы указали сумму за минуты из вашего счёта GitHub. Она заменяет расчёт по тарифу. Сброс вернёт пример с GitHub Free.','You supplied the minute fees from your GitHub bill. That overrides the plan estimate. Reset to return to GitHub Free.')}</p>
    <p>${external(rate,t('Linux x64 в приватном репозитории','Private repository Linux x64'))} · ${fill('normalRate')}${t('/мин. Из суммы за месяц вычитаем оставшийся кредит.','/min. We subtract available credit from the monthly cost.')}</p>
    <p>${external(plans,t('В тарифы GitHub','GitHub plans'))} ${t('входит $12 в месяц на Free и $18 на Pro и Team. Кредит общий для нескольких сервисов. По умолчанию считаем его доступным целиком.','include $12/month on Free and $18 on Pro and Team. Several services share this credit. The default assumes the full amount is available.')}</p>
    <p>${external(rules,t('Для публичных репозиториев','In public repositories'))} ${t('стандартные раннеры бесплатны. За минуты self-hosted GitHub также не берёт плату.','standard runners are free. Self-hosted minutes are also free.')}</p>
 </section>
 <section data-view="power" data-title="${t('Электричество','Electricity')}" hidden>
    <div class="nx-total"><b>${fill('power')}</b><span>${t('за месяц при такой нагрузке','per month at this workload')}</span></div>
    <p data-shortage hidden>${t('Это оценка для всего объёма заданий. Сейчас пулу не хватает ','This estimate covers the entire workload. The pool currently falls short by ')}${fill('shortfall')} ${t('минут.','minutes.')}</p>
    <p>${fill('energyRule')}</p>
    <div class="nx-math">
      ${calc(fill('minutes')+t(' мин ÷ 60',' min ÷ 60'),fill('hours')+t(' ч',' h'))}
      ${calc(fill('watts')+t(' Вт − ',' W − ')+fill('idle')+t(' Вт простоя',' W idle'),fill('delta')+t(' Вт',' W'))}
      ${calc(fill('hours')+t(' ч × ',' h × ')+fill('delta')+t(' Вт ÷ 1 000',' W ÷ 1,000'),fill('units')+t(' кВт·ч',' kWh'))}
      ${calc(fill('units')+t(' кВт·ч × ',' kWh × ')+fill('kwh'),fill('power'))}
    </div>
    <p>${t('На Гавайях (США) средняя цена ','In Hawaii, the average ')}${fill('sector')} ${t('в 2025 году — ','rate in 2025 was ')}<strong>${fill('preset')}${t('/кВт·ч','/kWh')}</strong> ${t('по данным','according to')} ${external(energy,'EIA')}. ${t('Это более чем вдвое выше среднего по США (','That’s over twice the US average (')}${fill('national')}${t('). У вас, скорее всего, дешевле.','). Your local rate is likely lower.')}</p>
    <form class="nx-fields nx-power-fields">${input('kwh',t('Тариф, $/кВт·ч','Price, $/kWh'),0,10,.0001)}${input('watts',t('В работе, Вт','Under load, W'),0,1000,.1)}${input('idle',t('В простое, Вт','At idle, W'),0,1000,.1)}</form>
    <label class="nx-idle"><input type="checkbox" data-idle> ${t('Без CI эти устройства были бы выключены','Devices would otherwise be off')}</label>
    <p>${sourcePC} ${t('измерили потребление мини-ПК GEEKOM A5 с 16 ГБ под Ubuntu. Для примера берём 4,4 Вт в простое и 25,3 Вт при длительной нагрузке на процессор. Укажите свои замеры для точной оценки.','measured the GEEKOM A5 with 16 GB on Ubuntu. We use 4.4 W at idle and 25.3 W under sustained CPU load. Enter your measurements for a closer estimate.')}</p>
    <p>${t('При полной загрузке пула (','Using the full capacity (')}${fill('capacity')} ${t('мин) электричество обойдётся в ','min) costs ')}${fill('fullPower')}${t(' за месяц.',' in power per month.')}</p>
 </section>`+
 serverDetails(t,id,{input,calc,deviceCount,reservation,sourcePC})+
 `</div>
 <div class="nx-actions"><button type="button" data-reset>${t('Сбросить','Reset')}</button><button type="button" data-details>${t('Весь расчёт','Full breakdown')}</button><button type="button" data-back>${t('Готово','Done')}</button></div>
 </dialog>`;
}

function serverDetails(t,id,{input,calc,deviceCount,reservation,sourcePC}){
 const heading=id===28?t('Покупка ПК для CI','Buying a CI machine'):t('Аренда Linux для CI','Linux rental for CI');
 const rental=`<div class="nx-total"><b>${fill('self')}</b><span>${t('за месяц аренды','monthly rent')}</span></div>
   <p>${external(pricing,'AWS Lightsail')} · ${t('В качестве примера взяли Linux с публичным IPv4, 2 vCPU и 8 ГБ памяти. По прайсу AWS одна такая машина стоит до','Our example uses a Linux instance with public IPv4, 2 vCPUs and 8 GB of memory. AWS lists this configuration at up to')} <strong>${t('$44 в месяц.','$44 per month.')}</strong></p>
   <p>${external(rules,'GitHub')} ${t('не берёт плату за минуты self-hosted. В сумму входит только аренда постоянно включённой машины.','charges no self-hosted minute fee. We include only the monthly price of an always-on machine.')}</p>
   <div class="nx-math">
     ${deviceCount}
     ${calc(fill('rentBasis')+t(' в месяц',' per month'),fill('self'))}
     ${id===14?calc(fill('self')+t(' × 12 мес.',' × 12 months'),fill('annualLease')):''}
   </div>
   <form class="nx-fields">${input('rent',t('Аренда одной машины, $/мес.','Monthly rent per instance, $'),0,9999,.01)}</form>
   <p>${reservation}</p>
   <p>${t('Можно запустить раннер на своём железе. Если за него не нужно доплачивать, введите $0. Автоматическое отключение серверов и скидки не учитываем.','You can also run a self-hosted runner on existing hardware. Enter $0 if it costs nothing extra. No discounts or automatic shutdowns are assumed.')}</p>`;
 if(id!==28)return `<section data-view="server" data-title="${heading}" hidden>${rental}</section>`;
 return `<section data-view="server" data-title="${heading}" hidden>
   <div class="nx-total"><b>${fill('ownership')}</b><span>${t('за ','over ')}${fill('months')} ${t('мес.','months')}</span></div>
   <p>${t('Для примера взяли мини-ПК GEEKOM A5 с 16 ГБ памяти за $520 из обзора','We use the $520 GEEKOM A5 with 16 GB of RAM from the Ubuntu test by')} ${sourcePC}. ${t('Укажите свою цену. Перепродажу не учитываем.','Enter your own purchase price. Resale value is excluded.')}</p>
   <form class="nx-fields">${input('buy',t('Цена одного ПК, $','Price per PC, $'),0,9999,.01)}${input('upkeep',t('Сервис 1 ПК, $/мес.','Upkeep per PC, $/mo'),0,999,.01)}</form>
   <div class="nx-math">
     ${deviceCount}
     ${calc(fill('count')+' × '+fill('unitBuy'),fill('buy'))}
     ${calc(fill('ownedMonthly')+t(' за свет × ',' power × ')+fill('months')+t(' мес.',' mo'),fill('ownedPower'))}
     ${calc(fill('count')+' × '+fill('unitUpkeep')+' × '+fill('months')+t(' мес.',' mo'),fill('care'))}
     ${calc(t('В среднем за месяц','Monthly average'),fill('self'))}
   </div>
   <p>${reservation}</p>
   <p>${t('Отдельные ПК включены весь месяц. Учитываем и задания, и простой.','Dedicated machines stay on all month. We count both active and idle time.')}</p>
   <p>(${fill('hours')} ${t('ч','h')} × ${fill('watts')} ${t('Вт','W')} + ${fill('ownedIdleHours')} ${t('ч','h')} × ${fill('idleOn')} ${t('Вт','W')}) ÷ 1 000 ≈ ${fill('ownedKwh')} ${t('кВт·ч','kWh')}.<br>${fill('ownedKwh')} ${t('кВт·ч','kWh')} × ${fill('kwh')} ≈ ${fill('ownedMonthly')}.</p>
   ${open('power',t('Тариф и потребление','Rate and power draw'))}
 </section>`;
}

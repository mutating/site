import {maxMinutes,runnerMinutes} from './price.mjs';
import {icon} from '../designs.mjs';

export const v=key=>`<span data-v="${key}"></span>`;
export const open=(key,body,cls='')=>`<button type="button" class="${cls}" data-open="${key}" aria-haspopup="dialog">${body}</button>`;
export const modes=(field,options,name,cls='')=>`<div class="fc-tabs ${cls}" role="group" aria-label="${name}">${options.map(([key,text])=>`<button type="button" data-mode="${field}" data-value="${key}">${text}</button>`).join('')}</div>`;
export function term(t){
  return modes('months', [12,24,36].map(m=>[m,m+t(' мес.',' mo')]),t('Срок сравнения','Comparison period'),'fc-term');
}
const urls={
  github:'https://docs.github.com/en/billing/reference/actions-runner-pricing',
  allowance:'https://docs.github.com/en/billing/reference/product-usage-included',
  rules:'https://docs.github.com/en/billing/concepts/product-billing/github-actions',
  specs:'https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-private-repositories',
  aws:'https://aws.amazon.com/lightsail/pricing/',
  test:'https://www.cnx-software.com/2026/12/01/geekom-a5-2027-edition-review-part-3-ubuntu-26-04-on-an-amd-ryzen-7-7730u-mini-pc/',
  bonaire:'https://www.webbonaire.com/2026/12/22/announcement-of-electricity-and-drinking-water-rates-effective-1-january-2027/?lang=en',
  caribbean:'https://marladukharan.com/special-reports/energy-sovereignty-the-ultimate-panacea-against-petro-political-shocks/',
  world:'https://www.globalpetrolprices.com/electricity_prices/'
};
const ext=(key,label)=>`<a href="${urls[key]}" target="_blank" rel="noopener noreferrer">${label} ${icon('out')}</a>`;
const input=(key,label,max,step=1,min=0)=>`<label class="fc-in"><span>${label}</span><input data-input="${key}" type="number" min="${min}" step="${step}" max="${max}" inputmode="${step===1?'numeric':'decimal'}"></label>`;
const line=(label,amount,bold=false)=>`<div class="fc-line${bold?' fc-line-sum':''}"><span>${label}</span><b>${amount}</b></div>`;
const note=text=>`<p>${text}</p>`;
const links=(...a)=>`<div class="fc-sources">${a.join('')}</div>`;
const go=(k,label)=>open(k,`<span>${label}</span>`+icon('next'),'fc-go');
const section=(name,html)=>`<section data-view="${name}" hidden>${html}</section>`;

export function modal(t){
  const mo=t('мес.','mo'),min=t('мин','min'),w=t('Вт','W');
  const use=t('Задания CI за месяц','Monthly workload');
  const hours=`${v('hours')} ${t('ч','h')}`;
  const spec=ext('specs',t('Конфигурация GitHub','GitHub runner specs'));
  const specs=t('Для сравнения берём Linux-раннер GitHub для приватных репозиториев с 2 vCPU и 8 ГБ памяти.','Our reference is a standard GitHub Linux runner for private repos. Each job gets 2 vCPUs and 8 GB of RAM.');
  const perMonth=`${t('За месяц','Per month')}`;
  const benefit=k=>line(v(k+'Benefit'),v(k+'Saving'));
  const total=k=>line(perMonth,v(k),true)+line(v('period'),v(k+'Total'))+(k==='compute'?'':benefit(k));
  const energyLink=go('energy',t('Как посчитали электричество','Electricity breakdown'));
  const tariff=`<aside class="fc-tariff">
    <h5>${t('Почему Бонайре?','Why Bonaire?')}</h5>
    <p>${t('На острове одни из самых высоких цен на электричество в мире.','Electricity prices on the island are among the highest in the world.')} ${v('bonaireComparison')}</p>
    <div class="fc-tariff-rate">
      <div>
        <b>${v('bonairePrice')} ${t('за кВт·ч','per kWh')}</b>
        ${ext('bonaire',t('Тариф WEB Bonaire','WEB Bonaire rate'))}
      </div>
      <span>${t('Для дома и офиса с 1 января по 30 июня 2027 года','Homes and offices · January 1 to June 30, 2027')}</span>
    </div>
    ${links(ext('caribbean',t('Цены на Карибах','Caribbean prices')),ext('world',t('Цены в мире','World prices')))}
  </aside>`;
  const load=go('load',v('minutes')+' '+t('минут CI в месяц','CI minutes a month'));
  const head=t('Расчёт','Breakdown');
  const tenant=modes('pool',[['personal',t('Личный','Personal')],['org',t('Организация','Organization')]],t('Тип пула','Pool type'));
  const guide=[
    ['capacity',t('Сколько нужно машин','Machine counts')],
    ['load',t('Задания и минуты','Jobs and minutes')],
    ['git','GitHub-hosted'],['rent',t('Аренда виртуалок','VM rental')],
    ['buy',t('Покупка ПК','Buying PCs')],['compute','Mutating Compute'],
    ['energy',t('Электричество','Electricity')]
  ];
  const detail=(k,title,content)=>section(k,`<h4>${title}</h4>${content}`);
  return `<dialog class="fc-pop" aria-label="${head}">
    <div class="fc-pop-top"><button type="button" data-back>${icon('next')} ${t('Назад','Back')}</button><span>GitHub Actions</span><button type="button" data-close aria-label="${t('Закрыть','Close')}" autofocus>${icon('plus')}</button></div>
    <div class="fc-scroll" tabindex="-1">
    ${detail('capacity',t('Сколько машин нужно?','How many machines?'),
      load+
      line(t('30 дней × 24 ч × 60','30 days × 24 h × 60'),v('runnerMinutes')+' '+min)+
      line(v('minutes')+' ÷ '+v('runnerMinutes'),v('runnerText'),true)+
      `<label class="fc-range">${t('Время простоя','Idle time')}<input type="range" data-input="availability" min="0" max="100"><b>${v('percent')}</b></label>`+
      line(v('runnerMinutes')+' × '+v('percent'),v('perDevice')+' '+min)+
      line(v('poolFormula'),v('deviceText'),true)+
      note(v('loadResult'))+
      note(t('Оба результата округляем вверх. Это минимум по времени за месяц при равномерной нагрузке. Если тесты должны стартовать одновременно, может понадобиться больше машин.','Round each result up separately. This is the minimum for an evenly spread workload. Jobs that must start together may require more machines.'))+
      note(specs+' '+t('Скорость заданий на разных ПК может отличаться.','Actual job speeds can vary by device.'))+links(spec)
    )}
    ${detail('load',use,
      input('minutes',t('Минут CI в месяц','CI minutes per month'),maxMinutes)+
      note(t('Сложите время всех заданий в GitHub Actions до вычета бесплатных минут. Два параллельных теста по 5 минут — это 10 минут CI.','Add up every GitHub Actions job before applying any included usage. Two parallel five-minute tests count as ten CI minutes.'))+
      line(v('minutes')+' '+min+' ÷ 60',hours)+
      go('capacity',v('runnerText')+t(' или ',' or ')+v('poolText'))+
      `<h5>${t('Откуда взялся пример?','Why this example?')}</h5>`+
      note(t('Два раннера, работающих круглосуточно 30 дней, дают 2 × 43 200 = 86 400 минут CI. Укажите своё число минут или выберите нагрузку на один, два или четыре раннера.','Two dedicated runners working around the clock for 30 days supply 2 × 43,200 = 86,400 CI minutes. Enter your workload or pick an example.'))+
      modes('minutes',[[runnerMinutes,'1 × 24/7'],[2*runnerMinutes,'2 × 24/7'],[4*runnerMinutes,'4 × 24/7']],t('Примеры загрузки','Workload examples'))+
      note(t('У всех вариантов одинаковый объём CI. Хранение, трафик, налоги и обслуживание в цену не входят.','We compare the same workload across options. Storage, traffic, tax and maintenance are excluded.'))+
      go('git',t('Тариф GitHub','GitHub plan'))
    )}
    ${detail('git','GitHub-hosted',
      note(t('Приватный репозиторий. Стандартный Linux x64, 2 vCPU, 8 ГБ. Суммируем минуты всех заданий.','Private repository. Standard Linux x64, 2 vCPUs, 8 GB. GitHub adds up minutes across jobs.'))+
      modes('plan',[['free','Free'],['team','Pro / Team'],['used',t('Лимит потрачен','Credit used')]],t('Тариф GitHub','GitHub plan'))+
      line(v('minutes')+' '+min+' × '+v('unitMinute'),v('gross'))+
      line(t('Покрывает тариф','Plan credit used'),'−'+v('credit'))+total('git')+
      note(t('На аккаунт в месяц включено $12 на Free или $18 на Pro и Team. Если кредит уже потрачен, выберите последний пункт.','Each month Free includes $12 per account, Pro and Team include $18. Select the last option if you have spent the allowance.'))+
      note(t('Стандартные раннеры в открытых репозиториях бесплатны. За минуты self-hosted раннеров GitHub тоже не берёт плату.','Standard runners are free in public repositories. GitHub also charges no per-minute fee for self-hosted runners.'))+
      links(ext('github',t('Тарифы','Rates')),ext('allowance',t('Лимиты','Allowances')),ext('rules',t('Правила','Billing')),spec)+load
    )}
    ${detail('rent',t('Аренда ВМ для CI','Renting for self-hosted CI'),
      note(t('Каждому раннеру нужна одна ВМ с Linux. У AWS Lightsail виртуалка с 2 vCPU, 8 ГБ памяти и публичным IPv4 стоит $44 за полный месяц.','One Linux VM per runner. AWS Lightsail lists $44 for a full month with 2 vCPUs, 8 GB RAM and a public IPv4 address.'))+
      input('rent',t('Цена за ВМ, $/мес.','Price per VM, $/mo'),9999,.01)+
      line(v('vm')+' × '+v('rentUnit'),v('rent'),true)+
      line(v('period'),v('rentTotal'))+benefit('rent')+
      note(t('Виртуалки доступны весь месяц. При почасовом запуске по требованию аренда может стоить меньше.','These VMs stay online all month. Starting them on demand can cost less.'))+
      links(ext('aws','AWS Lightsail'),spec)+go('capacity',t('Почему столько ВМ','How we count VMs'))
    )}
    ${detail('buy',t('Купить ПК для CI','Buying dedicated PCs'),
      line(v('pc')+' × '+v('buyUnit'),v('hardware'),true)+
      term(t)+line(v('hardware')+' ÷ '+v('months')+' '+mo,v('amortized'))+
      line(t('Электричество','Electricity'),v('pcPower'))+total('buy')+
      note(t('ПК оплачиваете сразу. В сумме за весь срок — покупка и электричество, без перепродажи.','The purchase is paid up front. We spread the cost over the selected period and add power. No resale value is assumed.'))+
      `<h5>${t('Почему GEEKOM A5?','Why the GEEKOM A5?')}</h5>`+
      note(specs)+
      note(t('A5 с Ryzen 7 и 16 ГБ подходит с запасом. В обзоре CNX есть и цена ($520), и замеры под Linux.','We picked a mini PC with extra memory and measured Linux power draw. CNX priced the Ryzen 7 7730U A5 with 16 GB at $520 in its review.'))+
      note(t('Для простоты один ПК выполняет одно задание. Мощный ПК может потянуть несколько. Ниже можно подставить свою цену.','We assume one runner per PC. The A5 exceeds the target specs and may handle multiple jobs. Enter the price of a suitable machine for your setup.'))+
      links(spec,ext('test','CNX Software · A5'))+
      input('buy',t('Цена одного ПК, $','Price per PC, $'),9999,.01)+energyLink+go('capacity',t('Сколько нужно ПК','Number of PCs'))
    )}
    ${detail('compute','Mutating Compute',
      tenant+go('capacity',v('poolText'))+
      line(v('bundle'),v('monthly'))+
      line(t('Электричество для CI','CI electricity'),v('power'))+
      total('compute')+energyLink+
      note(v('offer'))+
      note(t('Подключите репозиторий. Свободное устройство подхватит задание GitHub Actions. За минуты на своих устройствах доплаты нет. Облако выключено.','Connect a repository. An idle device picks up a GitHub Actions job. There is no per-minute charge on your devices. Cloud capacity is off.'))+
      note(v('loadResult'))+load
    )}
    ${detail('energy',t('Сколько стоит свет?','What about power?'),
      line(v('minutes')+' '+min+' ÷ 60',hours)+
      line(hours+' × '+v('extra')+' '+w+' ÷ 1 000',v('kwh')+' '+t('кВт·ч','kWh'))+
      line(v('kwh')+' × '+v('rate'),v('power'),true)+tariff+
      input('kwh',t('Ваша цена за кВт·ч, $','Your rate per kWh, $'),10,.0001)+
      `<button type="button" data-restore-rate hidden>${t('Вернуть тариф Бонайре','Restore Bonaire rate')}</button>`+
      note(v('powerRule')+' '+t('Фиксированная плата за подключение от нагрузки не меняется.','The fixed connection fee stays the same regardless of usage.'))+
      `<label class="fc-check"><input type="checkbox" data-input="off">${t('Без CI мои устройства были бы выключены','My devices would be off without CI')}</label>`+
      input('watts',t('При работе, Вт','Under load, W'),3000,.1)+
      input('idle',t('В простое, Вт','At idle, W'),3000,.1)+
      note(t('Пример по замерам A5 с Ubuntu. В простое 4,4–5,3 Вт, под нагрузкой 25,2–25,3 Вт. В расчёте берём наибольшую разницу.','Ubuntu measurements for the A5 range from 4.4–5.3 W at idle to 25.2–25.3 W under load. We use the largest difference.'))+
      links(ext('test','CNX Software · A5'))+
      `<h5>${t('Если купить отдельные ПК','For dedicated PCs')}</h5>`+
      note(t('Они включены весь месяц. К работе добавляем часы простоя всех ПК.','They stay online all month. We add the idle hours of all PCs to their active hours.'))+
      line(hours+' × '+v('watts')+' '+w+' + '+v('idleHours')+' '+t('ч','h')+' × '+v('idle')+' '+w,v('pcKwh')+' '+t('кВт·ч','kWh'))+
      line(v('pcKwh')+' × '+v('rate'),v('pcPower'),true)+load
    )}
    ${detail('all',t('Что сравниваем','How it works'),
      note(t('Один и тот же объём CI в приватном репозитории. Нажмите на пункт, чтобы увидеть формулу, поменять параметры или открыть источник.','One private repository, one workload. Open a row for the math, inputs and sources.'))+
      guide.map(([key,text])=>go(key,text)).join('')+
      `<h5>${t('Срок сравнения','Time horizon')}</h5>`+term(t)+
      note(t('Цены в долларах США. Во всех вариантах берём помесячные тарифы.','All prices in USD at monthly rates.'))
    )}
    <div class="fc-pop-end"><button type="button" data-open="all">${t('Все расчёты','All calculations')}</button><button type="button" data-reset>${t('Сбросить','Reset')}</button></div>
    </div></dialog>`;
}

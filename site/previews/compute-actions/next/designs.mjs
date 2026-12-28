import {mark as github} from '../../compute-python/cards.mjs';
import {icon} from '../designs.mjs';
import {fill as v,details,compare,availability,switcher} from './compare.mjs';
import {fleetMinutes} from './price.js';

export const designs=[
 ['Три цены','Сколько стоит месяц CI при вашей нагрузке.','cost'],
 ['На полке','Соберите пул из техники, которая уже дома.','art'],
 ['Изменения в CI','Сравните два способа перехода в формате diff.','demo'],
 ['Год без аренды','Проверьте годовую экономию на своём тарифе.','cost'],
 ['Пуш в main','Проверьте код одним нажатием на клавишу.','art'],
 ['Точка пересечения','На каком объёме выгоднее перейти на свой пул.','cost'],
 ['Заботы о раннере','Что берёт на себя Compute после установки.','demo'],
 ['Перерыв на кофе','Запустите тесты, пока компьютер свободен.','art'],
 ['Три способа','Сверьте расходы и обязанности по строкам.','demo'],
 ['Смена в офисе','Посмотрите, кто возьмёт задание в разное время.','demo'],
 ['По вашему счёту','Введите фактический расход из последнего счёта.','cost'],
 ['Открытый или закрытый','Проверьте, как тип репозитория влияет на выгоду.','cost'],
 ['Резерв мощности','Укажите долю простоя и узнайте, сколько минут получит CI.','demo'],
 ['Внутри workflow','Пример настройки одного задания в проекте.','demo'],
 ['Семь устройств','Сколько стоят семь устройств дома и в организации.','cost'],
 ['Одна сеть','Разные устройства подхватывают задания из одной очереди.','art'],
 ['Маршрут задания','Выберите путь от коммита до результата.','demo'],
 ['Покупка сервера','Оцените затраты на покупку и обслуживание.','cost'],
 ['Журнал в Actions','Запустите тесты на своём устройстве и откройте лог.','demo'],
 ['Задания за месяц','Оцените затраты по числу и длительности заданий CI.','cost']
];

const image=(n)=>`<img class="ac-art" alt="" src="art/${n}.webp" draggable="false">`;
const repeat=(n,fn)=>Array.from({length:n},(_,i)=>fn(i)).join('');
const mini=(x)=>`<div class="nx-mini">${x}</div>`;
const h=(a,b)=>`<h3>${a}${b?`<br><em>${b}</em>`:''}</h3>`;
const p=(x)=>`<p>${x}</p>`;
const pair=(a,b)=>`<div class="nx-line"><span>${a}</span><strong>${b}</strong></div>`;
const note=(x)=>`<div class="nx-note">${x}</div>`;
const tabs=(key,label,choices,start=0)=>`<div class="ac-pick" role="group" aria-label="${label}">${choices.map(([val,title],i)=>`<button type="button" data-mode="${key}" data-value="${val}" aria-pressed="${i===start}">${title}</button>`).join('')}</div>`;
const range=(name,title,max,unit='',min=0,step=1)=>`<div class="nx-range"><label for="nx-${name}"><span>${title}</span><b>${v(name)}${unit}</b></label><input type="range" id="nx-${name}" data-field="${name}" max="${max}" min="${min}" step="${step}"></div>`;
const station=(a,b,c)=>`<div class="nx-station"><i>${icon(a)}</i><div><strong>${b}</strong>${note(c)}</div></div>`;
export function render(id,lang,close){
 const t=(ru,en)=>lang==='ru'?ru:en;
 const gh='GitHub-hosted',rent=v('rentCompact');
 const monthly=range('minutes',t('Минут CI в месяц','CI minutes per month'),fleetMinutes);
 const plan=switcher(t);
 const average=()=>note(v('minutes')+t(' мин/мес. · ',' min/mo · ')+v('plan'));
 const savings=(host='vsHost',other='vsRent')=>`<div class="nx-duo" aria-live="polite">${pair(t('В сравнении с GitHub','vs GitHub-hosted'),v(host))}${pair(t('В сравнении с арендой','vs rented server'),v(other))}</div>`;
 const prices=()=>`<div class="nx-prices">${pair(gh,v('hosted'))}${pair(rent,v('self'))}${pair('Compute',v('compute'))}</div>`;
 const plans=[['free','Free'],['team','Pro / Team'],['public',t('Публичный','Public')]];
 let body='',tone='light';
 switch(id){
 case 11:
   body=h(t('Сколько стоит CI?','What does CI cost?'))+plan+
   `<div class="n11-board">${monthly}<div class="n11-rows">${[['hosted',gh],['self',v('selfTitle')],['compute',t('Compute + энергия','Compute incl. power')]].map(([key,name])=>`<div>${pair(name,v({hosted:'hostMonth',self:'rentMonth',compute:'computeMonth'}[key]))}<i><u data-bar="${key}"></u></i></div>`).join('')}</div></div>`+
   savings()+note(v('plan')+t(' · Для Compute не нужен отдельный сервер.',' · Compute needs no dedicated server.'));
   break;
 case 12:
   body=h(t('Ваш CI уже','Your CI is'),t('на полке.','on the shelf.'))+
   image('shelf')+p(t('Подключите репозиторий. Свободное устройство из пула запустит тесты, соберёт пакет или подготовит релиз. Статус появится в GitHub Actions.','Connect your repository. An idle device can run tests, build a package or prepare a release. Check the status in GitHub Actions.'))+
   `<div class="n12-rules">${station('server',t('Без отдельного сервера','No dedicated server'),t('Не нужно покупать и обслуживать машину для CI.','No extra CI machine to buy or maintain.'))}
   ${station('clock',t('Без счётчика минут','No minute meter'),v('poolOffer'))}</div>`;
   break;
 case 13:
   tone='dark';
   body=h(t('Что изменится','What changes'),t('в вашем CI?','in your CI?'))+
   tabs('diff',t('Сейчас вы используете','Currently using'),[['r',t('Аренда для CI','Rented runner')],['h',gh]])+
   `<div class="n13-code"><div>${icon('branch')} CI / main <b>−2&nbsp; +2</b></div>
    <section data-diff="r">${[t('Арендовать сервер для CI','Lease a dedicated CI server'),t('Обслуживать этот сервер','Maintain the extra server')].map(k=>`<div>${k}</div>`).join('')}</section>
    <section data-diff="h" hidden><div>${t('Следить за остатком минут','Track the included balance')}</div><div>${t('Платить за превышение','Pay for extra usage')}</div></section>
    <section class="added"><div>${t('Подключить свои устройства','Connect existing devices')}</div><div>${t('Выбрать задания в Compute','Select jobs in Compute')}</div></section>
    <footer>${icon('check')}${t('Статус и журнал остаются в Actions','Status and logs stay in Actions')}</footer>
   </div>`+p(t('Compute находит свободное устройство для каждого задания. Платить за минуты и держать отдельную машину для CI не нужно.','On push, Compute finds an idle device. Use your own pool without minute charges or a dedicated machine.'));break;
 case 14:
   tone='dark';
   body=h(t('Год без аренды','A year without rent'))+plan+
   `<div class="n14-tile">${mini(v('bigLabel')+t(' за 12 месяцев',' over 12 months'))}<strong aria-live="polite">${v('bigRent')}</strong>
   <div class="n14-dots">${repeat(12,i=>`<i>${String(i+1).padStart(2,'0')}</i>`)}</div></div>`+
   `<div class="n14-total">${pair(v('rental')+' · '+v('self')+t(' × 12 мес.',' × 12 mo'),v('annualLease'))}${pair('Compute · '+v('compute')+t(' × 12 мес.',' × 12 mo'),v('annualCost'))}</div>`+
   note(v('minutes')+t(' мин CI в месяц. Сравниваем аренду с подпиской и электричеством за год при помесячной оплате.',' CI min/month. Compare 12 monthly rental payments with the cost of your pool and power.'));
   break;
 case 15:
   body=h(t('Кто подхватит','Who picks up'),t('ваш пуш?','your push?'))+
   `<button type="button" class="n15-push" data-run>${image('key')}<span>${icon('play')}<strong>${t('Попробовать пуш','Simulate a push')}</strong></span></button>
   <div class="n15-steps" aria-live="polite">${[t('Пуш в main','Push to main'),t('Свободный узел','Idle device'),t('Проверки','Checks')].map(l=>`<span>${icon('check')}${l}</span>`).join('')}</div>`+
   p(t('После пуша Compute запустит проверки на свободном устройстве и вернёт статус в Actions. Нет квоты на минуты и отдельного сервера, который нужно обслуживать.','Compute picks an idle device from your pool and reports back to Actions. No monthly minute quota, no dedicated runner hardware to buy and maintain.'));break;
 case 16:
   body=h(t('Когда выгоднее?','When do you save?'))+plan+
   `<div class="n16-chart"><div class="n16-keys">${pair(gh,v('hosted'))}${pair(rent,v('self'))}${pair('Compute',v('compute'))}</div>
    <svg viewBox="0 0 480 164" preserveAspectRatio="none" aria-hidden="true"><path class="grid" d="M0 4H480 M0 56H480 M0 108H480 M0 160H480"/><path class="area"/><path class="hosted"/><path class="self"/><path class="compute"/><path class="cursor"/><circle r="6.5"/></svg>
    ${monthly}</div>`+
   `<div class="n16-point">${v('breakEven')}</div>`+savings()+
   note(t('Ступень на графике — аренда ещё одной машины.','Each step adds one more rented instance.'));
   break;
 case 17:{
   const questions=[
    [t('Где запускается раннер?','Where will the runner live?'),t('На свободном устройстве из вашего пула. Для задания Compute создаёт отдельную виртуальную машину, а после удаляет её.','On an idle device in your pool. Compute starts a fresh virtual machine for the job and removes it when done.')],
    [t('Кто обслуживает железо?','Who looks after the hardware?'),t('Вы по-прежнему следите за своими устройствами. Покупать, арендовать и обновлять ещё один сервер специально для CI не придётся.','You still maintain your own devices. There’s no extra server to buy, rent or patch just for CI.')],
    [t('Что будет с минутами?','What about minute fees?'),t('На своих устройствах вы не платите за минуты. Месячной квоты нет. ','On your devices there are no minute fees or monthly quotas. ')+v('poolOffer')],
    [t('Где смотреть логи?','Where do I read the logs?'),t('В GitHub Actions. Подключите репозиторий, выберите задание и добавьте настройки из Compute в workflow.','In GitHub Actions. Connect a repository, pick a job and add the settings from Compute to your workflow.')]
   ];
   body=h(t('Раннер без','A runner without'),t('нового сервера','another server'))+
   `<div class="n17-list">${questions.map(([title,text],i)=>`<details name="ci-faq" ${i===1?'open':''}><summary>${title}${icon('plus')}</summary>${p(text)}</details>`).join('')}</div>`+
   note(t('Для первого задания хватит одного свободного устройства с агентом Compute.','Connect what you already have. One idle device is enough for your first job.'));break;}
 case 18:
   body=`<div class="n18-clock">${mini(t('Перерыв · пример','Coffee break · example'))}<b>12:40</b></div>`+
   h(t('Вы за кофе.','Coffee break.'),t('Тесты идут.','Tests running.'))+
   image('break')+`<div class="n18-event"><i>${icon('check')}</i><strong>tests</strong><span>${t('Тесты прошли','Tests passed')}</span><b>12:47</b></div>`+
   p(t('Пока вы на перерыве, GitHub Actions запускает тесты на вашем компьютере. Платы за минуты нет. Для CI не придётся арендовать и обслуживать сервер.','While you’re away, an idle device runs your GitHub Actions tests. There are no minute fees and no extra server to rent or look after.'));break;
 case 19:{
   const rows=[
    [t('Где работает CI','Where CI runs'),'GitHub',v('rentLabel'),t('Ваш пул','Your pool')],
    [t('Минуты','Minutes'),v('minuteRule'),'$0','$0'],
    [t('Аренда','Rental'),t('Нет','No'),v('rented'),t('Нет','No')],
    [t('Настроить раннер','Set up runner'),t('Нет','No'),t('Да','Yes'),t('Нет','No')],
    [t('За месяц','Monthly'),v('hosted'),v('self'),v('compute')]
   ];
   body=h(t('Три способа','Three ways to run CI'))+plan+
   `<div class="n19-table"><table><thead><tr><th>${icon('branch')}</th><th>GitHub-<br>hosted</th><th>Self-<br>hosted</th><th>Compute</th></tr></thead><tbody>${rows.map(([title,...rest])=>`<tr><th scope="row">${title}</th>${rest.map(k=>`<td>${k}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`+
   average()+note(t('Self-hosted включает аренду Linux, Compute — подписку и электричество.','Self-hosted includes Linux rent. Compute includes the subscription and power.'));
   break;}
 case 20:
   tone='dark';
   body=h(t('Офис после','The office'),t('рабочего дня','after hours'))+
   p(t('Сколько устройств могут взять задания CI? Выберите время, чтобы увидеть свободные.','The team heads home. Some devices stay on. See how the capacity available to CI changes.'))+
   `<div class="n20-night"><div class="n20-windows" aria-hidden="true">${repeat(36,()=>'<i></i>')}</div><div>${mini(t('Свободно','Available'))}<b data-available>28</b><strong>${t('из 36 устройств','of 36 devices')}</strong>${note(t('Условный пример','Illustrative example'))}</div></div>`+
   tabs('time',t('Время в офисе','Office time'),[['9','09:00'],['13','13:00'],['16','16:00'],['20','20:00']],3)+
   note(t('Compute раздаёт задания при простое. Минуты бесплатны, отдельные серверы арендовать и обслуживать не нужно.','Compute assigns jobs to idle devices. No minute fees and no fleet of extra runners to rent or maintain.'));break;


 case 21:
   body=h(t('Ваш счёт за CI','Your CI bill'))+plan+
   p(t('Подставьте свои расходы за месяц. Для примера взяли GitHub Free и аренду одной Linux-машины.','Enter your monthly costs. The example uses GitHub Free and the price of one Linux instance.'))+
   `<div class="n21-slip">${[['actual',t('Счёт GitHub','GitHub bill')],['rent',t('Аренда за месяц','Rent per VM/mo')]].map(([field,title])=>`<label>${title}<span>$<input type="number" min="0" max="9999" step=".01" inputmode="decimal" data-field="${field}"></span></label>`).join('')}
    ${pair(t('Compute + энергия','Compute + power'),v('compute'))}</div>`+
   savings()+note(v('minutes')+t(' мин CI за месяц · машин в аренде — ',' CI minutes per month · rented machines · ')+v('count'));
   break;
 case 22:
   body=h(t('GitHub бесплатно?','Free on GitHub?'))+plan+
   tabs('plan',t('Условия GitHub','GitHub billing'),plans)+
   `<div class="n22-scale"><div class="n22-ring">${mini(gh)}<strong>${v('hosted')}</strong></div>
    <div><strong>${v('minutes')} ${t('мин/мес.','min/mo')}</strong>${note(v('tariff'))}${pair('Compute',v('compute'))}${pair(rent,v('self'))}</div></div>`+
   `<div class="n22-verdict" data-verdict></div>`+savings()+
   note(t('Free и Pro / Team — для приватных репозиториев.','Free and Pro / Team show private repository costs.'));
   break;
 case 23:
   body=h(t('Сколько времени','How much time'),t('есть для CI?','can CI use?'))+
   p(t('За 30 дней каждое из семи устройств сможет отдать заданиям CI до ','Over 30 days, each of the seven devices can run CI jobs for up to ')+v('deviceHours')+t(' ч.',' hours.'))+availability(t)+
   `<div class="n23-count"><div class="n23-meters" aria-hidden="true">${repeat(7,()=>'<i></i>')}</div><strong>${v('capacity')}</strong>${mini(t('минут CI за месяц','CI minutes per month'))}</div>`+
   note('7 × 30 × 24 × 60 × '+v('availability')+' = '+v('capacity')+t(' мин. По одному заданию на устройство. В своём пуле вы не платите за минуты CI.',' min. One job per device. No minute fees in your own pool.'));break;
 case 24:
   tone='dark';
   body=h(t('Всё начинается','It starts with'),t('с одного задания','a single job'))+
   p(t('Подключите репозиторий к Compute. Выберите в workflow задание, которое хотите отправить на свои устройства.','Connect a repository to Compute. Pick the job in your workflow that you want to send to your devices.'))+
   `<div class="n24-ide"><div>${icon('file')} .github/workflows/ci.yml</div>
   <code><span>on: <b>push</b></span><span>jobs:</span>${['tests','build','release'].map((job,i)=>`<button data-mode="job" data-value="${job}" aria-pressed="${!i}" type="button">${job}:<i>${icon('check')} Compute</i></button>`).join('')}</code>
   <footer>${icon('branch')}main ${icon('arrow')}<b data-job-name>tests</b>${icon('arrow')}${t('ваш пул','your pool')}</footer></div>`+
   note(t('Добавьте конфигурацию из Compute в выбранное задание. После пуша его подхватит свободное устройство. Отдельный сервер не нужен, за минуты платить не придётся.','Apply the settings from Compute to that job. After a push, an idle device picks it up. No minute fees or extra server to maintain.'));
   break;
 case 25:
   body=h(t('Семь устройств','Seven devices'))+plan+
   `<div class="n25-plane"><div class="n25-nodes" aria-hidden="true">${repeat(7,()=>'<i></i>')}</div>
   <div><strong>${v('pool')}</strong><span data-plan-text></span></div></div>`+
   prices()+savings()+average()+note(t('В Compute учтены подписка и электричество. Отдельный сервер не нужен.','Compute includes power and membership. No dedicated server required.'));
   break;
 case 26:
   body=h(t('Одна очередь','One queue for'),t('на все устройства','all your devices'))+
   `<div class="n26-stream">${image('queue')}<div>${['build','tests','lint'].map(job=>`<b>${icon('check')}${job}</b>`).join('')}</div></div>`+
   p(t('Разделите workflow на независимые задания. Compute раздаст их свободным устройствам. Сколько задач пойдёт параллельно, зависит от мощности вашего пула.','Split your workflow into independent jobs. Compute sends them to idle devices. Your pool’s available capacity determines how many can run at once.'))+
   note(t('Минуты бесплатны без месячной квоты. Сервер для CI арендовать и обслуживать не нужно.','No minute fees or monthly quota. No separate fleet of servers to rent and maintain.'));break;
 case 27:{
   tone='dark';
   const paths=[
    [gh,'hosted',t('Задание выполняет раннер GitHub. В приватном репозитории сверх включённой суммы вы платите за минуты.','GitHub provides the runner. For private repos, extra usage beyond the allowance is billed per minute.')],
    [v('selfTitle'),'self',t('GitHub не берёт денег за минуты. В этом примере вы арендуете Linux-машину и настраиваете раннер.','GitHub does not charge for minutes. This example includes renting a Linux instance for your own runner.')],
    ['Compute','compute',t('Задание выполняет одно из ваших устройств. Не нужно арендовать и обслуживать сервер. В сумму входят пул и электричество.','One of your devices runs the job. Skip server rental and upkeep. The cost covers the pool and electricity.')]];
   body=h(t('Где запустить CI?','Where do jobs run?'))+plan+
   `<div class="n27-trace"><div class="n27-start">${icon('git')}git push <b>main</b></div>
    ${paths.map(([title,k],i)=>`<button data-mode="route" data-value="${i}" aria-pressed="${i===2}" type="button">${icon(['cloud','server','cubes'][i])}<strong>${title}</strong><b>${v(['hostMonth','rentMonth','computeMonth'][i])}</b>${icon('next')}</button>`).join('')}</div>
    <div class="ac-panes">${paths.map(([,k,copy],i)=>`<div data-pane="${i}" aria-hidden="${i!==2}">${p(copy)}</div>`).join('')}</div>`+
   note(t('Пример за месяц · ','Monthly example · ')+v('minutes')+t(' минут',' min'));
   break;}
 case 28:
   body=h(t('Отдельный ПК?','A dedicated PC?'))+plan+
   tabs('years',t('Срок использования','Period'),[[1,t('1 год','1 year')],[2,t('2 года','2 years')],[3,t('3 года','3 years')]],1)+
   `<div class="n28-cart"><div>${icon('server')}<strong>Self-hosted · ${v('months')} ${t('мес.','mo')}</strong><b>${v('ownership')}</b></div>
    ${pair(v('hardwareSource')+' × '+v('count'),v('buy'))}${pair(t('Свет и обслуживание','Power and upkeep'),v('upkeep'))}
    <div>${icon('cubes')}<strong>Compute · ${v('months')} ${t('мес.','mo')}</strong><b>${v('runCost')}</b></div>${pair(t('Пул и энергия в месяц','Monthly pool + power'),v('compute'))}
    <footer>${t('С Compute','With Compute')}<strong>${v('vsBuy')}</strong></footer></div>`+
   note(v('minutes')+t(' мин/мес. · Помесячная оплата Compute.',' min/month · Monthly Compute payments.'));
   break;
 case 29:
   body=h(t('Код у вас.','Your hardware.'),t('Логи в Actions.','Logs in Actions.'))+
   `<div class="n29-run"><div>${github} demo / api <span>main</span></div>
    <strong>${icon('check')} tests <span>1m 19s</span></strong>
    <details open><summary>${t('Пример журнала задания','Example job log')}${icon('more')}</summary><code>$ pytest -q<br>......................  [100%]<br>22 passed in 71.04s</code></details></div>`+
   p(t('Подключите репозиторий и отправьте код. Агент на свободном устройстве подхватит задание, а статус и журнал появятся в GitHub.','Connect a repository and push code. The agent on an idle device picks up the job. GitHub shows the status and the log.'))+
   note(t('Вам не нужно покупать, арендовать и обслуживать машину для раннера. На своих устройствах минуты CI бесплатны без месячной квоты.','No need to buy, rent or maintain a machine for the runner. CI minutes on your devices are free with no monthly quota.'));break;
 case 30:
   body=h(t('Задания за месяц','Monthly CI jobs'))+plan+
   `<div class="n30-example"><div>${range('runs',t('Заданий в месяц','Jobs per month'),5400,'',0,1)}${range('duration',t('Минут на задание','Minutes per job'),60,'',1,1)}</div></div>
   <div class="n30-cost">${mini(v('minutes')+t(' минут / месяц',' minutes / month'))}${prices()}${savings()}</div>`+
   note(t('Например, один workflow запускает три задания — тесты, сборку и публикацию релиза. Считаем время каждого.','Count each job separately. One workflow might run three jobs for testing, building and releasing a package.'));
   break;
 }
 return `<div class="ac nx ac-${id} ${tone==='dark'?'nx-dark':''}" data-design="${id}"><div class="ac-bar"><span>${github}GitHub Actions</span>${close}</div>${body}${details(t,id)}${compare(t,id)}</div>`;
}

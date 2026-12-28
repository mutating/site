import {rack} from './devices.mjs';import {mark as github} from '../compute-python/cards.mjs';

export const designs = [
  ['Как в Actions','Сборка на устройстве из пула и её журнал.'],
  ['Без счётчика','Сдвиньте ползунок и проверьте цену минуты.'],
  ['Ночная смена','История одной вечерней сборки в трёх сценах.'],
  ['Параллельные задачи','Добавляйте устройства и запускайте больше заданий.'],
  ['Первый запуск','Пример подключения проекта по шагам.'],
  ['Выбор раннера','Сравните три способа запустить один workflow.'],
  ['Счёт за месяц','Посмотрите, как размер пула влияет на сумму.'],
  ['Нажмите PUSH','Попробуйте запустить сборку из терминала.'],
  ['Одноразовый раннер','Что происходит со средой во время сборки.'],
  ['Конвейер','Короткий плакат с иллюстрацией и ценой минуты.']
];
const paths = {
  branch:'M6 3v12a3 3 0 1 0 3 3 3 3 0 0 0-3-3ZM9 17q9-1 9-9a3 3 0 1 0-3-3 3 3 0 0 0 3 3',
  arrow:'M4 12h16m-6-6 6 6-6 6',more:'M7 10l5 5 5-5',check:'M4 13l5 5L20 6',
  git:'M3 12h5m8 0h5M12 8a4 4 0 1 0 .01 0z',
  cloud:'M6 19A5 5 0 0 1 5 9.1a7 7 0 0 1 13.6 1.05A4.5 4.5 0 0 1 18 19Z',
  pc:'M4 4h16v12H4zM4 16l-2 4h20l-2-4M10 19h4',
  server:'M3 3h18v7H3ZM3 14h18v7H3ZM6 6.5h.1M6 17.5h.1M12 6.5h5m-5 11h5',
  cubes:'M8 3h8v6H8zM12 9v3M5 15v-3h14v3M2 15h7v6H2zM15 15h7v6h-7z',
  clock:'M12 3a9 9 0 1 0 .01 0zM12 7v5l3 2',
  chart:'M4 21V11m5 10V5m6 16V9m5 12V3',
  out:'M6 18 18 6M6 6h12v12',next:'M9 5l7 7-7 7',plus:'M5 12h14M12 5v14',minus:'M5 12h14',
  file:'M6 2h8l5 5v15H6zM14 3v5h5M9 13h6M9 17h4',
  lock:'M5 11h14v10H5ZM8 11V7a4 4 0 1 1 8 0v4M12 15v2',
  shell:'m4 6 6 6-6 6m9 0h7',play:'M6 4v16l13-8Z'
};
export const icon = name=>`<svg class="ac-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
const art = name=>`<img class="ac-art" src="art/${name}.webp" alt="" draggable="false">`;
const tag=(label)=>`<span class="ac-meta">${label}</span>`;
const note=(label)=>`<div class="ac-note">${label}</div>`;
const pick=(items,label,initial=0)=>`<div class="ac-pick" role="group" aria-label="${label}">${items.map((item,i)=>`<button type="button" data-set="${i}" aria-pressed="${i===initial}">${item}</button>`).join('')}</div>`;
const panes=(items,initial=0)=>`<div class="ac-panes" aria-live="polite">${items.map((item,i)=>`<div data-pane="${i}" aria-hidden="${i!==initial}">${item}</div>`).join('')}</div>`;
const heading=(a,b)=>`<h3>${a}${b?`<br><em>${b}</em>`:''}</h3>`;
const runLog=(texts,meta)=>`<div class="ac-log">${texts.map((text,i)=>`<div><i>${icon('check')}</i><strong>${text}</strong><small>${meta[i]}</small></div>`).join('')}</div>`;
const link='https://docs.github.com/en/billing/concepts/product-billing/github-actions';
export function render(n,lang,close){
 const ru=lang==='ru',t=(a,b)=>ru?a:b;
 const header=(label='GitHub Actions')=>`<div class="ac-bar"><span>${github}${label}</span>${close}</div>`;
 const personal=t('Два личных устройства бесплатно.','Two personal devices are free.');
 const network=`<span class="ac-label">${icon('branch')} main</span>`;
 let body;
 switch(n){
 case 1:
 body=`<div class="ac-bar"><h3>GitHub Actions</h3>${close}</div>
 <p>${t('Подключите репозиторий к Compute. После пуша сборку подхватит свободное устройство из вашего кластера. Отдельный сервер не нужен.','Connect a repository to Compute. After a push, an idle device in your cluster picks up the build. No dedicated server required.')}</p>
 <div class="ac-git">
   <div class="ac-repo">${github}<b>demo / api</b>${network}</div>
   <div class="ac-git-status"><i>${icon('check')}</i><div><strong>build</strong>
   <small>Compute &nbsp;·&nbsp; node-03</small></div><b>2m 14s</b></div>
   <div class="ac-git-path">${['Checkout','Build','Test'].map(x=>`<span>${icon('check')}${x}</span>`).join('')}</div>
   <button type="button" data-log aria-expanded="false" aria-controls="ac-example-log">${icon('shell')}${t('Журнал сборки','Build log')}${icon('more')}</button>
   <code id="ac-example-log" hidden>$ npm run build<br>✓ 42 modules compiled<br>$ npm test<br>✓ 18 tests passed</code>
 </div>
 <div class="ac-sum"><b>$0</b><div><strong>${t('За все минуты на своих устройствах','For all minutes on your devices')}</strong>${note(t('Месячной квоты нет. '+personal,'No monthly quota. '+personal))}</div></div>`;
 break;
 case 2:
 body=`${header()}
 <div class="ac-inf">${heading(t('CI без','CI with'),' '+t('лимита минут','unlimited minutes'))}${art('stopwatch')}</div>
 <p>${t('Запускайте сборки на своих устройствах. Compute не берёт плату за минуты и не ограничивает их число в месяц.','Run builds on devices you already own. Compute charges nothing per minute and sets no monthly quota.')}</p>
 <div class="ac-meter">
   <label for="ac-min">${t('Минут сборки за месяц','Build minutes per month')}</label>
   <output for="ac-min">${t('12 000','12,000')}</output>
   <input id="ac-min" type="range" min="1000" max="50000" step="1000" value="12000">
   <div><span>${t('1 000','1,000')}</span><span>${t('50 000','50,000')}</span></div>
   <footer><strong>${t('Плата за минуты','Minute charges')}</strong><b>$0</b></footer>
 </div>
 ${note(t('Тариф зависит от числа устройств. У каждого задания есть тайм-аут.','Your plan depends on device count. Individual jobs still have a timeout.'))}`;
 break;
 case 3:
 body=`${header()}
 ${heading(t('Рабочий день','The day is over.'),t('окончен. CI идёт.','CI runs on.'))}
 ${art('night')}
 <div class="ac-story">
 ${pick(['18:40','19:00','19:08'],t('Вечерняя сборка','Evening build'),2)}
 ${panes([
  t('Рабочий день закончился. Агент сообщает кластеру, какие устройства в офисе включены и свободны.','You’re done for the day. Agents report which devices in the office are still on and idle.'),
  t('Коллега отправляет код в main. Compute выбирает свободное устройство в кластере и запускает на нём сборку.','A teammate pushes to main. Compute finds an idle device in the cluster and starts the build.'),
  t('Сборка прошла на одном из устройств команды. Результат и журнал уже в GitHub Actions. Сервер арендовать не пришлось.','One of your team’s devices built the project. The result and log are in GitHub Actions. No server rental needed.')
 ],2)}
 </div>
 <footer>${icon('clock')}${t('На своих устройствах минуты CI бесплатны, месячной квоты нет.','Build minutes on your devices are free, with no monthly quota.')}</footer>`;
 break;
 case 4:
 body=`${header()}
 ${heading(t('Больше устройств.','More devices.'),t('Больше сборок.','More builds.'))}
 <p>${t('Разделите проверки на независимые задания GitHub Actions. Compute распределит их по свободным устройствам кластера.','Split your checks into independent GitHub Actions jobs. Compute assigns them to idle devices in your cluster.')}</p>
 <div class="ac-deck">
   <div class="ac-level">${tag(t('Свободно устройств','Idle devices'))}<div><button type="button" data-step="-1" aria-label="${t('Убрать устройство','Remove a device')}">${icon('minus')}</button><b data-count>3</b><button type="button" data-step="1" aria-label="${t('Добавить устройство','Add a device')}">${icon('plus')}</button></div></div>
   <div class="ac-rack">${rack(ru)}</div>
   <div class="ac-gauge"><strong data-total aria-live="polite">${t('3 задания одновременно','3 jobs in parallel')}</strong><div>${Array.from({length:20},()=>'<i></i>').join('')}</div></div>
 </div>
 ${note(t('Здесь каждое устройство берёт по заданию. На своём железе минуты CI бесплатны, месячной квоты нет.','In this example each device handles one job at a time. CI minutes on your devices are free, with no monthly cap.'))}`;
 break;
 case 5:{
 const steps=[
  [t('Выберите репозиторий','Choose a repository'),t('В Compute дайте доступ к проекту. Выберите ветку и задание для своего кластера.','Give Compute access to the project. Choose the branch and the job for your cluster.'),`<div class="ac-choice">${github}demo/api ${icon('branch')} main ${icon('arrow')} build</div>`],
  [t('Обновите workflow','Update your workflow'),t('Вставьте настройки из Compute в выбранное задание. Сохраните свои команды в steps.','Apply the settings from Compute to the selected job. Keep your own commands in steps.'),`<div class="ac-choice">${icon('file')} ci.yml &nbsp; / &nbsp; build ${icon('arrow')} runs-on</div>`],
  [t('Отправьте код','Push a commit'),t('Свободное устройство из пула подхватит сборку. Результат и логи появятся в GitHub Actions.','An idle device in your cluster picks up the build. GitHub Actions shows the result and log.'),`<div class="ac-choice">${icon('git')} git push ${icon('arrow')} ${icon('check')} build</div>`]
 ];
 body=`${header()}${heading(t('Настройте CI','Set up CI'),t('за три шага','in three steps'))}
 <div class="ac-steps">${steps.map(([name,text,example],i)=>`<div><button type="button" data-open="${i}" aria-expanded="${!i}" aria-controls="ac-step-${i}"><small>0${i+1}</small>${name}${icon('more')}</button><div id="ac-step-${i}" ${i?'hidden':''}><p>${text}</p>${example}</div></div>`).join('')}</div>
 <p>${t('Для CI хватит ваших устройств. Сервер арендовать не нужно. В Compute минуты сборки бесплатны, месячной квоты нет.','Use the devices you own. No server rental needed. Compute charges nothing per minute and has no monthly minute limit.')}</p>`;
 break;}

 case 6:{
 const columns=[
  ['cubes',t('Ваш кластер','Your cluster'),t('Ваши устройства','Devices you already own'),t('$0 без месячной квоты','$0, no monthly quota'),t('Compute найдёт свободное устройство в кластере. Первые два устройства в личном пуле бесплатны.','Compute automatically picks an idle device for each job. Two personal devices are free.')],
  ['cloud','GitHub-hosted',t('Стандартный раннер GitHub','A standard GitHub runner'),t('По тарифу сверх пакета','Billed beyond the allowance'),t('GitHub предоставляет машину. В приватных репозиториях после исчерпания включённого объёма работа оплачивается по тарифу.','GitHub provides the machine. For private repositories, usage beyond the included allowance is billed at your plan’s rates.')],
  ['server',t('Выделенный сервер','Dedicated server'),t('Отдельная машина для CI','A separate machine for CI'),t('$0 на своём раннере','$0 on a self-hosted runner'),t('Сервер нужно купить или арендовать. Вы сами настраиваете и обслуживаете раннер.','Buy or rent a server, then configure and maintain the runner yourself.')]
 ];
 body=`${header()}
 ${heading(t('Где запустить CI?','Where should CI run?'))}
 <p>${t('Сравните варианты для приватного репозитория. Во всех трёх случаях вы работаете в GitHub Actions.','Compare options for a private repository. All three keep your workflow in GitHub Actions.')}</p>
 ${pick([t('Кластер','Cluster'),'GitHub',t('Сервер','Server')],t('Где запустить задание','Where to run a job'))}
 ${panes(columns.map(([sign,h,device,rate,copy])=>`<div class="ac-vendor">
   <div class="ac-vname"><i>${icon(sign)}</i>${h}</div>
   <dl><div><dt>${t('Железо','Hardware')}</dt><dd>${device}</dd></div>
   <div><dt>${t('Минуты','Minutes')}</dt><dd>${rate}</dd></div></dl>
   <p>${copy}</p></div>`))}
 <a class="ac-doc" href="${link}" target="_blank" rel="noopener">${t('Как GitHub считает расходы','How GitHub bills for Actions')}${icon('out')}</a>`;
 break;}
 case 7:
 body=`${header()}
 ${heading(t('Что будет в счёте?','What’s on the bill?'))}
 <p>${t('Цена зависит от числа устройств в личном пуле. Минуты CI бесплатны, месячной квоты нет.','Run CI on your devices. Personal plans are priced by device count. Build minutes are free with no monthly limit.')}</p>
 ${pick([t('2 устройства','2 devices'),t('7 устройств','7 devices'),t('12 устройств','12 devices')],t('Личный пул','Personal pool'))}
 <div class="ac-sheet">
  <div class="ac-ticket">${tag('Mutating Compute')}<small>${t('01 мес.','1 mo.')}</small></div>
  <dl><div><dt data-plan>${t('2 личных устройства','2 personal devices')}</dt><dd data-base>$0</dd></div>
  <div><dt>${t('12 000 минут CI','12,000 CI minutes')}</dt><dd>$0</dd></div>
  <div><dt>${t('Аренда сервера','Server rental')}</dt><dd>$0</dd></div></dl>
  <div class="ac-ticket"><strong>${t('За месяц','Monthly total')}</strong><b data-bill aria-live="polite">$0</b></div>
  <div class="ac-barcode" aria-hidden="true"></div>
 </div>
 ${note(t('В расчёт не входят электричество, хранение артефактов и другие услуги GitHub.','Example Compute bill. Excludes electricity, storage and other GitHub services.'))}`;
 break;
 case 8:
 body=`${header()}${heading(t('Пуш в main.','Push to main.'),t('Сборка в кластере.','Build on your cluster.'))}
 <p>${t('Репозиторий уже подключён. Нажмите кнопку, чтобы увидеть, как Compute выберет устройство для сборки.','Your repository is connected. Try a build to see how Compute picks a device from your cluster.')}</p>
 <div class="ac-term" data-phase="0">
   <div class="ac-tab"><i></i><i></i><i></i><span>demo / main</span></div>
   <code><b>$</b> git push origin main<i></i></code>
   ${runLog([t('Коммит в GitHub','Pushed to GitHub'),t('Устройство выбрано','Device selected'),t('Сборка прошла','Build passed')],['main','node-03','build'])}
 </div>
 <button class="ac-trigger" type="button" data-push>${art('keyci')}<span><strong data-button>${t('Попробовать запуск','Try a build')}</strong>${note(t('Демо без доступа к репозиторию','Demo with no repository access'))}</span>${icon('arrow')}</button>
 <span class="ac-sr" data-announce aria-live="polite"></span>
 <footer>${t('Сборка идёт на вашем устройстве. Аренда сервера не нужна. Платы за минуты и месячной квоты нет.','Your device runs the build without a rented server. No minute charges or monthly quota.')}</footer>`;
 break;
 case 9:
 body=`${header()}
 ${heading(t('Одна сборка.','One build.'),t('Один раннер.','One runner.'))}
 <div class="ac-ice">${art('vault')}</div>
 <p>${t('Compute выбирает свободное устройство в кластере и запускает раннер в отдельной виртуальной машине. После сборки Compute удаляет её вместе с раннером.','Compute picks an idle device in your cluster and starts a runner in an isolated virtual machine. After the build, Compute removes both the VM and the runner.')}</p>
 <div class="ac-facts"><span>${icon('server')}${t('Свои устройства без аренды сервера','Your own devices, no server rental')}</span>
 <span>${icon('clock')}${t('Минуты бесплатны, месячной квоты нет','Free minutes, no monthly quota')}</span></div>`;
 break;
 case 10:
 body=`${header()}
 ${heading(t('Собирайте хоть','Build on'),t('каждый коммит','every commit'))}
 <div class="ac-factory">${art('pipeline')}<div class="ac-stamp"><b>$0</b>${t('за минуту','per minute')}</div></div>
 <p>${t('Отправьте код в GitHub. Свободное устройство в кластере выполнит сборку и вернёт результат в Actions.','Push code to GitHub. An idle device in your cluster runs the build and sends the result back to Actions.')}</p>
 <footer>${t('Аренда сервера не нужна. Число параллельных сборок зависит от свободной мощности кластера. Месячной квоты минут нет.','No server rental needed. Available capacity in your cluster determines how many builds run in parallel. There’s no monthly minute quota.')}</footer>`;
 break;
 }
 return `<div class="ac ac-${n}" data-design="${n}">${body}</div>`;
}

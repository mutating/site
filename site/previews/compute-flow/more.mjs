// A second series. Every starting frame includes the full path, from setup to result.
export const moreNames = ['Два стола','Три кадра','До и после','Кто свободен?','Параллельно','Перекличка','Внутри компьютера','Один раз','В разных местах','Маршрут задачи'];
export function moreSection(i,{index,download,target,agentLink,img,icon,light,button}){
  const ways = ['GitHub Actions','Python','pytest'];
  const select=(group='via',count=2)=>`<div class="x-choice" role="group" aria-label="Как отправить задание">${ways.slice(0,count).map((w,k)=>`<button data-${group}="${k}" aria-pressed="${!k}">${icon(['git','code','test'][k])}${w}</button>`).join('')}</div>`;
  const cable=(dir='')=>`<b class="x-cable ${dir}" aria-hidden="true"><i></i></b>`;
  const machine=(src,title,sub)=>`<div class="x-desk">${img(src)}<h3>${title}</h3><p>${sub}</p></div>`;
  if(i===11)return `<div class="x-desks">
    <header>${index}<h2>Вы пишете код.<br><em data-action>Домашний ПК собирает проект.</em></h2>
    <p>Установите программу ${agentLink} на ноутбук и&nbsp;ПК. Она объединит их в одну сеть. Когда вы работаете на ноутбуке, Compute отправит задачу свободному ПК.</p></header>
    <div class="x-workspace">
      ${machine('writer','На ноутбуке','<span data-from>Вы отправляете код в GitHub</span>')}
      <div class="x-transfer">
        <div class="x-tell"><strong data-request>Собрать проект</strong>${cable()}</div>
        <div class="x-gate">${icon('star')} Mutating Compute</div>
        <div class="x-tell back">${cable('reverse')}<strong data-answer>Результат в GitHub</strong></div>
      </div>
      ${machine('worker','На свободном ПК','<span data-to>Агент запускает сборку</span>')}
    </div>
    <div class="x-method"><span>Откуда отправить задачу</span>${select('via',3)}</div>
  </div>`;
  if(i===12)return `<div class="x-strip">
    <div class="x-lead">${index}<h2>От установки <em>до первой сборки.</em></h2></div>
    <div class="x-frames">
      ${[
        ['Установите агент',`Скачайте ${agentLink}. Установите эту программу на ноутбук и&nbsp;домашний ПК.`,'На оба устройства'],
        ['Войдите в аккаунт','Используйте один аккаунт на обоих устройствах. Агент объединит их в вашу сеть — личный пул.','Два компьютера в сети'],
        ['Запустите сборку','Отправьте код в GitHub. GitHub Actions передаст сборку свободному ПК и покажет результат.','Сборка готова']
      ].map(([h,p,t],j)=>`<article><div class="x-cel"><span>${t}</span>${img('pair'+(j+1))}${j===1?'<b></b>':j===2?'<b>✓</b>':''}</div>
        <h3><i>${j+1}</i>${h}</h3><p>${p}</p></article>`).join('')}
    </div>
    <div class="x-postscript">${icon('code')}<p>Работаете с Python? Та же сеть принимает команды через <b>throng</b> и <b>mutacomp</b>, а тесты — через <b>throngtest</b>.</p></div>
  </div>`;
  if(i===13)return `<div class="x-proof">
    <div class="x-proof-copy">${index}
      <h2>Что меняет<br><em>агент?</em></h2>
      <p>Вы пишете код и <span data-local>собираете проект</span> на ноутбуке. Домашний ПК простаивает.</p>
      <p>Установите ${agentLink} на обе машины. Агент объединит их в сеть, и свободный ПК сможет взять задачу на себя.</p>
      <div class="x-proof-choose"><span class="f-mono">Сравнить на примере</span>${select()}</div>
    </div>
    <div class="x-paper">
      <div class="x-paper-title">${icon('star')} <b data-tasktitle>Сборка проекта</b><small>Пример</small></div>
      <div class="x-matrix">
        <div></div>
        <div class="x-column">${img('codebook')}<b>Ноутбук</b></div>
        <div class="x-column">${img('station')}<b>Домашний ПК</b></div>
        <div class="x-before">Без агента</div>
        <div class="x-load"><span>Редактор</span><strong data-load>Сборка</strong></div><div class="x-load"><small>Простаивает</small></div>
        <div class="x-after">С агентом</div>
        <div class="x-load after"><span>Редактор</span></div><div class="x-load after"><strong data-load>Сборка</strong></div>
      </div>
      <p data-summary aria-live="polite">После отправки кода в GitHub сборка из GitHub Actions идёт на ПК. На ноутбуке остаётся ваш редактор.</p>
    </div>
  </div>`;
  if(i===14)return `<div class="x-lab">
    <div class="x-lab-intro"><div>${index}<h2>Кто возьмёт<br><em>вашу задачу?</em></h2></div>
    <p>Установите ${agentLink} на свои устройства. Пока агент включён, компьютер в вашей сети. Здесь включён режим «Только в простое». Команды получают свободные машины.</p></div>
    <div class="x-console">
      <div class="x-console-head"><span>${icon('net')} Моя сеть <b data-total>2 устройства</b></span><span class="f-mono">Демо · переключайте агенты</span></div>
      <div class="x-machines">
        ${['Ноутбук','Домашний ПК','Mac mini'].map((n,j)=>`<button class="x-machine" data-pc="${j}" aria-label="Агент на устройстве «${n}»" role="switch" aria-checked="${j!==2}">
          <span class="x-switch"><b>Агент</b><i></i></span>${img(['codebook','station','mini'][j])}<b>${n}</b><span data-state>${['Вы работаете','Свободен','Не подключён'][j]}</span></button>`).join('')}
      </div>
      <div class="x-jobbar">${select()}<p role="status" data-chosen></p>${button('send','Запустить сборку','play')}</div>
    </div>
  </div>`;
  if(i===15)return `<div class="x-tests">
    <header>${index}<h2>Двенадцать тестов.<br><em>Зачем ждать по очереди?</em></h2>
    <p>Установите ${agentLink} на свободные компьютеры. Они объединятся в пул. Запустите pytest с плагином <b>throngtest</b>, чтобы распределить тесты между ними.</p></header>
    <div class="x-distribute">
      <div class="x-batch">${img('testjob')}<h3>Один запуск</h3><span>pytest · 12 тестов</span></div>
      <div class="x-fork" aria-hidden="true"><svg viewBox="0 0 160 360" preserveAspectRatio="none"><g data-traces></g></svg></div>
      <div class="x-tasks" aria-live="polite"></div>
    </div>
    <div class="x-test-control"><span>Свободно компьютеров</span><div role="group" aria-label="Число свободных компьютеров">${[1,2,3,4].map(n=>`<button data-nodes="${n}" aria-pressed="${n===3}">${n}</button>`).join('')}</div>
      <p data-split></p></div>
    <p class="x-also">Пример для равных по длительности тестов. В ту же сеть можно отправлять сборки из GitHub Actions и команды из Python.</p>
  </div>`;

  if(i===16)return `<div class="x-team">
    <header>${index}<h2>«Кто свободен? <em>Есть сборка!»</em></h2>
    <p>Установите ${agentLink} на ноутбук и ПК. Теперь они в одной сети. Отправляйте сборки из GitHub Actions или задавайте команды через Python. Compute сам ищет свободное устройство.</p></header>
    <div class="x-dialogue">
    ${['Ноутбук','Домашний ПК'].map((title,j)=>`<div class="x-pal"><div class="x-balloon"><span></span></div>
        <div class="x-faces">${img(j?'mateplay':'palplay')}${img(j?'materun':'palrun')}</div>
        <h3>${title}</h3></div>`).join('')}
      <div class="x-summon">${img('zipjob')}<b>GitHub Actions</b><span>Сборка</span>
      <svg viewBox="0 0 200 65" aria-hidden="true"><path d="M10 12Q91 94 187 23m-6 24 8-27-29 1" fill="none" stroke="currentColor" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
    </div>
    <div class="x-sit"><span>Где вы сейчас работаете?</span><div class="x-choice" role="group" aria-label="Занятый компьютер"><button data-sit="0" aria-pressed="true">На ноутбуке</button><button data-sit="1" aria-pressed="false">На ПК</button></div></div>
    <p class="x-explain" role="status" data-next></p>
  </div>`;
  if(i===17)return `<div class="x-inside">
    <div class="x-inside-copy">${index}
      <h2>Что происходит<br><em>на другом ПК?</em></h2>
      <p>Установите ${agentLink} на свои компьютеры, чтобы объединить их в сеть. Отправьте команду из Python или запустите сборку через GitHub Actions.</p>
      <ol class="x-life">
        ${[['Compute находит свободный ПК','Вы работаете на ноутбуке, поэтому Compute выбирает домашний ПК.'],['Агент запускает команду','Для неё он создаёт отдельную виртуальную машину на свободном ПК.'],['Вы получаете результат','Агент возвращает результат и удаляет виртуальную машину.']].map(([title,copy],j)=>`<li><button data-phase="${j}" aria-pressed="${j===1}"><i>${j+1}</i><span><strong>${title}</strong><small>${copy}</small></span></button></li>`).join('')}
      </ol>
    </div>
    <div class="x-crt">
      <div class="x-tv">${img('chassis')}
        <div class="x-glass">
          <div class="x-pc-line">${icon('star')} Домашний ПК <span>Агент в сети</span></div>
          <div class="x-vm-body" data-vm aria-live="polite"></div>
          <div class="x-vm-foot"><span>GitHub Actions</span><b data-monitor></b></div>
        </div>
      </div>
      <div class="x-video-buttons">${button('replay','Показать весь процесс','play')}</div>
    </div>
  </div>`;
  if(i===18)return `<div class="x-manual">
    <div class="x-once">${index}
      <h2>Один раз <br>подключите<br>устройства.</h2>
      <p>Установите ${agentLink} на каждый компьютер и войдите в один аккаунт. Теперь это ваша вычислительная сеть.</p>
      ${img('cabletray')}
      <div class="x-connected">${icon('net')} Три устройства в одном пуле</div>
    </div>
    <div class="x-often">
      <h2>Запускайте задачи<br><em>как привыкли.</em></h2>
      <div class="x-ways">
      ${[
        ['zipjob','Сборки из GitHub Actions','Подключите репозиторий. Настройте запуск при отправке кода. Сборку подхватит свободный компьютер.'],
        ['pyjob','Команды из Python','Опишите задачу с помощью throng. Плагин mutacomp отправит её на свободное устройство.'],
        ['testjob','Тесты из pytest','Подключите throngtest. Плагин разделит долгие тесты между свободными компьютерами.']
      ].map(([art,h,p])=>`<article>${img(art)}<div><h3>${h}</h3><p>${p}</p></div></article>`).join('')}
      </div>
    </div>
  </div>`;
  if(i===19)return `<div class="x-atlas">
    <div class="x-maphead">${index}
      <h2>Вы в кафе.<br>Сборка <em>дома.</em></h2>
      <p>Установите ${agentLink} на ноутбук и домашний ПК. Агент объединит их в вашу сеть через интернет.</p>
    </div>
    <div class="x-map" aria-hidden="true">
      <svg viewBox="0 0 1200 720" preserveAspectRatio="xMidYMid slice">
        <defs><pattern id="x-block" patternUnits="userSpaceOnUse" width="173" height="130" patternTransform="rotate(-21)"><g>
          <rect x="6" y="6" width="81" height="55" rx="6"/><rect x="96" y="6" width="71" height="118" rx="6"/><rect x="6" y="70" width="81" height="54" rx="6"/>
        </g></pattern></defs>
        <rect width="1200" height="720" fill="url(#x-block)"/>
        <path d="M609 -60 Q795 31 712 203 T 645 450 Q689 602 498 771" class="x-river"/>
        <path d="M621 -56 Q803 31 721 207 T 654 449 Q698 602 513 771" class="x-shore"/>
      </svg>
    </div>
    <div class="x-stops">
      <div class="x-city a">${img('coffeeshop')}<strong>${light} Кафе · ноутбук</strong><p>Вы отправляете код в GitHub.</p></div>
      <div class="x-trip"><div>${icon('git')} GitHub Actions</div>
        <b>Задание на сборку</b>${cable()}
        <small>Compute находит свободный ПК</small></div>
      <div class="x-city b">${img('cottage')}<strong>${light} Дом · свободный ПК</strong><p>Агент собирает проект и возвращает результат в GitHub.</p></div>
    </div>
    <p class="x-map-key">${icon('code')} В эту же сеть можно отправить задачу из Python через throng и mutacomp.</p>
  </div>`;
  if(i===20)return `<div class="x-route">
    <div class="x-route-title">${index}<h2>Вы выбираете задачу.<br><em>Compute — компьютер.</em></h2></div>
    <div class="x-diagram">
      <div class="x-prepare">
        <div class="x-part"><i>1</i><span>Один раз</span></div>
        <h3>Установите агент</h3>
        <p>${agentLink} — программа для ваших устройств. Установите её на каждое из них и войдите в свой аккаунт. Устройства появятся в одной сети.</p>
        <a class="x-get" href="${download}"${target}>${img('install')}<span>Скачать агент ${icon('download')}</span></a>
      </div>
      <div class="x-submit">
        <div class="x-part"><i>2</i><span>При каждом запуске</span></div>
        <h3>Дайте команду</h3>
        <div class="x-routes" role="group" aria-label="Пример команды">
          ${[['Собрать проект','GitHub Actions'],['Обработать данные','Python · throng + mutacomp'],['Запустить тесты','pytest · throngtest']].map(([h,p],j)=>`<button data-case="${j}" aria-pressed="${j===0}">${icon(['git','code','test'][j])}<span><b>${h}</b><small>${p}</small></span>${icon('next')}</button>`).join('')}
        </div>
      </div>
      <div class="x-pool">
        <div class="x-part"><i>3</i><span>Автоматически</span></div>
        <h3>Команду выполнит свободный ПК</h3>
        <div class="x-pool-list">${['Ноутбук','Домашний ПК','Mac mini'].map((name,j)=>`<div data-node="${j}">${img(['codebook','station','mini'][j])}<span><b>${name}</b><small data-info></small></span></div>`).join('')}</div>
      </div>
      <svg class="x-wires" aria-hidden="true"></svg>
    </div>
    <div class="x-verdict" role="status">${icon('check')}<p data-verdict></p></div>
  </div>`;
  throw new RangeError('Unknown variant '+i);
}

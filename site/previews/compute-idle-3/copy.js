// First glance, explanation, brevity, clarity at a small size, art direction.
// All scores are editorial. The gallery does not record votes or device activity.
window.idleBriefs = [
  {
    ru: [
      'Пока вы работаете,',
      'Compute ограничивает нагрузку.',
      'Через пять минут простоя задачам доступно больше ядер. Стоит вам вернуться, и агент сразу снижает лимит.',
    ],
    en: [
      'While you work,',
      'Compute limits its CPU use.',
      'Jobs get more cores after five idle minutes. As soon as you return, the agent lowers the limit again.',
    ],
    scores: [10, 10, 9, 10, 10],
  },
  {
    ru: [
      'Пока вы работаете,',
      'задачам доступно одно ядро.',
      'В простое Compute может использовать до половины ядер. Агент сам меняет лимит. Для компьютера с восемью ядрами это одно ядро при работе и четыре в простое.',
    ],
    en: [
      'One core while you work.',
      'Up to half when idle.',
      'These are the default limits for all Compute jobs combined. On an eight-core computer, the agent switches between one core and four.',
    ],
    scores: [10, 10, 10, 9, 10],
  },
  {
    ru: [
      'Запускайте задачи,',
      'только когда компьютер свободен.',
      'Задайте нулевой лимит на время работы и включите немедленную остановку. Когда вы вернётесь, агент остановит текущие задачи и не примет новые.',
    ],
    en: [
      'Run jobs only',
      'when your computer is idle.',
      'Choose idle-only mode. The agent accepts no jobs while you work. With instant stop enabled, it stops running jobs when you return.',
    ],
    scores: [10, 9, 9, 10, 9],
  },
  {
    ru: [
      'Compute повышает нагрузку,',
      'только когда вы отошли.',
      'Пока вы за компьютером, задачам доступно одно ядро. Через пять минут без клавиатуры и мыши агент повышает лимит.',
    ],
    en: [
      'Compute gets more CPU time',
      'only when you step away.',
      'While you work, jobs share a single core. After five minutes without keyboard or mouse input, the agent raises the limit.',
    ],
    scores: [10, 9, 9, 9, 10],
  },
  {
    ru: [
      'Когда вы за ноутбуком,',
      'Compute снижает нагрузку.',
      'Лимит на все задачи вместе — одно ядро и 1 ГиБ памяти. В простое агент разрешает занять до половины ядер и памяти.',
    ],
    en: [
      'When you use your laptop,',
      'Compute cuts back.',
      'By default, jobs share one core and 1 GiB while you work. When the laptop is idle, they can use up to half its cores and memory.',
    ],
    scores: [9, 10, 9, 9, 9],
  },
  {
    ru: [
      'Сдвинули мышь?',
      'Compute сразу снижает нагрузку.',
      'После простоя достаточно одного движения мыши. Агент возвращает ограничение в одно ядро, чтобы компьютер был готов к работе.',
    ],
    en: [
      'Move the mouse.',
      'Compute cuts back immediately.',
      'After idle time, a single movement brings the limit back down to one core so you can get back to work.',
    ],
    scores: [10, 10, 9, 9, 9],
  },
  {
    ru: [
      'Работаете за ПК весь день?',
      'Запускайте задачи в простое.',
      'Разрешите задачи только на свободном компьютере. Агент определяет простой по активности, поэтому вы можете спокойно работать и ночью.',
    ],
    en: [
      'Using your computer all day?',
      'Let jobs run when it’s free.',
      'Choose idle-only mode. The agent checks for activity at any hour, so you can work at night, too.',
    ],
    scores: [9, 9, 8, 9, 10],
  },
  {
    ru: [
      'Работаете за компьютером?',
      'Задачу может взять свободный ПК.',
      'Разрешите запуск только в простое на всех устройствах. Compute пропустит занятые компьютеры и отправит задачу на свободный.',
    ],
    en: [
      'Using your computer?',
      'An idle PC can take the job.',
      'Set each device to accept jobs only while idle. Compute skips the computers in use and sends the job to a free one.',
    ],
    scores: [9, 10, 8, 9, 10],
  },
  {
    ru: [
      'Вы вернулись к работе.',
      'Compute уже снизил нагрузку.',
      'Когда компьютер свободен, агент выделяет задачам больше ресурсов. При первом нажатии клавиши агент возвращает рабочий лимит.',
    ],
    en: [
      'Back to work?',
      'Compute has already scaled down.',
      'The agent gives jobs more resources while your device is idle. One keystroke restores the one-core limit.',
    ],
    scores: [9, 9, 9, 10, 9],
  },
  {
    ru: [
      'Можно запускать задачи',
      'только при заблокированном экране.',
      'Выберите блокировку как признак простоя и задайте ноль ядер на время работы. Агент не запустит новые задачи, даже если вы долго читаете с экрана.',
    ],
    en: [
      'Start jobs only',
      'when the screen is locked.',
      'Use screen lock to detect idle time and set the active limit to zero. No jobs will start while you’re reading, even if you never touch a key.',
    ],
    scores: [10, 9, 8, 9, 9],
  },
  {
    ru: [
      'Вы решаете, сколько ядер',
      'доступно Compute во время работы.',
      'По умолчанию при работе задачам доступно одно ядро. Установите ноль, чтобы новые задачи запускались только в простое.',
    ],
    en: [
      'You choose how many cores',
      'Compute can use while you work.',
      'The default limit is one core while you work. Set it to zero to allow new jobs only during idle time.',
    ],
    scores: [9, 10, 9, 9, 9],
  },
  {
    ru: [
      'Начали печатать?',
      'Compute освобождает ресурсы.',
      'В простое задачам доступно до половины ядер. Нажмите клавишу, и агент сразу вернёт рабочий лимит в одно ядро.',
    ],
    en: [
      'Start typing.',
      'Compute frees up resources.',
      'While the computer is idle, jobs can use up to half its cores. A keystroke brings the limit back to one.',
    ],
    scores: [10, 10, 9, 9, 8],
  },
  {
    ru: [
      'Пока вы работаете,',
      'Compute снижает нагрузку.',
      'Когда вы садитесь за компьютер, агент уменьшает лимит для всех задач. Уровень нагрузки для каждого режима можно задать отдельно.',
    ],
    en: [
      'Less CPU use while you work.',
      'More room for jobs when idle.',
      'The agent cuts the limit for all jobs when you return. You can set a different limit for each mode.',
    ],
    scores: [10, 9, 8, 9, 10],
  },
  {
    ru: [
      'Compute снижает нагрузку',
      'именно там, где вы работаете.',
      'Подключите все свои компьютеры. Каждый агент сам замечает активность на своём устройстве. На свободных компьютерах задачи продолжают выполняться.',
    ],
    en: [
      'Compute scales back',
      'on the computer you’re using.',
      'Connect all your computers. Each agent detects activity on its own device. The others keep running jobs.',
    ],
    scores: [9, 10, 8, 9, 9],
  },
  {
    ru: [
      'Пока вы за компьютером,',
      'задачи можно отключить.',
      'Для запуска только в простое задайте рабочий лимит в ноль ядер. Агент сам возобновит приём задач, когда вы отойдёте.',
    ],
    en: [
      'Keep jobs off your computer',
      'while you use it.',
      'Set the active limit to zero. The agent will accept new jobs once it detects that the computer is idle.',
    ],
    scores: [10, 9, 10, 10, 8],
  },
  {
    ru: [
      'Пока вы работаете,',
      'задачи используют до одного ядра.',
      'Этот лимит действует по умолчанию. В простое он вырастает до половины ядер. Остальные ядра остаются доступными для ваших программ.',
    ],
    en: [
      'Compute jobs share one core',
      'while you work.',
      'That’s the default limit. It rises to half the cores when the computer is idle. The other cores stay available to your applications.',
    ],
    scores: [9, 9, 8, 9, 9],
  },
  {
    ru: [
      'Короткая пауза в работе',
      'не увеличит нагрузку.',
      'По умолчанию агент ждёт пять минут без ввода. Вернётесь раньше — задачам по-прежнему будет доступно одно ядро.',
    ],
    en: [
      'A short break',
      'keeps the CPU limit low.',
      'By default, the agent waits for five minutes without input. Come back sooner and jobs still have just one core.',
    ],
    scores: [9, 10, 9, 8, 9],
  },
  {
    ru: [
      'Когда вы вернётесь,',
      'Compute может остановить задачи.',
      'Разрешите запуск только в простое. При первом движении мыши агент перестанет принимать новые задачи. Текущие можно остановить сразу или дать им время завершиться.',
    ],
    en: [
      'When you return,',
      'Compute can stop running jobs.',
      'Enable idle-only mode. When you come back, the agent stops accepting jobs. You can also stop a running job immediately.',
    ],
    scores: [9, 9, 8, 9, 9],
  },
  {
    ru: [
      'Compute даёт задачам больше ресурсов,',
      'только когда компьютер свободен.',
      'Выберите, как определять простой. Агент сам повысит лимит после паузы и снизит его, как только заметит активность.',
    ],
    en: [
      'Compute only gives jobs more resources',
      'when the computer is idle.',
      'Choose how the agent detects idle time. It raises the limit after a quiet period and lowers it as soon as it detects activity.',
    ],
    scores: [9, 10, 8, 9, 9],
  },
  {
    ru: [
      'Чтобы не мешать работе,',
      'Compute сам снижает нагрузку.',
      'Один раз установите и включите агент на своих устройствах. Пока вы работаете, задачам доступно одно ядро. Больше ресурсов они получают только в простое.',
    ],
    en: [
      'Compute reduces its load',
      'so you can keep working.',
      'Enable the agent on your devices once. Jobs share one core while you work and only get more resources during idle time.',
    ],
    scores: [10, 10, 9, 10, 9],
  },
];

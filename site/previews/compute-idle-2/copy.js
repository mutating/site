// First line, highlighted clause and the explanation visible before any interaction.
// Editorial scores: intuitive meaning, explanation, brevity, clarity and visual appeal.
window.idleBriefs = [
  {
    ru: [
      'Пока вы работаете,',
      'Compute ограничивает нагрузку.',
      'По умолчанию всем задачам вместе доступно одно ядро. Больше ресурсов агент выделяет только после пяти минут простоя.',
    ],
    en: [
      'While you work,',
      'Compute limits CPU use.',
      'By default, jobs share a single core. The agent only raises the limit after five minutes of inactivity.',
    ],
    scores: [10, 10, 9, 10, 10],
  },
  {
    ru: [
      'Вернулись за компьютер?',
      'Compute сразу снижает нагрузку.',
      'Достаточно сдвинуть мышь или нажать клавишу. Вместо половины ядер задачам снова доступно только одно.',
    ],
    en: [
      'Back at your computer?',
      'Compute scales down immediately.',
      'Move the mouse or press a key. The limit drops from half the cores to just one.',
    ],
    scores: [10, 10, 9, 9, 9],
  },
  {
    ru: [
      'Задачи можно запускать',
      'только в простое.',
      'Включите этот режим на каждом устройстве. Пока вы за компьютером, агент не принимает новые задачи.',
    ],
    en: [
      'Run jobs only',
      'when your computer is idle.',
      'Enable idle-only mode on each device. The agent won’t accept new jobs while you’re using it.',
    ],
    scores: [10, 9, 10, 9, 9],
  },
  {
    ru: [
      'Пока вы работаете,',
      'задачам доступно одно ядро.',
      'Это стандартный лимит Compute даже на мощном компьютере. В простое задачи могут занять до половины ядер и памяти.',
    ],
    en: [
      'While you work,',
      'jobs can use one core.',
      'That’s the default even on a powerful computer. When it’s idle, jobs can use up to half the cores and memory.',
    ],
    scores: [10, 9, 9, 10, 8],
  },
  {
    ru: [
      'Во время работы Compute',
      'ограничивает расход ресурсов.',
      'По умолчанию всем задачам вместе доступно одно ядро и 1 ГиБ памяти. Оба лимита растут только в простое.',
    ],
    en: [
      'While you work,',
      'Compute keeps resource use low.',
      'Jobs share a default limit of one core and 1 GiB of memory. Both limits increase only during idle time.',
    ],
    scores: [9, 9, 8, 9, 8],
  },
  {
    ru: [
      'Нажали клавишу?',
      'Compute сразу снижает нагрузку.',
      'В простое задачи могут занять четыре ядра из восьми. Как только вы начинаете печатать, им снова доступно одно.',
    ],
    en: [
      'Start typing and',
      'Compute scales back.',
      'On an eight-core computer, jobs can use up to four cores when idle. One keystroke brings the limit back to one.',
    ],
    scores: [10, 10, 8, 9, 9],
  },
  {
    ru: [
      'Во время работы Compute',
      'не запускает тяжёлые задачи.',
      'По умолчанию на этом ПК запустятся только задачи, которым хватит одного ядра и 1 ГиБ памяти. В простое им доступно больше ресурсов.',
    ],
    en: [
      'While you work,',
      'Compute holds off on large jobs.',
      'By default, only jobs that fit within one core and 1 GiB of memory can start on this PC while you work. Larger jobs can run once it’s idle.',
    ],
    scores: [9, 9, 8, 8, 8],
  },
  {
    ru: [
      'Запускайте задачи',
      'только при заблокированном экране.',
      'Выберите блокировку экрана как признак простоя и задайте нулевой лимит на время работы. Даже если вы долго читаете, агент не запустит новые задачи.',
    ],
    en: [
      'Only start jobs',
      'when the screen is locked.',
      'Choose screen lock as the idle signal and set the active limit to zero. No new jobs will start, even if you spend a long time reading.',
    ],
    scores: [9, 9, 7, 8, 9],
  },
  {
    ru: [
      'Compute не увеличит нагрузку',
      'из-за короткой паузы.',
      'По умолчанию агент ждёт пять минут без клавиатуры и мыши. Вернётесь раньше — лимит останется низким.',
    ],
    en: [
      'Compute keeps the limit low',
      'during short breaks.',
      'By default, the agent waits five minutes without keyboard or mouse input. Return sooner and the limit stays low.',
    ],
    scores: [9, 9, 9, 8, 9],
  },
  {
    ru: [
      'Ограничьте нагрузку',
      'на время работы.',
      'Пока вы работаете, задачам по умолчанию доступно одно ядро и 1 ГиБ памяти. Задайте свои лимиты для работы и простоя. Агент переключит их сам.',
    ],
    en: [
      'Limit resource use',
      'while you work.',
      'While you work, jobs share one core and 1 GiB by default. Set separate limits for active and idle time. The agent switches automatically.',
    ],
    scores: [10, 9, 9, 9, 8],
  },
  {
    ru: [
      'Пока сотрудник работает,',
      'Compute ограничивает нагрузку на его ПК.',
      'Установите агент на все компьютеры. Когда сотрудник возвращается, лимит снижается только на его ПК. Остальные продолжают вычисления.',
    ],
    en: [
      'Compute limits the load',
      'on every PC in use.',
      'Install the agent on every computer. When someone returns to their desk, only their PC lowers its limit. The others keep running jobs.',
    ],
    scores: [10, 9, 7, 9, 10],
  },
  {
    ru: [
      'Пока вы работаете,',
      'задачу может выполнить другой компьютер.',
      'Разрешите запуск только в простое. Compute пропустит занятые устройства и отправит задачу на свободное.',
    ],
    en: [
      'While you work,',
      'another computer can run the job.',
      'Enable idle-only mode. Compute skips devices in use and sends the job to an idle one.',
    ],
    scores: [9, 10, 8, 9, 9],
  },
  {
    ru: [
      'Большая часть ядер остаётся',
      'для вашей работы.',
      'Пока вы за компьютером, у задач Compute одно ядро из восьми. В простое им доступны четыре.',
    ],
    en: [
      'Most cores stay available',
      'for your work.',
      'On an eight-core computer, Compute jobs can use one core while you work and up to four when the device is idle.',
    ],
    scores: [9, 8, 9, 9, 9],
  },
  {
    ru: [
      'Если процессор занят,',
      'Compute ограничит свои задачи.',
      'Агент может отслеживать загрузку процессора. Задачи получат больше ресурсов, только если она останется ниже порога пять минут подряд.',
    ],
    en: [
      'Keep Compute’s limit low',
      'when your CPU is busy.',
      'Select CPU usage as the idle signal. Jobs only get more resources if CPU usage stays below the threshold for five minutes.',
    ],
    scores: [8, 9, 7, 9, 8],
  },
  {
    ru: [
      'Пока вы читаете,',
      'нагрузку тоже можно ограничить.',
      'Выберите блокировку экрана как признак простоя. Тогда агент не повысит лимит, даже если вы долго не трогаете клавиатуру и мышь.',
    ],
    en: [
      'Keep resource use low',
      'while you read.',
      'Choose screen lock as the idle signal. The agent won’t raise the limit just because you stopped typing or moving the mouse.',
    ],
    scores: [8, 9, 8, 9, 9],
  },
  {
    ru: [
      'Когда вы возвращаетесь,',
      'тяжёлые задачи можно остановить сразу.',
      'При первом нажатии клавиши лимит снижается. По умолчанию агент сразу останавливает задачи, которые его превышают.',
    ],
    en: [
      'When you return,',
      'large jobs can stop right away.',
      'A keystroke lowers the limit. By default, the agent stops jobs that no longer fit.',
    ],
    scores: [9, 9, 8, 9, 8],
  },
  {
    ru: [
      'Новые задачи можно отключить',
      'на время работы.',
      'По умолчанию задачам доступно одно ядро. Задайте ноль, и агент будет принимать новые задачи только в простое.',
    ],
    en: [
      'Block new jobs',
      'while you work.',
      'Jobs can use one core by default. Set the limit to zero and the agent will only accept new jobs when idle.',
    ],
    scores: [9, 9, 9, 8, 8],
  },
  {
    ru: [
      'Пока вы работаете,',
      'у задач Compute общий лимит в 1 ГиБ памяти.',
      'Через пять минут простоя лимит растёт до половины всей памяти. Как только вы возвращаетесь, он снова снижается.',
    ],
    en: [
      'While you work,',
      'jobs share 1 GiB of memory.',
      'After five idle minutes the limit rises to half your memory. It drops again as soon as you return.',
    ],
    scores: [8, 9, 8, 8, 9],
  },
  {
    ru: [
      'Compute выделяет больше ресурсов',
      'только в простое.',
      'Выберите, как агент определит, что компьютер свободен. Когда он заметит активность, лимит задач сразу снизится.',
    ],
    en: [
      'Give jobs more resources',
      'only when the device is idle.',
      'Choose how the agent detects inactivity. As soon as it detects activity, the limit drops.',
    ],
    scores: [10, 9, 8, 10, 9],
  },
  {
    ru: [
      'Чтобы не мешать работе,',
      'Compute сам снижает нагрузку.',
      'Установите и включите агент на каждом устройстве. Он сам определит, когда компьютер свободен, и только тогда даст задачам больше ресурсов.',
    ],
    en: [
      'Compute reduces its load',
      'so you can keep working.',
      'Install and enable the agent once on each device. It gives jobs more resources only when it detects that the computer is idle.',
    ],
    scores: [10, 10, 9, 10, 9],
  },
];

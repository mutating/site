// 61–80. The scores are an editorial assessment of the default views, not usage data.
// Order: image alone, explanation, brevity, at thumbnail size, art direction.
window.idleBriefs = [
  {
    ru: [
      'Пока вы работаете,',
      'Compute ограничивает нагрузку.',
      'По умолчанию всем задачам вместе доступно одно ядро. Через пять минут простоя агент повышает лимит до половины ядер.',
    ],
    en: [
      'While you work,',
      'Compute keeps its CPU use low.',
      'By default, all jobs share one core. After five idle minutes, the agent raises the limit to half the cores.',
    ],
    scores: [10, 10, 9, 10, 10],
  },
  {
    ru: [
      'Одно ядро при работе.',
      'До четырёх в простое.',
      'Так Compute работает на восьмиядерном компьютере. Агент сам меняет лимит, когда вы отходите и возвращаетесь.',
    ],
    en: [
      'One core while you work.',
      'Up to four when idle.',
      'That’s the default on an eight-core computer. Compute adjusts the limit when you step away and when you return.',
    ],
    scores: [10, 10, 10, 9, 9],
  },
  {
    ru: [
      'Компьютер свободен?',
      'Compute повышает лимит.',
      'Агент реагирует на вашу активность в любое время суток. Даже ночью достаточно сдвинуть мышь, чтобы лимит снова снизился.',
    ],
    en: [
      'Computer idle?',
      'Compute can use more cores.',
      'The agent responds to activity at any hour. Even at night, moving the mouse is enough to bring the limit back down.',
    ],
    scores: [9, 9, 9, 9, 10],
  },
  {
    ru: [
      'Запускайте задачи,',
      'только когда вы отошли.',
      'Установите нулевой лимит на время работы. Агент начнёт принимать задачи после пяти минут простоя и прекратит, как только вы вернётесь.',
    ],
    en: [
      'Let jobs start',
      'only when you step away.',
      'Set the active limit to zero. The agent starts accepting jobs after five idle minutes and stops accepting them as soon as you return.',
    ],
    scores: [10, 10, 9, 10, 9],
  },
  {
    ru: [
      'Сдвинули мышь —',
      'Compute снизил нагрузку.',
      'Когда вы возвращаетесь к работе, лимит для задач сразу снижается до одного ядра. Менять настройки вручную не нужно.',
    ],
    en: [
      'Move the mouse.',
      'Compute cuts its CPU use.',
      'As soon as you get back to work, the limit for jobs drops to one core. The agent takes care of the switch.',
    ],
    scores: [10, 10, 9, 9, 9],
  },
  {
    ru: [
      'Compute использует больше ядер,',
      'пока вы на перерыве.',
      'Пять минут без ввода — и лимит для задач вырастает с одного ядра до четырёх. Нажмите клавишу, и агент вернёт прежний лимит.',
    ],
    en: [
      'Compute can use more cores',
      'while you take a break.',
      'After five minutes without input, jobs can use up to four cores instead of one. Press a key and the original limit returns.',
    ],
    scores: [10, 9, 8, 10, 10],
  },
  {
    ru: [
      'Вы задаёте лимиты.',
      'Compute сам их переключает.',
      'Ограничьте нагрузку на время работы и разрешите больше вычислений в простое. У каждого компьютера могут быть свои настройки.',
    ],
    en: [
      'Set two limits.',
      'Compute switches between them.',
      'Keep job limits low during work and let jobs use more resources when idle. You can set a different pair of limits on every computer.',
    ],
    scores: [9, 9, 9, 9, 9],
  },
  {
    ru: [
      'Работаете за компьютером?',
      'Задачи можно остановить.',
      'Выберите запуск только в простое и немедленную остановку. Тогда при возвращении агент остановит текущие задачи и не запустит новые.',
    ],
    en: [
      'Using your computer?',
      'Compute can stop its jobs.',
      'Enable idle-only operation and immediate stop. When you return, the agent stops running jobs and accepts no new ones.',
    ],
    scores: [9, 10, 8, 9, 9],
  },
  {
    ru: [
      'Пока вы за компьютером,',
      'задачи делят одно ядро.',
      'Это общий лимит для всех задач Compute. Когда компьютер простаивает, агент разрешает им использовать до половины ядер.',
    ],
    en: [
      'While you work,',
      'jobs share a single core.',
      'That limit covers all Compute jobs together. The agent lets them use up to half the cores when the computer is idle.',
    ],
    scores: [9, 10, 10, 9, 9],
  },
  {
    ru: [
      'Задачи получают меньше ресурсов,',
      'как только вы возвращаетесь.',
      'Агент замечает движение мыши или нажатие клавиши. Лимит для Compute снижается, и больше ядер остаётся вашим программам.',
    ],
    en: [
      'The moment you return,',
      'Compute uses fewer resources.',
      'The agent detects a keystroke or mouse movement and lowers the limit for Compute, leaving more cores for your apps.',
    ],
    scores: [9, 9, 9, 8, 9],
  },
  {
    ru: [
      'Начали печатать?',
      'Агент сразу снижает лимит.',
      'В простое задачам доступны четыре ядра. Первое нажатие клавиши возвращает лимит в одно ядро. Попробуйте в поле ниже.',
    ],
    en: [
      'Start typing.',
      'Compute lowers its limit.',
      'Idle jobs can use up to four cores. The first keystroke brings the limit back to one. Try it in the field below.',
    ],
    scores: [10, 10, 9, 10, 9],
  },
  {
    ru: [
      'Новые задачи могут ждать,',
      'пока компьютер занят.',
      'Задайте ноль ядер на время работы. Через пять минут простоя Compute снова начнёт принимать задачи на этом устройстве.',
    ],
    en: [
      'New jobs can wait',
      'until your computer is idle.',
      'Set the active limit to zero cores. After five idle minutes, Compute can accept jobs on this device again.',
    ],
    scores: [9, 10, 8, 9, 10],
  },
  {
    ru: [
      'Пока вы работаете,',
      'лимит Compute — одно ядро из восьми.',
      'На таком компьютере задачи получают до 12,5% процессорного времени. В простое лимит растёт до 50%. Оба значения можно изменить.',
    ],
    en: [
      'While you work,',
      'jobs can use up to 12.5% of the CPU.',
      'That’s one core on an eight-core computer. When idle, the limit goes up to four cores. You can change both limits.',
    ],
    scores: [9, 10, 8, 9, 9],
  },
  {
    ru: [
      'Часто читаете с экрана?',
      'Запускайте задачи после блокировки.',
      'Выберите блокировку экрана как признак простоя и задайте нулевой лимит при работе. Пока экран открыт, агент не примет задачи, даже если вы не двигаете мышью.',
    ],
    en: [
      'Reading on screen?',
      'Have jobs wait for screen lock.',
      'Choose screen lock as the idle signal and set the active limit to zero. While the screen is unlocked, the agent won’t take jobs even if the mouse is still.',
    ],
    scores: [10, 10, 8, 9, 10],
  },
  {
    ru: [
      'Установите агент один раз.',
      'Нагрузка меняется сама.',
      'Включите Compute на своих устройствах. Пока вы работаете за ноутбуком, задачи делят одно ядро. Когда он свободен, лимит растёт.',
    ],
    en: [
      'Set up the agent once.',
      'The CPU limit changes automatically.',
      'Enable Compute on your devices. Jobs share one core while you use your laptop. The limit rises when the laptop is idle.',
    ],
    scores: [10, 9, 9, 9, 10],
  },
  {
    ru: [
      'Во время работы Compute ограничивает',
      'и процессор, и память.',
      'По умолчанию задачам доступны одно ядро и 1 ГиБ памяти. После пяти минут простоя оба лимита вырастают до половины ресурсов компьютера.',
    ],
    en: [
      'While you work, Compute limits',
      'both CPU and memory.',
      'By default, jobs share one core and 1 GiB of memory. After five idle minutes, each limit rises to half of the available hardware.',
    ],
    scores: [9, 10, 8, 8, 9],
  },
  {
    ru: [
      'Каждый компьютер сам снижает нагрузку,',
      'когда за ним работают.',
      'Установите и включите агент на каждом устройстве. У занятого компьютера лимит ниже, а свободные машины в том же пуле могут использовать больше ядер.',
    ],
    en: [
      'Each computer lowers its limit',
      'when someone uses it.',
      'Install and enable the agent on each device. Machines in use limit their jobs, while idle computers in the same pool can use more cores.',
    ],
    scores: [9, 10, 8, 8, 9],
  },
  {
    ru: [
      'Короткая пауза',
      'не увеличит нагрузку.',
      'По умолчанию Compute ждёт пять минут без клавиатуры и мыши, прежде чем разрешить задачам больше ядер. Время ожидания можно изменить.',
    ],
    en: [
      'A short pause',
      'keeps the CPU limit low.',
      'By default, Compute waits five minutes without keyboard or mouse input before it lets jobs use more cores. You can adjust this delay.',
    ],
    scores: [10, 10, 9, 9, 10],
  },
  {
    ru: [
      'Вернулись к работе?',
      'Задачи можно остановить сразу.',
      'Запускайте задачи только в простое. Когда вы снова за компьютером, агент может остановить их сразу или дать им время завершиться.',
    ],
    en: [
      'Back at your desk?',
      'Compute can stop jobs immediately.',
      'Allow jobs only during idle time. On your return, the agent can stop running jobs immediately or give them time to finish.',
    ],
    scores: [10, 9, 9, 9, 9],
  },
  {
    ru: [
      'Больше ресурсов для задач,',
      'только когда компьютер свободен.',
      'Пока вы работаете, Compute использует не больше одного ядра для задач. В простое агент сам повышает лимит. Вы возвращаетесь — лимит снова снижается.',
    ],
    en: [
      'More resources for jobs',
      'only when the computer is idle.',
      'While you work, Compute jobs use at most one core. The agent raises the limit during idle time and lowers it when you return.',
    ],
    scores: [10, 10, 9, 10, 10],
  },
];

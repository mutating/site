# Mutating Compute · Нагрузка во время работы

Варианты 21–40 для третьей секции. У каждого есть заголовок и короткое пояснение, которые видны до взаимодействия с примером. Интерфейс поддерживает русский и английский языки и обе темы сайта. Раздел «Рейтинг» содержит редакционную оценку по пяти критериям.

## Локальный просмотр

При установленных зависимостях проекта и браузерах Playwright выполните из корня репозитория

```sh
npm run build:ui
preview_root="$(mktemp -d)"
preview_url=http://127.0.0.1:18374
preview_src=site/previews/compute-idle-2
hugo --source site --destination "$preview_root" --baseURL "$preview_url/" --environment development --noBuildLock
node "$preview_src/build.mjs" "$preview_root"
python3 "$preview_src/serve.py" "$preview_root" 18374 &
node "$preview_src/thumbs.mjs" "$preview_root" "$preview_url"
```

- [Галерея](http://127.0.0.1:18374/idle/)
- [Только тексты](http://127.0.0.1:18374/idle/?view=words)
- [Редакционная оценка](http://127.0.0.1:18374/idle/?view=scores)
- [Вариант 21 в копии лендинга](http://127.0.0.1:18374/ru/products/compute/?v=21#resources)

Примеры работают локально. Клавиши ← и → листают варианты, когда фокус вне полей ввода и диалога. Сердечко сохраняет вариант в этом браузере. Если открыть вариант из «Избранного», стрелки листают сохранённые варианты.

Скрипт `build.mjs` добавляет галерею только в отдельную сборку Hugo. При изменениях повторите `build.mjs` и `thumbs.mjs` для того же каталога. Для сохранения автономной галереи и проверки в браузерах выполните

```sh
node "$preview_src/offline.mjs" "$preview_root" "$preview_root/gallery.html"
node "$preview_src/check.mjs" "$preview_url" chromium "$preview_root/gallery.html"
node "$preview_src/check.mjs" "$preview_url" webkit "$preview_root/gallery.html"
```

Автономный файл включает стили, шрифты, миниатюры, иллюстрации и сценарии. Для переходов на полный лендинг используется версия с локальным сервером.

## Что показывает пример

Исходные значения сверены с `rust/crates/mc-domain/src/model.rs` и `policy.rs` в проекте `mac_agent`. В демонстрации агент включён. На компьютере с 8 ядрами и 16 ГиБ памяти общие лимиты для задач по умолчанию составляют 1 ядро и 1 ГиБ при работе и 4 ядра и 8 ГиБ при простое. Задержка до перехода в простой составляет 5 минут. Агент может учитывать ввод, блокировку, сочетание этих сигналов или загрузку процессора. Нулевой лимит при работе блокирует приём новых задач в этом режиме. Для задач сверх нового лимита предусмотрены немедленная остановка, отсрочка и ожидание завершения.

Все примеры меняют только данные на странице. Условия питания, сна и прочие ограничения хоста в них не моделируются.

## Иллюстрации

Готовые WebP хранятся в `art/`. Для повторного рендера из каталога этой галереи используются Blender 5.3 с Cycles и `cwebp`.

```sh
export RENDERS="$(mktemp -d)"
blender --background --factory-startup --python-exit-code 1 --python models.py
for file in "$RENDERS"/*.png
do
  cwebp -quiet -q 94 -alpha_q 98 "$file" -o "art/$(basename "$file" .png).webp"
done
```

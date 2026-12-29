# Mutating Compute · режим простоя

20 вариантов третьей секции и рейтинг всех 24 концепций. Сборка галереи использует отдельный каталог с копией сайта Hugo. Для просмотра нужен только сайт. В папке `art/` уже лежат готовые иллюстрации.

## Локальный запуск

Из корня репозитория при установленных зависимостях и браузерах Playwright выполните

```sh
npm run build:ui
preview_root="$(mktemp -d)"
hugo --source site --destination "$preview_root" --baseURL http://127.0.0.1:18373/ --environment development
node site/previews/compute-idle/build.mjs "$preview_root"
python3 -m http.server 18373 --bind 127.0.0.1 --directory "$preview_root" &
node site/previews/compute-idle/thumbs.mjs "$preview_root"
```

- [Все варианты](http://127.0.0.1:18373/idle/)
- [Рейтинг](http://127.0.0.1:18373/idle/?view=rank)
- [Первая секция в галерее](http://127.0.0.1:18373/idle/?v=1)
- [Вариант 1 на странице продукта](http://127.0.0.1:18373/ru/products/compute/?v=1#resources)

Клавиши ← и → переключают варианты, когда фокус вне полей ввода и диалога. Избранное хранится в текущем браузере. Все расчёты выполняются по демонстрационным данным.

После правок повторите `build.mjs` и `thumbs.mjs` для того же каталога. Для повторной проверки сценариев выполните

```sh
node site/previews/compute-idle/check.mjs
node site/previews/compute-idle/check.mjs http://127.0.0.1:18373 webkit
```

## Модель

Стандартные лимиты сверены с `mac_agent` в `rust/crates/mc-domain/src/model.rs` и `policy.rs`, варианты настроек с `Sources/ComputeAgentApp/PreferencesView.swift`. У демонстрационного устройства 8 ядер и 16 ГиБ памяти. Рабочий лимит задач после включения агента составляет 1 ядро и 1 ГиБ. После пяти минут покоя агент допускает до половины ядер и памяти. Сигналы зависят от выбранного режима. Нулевой рабочий лимит CPU запрещает приём новых задач при активности. Для задач сверх лимита доступны немедленная остановка, отсрочка и ожидание завершения.

## Иллюстрации

Для повторного рендера из этого каталога подойдут Blender 5.3 с Cycles и `cwebp`. Рендеры не участвуют в сборке сайта или тестах.

```sh
export RENDERS="$(mktemp -d)"
SAMPLES=24 blender --background --factory-startup --python-exit-code 1 --python render.py
for file in "$RENDERS"/*.png
do
  cwebp -quiet -q 92 -alpha_q 98 "$file" -o "art/$(basename "$file" .png).webp"
done
```

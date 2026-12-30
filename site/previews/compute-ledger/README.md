# Mutating Compute · Калькулятор личного пула

Галерея из десяти вариантов для `.compute-ledger__seeds`. Общий вид позволяет менять количество устройств во всех карточках сразу. Чтобы сравнить варианты в секции, откройте карточку и переключайтесь стрелками. Клавиша Esc возвращает к списку. Ссылки с `#01` по `#10` ведут прямо к варианту.

## Сборка из корня репозитория

```sh
npm run build:site
node site/previews/compute-ledger/build.mjs
node site/previews/compute-ledger/check.mjs
```

В `dist/index.html` встроены стили и шрифты сайта, разметка секции `#calculator`, функция `initEstimate` и все изображения. Галерея работает с диска. Сборка принимает два необязательных аргумента, путь к собранному сайту и каталог результата. Для проверки укажите тот же каталог результата первым аргументом `check.mjs`. Скрипт использует браузеры Playwright.

## Миниатюры

На лендинге используется вариант № 2 «Парк устройств». Галерея берёт порядок устройств из секции калькулятора, а шесть WebP из `../../themes/mutating/static/compute-ledger/`. Остальные миниатюры лежат в `art/`. Модели используют материалы, свет и контур логотипа из `../compute-desk/`. Планета взята с лендинга, билет сделан в SVG.

Чтобы заново отрендерить миниатюры, из каталога этой галереи выполните команды с Blender и cwebp.

```sh
export RENDERS="$(mktemp -d)"
SCALE=100 TILE=320 SAMPLES=26 blender --background --factory-startup --python-exit-code 1 --python models.py --
for image in "$RENDERS"/*.png; do
  name="$(basename "$image" .png)"
  output=art
  case "$name" in
    desktop|laptop|monitor|phone|mini|tv) output=../../themes/mutating/static/compute-ledger ;;
  esac
  cwebp -quiet -q 93 -alpha_q 100 -m 6 "$image" -o "$output/$name.webp"
done
```

После `--` можно указать имена нужных моделей без расширений, например `desktop laptop branch-7`.

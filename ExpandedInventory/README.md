# Expanded Inventory (MTEI)

Дополнительные слоты в окне инвентаря **Motor Town: Behind The Wheel**.

Мод клиентский, написан на Lua для UE4SS. Он находит окно инвентаря
(`W_CompositeInventory` — то, что открывается клавишей **I**, а также
`W_Inventory` у контейнеров), клонирует настоящий виджет слота и добавляет
клоны в ту же сетку (`WrapBox`), где лежат штатные слоты. Визуально
дополнительные слоты неотличимы от ванильных: та же рамка, та же подпись
`Item`, тот же размер и отступы.

```
┌──────────────────────────────────────────────┐
│ INVENTORY                                    │
├──────────────────────────────────────────────┤
│ ITEM                                         │
│  ┌────┐┌────┐┌────┐┌────┐┌────┐┌────┐┌────┐  │
│  │Item││Item││Item││Item││Item││Item││Item│  │   ← серые: ванильные
│  └────┘└────┘└────┘└────┘└────┘└────┘└────┘  │     светлые: добавленные
└──────────────────────────────────────────────┘
```

## Важно понимать

Слоты **декоративные**. Игра (и сервер) знает только о своих пяти слотах,
поэтому предмет в дополнительный слот положить нельзя — они не принимают
мышь (`HitTestInvisible`), чтобы клик или drag&drop не привёл к рассинхрону
с сервером. Ёмкость инвентаря при этом не увеличивается: это расширение
**визуальной сетки**, а не игровой механики.

Причина в устройстве игры: количество слотов задаётся сервером, в дампах SDK
нет ни одного свойства или RPC, которым клиент мог бы увеличить личную
ёмкость (`FMTItemInventory.Slots` — обычный массив, `EMTUserSettingType` не
содержит настройки ёмкости, `ServerDropItem` принимает `InventorySlotIndex`
и валидирует его на сервере). Подробнее — в `docs/DESIGN.md`.

## Установка

Есть два варианта: обычный (папка со скриптами) и минимальный — **всё одним
файлом** (два файла: сам мод и пустой маркер). Оба работают одинаково.

### Вариант «одним файлом» (проще всего)

Готовая сборка лежит в `ExpandedInventorySingle/`:

```
ExpandedInventorySingle/
├── enabled.txt        # пустой файл-маркер, обязателен
├── Scripts/main.lua   # весь мод в одном файле (~1520 строк)
└── README.txt
```

Скопируйте папку в `Motor Town/Binaries/Win64/ue4ss/Mods/` и переименуйте в
`ExpandedInventory` — всё. Настройки находятся в том же `main.lua`, сразу
после шапки, в блоке `mtei_config.lua`.

> Почему не один-единственный файл? UE4SS ищет мод по каталогу и маркеру
> `enabled.txt` внутри него — это жёсткое требование загрузчика. Два файла
> (`enabled.txt` + `Scripts/main.lua`) — физический минимум.

Сборку можно повторить из исходников:

```bash
python3 ExpandedInventory/tools/build_single_file.py
```

### Обычная установка (модульная)

1. Поставьте **экспериментальную** сборку UE4SS — стабильная v3.0.1 с этой
   игрой не работает. Проверенная сборка: `UE4SS_v3.0.1-1124-gf89f49cf`
   (её же требует мод «Immersive HUD» с Nexus).
2. Скопируйте в `ue4ss/Mods/` **либо** папку `ExpandedInventory` (модульная
   сборка), **либо** `ExpandedInventorySingle` (одним файлом) — только одну из
   двух, иначе слоты добавятся дважды. Путь:
   ```
   <Motor Town>/Binaries/Win64/ue4ss/Mods/
   ```
   Должно получиться:
   ```
   Motor Town/Binaries/Win64/ue4ss/Mods/ExpandedInventory/enabled.txt
   Motor Town/Binaries/Win64/ue4ss/Mods/ExpandedInventory/Scripts/main.lua
   ```
3. Запустите игру в **одиночной игре** (в мультиплеере сервер не знает о
   дополнительных слотах — мод рассчитан на сингл).
4. Откройте инвентарь клавишей **I**.

Подробности и решение проблем — `docs/INSTALL.ru.md`.

## Настройки

Всё в `Scripts/mtei_config.lua`, применяется после перезапуска игры:

| Параметр | По умолчанию | Что делает |
|---|---|---|
| `ExtraSlots` | `5` | сколько дополнительных слотов добавить |
| `Interactive` | `false` | `true` — слоты начнут принимать мышь (экспериментально) |
| `WatchCompositeInventory` | `true` | окно `W_CompositeInventory` (клавиша I) |
| `WatchSimpleInventory` | `true` | окно `W_Inventory` (контейнеры) |
| `WatchMiniInventory` | `false` | мини-инвентарь |
| `VisualFallback` | `true` | рисовать простую рамку, если клон слота не создался |
| `PlaceholderSize` | `76` | размер такой рамки |
| `VerboseLogging` | `false` | подробный лог |
| `GuardIntervalMs` | `1000` | как часто проверять, что дополнительные слоты на месте |
| `ReactIntervalMs` | `250` | ускоренный интервал, пока пересобирается сетка или открыто окно |
| `DiscoverByFields` | `true` | резервный поиск окна по именам полей, если классы переименуют |
| `RetryDelays` | `{0,60,250,750,1500}` | попытки на первое построение сетки, мс |

## Диагностика

* Лог: `Motor Town/Binaries/Win64/ue4ss/UE4SS.log`, строки с префиксом
  `[MTEI]`.
* `Ctrl+F10` в игре — дамп состояния мода в лог: какие окна найдены, сколько
  в сетке детей, сколько из них добавлено модом, какие подписи у слотов.
  Если `Ctrl+F10` занят игрой, мод при старте сообщит об этом в лог.

## Структура

```
ExpandedInventory/
├── enabled.txt                  # маркер для UE4SS
├── README.md
├── Scripts/
│   ├── main.lua                 # точка входа: настройки, бинд, запуск
│   ├── mtei_config.lua          # пользовательские настройки
│   ├── mtei_log.lua             # логирование с префиксом [MTEI]
│   ├── mtei_widgets.lua         # обёртки над UMG/UE4SS API (всё в pcall)
│   ├── mtei_placeholder.lua     # запасной «нарисованный» слот
│   └── mtei_inventory.lua       # поиск окна, клонирование, guard-цикл
├── docs/
│   ├── INSTALL.ru.md
│   └── DESIGN.md
└── tools/
    ├── lua_harness.py            # прогон модульной сборки без игры
    ├── build_single_file.py      # сборка «одним файлом» в ExpandedInventorySingle/
    └── lua_harness_single.py     # прогон однофайловой сборки
```

Рядом, в корне репозитория:

```
ExpandedInventorySingle/          # готовая сборка «одним файлом»
├── enabled.txt
├── Scripts/main.lua
└── README.txt
ExpandedInventory.zip             # модульная сборка одним архивом
ExpandedInventorySingle.zip       # однофайловая сборка одним архивом
```

Проверить логику без игры:

```bash
pip install lupa
python3 ExpandedInventory/tools/build_single_file.py        # пересобрать однофайловую версию
python3 ExpandedInventory/tools/lua_harness.py              # логика модулей
python3 ExpandedInventory/tools/lua_harness_single.py       # логика однофайловой сборки
```

Оба харнесса должны завершиться кодом 0 (в конце печатают `ALL CHECKS PASSED`
и `SINGLE-FILE CHECKS PASSED`).

## Почему не `.pak`

Короткий ответ: Lua-мод нельзя упаковать в `.pak` — UE4SS его там не найдёт.

* UE4SS обходит `ue4ss/Mods/` через `std::filesystem::directory_iterator` и
  **пропускает всё, что не каталог** (`if (!mod_directory.is_directory(ec))
  continue;` — `UE4SSProgram.cpp`). Файл `Whatever_P.pak` в этой папке просто
  не будет замечен.
* `main.lua` читается из обычной ФС (`m_scripts_path / "main.lua"` —
  `LuaMod.cpp`), мимо pak-слоя UE, поэтому «спрятать» скрипт в pak, который
  монтирует движок, тоже нельзя.
* `.pak` для этой игры (UE 5.5) — это ассеты/конфиг: патч-паки `_P.pak` с
  точкой монтирования `../../../`, собираются `mod_pack` из mt-pak-extract.
  Положить туда Lua-скрипт можно технически, но загружать его будет некому.

Что реально даёт «один файл» в мире UE: **Blueprint-мод** (LogicMods /
BPModLoader: `Content/Paks/LogicMods/*_P.pak` с cooked Blueprint для
`ModActor`). Это другой класс мода: нужен UE-редактор, cook под версию игры и
пересборка после патчей; к тому же наш сценарий (добавить виджеты в чужое
окно) требует правки Blueprint-виджета инвентаря, а не отдельного актора.
Поэтому здесь выбран Lua + UE4SS, а «одним файлом» сделана максимально
компактная раскладка — `enabled.txt` + один `main.lua`.

### А можно ли всё-таки модом-паком, без UE4SS?

Можно — но не «слоты персонажа», а **слоты от запчастей**. Разбор по `.usmap`,
дампу сейва и базе игры 0.7.20 лежит в
[`docs/PAK_FINDINGS.md`](docs/PAK_FINDINGS.md), кратко:

* у самого персонажа числа слотов в ассетах нет (в сейве только список
  предметов);
* в игре слоты дают **запчасти категории Utility**: Utility Box - A и - B дают
  +5 слотов, Utility Box - Small A — +2;
* это поле `MTVehiclePartItemInventory.NumSlots` в таблице
  `MotorTown/Content/DataAsset/VehicleParts/UtilityParts` — обычное целое
  число, и pak-мод его правит штатно.

То есть мод-пак может сделать так, что один Utility Box даёт, скажем, +50
слотов. Готовые инструменты для последнего шага — в `tools/pakmod/`:

```bash
# staging с исправленными UtilityParts.uasset / .uexp
python3 ExpandedInventory/tools/pakmod/build_pak.py staging MyMod_P.pak --content-only
# MyMod_P.pak -> <Игра>/MotorTown/Content/Paks/
```

Сами ассеты правятся в UAssetGUI (Windows + .NET): здесь этого шага нет.
Сборка и проверка пака — `build_pak.py` / `read_pak.py`, регрессия —
`python3 ExpandedInventory/tools/pakmod/selftest.py`.

## Совместимость

* Версия игры, на которую ориентирован мод: **0.7.20**.
* Мод ничего не пишет в сейв и не патчит классы игры — только добавляет
  виджеты в уже открытое окно, поэтому отключается удалением папки.
* Если игра переименует классы окон, мод включит резервный поиск по полям
  (`ItemInventoryWrapBox` / `SlotsWrapBox`) и продолжит работать; в логе
  появится `field-based discovery enabled`.
* Если в `Mods/` окажутся две копии мода, в лог уйдёт предупреждение о
  дубликате — уберите лишнюю папку.

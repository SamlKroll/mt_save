# pakmod tools

Инструменты для `.pak`-модов Motor Town (UE 5.5), без Windows и без .NET.

| Файл | Назначение |
|---|---|
| `build_pak.py` | собрать каталог в `*_P.pak` |
| `read_pak.py` | посмотреть/распаковать `.pak` |
| `extract_tables.py` | достать таблицы `DataAsset` из пака установленной игры |
| `utility_box_patch.py` | Utility Box A/B → N слотов и сборка `_P.pak` (без UAssetGUI) |
| `test_utility_box_patch.py` | регрессия патчера ящика (синтетические таблицы) |
| `usmap_dump.py` | полный разбор `.usmap`: имена, enum'ы, свойства классов |
| `usmap_names.py` | быстрый поиск имён в `.usmap` |

Требуется Python 3.10+ и `pip install repak zstandard` (`zstandard` нужен только
для сжатых `.usmap`; для ящика достаточно `repak` — `MakeBox20.cmd` поставит
его сам).

На Windows `python` из свежей системы — это заглушка Microsoft Store: она
печатает слово `Python` и открывает магазин. Рабочий интерпретатор запускается
как `py -3` (лаунчер ставится вместе с Python с python.org). Проверка:

```bat
py -3 -V
py -3 -m pip install repak
```

## Собрать мод

```bash
mkdir -p staging/MotorTown/Content/DataAsset
cp Items.uasset Items.uexp staging/MotorTown/Content/DataAsset/

python3 build_pak.py staging MyMod_P.pak --content-only
```

`--content-only` повторяет раскладку настоящих мод-паков этой игры: точка
монтирования `../../../MotorTown/Content/DataAsset/`, внутри — только имена
файлов. Без флага файлы хранятся полными путями от `../../../`; в игре оба
варианта дают одно и то же.

Готовый файл кладётся в `<Игра>/MotorTown/Content/Paks/`.

## Параметры сборки

| Флаг | Значение по умолчанию | Зачем |
|---|---|---|
| `--version V3\|V11` | `V3` | V3 — как у работающих мод-паков Motor Town; V11 — формат UE 5.5 |
| `--content-only` | выключен | монтирование подкаталога `MotorTown/Content/...` |
| `--mount <path>` | вычисляется | задать точку монтирования вручную |

После записи pak сразу перечитывается и сверяется — если раскладка не сошлась,
скрипт завершится с ошибкой.

## Проверить чужой мод

```bash
python3 read_pak.py SomeMod_P.pak                      # список файлов
python3 read_pak.py SomeMod_P.pak --extract unpacked/  # распаковать
python3 read_pak.py SomeMod_P.pak --get Cargos.uasset -o Cargos.uasset
```

## Дроны: какие паки трогают таблицы дронов

Данные дронов лежат в двух DataTable:
`MotorTown/Content/DataAsset/Drones.*` и `.../DataAsset/Items/Items_Drones.*`.
Модов может быть несколько, побеждает тот, что грузится последним, — поэтому
сначала смотрим, кто вообще эти таблицы везёт:

```bash
py -3 drone_probe.py                                   # список паков с таблицами дронов
py -3 drone_probe.py --extract build/drone_probe       # вытащить все копии для сверки
```

Ванильную копию и копию из мода, который поднимает лимиты, удобно сравнивать
побайтово: разница показывает, где в строке лежит батарея, а где дальность.

## Дроны: где числа и как их найти

Числа полёта **не** в таблице `Drones` — там на строку всего 35 байт, только
ссылки на классы. И не в таблицах `Vehicles*`. Поэтому путь такой:

```bash
py -3 drone_probe.py --extract build/drone_probe   # все копии всех паков, по папкам
py -3 drones_inspect.py build/drone_probe          # что вообще лежит в .uexp
py -3 drones_diff.py build/drone_probe/MotorTown-Windows.pak \
                      build/drone_probe/ExtendedDroneLimits_0.7.20_P.pak
```

`drones_diff.py` — самый полезный: он показывает, какие байты отличает рабочая
мод-правка и что это за числа (`i32`, `u32`, `f32`). Если у тебя стоит мод,
который уже поднимает лимиты, диф с ванилью сразу выдаёт нужное смещение.

## Дроны: собрать мод

### Что важно понять сразу

Два независимых факта, на которых всё держится:

1. **`1e8` ломает полёт.** Если записать `1e8` в поля расстояний блюпринта
   дрона, у него сходят с ума скорость перемещения, скорость разворота и
   скорость взлёта. Именно это делает `ExtendedDroneLimits`.
2. **Ванильный массив `float64` перекрывает не всё.** Он есть только в
   `Sparrow1`, `Falcon1`, `Crane1`, и его раскладка у дронов **разная**:

   | Дрон | массив |
   |---|---|
   | Sparrow1 | `50000, 300, 2, 250, 5000` |
   | Falcon1 | `4, 3000, 800, 200, 45` |
   | Crane1 | `200000, 1200, 2000, 600, 150` |

   У Sparrow и Crane `[0]` — дальность в см, `[1]` — время в секундах.
   У Falcon на этих местах лежит не то, поэтому его править «по позиции»
   нельзя.

### Правильный способ

Не собирать байты с нуля, а **взять файлы рабочего мода** и уменьшить в них
только величину sentinel-значений. Структура остаётся той, которую игра уже
принимает, меняются только числа:

```bash
py -3 drone_rescale.py --src build/mod_drones --dry-run
py -3 drone_rescale.py --src build/mod_drones --out build/drones
py -3 build_pak.py build/drones Z_DronesUnlimited_P.pak --content-only
```

По умолчанию: 50 км дальности, 10 часов полёта. Настроить можно так:

```bash
py -3 drone_rescale.py --src build/mod_drones --out build/drones \
    --distance-km 10000 --minutes 6000 --speed-kmh 150
```

**Скорость этими числами не задаётся.** Не пытайтесь её тут искать: байты
`54 59 50 45` по смещению 147 читаются как `float32 = 3333.583`, но на самом
деле это текст `TYPE` из строки `BPTYPE_Normal`. Первая версия скрипта
приняла их за скорость и затёрла байткод. Скорость живёт в логике
блюпринта, а не в массиве чисел; менять её паком без `.usmap` нельзя.

`1e8` заменяется везде, где встречается, поэтому заодно уходит и скачок
скоростей. Время (`3.6e6` = 1000 ч) заменяется отдельно.

**Оба файла обязательны.** Пак обязан везти `.uasset` и `.uexp`: движок
читает name-таблицу из `.uasset`, значения — из `.uexp`. Пак только с `.uexp`
роняет игру на загрузке.

Готовый пак: `../../releases/Z_DronesFar_P.pak` (13 185 B, 6 файлов):
10 000 км, 100 часов. Скорость ванильная.

## Разобрать usmap

```bash
python3 usmap_dump.py Mappings.usmap --find NumSlots
python3 usmap_dump.py Mappings.usmap --class MTBuildingRow
python3 usmap_names.py Mappings.usmap --grep inventory --grep slot
```

`usmap_dump.py` сам подбирает раскладку заголовка (встречаются файлы с лишним
полем) и проверяет, что разбор дошёл ровно до конца файла.


## Utility Box: 5 → 20 слотов

`Inventory_01` / `Inventory_02` — это `Utility Box - A` и `- B` (\$500, 10 кг,
5 слотов по базе motortown.info для 0.7.20+T5). Число слотов лежит в cooked
DataTable как обычный int32, поэтому правится байтами: без UAssetGUI, без
`.usmap`, размер файла не меняется.

```bash
# один шаг: достать таблицы из игры, поднять оба ящика до 20, собрать pak
python3 utility_box_patch.py --game "D:/Steam/steamapps/common/Motor Town" \
    --slots 20 --out UtilityBox20_P.pak --work build/box20

# если таблицы уже выгружены (FModel / repak):
python3 utility_box_patch.py --src build/vanilla --slots 20 \
    --out UtilityBox20_P.pak --work build/box20

# все контейнеры до 50 слотов (не только A/B)
python3 utility_box_patch.py --src build/vanilla --slots 50 --all \
    --out UtilityBox50_P.pak --work build/box50

# только посмотреть, что нашлось (ничего не пишет)
python3 utility_box_patch.py --game "..." --report
```

Как находится поле. Строки опознаются по **имени** из name-таблицы `.uasset`
(`Inventory_01`, `Inventory_02`, `Tank40_Inventory`, …), а не по цене: пара
`$500 / 10 кг` есть и у шин (`BasicTire_*`). Позиция `NumSlots` — int32 за
10 байт до конца строки, и она не угадывается: инструмент требует, чтобы на
этом смещении сошлись **все** опубликованные строки таблицы (в `UtilityParts`
их десять — 5, 8 и восемь двоек). Если хотя бы одна не сходится, патч не
применяется; после записи байты перечитываются.

`--report` печатает, что именно нашлось (имя строки, длину, число слотов), —
этот вывод и нужен, если в игре другая версия таблиц.

Ограничения, о которых стоит знать:

* таблица поставляется целиком — после патча игры мод надо пересобирать;
* правятся все таблицы, где нашлись оба ящика: в 0.7.20 это `UtilityParts`
  (18 строк) и `VehicleParts` (889 строк, мастер-таблица). Какая из них
  читается магазином, заранее неизвестно, поэтому обе;
* `--all` поднимает **все** контейнеры, а не только два Utility Box: в
  `UtilityParts` таких строк 13 (`Inventory_01/02`, `Inventory_Small_01`,
  `Tank40_Inventory`, `Pulio_*`, `Brutus_Wrecker_*`, `Golima_*`, `_Deprecated_Dory_*`).
  Внешний вид и топливные баки при этом не трогаются;
* `Cost` можно поменять сразу: `--cost 800`;
* мод-паки в `Paks/` и `~mods/` перекрывают друг друга: если стоит
  `AAAA_DataTableFramework_99_P.pak` (композитная таблица запчастей), наш
  override может не примениться. Проверять без него;
* личный инвентарь (5 слотов) этим не меняется — см. `../../docs/PAK_FINDINGS.md`.

## Что этими инструментами не сделать

Виджет-блюпринты (UMG) — их логика лежит в байткоде внутри `.uexp`, нужен
UAssetGUI (Windows, .NET). Подробности и разбор того, где хранятся данные
инвентаря: `../../docs/PAK_FINDINGS.md`.

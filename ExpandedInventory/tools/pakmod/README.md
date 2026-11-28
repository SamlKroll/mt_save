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

## Разобрать usmap

```bash
python3 usmap_dump.py Mappings.usmap --find NumSlots
python3 usmap_dump.py Mappings.usmap --class MTBuildingRow
python3 usmap_names.py Mappings.usmap --grep inventory --grep slot
```

`usmap_dump.py` сам подбирает раскладку заголовка (встречаются файлы с лишним
полем) и проверяет, что разбор дошёл ровно до конца файла.


## Utility Box: 5 → 20 слотов

`inventory_01` / `inventory_02` — это `Utility Box - A` и `- B` (\$500, 10 кг,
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

# только посмотреть, что нашлось (ничего не пишет)
python3 utility_box_patch.py --game "..." --report
```

Как находится поле: строки в cooked-таблице сериализованы без тегов, и
расстояние до `NumSlots` гуляет от строки к строке (FText и массивы разной
длины). Поэтому инструмент ищет не смещение, а совпадение по опубликованным
числам: `$500/10 кг → 5`, `$200/3 кг → 2`, `$3000/80 кг → 8`. Позиция
считается от `Cost`, от конца строки или от её начала; годится только та,
что читает **все** опубликованные значения сразу. Патч не применяется, если
подходящей позиции нет или их несколько, а после записи байты перечитываются.

Ограничения, о которых стоит знать:

* таблица поставляется целиком — после патча игры мод надо пересобирать;
* если в игре таблица запчастей лежит в нескольких файлах (`VehicleParts`,
  `VehicleParts0`, `UtilityParts`, …), правятся все, где нашлись оба ящика:
  неизвестно, какой из них читает магазин;
* `Cost` можно поменять сразу: `--cost 800`.

## Что этими инструментами не сделать

Виджет-блюпринты (UMG) — их логика лежит в байткоде внутри `.uexp`, нужен
UAssetGUI (Windows, .NET). Подробности и разбор того, где хранятся данные
инвентаря: `../../docs/PAK_FINDINGS.md`.

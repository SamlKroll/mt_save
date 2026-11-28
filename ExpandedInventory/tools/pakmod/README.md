# pakmod tools

Инструменты для `.pak`-модов Motor Town (UE 5.5), без Windows и без .NET.

| Файл | Назначение |
|---|---|
| `build_pak.py` | собрать каталог в `*_P.pak` |
| `read_pak.py` | посмотреть/распаковать `.pak` |
| `usmap_dump.py` | полный разбор `.usmap`: имена, enum'ы, свойства классов |
| `usmap_names.py` | быстрый поиск имён в `.usmap` |

Требуется `pip install repak zstandard` (`zstandard` нужен только для сжатых
`.usmap`).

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

## Что этими инструментами не сделать

Виджет-блюпринты (UMG) — их логика лежит в байткоде внутри `.uexp`, нужен
UAssetGUI (Windows, .NET). Подробности и разбор того, где хранятся данные
инвентаря: `../../docs/PAK_FINDINGS.md`.

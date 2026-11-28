# `.pak`-маршрут: что удалось доказать

Дата: 2026-11-28. Цель — выяснить, можно ли поставить «больше слотов инвентаря»
одним `.pak`-файлом (без UE4SS), и если да — что для этого нужно.

Короткий ответ: **упаковщик и читатель pak готовы и проверены**, но правкой
пака число слотов личного инвентаря не меняется — это число не хранится ни в
одном ассете. Подробности ниже, все выводы получены из реальных файлов игры.

---

## 1. Что уже работает

| Инструмент | Что делает | Проверено на |
|---|---|---|
| `tools/pakmod/build_pak.py` | собирает staging-каталог в `*_P.pak` (V3 или V11) | round-trip: собрал → прочитал → распаковал, байт-в-байт |
| `tools/pakmod/read_pak.py` | список/распаковка любого `.pak` | на настоящем мод-паке из гайда сообщества |
| `tools/pakmod/usmap_dump.py` | полный разбор `.usmap` (имена, enum'ы, схемы) | `MotorTown-5.5.4` (2.1 МБ): 50 314 имён, 2 167 enum'ов, 10 862 схемы — до последнего байта |
| `tools/pakmod/usmap_names.py` | быстрый поиск имён в `.usmap` | тот же файл |
| `tools/pakmod/selftest.py` | регрессия сборщика и читалки | 17 проверок, `PAK TOOL CHECKS PASSED` |

Сборка pak:

```bash
# 1. разложить файлы как в игре
#    staging/MotorTown/Content/DataAsset/Items.uasset
# 2. собрать (формат настоящих мод-паков Motor Town)
python3 ExpandedInventory/tools/pakmod/build_pak.py staging MyMod_P.pak --content-only
# 3. положить MyMod_P.pak в  <Игра>/MotorTown/Content/Paks/
```

`--content-only` даёт ровно ту раскладку, что у работающих мод-паков
(`mount '../../../MotorTown/Content/DataAsset/'`, имена файлов внутри — без
каталогов). Вариант по умолчанию (`mount '../../../'`, полные пути) даёт в игре
тот же результат. Формат V3 выбран потому, что именно его использует реальный
мод-пак из гайда; V11 (UE 5.5) тоже собирается и читается.

## 1a. Проверка инструментов

`python3 ExpandedInventory/tools/pakmod/selftest.py` собирает временные каталоги,
пакует их обоими способами, распаковывает и сверяет пути и байты. Сейчас
проходит 17 проверок, включая крайние случаи: один файл в staging (раньше давал
монтирование `.../Items.uasset/`), вложенный подкаталог и отказ при staging вне
`MotorTown/Content/`.

## 2. Где в игре лежат данные

Разобрано по `.usmap` (схемы классов) и по дампу сейва.

```
MTSaveGamePlayer                     (сохранение игрока)
├── ItemInventory  : MTSaveGameItemInventory
│                    └── Items : TArray<MTSaveGameItem>      <- только предметы
├── CouponInventory: MTSaveGameItemInventory
└── Items          : TArray<MTSaveGameItem>

MTItemInventory                      (живой инвентарь)
└── Slots : TArray<MTItemInventorySlot>
              └── Key : Name, NumStack : int32
```

Дамп реального сейва подтверждает: у инвентаря в данных **только список
предметов**, никакого поля «сколько слотов». Максимальная длина массива в сейве —
5, то есть столько, сколько слотов показано в окне.

`NumSlots` в игре есть, но принадлежит другим структурам:

| Структура | Где используется |
|---|---|
| `MTBuildingItemInventory.NumSlots` | колонка `ItemInventory` в таблице `MTBuildingRow` (склад зданий) |
| `MTVehiclePartItemInventory.NumSlots` | колонка `ItemInventory` в таблице `VehiclePartRow` (багажник запчасти) |

Это **не** инвентарь игрока. Слотов карманов/рюкзака в данных нет.

`MTItemInventoryAccessor` и его наследники (`MTPlayerItemInventoryAccessor`
и т.д.) в `.usmap` вообще без свойств — вся логика в C++.

## 3. Значит, править нечего

Чтобы `.pak` дал лишние слоты, нужно поменять одно из двух:

1. **число слотов** — его нет ни в одном ассете (см. выше);
2. **виджет** `W_CompositeInventory` — он Blueprint: логика в `ScriptBytecode`
   внутри `.uexp`. Без UE4SS/редактора это не правится (у `UAssetTool` из
   mt-pak-extract поддержки виджетов нет — проверено, 0 совпадений «widget»).
   Даже если поправить число в коде виджета, заполнять слоты и принимать
   перетаскивание будет серверная логика, а она клиентским паком не меняется.

Проверенная граница: pak-моды этой игры (например, `Oldum Capacity Increase`,
`20x Economy`) правят **числовые поля в DataTable/DataAsset** — то, что лежит
в `.uexp` готовыми значениями. Инвентарь игрока к таким данным не относится.

## 4. Что pak-моды в этой игре делают хорошо

| Что | Ассет |
|---|---|
| выплаты за работу, экономика | `MotorTown/Content/DataAsset/GameResource` (BalanceTable) |
| оплата грузов | `MotorTown/Content/DataAsset/Cargos` |
| число слотов **складов зданий** | `MotorTown/Content/DataAsset/Buildings` → `MTBuildingRow.ItemInventory.NumSlots` |
| число слотов **багажников запчастей** | `MotorTown/Content/DataAsset/VehicleParts` → `VehiclePartRow.ItemInventory.NumSlots` |
| сколько предметов в один слот | `MotorTown/Content/DataAsset/Items/*` → `MTItemRow.MaxStack` (int64) |
| дома | `MotorTown/Content/DataAsset/Houses` (DataTable `MTHouseRow`) |

Это согласуется с тем, что выложено на Nexus: «Quattro Storage» поднимает
`MaxStorage` у точек доставки (`MTDeliveryStorageConfig` / `MTDeliveryDemandConfig`),
«Capitalist Economy — Vehicle Cargo Boost» — вместимость транспорта, «Cargo
stack» — размеры стопок. Модов, добавляющих слоты **личного** инвентаря, там
нет — по той же причине.

Таблица предметов — `CompositeDataTable`: у `MotorTown/Content/DataAsset/Items/Items`
свои строки игнорируются, движок идёт в дочерние таблицы
(`Items_Etc`, `Items_Furnitures`, …) через `ParentTables`. Поэтому `MaxStack`
правится в дочерних таблицах, а не в мастере. Это же верно для `Cargos`
(`Cargos_01`, `Cargos_Deprecated`).

Важно и то, что такие таблицы поставляются **целиком**: pak-подмена заменяет
`.uasset` и `.uexp` файла, а не отдельную строку. Значит мод на `MaxStack`
надо заново собирать после каждого патча игры (в игре появляются новые
предметы), и он конфликтует с другими модами, меняющими ту же таблицу.

## 5. Если всё же нужен мод на вместимость

- `MTItemRow.MaxStack` (тип int64) — сколько предметов в один слот. Увеличив его,
  вы получите «больше вещей в те же 5 слотов». Это правится pak-модом штатно.
  Файл: таблица предметов (`MTGameResource.Items` → `MotorTown/Content/DataAsset/Items`).
- Число слотов **склада** конкретного здания — тоже правится через
  `MTBuildingRow.ItemInventory.NumSlots`.

Оба варианта меняют игровой баланс, но никак не связаны с UE4SS и ставятся
как обычный `.pak` в `Content/Paks/`.

## 6. Что понадобилось бы для слотов игрока

Редактор ассетов класса UAssetGUI (**Windows**, .NET) + `usmap` этой версии
игры. Процедура (из публичного гайда сообщества): распаковать игровой `.pak`
(нужен AES-ключ из `MotorTown-Win64-Shipping.exe`, утилита AES Dumpster),
взять `.uasset` + `.uexp` виджета, открыть в UAssetGUI с подгруженным `usmap`,
поправить, сохранить, собрать `.pak` — этим же `build_pak.py`.

Ограничение остаётся: это правка **клиентского** виджета, а не серверной
логики инвентаря.

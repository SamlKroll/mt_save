# `.pak`-маршрут: что удалось доказать

Дата: 2026-11-28. Цель — выяснить, можно ли поставить «больше слотов инвентаря»
одним `.pak`-файлом (без UE4SS), и если да — что для этого нужно.

Короткий ответ:

* собственного числа слотов у персонажа в ассетах **нет** — только у запчастей
  и складов;
* но **запчасти дают слоты**, и эти числа правятся pak-модом штатно
  (Utility Box: `NumSlots` = 5) — см. §3;
* упаковщик и читатель pak готовы и проверены (§1).

Всё ниже получено из реальных файлов игры: `.usmap` 5.5.4, cooked-ассет
`Houses`, дамп сейва и база `motortown.info` для 0.7.20+T5.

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

`NumSlots` в игре есть, но не как свойство персонажа, а в двух других местах:

| Структура | Где используется |
|---|---|
| `MTBuildingItemInventory.NumSlots` | колонка `ItemInventory` в таблице `MTBuildingRow` (склад зданий) |
| `MTVehiclePartItemInventory.NumSlots` | колонка `ItemInventory` в таблице `VehiclePartRow` (**слоты от запчасти**, см. §3) |

Слотов «в карманах» у самого персонажа в данных нет — их добавляют запчасти.

`MTItemInventoryAccessor` и его наследники (`MTPlayerItemInventoryAccessor`
и т.д.) в `.usmap` вообще без свойств — вся логика в C++.

## 3. Слоты игрока: где их всё-таки можно взять

Числа «5 слотов в окне инвентаря» в ассетах нет — но есть **запчасти, которые
эти слоты добавляют**. Проверено по базе игры `motortown.info` (версия
0.7.20+T5) и по `.usmap`:

| Запчасть | `NumSlots` | Категория |
|---|---|---|
| Utility Box - A (`inventory_01`) | +5 | Utility |
| Utility Box - B (`inventory_02`) | +5 | Utility |
| Utility Box - Small A (`inventory_small_01`) | +2 | Utility |
| Inventory (Pulio) (`pulio_inventory_l/_r`) | +? | Utility |
| Inventory (Golima …, Tanko 40, Brutus, Dory) | +? | Utility |

Цепочка в данных:

```
VehicleParts / UtilityParts (DataTable)
└── VehiclePartRow
      ├── PartType : EMTVehiclePartType   (в enum'е есть значение 'Utility')
      └── ItemInventory : MTVehiclePartItemInventory
                └── NumSlots : int32      <- эти самые слоты
```

`NumSlots` — обычное int-поле в строке DataTable, то есть **ровно то, что
pak-мод правит штатно** (как `Oldum Capacity Increase` правит аналогичное
число). Отсюда два реальных варианта мода-пака:

* **«больше слотов на ту же запчасть»** — поднять `NumSlots` у
  `inventory_01` / `inventory_02` (например, 5 → 50). Игрок по-прежнему
  ставит Utility Box на машину, но получает больше слотов;
* **«дёшево и доступно»** — заодно уменьшить `Cost` / требования уровня в тех
  же строках.

Ограничение по существу: слоты приходят от **запчасти автомобиля**, а не от
самого персонажа. Пешком (без машины с Utility Box) карманов больше не станет.

Что для этого нужно: `.uasset` + `.uexp` таблицы (в игре это
`MotorTown/Content/DataAsset/VehicleParts/UtilityParts`, и, возможно,
`VehicleParts`/`VehicleParts0` — их движок грузит все, а `VehicleParts0`
перекрывает базу), правка в UAssetGUI, сборка этим же `build_pak.py`.

## 3a. Почему нельзя просто «добавить слоты персонажу»

Чтобы `.pak` дал лишние слоты **самому игроку**, нужно поменять одно из двух:

1. **число слотов** — его нет ни в одном ассете (в сейве только список
   предметов, максимальная длина массива в дампе — 5);
2. **виджет** `W_CompositeInventory` — он Blueprint: логика в `ScriptBytecode`
   внутри `.uexp`. Без UE4SS/редактора это не правится (у `UAssetTool` из
   mt-pak-extract поддержки виджетов нет — 0 совпадений «widget»). И даже
   поправив виджет, вы получите пустые квадраты: наполнение и перетаскивание
   делает серверная логика, а она клиентским паком не меняется.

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

## 5. Что именно править и как

Три уровня «больше места», от самого простого к самому инвазивному:

| Что | Где правится | Эффект |
|---|---|---|
| слоты от Utility Box (`NumSlots` 5 → N) | `DataAsset/VehicleParts/UtilityParts` | +N слотов, когда запчасть стоит на машине |
| сколько предметов в слот (`MaxStack`) | `DataAsset/Items/*` (дочерние таблицы) | больше вещей в те же слоты |
| склад здания (`NumSlots`) | `DataAsset/Buildings` (`MTBuildingRow`) | больше места в сундуках дома |

Практическая процедура (то, что сделал бы пользователь со своим FModel):

1. вытащить из игры `UtilityParts.uasset` **и** `UtilityParts.uexp`
   (`MotorTown/Content/DataAsset/VehicleParts/UtilityParts.*`);
2. открыть `.uasset` в UAssetGUI с подгруженным `.usmap` этой версии;
3. найти строки `inventory_01` / `inventory_02` и поднять `NumSlots`
   (поле лежит внутри `ItemInventory`), при желании поправить `Cost`;
4. сохранить, положить оба файла в
   `staging/MotorTown/Content/DataAsset/VehicleParts/`;
5. собрать: `python3 ExpandedInventory/tools/pakmod/build_pak.py staging MyMod_P.pak --content-only`;
6. `MyMod_P.pak` — в `<Игра>/MotorTown/Content/Paks/`.

Шаги 1–3 — это то, что делается только на Windows с UAssetGUI (здесь .NET нет,
поэтому правку самих ассетов я не выполняю). Шаги 4–6 полностью закрыты
инструментами из этого репозитория.

## 6. Ограничения, о которых стоит знать

* Таблица поставляется **целиком**: pak заменяет файл, а не строку. После
  патча игры с новыми запчастями мод надо пересобирать, иначе он откатит
  изменения.
* Конфликты: два мода на один `UtilityParts.uasset` не сливаются — побеждает
  тот, чей pak идёт последним по алфавиту.
* Есть `VehicleParts` (713 строк) и `VehicleParts0` (50 строк, перекрывает
  базу) — если строка есть в обоих, править нужно `VehicleParts0`.
* Слоты приходят от запчасти: пешком, без машины с Utility Box, их не будет.
* Правка **виджета** (нарисовать больше квадратов) клиентским паком возможна
  только через UAssetGUI и ничего не даёт без серверной логики — пустые
  квадраты не заполнятся.

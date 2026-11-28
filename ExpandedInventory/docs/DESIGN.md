# Как устроен мод (Expanded Inventory)

Документ фиксирует, что известно об инвентаре Motor Town 0.7.20, почему мод
сделан именно так и где границы применимости.

## 1. Что есть в игре (по дампам SDK)

Дампы: `MotorTown.lua` и `MotorTown_enums.lua` из `ASEAN-Motor-Club/MTDediMod`
(ветка `master`), плюс `MT_SDK/W_*.lua` из `xesdoog/MotorTown_Stuff`.

### Окна инвентаря

| Класс Blueprint | Родной класс | Поля сетки |
|---|---|---|
| `UW_CompositeInventory_C` | `UMTCompositeInventoryWidget` | `ItemInventoryWrapBox` (`UWrapBox`), `SlotWidgetClass`, `ItemSlotWidgets` (`TArray<UMTCompositeInventorySlotWidget>`) |
| `UW_Inventory_C` | `UInventoryWidget` | `SlotsWrapBox`, `SlotWidgetClass`, `SlotWidgets` |
| `UW_MiniInventory_C` | `UMiniInventoryWidget` | `SlotsWrapBox`, `SlotWidgetClass`, `SlotWidgets` |

`UW_CompositeInventory_C` — то самое окно с заголовками `INVENTORY` / `ITEM` /
`EQUIPMENT`; им управляет `UW_InGameMenu_C` (поле `W_CompositeInventory`).

Слоты:

* `UMTCompositeInventorySlotWidget`: `DragWidgetClass`, `Overlay`,
  `ItemWidget`, `HoldingHighlight`, `SlotTypeText` (подпись `ITEM`),
  `SlotInfo` = `FMTCompositeInventorySlotInfo { Accessor, SlotIndex, ItemKey,
  NumStack }`.
* `UInventorySlotWidget`: те же поля, кроме `SlotInfo`/`SlotTypeText`.

Данные:

* `FMTItemInventory { Slots : TArray<FMTItemInventorySlot{ Key, NumStack }> }`
* `FMTSaveGamePlayer { ItemInventory, CouponInventory, EquipmentInventory,
  QuickbarSlots }`
* `UMTItemInventoryAccessor` и наследники: `UMTPlayerItemInventoryAccessor`,
  `UMTPlayerEquipmentInventoryAccessor`, `UMTBuildingItemInventoryAccessor`,
  `UMTVehiclePartItemInventoryAccessor`.

RPC, которые трогают предметы (все — на `AMotorTownPlayerController`):
`ServerDropItem(ItemKey, InventorySlotIndex, bOwnItem, Location, Rotation,
bHoldingItem)`, `ServerPickupItem`, `ServerHoldItem(QuickSlotIndex, ItemKey)`,
`ServerTrashItem`, `ServerThrowItem`, `ServerSetEquipmentInventory`,
`ServerSetBuildingInventory`, `ServerSetPartInventory`, `ClientAddItem`,
`ClientRemoveItemBySlot(ItemKey, QuickSlotIndex)`.
Личного «добавить слот» RPC нет.

### Чего нет

* нет настройки ёмкости в `EMTUserSettingType` (119 значений) и в
  `UMTPlayerDataSubsystem` / `UMTSaveGameSubsystem` / `UMTQuickbar`;
* нет функции вида `ShowInventory` / `ToggleInventory` (окно открывается
  через `InGameMenu`, клавиша I);
* нет открытого способа попросить сервер увеличить `FMTItemInventory.Slots`;
  у building/vehicle-part инвентарей есть `NumSlots`, у личного — нет.

Вывод: **увеличить настоящую ёмкость клиентским модом нельзя**. Максимум —
сделать сетку визуально больше.

## 2. Что делает мод

```
NotifyOnNewObject("/Script/MotorTown.MTCompositeInventoryWidget")
        │  на каждое новое окно
        ▼
registerWindow(widget)  ──►  ExecuteInGameThreadWithDelay(0/60/250/750/1500 мс)
        │                        │
        │                        ▼
        │                 syncEntry(): читает ItemInventoryWrapBox,
        │                 сверяет детей со списком «своих», находит слот-шаблон
        │                        │
        │                        ▼
        │                 UWidgetBlueprintLibrary:Create(
        │                     widget, SlotWidgetClass, OwningPlayer)
        │                        │
        │                        ▼
        │                 SetText(подпись шаблона),
        │                 SetVisibility(SelfHitTestInvisible)
        │                        │
        │                        ▼
        │                 ItemInventoryWrapBox:AddChildToWrapBox(clone)
        ▼
guard-таймер: 1 с в покое, 250 мс пока открыто окно или идёт пересборка
```

Почему так:

* **Клонируем класс настоящего слота, а не собираем свой виджет.** Так
  получается ровно тот же размер, рамка, шрифт и отступы, что и у ванильных
  слотов, причём без хардкода координат. `UWidgetBlueprintLibrary:Create`
  (CDO `/Script/UMG.Default__WidgetBlueprintLibrary`) запускает Construct-граф
  блюпринта, а `StaticConstructObject` — нет, поэтому для слотов используется
  именно `Create` (этот приём подтверждён в чужих UE4SS-модах:
  UniversalConfigManager, Palworld-Undepresso).
* **Клоны не попадают в `ItemSlotWidgets`.** Игровая логика обновления
  перебирает этот массив, и нам важно, чтобы она продолжала работать на пяти
  своих слотах. Наши виджеты — только дети `WrapBox`.
* **Идентификация по адресу.** Считаем «свои» виджеты по `GetAddress()`, а не
  по количеству детей: если игра пересобрала сетку, наши исчезнут из списка
  детей — и guard добавит их заново. Адрес мёртвого объекта проверяется через
  `IsValid()`, чтобы повторное использование адреса не сбило учёт.
* **SelfHitTestInvisible.** Виджет рисуется, но не получает мышь, поэтому
  drag&drop и клики не могут сработать на слоте без индекса в инвентаре.
  Именно `Self...`: с обычным `HitTestInvisible` внутренняя обёртка слота
  (`Overlay`/`SizeBox`) продолжала бы ловить курсор
  (`Config.Interactive = true` снимает ограничение для экспериментов).

* **Подпись берётся у игры, а не из константы.** У пустого слота игра сама
  приглушает «Item» — цветом/прозрачностью на `SlotTypeText`, по состоянию
  слота. Клон в `ItemSlotWidgets` не входит, игровой проход его не обновляет,
  поэтому мод снимает стиль с реально пустого ванильного слота
  (`Widgets.captureEmptyStyle`) и повторяет его на клонах каждый проход
  (`Widgets.applySlotStyle`). Захардкоженных цветов в коде нет: при смене
  оформления в игре всё подстроится само.

* **Почему слоты не могут принимать предметы.** Ёмкость личного инвентаря —
  это длина `FMTItemInventory.Slots` на сервере. UE4SS-Lua не умеет менять
  длину TArray (нет resize; есть `GetArrayNum`/`ForEach`/индекс), а RPC
  «добавь слот игроку» в игре отсутствует: `ServerSetPartInventory` и
  `ServerSetBuildingInventory` есть, личного аналога нет. Поэтому extras —
  декоративные. `Config.AliasSlotInfo` указывает `SlotInfo` клона на
  настоящий слот: дроп принимается, но ведёт в тот реальный слот.
* **Все вызовы UMG — в game thread.** UE4SS делает это через
  `ExecuteInGameThreadWithDelay`; старый `ExecuteWithDelay` срабатывает в
  потоке мода, поэтому используется только как обёрнутый fallback для старых
  сборок.
* **Резервный вариант.** Если клон создать не удалось (например, игра
  переименовала класс), мод рисует рамку сам: `SizeBox` → `Border` → `TextBlock`
  с подписью «Item» (`mtei_placeholder.lua`).
* **Резервный поиск окна.** Если после открытия меню окна так и не нашлись,
  мод подписывается на все `UserWidget` и ищет у них поля
  `ItemInventoryWrapBox` / `SlotsWrapBox`. Подписка «взводится» только после
  появления `MotorTownPlayerController`, чтобы не сканировать виджеты,
  создаваемые при загрузке мира. Так переименование класса не выключает мод
  молча, и в логе появляется явное предупреждение.

## 3. Как это проверялось без запуска игры

Логика прогонялась против фейкового UE4SS/UMG-окружения (Lua 5.4 через
`lupa`) со стабами `ExecuteInGameThreadWithDelay`, `NotifyOnNewObject`,
`WidgetBlueprintLibrary:Create`, `UUserWidget`/`WrapBox` и т.п. Покрытые
сценарии:

* окно создано до загрузки мода и после — оба пути дают 5 клонов;
* клоны получают подпись шаблона и `SelfHitTestInvisible`;
* повторные тики guard не добавляют лишних виджетов (проверка по адресам,
  а не по количеству);
* игра пересобрала сетку (все наши виджеты исчезли) — guard возвращает их за
  один короткий интервал; при закрытом окне сетка не трогается;
* окно без собственного `OwningPlayer` — клон всё равно создаётся
  (`guessOwningPlayer`);
* `Create()` бросает исключение — включается запасной «нарисованный» слот;
* пустая подпись у шаблона — подпись доезжает позже через `fixCaptions`;
* два окна одновременно, уничтожение окна, дамп `Ctrl+F10`, повторная
  загрузка модулей (hot reload) — без ошибок;
* реальный `main.lua` грузится целиком: бинд, watcher'ы, резервный поиск,
  предупреждения в логе.

## 4. Что осталось проверить на живой игре

1. **Какое окно открывает I.** По дампам — `W_CompositeInventory` внутри
   `W_InGameMenu`. Если окажется, что I открывает `W_Inventory`, мод уже
   подписан и на него (`WatchSimpleInventory = true`).
2. **Примет ли `UWidgetBlueprintLibrary:Create` класс слота.** Если вернёт
   невалидный виджет, в лог уйдёт `clone failed`, и включится запасной
   вариант с рамкой.
3. **Переживёт ли клон пересборку сетки.** Игра пересоздаёт все виджеты слотов
   при каждом изменении инвентаря, поэтому это главный сценарий. Guard-цикл
   сверяет детей сетки со списком «своих» (по адресу объекта) и возвращает
   недостающие; при открытом окне — каждые 250 мс. В логе
   `re-added N extra slot(s)` (только при `VerboseLogging = true`).
4. **Отступы в WrapBox.** Клоны добавляются в конец, поэтому оказываются на
   новой строке, если не влезают. При 5 штатных слотах и 5 добавленных
   получается ровно два ряда — как на референсе пользователя.

## 5. Отвергнутые варианты

| Вариант | Почему нет |
|---|---|
| pak-мод с правкой `W_CompositeInventory` | нужен UAssetAPI + распакованный `.usmap`, а публичного парсера под эту версию нет; правка ассетов ломается с каждым патчем |
| увеличить `NumSlots` в сейве | у личного инвентаря нет `NumSlots`, сервер пересчитывает инвентарь из `FMTItemInventory.Slots` |
| подделать `ServerDropItem` для слотов > 5 | сервер валидирует индекс; риск бана/краша без пользы |
| переиспользовать `ServerSetPartInventory` | это инвентарь детали машины, не игрока |
| `DuplicateObject` для клонирования слота | функции нет в UE4SS Lua API |
| упаковать Lua-мод в `_P.pak` | UE4SS не сканирует файлы в `Mods/` и читает `main.lua` через `std::filesystem` — см. раздел 6 |

## 6. Почему нет `.pak`-версии

Проверено по исходникам UE4SS (`UE4SSProgram.cpp`, `Mod/LuaMod.cpp`):

| Что | Как есть в коде | Следствие |
|---|---|---|
| Поиск модов | `std::filesystem::directory_iterator(Mods)` + `if (!mod_directory.is_directory(ec)) continue;` | `.pak` в `Mods/` не увидит вообще |
| Активация | наличие `enabled.txt` **внутри** каталога мода | без каталога нет активации |
| `main.lua` | `m_scripts_path / "main.lua"`, `std::filesystem::exists` | читается из ФС, pak-слой UE не используется |
| Регистрация Lua-мода | `std::filesystem::exists(sub_directory.path() / "scripts")` | обязателен каталог `Scripts` |

Значит, минимум для Lua-мода — каталог + `enabled.txt`, а внутри уже может
лежать один файл `Scripts/main.lua`. Это и есть «одним файлом»:
`ExpandedInventorySingle/` (генерируется `tools/build_single_file.py`).
Проверяется тем же фейковым окружением (`tools/lua_harness_single.py`).

Pak-путь в этой игре — ассеты/конфиг (`_P.pak`, V11, mount `../../../`,
пайплайн mt-pak-extract). Lua-скрипт там технически лежит, но загружать его
некому. Альтернатива, которая в UE действительно «одним файлом», —
Blueprint-мод (LogicMods + BPModLoader), но он требует UE-редактора, cook под
версию игры и правки Blueprint-виджета инвентаря; для расширения чужого окна
это заметно тяжелее и ломается от каждого патча.

## 7. Ссылки

* Дампы SDK: `github.com/ASEAN-Motor-Club/MTDediMod` (`types/`),
  `github.com/xesdoog/MotorTown_Stuff` (`ue4ss/Mods/shared/MT_SDK/`).
* Документация UE4SS: `docs/lua-api.md`, `global-functions/*`,
  `classes/*` (`github.com/UE4SS-RE/RE-UE4SS`).
* Приёмы создания виджетов: `Alkeari/UniversalConfigManager-PUBLIC`
  (`Scripts/widgets.lua`), `tlechien/Palworld-Undepresso-NativeModOptions`
  (`Scripts/widgets.lua`).
* Требование к сборке UE4SS: описание мода Immersive HUD (Nexus mod 182).

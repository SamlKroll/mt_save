# Установка и решение проблем

## 1. Что нужно

| Что | Зачем |
|---|---|
| Motor Town: Behind The Wheel (Steam) | собственно игра, целевая версия 0.7.20 |
| **Экспериментальная** сборка UE4SS | стабильная v3.0.1 несовместима с игрой |
| Одиночная игра | мод клиентский, сервер о дополнительных слотах не знает |

Проверенная сборка UE4SS — `UE4SS_v3.0.1-1124-gf89f49cf` (та же, что требует
мод Immersive HUD с Nexus; автор того мода отдельно отмечает, что стабильный
релиз v3.0.1 не работает).

## 2. Куда класть UE4SS

Если UE4SS ещё не стоит:

1. Распакуйте архив UE4SS так, чтобы файлы оказались в
   ```
   <Motor Town>/Binaries/Win64/
   ```
   Там должны появиться `UE4SS.dll`, `xinput1_3.dll`(или `dwmapi.dll`),
   папка `ue4ss/`.
2. Запустите игру один раз. Если всё хорошо, появится консоль UE4SS
   (её можно свернуть) и файл `ue4ss/UE4SS.log`.

## 3. Куда класть мод

```
<Motor Town>/Binaries/Win64/ue4ss/Mods/ExpandedInventory/
    enabled.txt
    README.md
    Scripts/
        main.lua
        mtei_config.lua
        mtei_log.lua
        mtei_widgets.lua
        mtei_placeholder.lua
        mtei_inventory.lua
```

`enabled.txt` должен быть именно **файлом** с таким именем (содержимое может
быть пустым) — по нему UE4SS понимает, что мод включён.

## 4. Проверка, что мод загрузился

Откройте `ue4ss/UE4SS.log` и найдите строки:

```
[MTEI] INFO: Expanded Inventory 0.1.0 loading (extra slots: 5, interactive: false)
[MTEI] INFO: watching /Script/MotorTown.MTCompositeInventoryWidget
[MTEI] INFO: watching /Script/MotorTown.InventoryWidget
[MTEI] INFO: ready - open the inventory (I) to see the extra slots
```

После первого открытия инвентаря должно появиться:

```
[MTEI] INFO: CompositeInventory: grid found (5 vanilla slot(s)), adding 5 extra
[MTEI] INFO: CompositeInventory: added 5 extra slot(s) [pass 2]; grid now has 10
```

## 5. Если слотов не видно

1. Нажмите `Ctrl+F10` в игре и пришлите хвост лога — в нём будет видно, нашлось
   ли окно и что мод считает про сетку.
2. Если в логе нет строк `watching ...`, значит не загрузился сам мод:
   * проверьте, что `enabled.txt` лежит прямо в папке мода;
   * проверьте, что `main.lua` лежит в `Scripts/`, а не в корне мода;
   * убедитесь, что UE4SS — экспериментальная сборка.
3. Если есть `watching`, но нет `grid found` — окно инвентаря построено не так,
   как ожидалось. Мод через 5 секунд включит резервный поиск
   (`field-based discovery`) и напишет в лог
   `[MTEI] INFO: field-based discovery enabled`. Откройте инвентарь ещё раз.
4. Если есть `mounted a placeholder slot`, значит клонировать настоящий слот
   не удалось, и мод нарисовал рамку сам. Слоты при этом есть, но выглядят
   проще — пришлите лог, поправим имена классов.

## 6. Известные ограничения

* Предметы **нельзя** класть в дополнительные слоты: игра и сервер знают
  только про свои слоты. Мод расширяет вид сетки, а не ёмкость инвентаря.
* В мультиплеере ничего не ломается (все вызовы только на клиенте), но и
  пользы нет: сервер по-прежнему разрешает 5 слотов.
* Мод не совместим с модами, которые пересобирают окно инвентаря целиком
  (например, полностью заменяют `W_CompositeInventory`): в этом случае
  резервный поиск подхватит новое окно только если у него сохранены имена
  полей `ItemInventoryWrapBox` / `SlotsWrapBox`.

## 7. Как удалить

Удалите папку `ue4ss/Mods/ExpandedInventory` — всё, никаких следов в сейве
не остаётся.

Expanded Inventory (MTEI) - однoфайловая сборка
=============================================

Это минимальная установка мода: два файла вместо папки со скриптами.

Установка
---------
1. Создайте папку:
      <Motor Town>/Binaries/Win64/ue4ss/Mods/ExpandedInventory/
2. Положите в неё:
      enabled.txt              (пустой файл-маркер)
      Scripts/main.lua         (весь мод в одном файле)
   Должно получиться:
      .../ue4ss/Mods/ExpandedInventory/enabled.txt
      .../ue4ss/Mods/ExpandedInventory/Scripts/main.lua
3. Запустите игру (одиночную) и откройте инвентарь клавишей I.

Настройки
---------
Откройте Scripts/main.lua: сразу после шапки идёт блок mtei_config.lua с
комментариями. Меняются значения ExtraSlots, Interactive, RetryDelays и др.
После правки - перезапуск игры.

Важно
-----
* Файл сгенерирован из ExpandedInventory/Scripts/*.lua. Если правите логику -
  правьте исходники и пересоберите:
      python3 ExpandedInventory/tools/build_single_file.py
* Мод клиентский и декоративный: ёмкость инвентаря задаётся сервером, слоты
  не принимают предметы (подробности в docs/DESIGN.md основного проекта).
* Требуется экспериментальная сборка UE4SS (стабильная v3.0.1 с Motor Town
  не работает).
* Диагностика: ue4ss/UE4SS.log, строки с префиксом [MTEI]; дамп состояния -
  Ctrl+F10 в игре.

Почему не .pak
--------------
UE4SS ищет Lua-моды только как каталоги в ue4ss/Mods/ и читает main.lua из
обычной файловой системы, поэтому Lua-мод в pak-файл не кладётся. Pak-мод для
этой игры - это отдельная история (Blueprint Modloader / LogicMods), требующая
UE-редактора и правки cooked-ассетов.

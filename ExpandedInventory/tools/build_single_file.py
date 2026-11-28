#!/usr/bin/env python3
"""Bundle the Expanded Inventory Lua mod into a single main.lua.

UE4SS loads a Lua mod from `Mods/<Name>/Scripts/main.lua` plus the marker file
`Mods/<Name>/enabled.txt` - those two files are the minimum a mod can be. The
modular source keeps five files for readability; this script inlines them into
one `main.lua` so the install is "two files, one of them a marker".

Usage (from the repository root):
    python3 ExpandedInventory/tools/build_single_file.py

Output:
    ExpandedInventorySingle/enabled.txt
    ExpandedInventorySingle/Scripts/main.lua
    ExpandedInventorySingle/README.txt
"""

import os
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
MOD_DIR = os.path.dirname(HERE)
REPO_ROOT = os.path.dirname(MOD_DIR)
OUT_DIR = os.path.join(REPO_ROOT, "ExpandedInventorySingle")

# Registration order: the config first so the settings sit near the top of the
# generated file, where people look for them.
MODULES = [
    ("mtei_config", "config-модуль: значения настроек"),
    ("mtei_log", "логирование с префиксом [MTEI]"),
    ("mtei_widgets", "обёртки над UMG/UE4SS API"),
    ("mtei_placeholder", "запасной нарисованный слот"),
    ("mtei_inventory", "поиск окна, клонирование слотов, guard-цикл"),
]

HEADER = """--[[
  Expanded Inventory (MTEI) v0.1.0 - single-file build
  Extra item slots in the Motor Town: Behind The Wheel inventory window.

  Install (2 files, no other setup):
    1. create the folder  <Motor Town>/Binaries/Win64/ue4ss/Mods/ExpandedInventory/
    2. put this file at   .../ExpandedInventory/Scripts/main.lua
    3. put an empty file  .../ExpandedInventory/enabled.txt
    4. start the game, open the inventory with I

  Requires the experimental UE4SS build that Motor Town needs (stable v3.0.1
  does not work with this game). Client-side: works in single player, changes
  nothing on the server.

  THIS FILE IS GENERATED - edit the sources in ExpandedInventory/Scripts/*.lua
  and rebuild with ExpandedInventory/tools/build_single_file.py. The only part
  meant to be edited by hand is the MT_CONFIG block below (the settings).
]]

-- ===========================================================================
--  НАСТРОЙКИ / SETTINGS
--  Первый блок кода ниже - mtei_config.lua: ExtraSlots, Interactive,
--  RetryDelays и остальное. Меняй только значения, они описаны рядом.
--  После правки перезапусти игру.
-- ===========================================================================
"""

SHIM = """
-- ===========================================================================
--  Ниже - собранный код мода. Правки здесь будут перезаписаны при сборке.
-- ===========================================================================
local MTEI_MODULES = {}
local MTEI_CACHE = {}

---`require` для встроенных модулей: сначала отдаёт уже загруженный модуль,
---иначе выполняет его загрузчик. Глобальный require (ФС) здесь не нужен.
local function require(name)
  local cached = MTEI_CACHE[name]
  if cached ~= nil then
    return cached
  end
  local loader = MTEI_MODULES[name]
  if loader == nil then
    error("MTEI: module '" .. tostring(name) .. "' is not part of this build", 2)
  end
  local result = loader()
  if result == nil then
    result = true
  end
  MTEI_CACHE[name] = result
  return result
end
"""

FOOTER_CONTRACT = """
-- ===========================================================================
--  Точка входа (тот же код, что в Scripts/main.lua исходников)
-- ===========================================================================
"""


def read_module(name: str) -> str:
    path = os.path.join(MOD_DIR, "Scripts", name + ".lua")
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def indent(block: str, spaces: int = 2) -> str:
    prefix = " " * spaces
    return "\n".join(prefix + line if line.strip() else line
                     for line in block.splitlines())


def build() -> str:
    parts = [HEADER]
    # The config module opens with its own doc comment; strip it so the banner
    # above is the first thing a reader sees.
    config_src = read_module("mtei_config")
    parts.append('MODULE_ORDER_PLACEHOLDER\n')
    parts.append(SHIM)

    ordered = sorted(MODULES, key=lambda item: 0 if item[0] == "mtei_config" else 1)
    for name, description in ordered:
        body = config_src if name == "mtei_config" else read_module(name)
        body = body.rstrip("\n")
        parts.append(f'\n-- ---------------------------------------------------------------------'
                     f'------\n-- {name}.lua - {description}\n'
                     f'-- ---------------------------------------------------------------------'
                     f'------\n')
        parts.append(f'MTEI_MODULES["{name}"] = function()\n')
        parts.append(indent(body) + "\n")
        parts.append('end\n')

    parts.append(FOOTER_CONTRACT)
    main_body = read_module("main")
    # The generated file already has the version banner; keep the code as is so
    # the two builds cannot drift.
    parts.append(main_body.rstrip("\n") + "\n")

    built = "".join(parts)
    # Explain where the settings are, since the config is now a module.
    built = built.replace("MODULE_ORDER_PLACEHOLDER\n", "")
    return built


README = """Expanded Inventory (MTEI) - однoфайловая сборка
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
* В дополнительных слотах раньше были видны иконки из первого слота - это
  отрисовка клона, а не реальные предметы. Теперь мод их гасит
  (EmptySlots = true в блоке настроек сверху) и повторяет на них
  приглушённый вид подписи пустого слота, который берёт у самой игры
  (переснимая его каждый проход - игра применяет приглушение с задержкой).
  Если в вашей сборке игры цвет не читается, задайте его руками:
  Config.CaptionTint / Config.CaptionOpacity в блоке настроек.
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
"""


def main() -> int:
    os.makedirs(os.path.join(OUT_DIR, "Scripts"), exist_ok=True)
    built = build()
    main_path = os.path.join(OUT_DIR, "Scripts", "main.lua")
    with open(main_path, "w", encoding="utf-8") as handle:
        handle.write(built)
    with open(os.path.join(OUT_DIR, "enabled.txt"), "w", encoding="utf-8") as handle:
        handle.write("")
    with open(os.path.join(OUT_DIR, "README.txt"), "w", encoding="utf-8") as handle:
        handle.write(README)
    lines = built.count("\n") + 1
    print(f"wrote {main_path} ({lines} lines, {len(built)} bytes)")
    print(f"wrote {os.path.join(OUT_DIR, 'enabled.txt')}")
    print(f"wrote {os.path.join(OUT_DIR, 'README.txt')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

--[[
  Expanded Inventory (MTEI) v0.1.0
  Extra item slots in the Motor Town inventory window.

  Install: copy the ExpandedInventory folder into
    <Motor Town>/Binaries/Win64/ue4ss/Mods/
  so that you end up with
    .../ue4ss/Mods/ExpandedInventory/enabled.txt
    .../ue4ss/Mods/ExpandedInventory/Scripts/main.lua
  then start the game. This is a client-side Lua mod: the extra slots are
  cosmetic, the server keeps operating the five real ones.

  Requires the experimental UE4SS build that Motor Town needs (stable v3.0.1
  does not work with this game).

  Settings live in Scripts/mtei_config.lua. Ctrl+F10 in game dumps the mod's
  state into ue4ss/UE4SS.log.
]]

local MOD_VERSION = "0.1.0"

local function loadModule(name)
  local ok, module = pcall(require, name)
  if not ok then
    print("[MTEI] ERROR: could not load module '" .. name .. "': " .. tostring(module) .. "\n")
    return nil
  end
  if module == nil then
    print("[MTEI] ERROR: module '" .. name .. "' returned nothing\n")
  end
  return module
end

local Log = loadModule("mtei_log")
if Log == nil then
  pcall(function()
    UninstallCurrentMod()
  end)
  return
end

local Config = loadModule("mtei_config")
local Inventory = loadModule("mtei_inventory")
if Config == nil or Inventory == nil then
  Log.error("startup aborted: a module failed to load (see the errors above)")
  return
end

Log.setVerbose(Config.VerboseLogging)
Log.info("Expanded Inventory %s loading (extra slots: %d, interactive: %s)",
  MOD_VERSION, Config.ExtraSlots, tostring(Config.Interactive))

local function start()
  if Config.ExtraSlots <= 0 then
    Log.warn("ExtraSlots is 0 - nothing to do, mod idle")
    return
  end
  local ok, err = pcall(Inventory.init, Config)
  if not ok then
    Log.error("Inventory.init failed: %s", tostring(err))
    return
  end
  Log.info("ready - open the inventory (I) to see the extra slots")
  Log.debug("game thread timers: %s",
    type(ExecuteInGameThreadWithDelay) == "function" and "ExecuteInGameThreadWithDelay"
    or "ExecuteWithDelay + ExecuteInGameThread")
end

-- NotifyOnNewObject/FindAllOf need a live engine; queue into the game thread.
Inventory.runOnGameThread("startup", start)

if Config.EnableDebugDumpKey then
  local function dump()
    Inventory.runOnGameThread("dump", Inventory.dumpState)
  end
  -- Ctrl+F10 is the documented binding; if the game consumes the modifier and
  -- UE4SS never fires it, a plain F10 is registered instead.
  local ok, err = pcall(function()
    RegisterKeyBind(Key.F10, { ModifierKey.CONTROL }, dump)
  end)
  if ok then
    Log.info("debug dump is on Ctrl+F10")
  else
    Log.warn("could not bind Ctrl+F10 (%s), trying plain F10", tostring(err))
    local okPlain, errPlain = pcall(function()
      RegisterKeyBind(Key.F10, dump)
    end)
    if okPlain then
      Log.info("debug dump is on F10")
    else
      Log.warn("could not bind F10 either (%s); the mod still works", tostring(errPlain))
    end
  end
end

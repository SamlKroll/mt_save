"""Smoke-test the generated single-file build (ExpandedInventorySingle).

Same fake UE4SS/UMG environment as lua_harness.py, but the mod is loaded as one
file through load(), exactly like UE4SS would run its main.lua. Run it after
tools/build_single_file.py to be sure the bundle still behaves.

Usage (from the repository root):
    python3 ExpandedInventory/tools/lua_harness_single.py
"""

import os
import sys

import lupa

HERE = os.path.dirname(os.path.abspath(__file__))
src_path = os.path.join(os.path.dirname(os.path.dirname(HERE)),
                        "ExpandedInventorySingle", "Scripts", "main.lua")
LUA = lupa.LuaRuntime(unpack_returned_tuples=True)
LUA.globals().MOD_SOURCE = open(src_path, encoding="utf-8").read()
result = LUA.execute(r"""

-- ============ fake UE4SS / UMG environment ============
local NEXT_ADDR = 1000
local ALL_OBJECTS = {}

local Obj = {}
Obj.__index = function(t, k)
  local m = Obj.methods[k]
  if m then return m end
  local fields = rawget(t, "_fields")
  if fields ~= nil and fields[k] ~= nil then return fields[k] end
  -- unknown member: UObject.__index would raise; model that
  error("attempt to index missing member '" .. tostring(k) .. "'", 2)
end

Obj.methods = {}
function Obj.methods:IsValid() return rawget(self, "_alive") == true end
function Obj.methods:GetAddress() return rawget(self, "_addr") end
function Obj.methods:GetFullName() return rawget(self, "_name") end
function Obj.methods:GetClass() return rawget(self, "_class") end
function Obj.methods:GetOwningPlayer() return rawget(self, "_owner") end
function Obj.methods:SetVisibility(v) rawget(self, "_fields").Visibility = v end
function Obj.methods:SetIsEnabled(v) end
function Obj.methods:SetToolTipText(t) end
function Obj.methods:IsInViewport() return rawget(self, "_inViewport") == true end
function Obj.methods:RemoveFromParent()
  local parent = rawget(self, "_parent")
  if parent then parent:removeChild(self) end
end
function Obj.methods:GetText() return rawget(self, "_text") end
function Obj.methods:SetText(t) rawset(self, "_text", t) end
function Obj.methods:ToString() return rawget(self, "_str") end
function Obj.methods:GetChildrenCount()
  return #rawget(rawget(self, "_fields"), "children")
end
function Obj.methods:GetChildAt(i)
  local children = rawget(rawget(self, "_fields"), "children")
  return children[i + 1]
end
function Obj.methods:AddChildToWrapBox(child)
  if rawget(self, "_alive") ~= true then error("dead panel", 2) end
  table.insert(rawget(self, "_fields").children, child)
  rawset(child, "_parent", self)
  return { __isSlot = true }
end
function Obj.methods:removeChild(child)
  local children = rawget(self, "_fields").children
  for i = #children, 1, -1 do
    if children[i] == child then table.remove(children, i) end
  end
end
function Obj.methods:GetArrayNum() return #rawget(self, "_array") end
function Obj.methods:GetArrayItem(i) return rawget(self, "_array")[i + 1] end

-- TArray emulation: __index with numeric keys
local ArrayMT = {}
ArrayMT.__index = function(t, k)
  if type(k) == "number" then
    local items = rawget(t, "_array")
    return items[k + 1]
  end
  return Obj.methods[k]
end
function makeArray(items)
  return setmetatable({ _array = items }, ArrayMT)
end

function makeObject(name, class, fields)
  NEXT_ADDR = NEXT_ADDR + 1
  local o = setmetatable({
    _addr = NEXT_ADDR, _name = name, _class = class, _alive = true,
    _fields = fields or {},
  }, Obj)
  table.insert(ALL_OBJECTS, o)
  return o
end

-- ============ engine globals ============
local CALLBACKS = {}
PLAYER_FOR_FIND = nil
local DELAYED = {}
ExecuteWithDelay = function(ms, fn) table.insert(DELAYED, { ms = ms, fn = fn }) end
ExecuteInGameThreadWithDelay = function(ms, fn) table.insert(DELAYED, { ms = ms, fn = fn }) end
ExecuteInGameThread = function(fn) fn() end
function runDelayed(maxRounds)
  local rounds = 0
  while #DELAYED > 0 and rounds < (maxRounds or 50) do
    local batch = DELAYED
    DELAYED = {}
    table.sort(batch, function(a, b) return a.ms < b.ms end)
    for _, d in ipairs(batch) do d.fn() end
    rounds = rounds + 1
  end
end
NotifyOnNewObject = function(path, cb)
  CALLBACKS[path] = CALLBACKS[path] or {}
  table.insert(CALLBACKS[path], cb)
end
function fireNewObject(path, obj)
  for _, cb in ipairs(CALLBACKS[path] or {}) do cb(obj) end
end
FindAllOf = function(name) return {} end
FindFirstOf = function(name) return PLAYER_FOR_FIND end
RegisterKeyBind = function(k, mods, cb) end
Key = { F10 = 68, I = 73 }
ModifierKey = { CONTROL = 1, SHIFT = 2, ALT = 3 }
UninstallCurrentMod = function() end
FText = function(s) return { _str = s } end

local WBL = makeObject("Default__WidgetBlueprintLibrary", "Class", {})
function WBL:Create(worldContext, class, owner)
  if rawget(self, "_brokenCreate") then error("Create broken", 2) end
  -- A real Blueprint slot has its SlotTypeText bound by the widget tree, but
  -- it is empty until Construct/SlotInfo runs.
  local stt = makeObject("SlotTypeText", "Class", {})
  stt._text = FText("")
  local w = makeObject("NEW_" .. tostring(class._name), class, {
    children = {},
    SlotTypeText = stt,
    SlotInfo = { ItemKey = "None" },
  })
  rawset(w, "_owner", owner)
  return w
end
StaticFindObject = function(path)
  if path == "/Script/UMG.Default__WidgetBlueprintLibrary" then return WBL end
  return makeObject(path, "Class", {})
end
StaticConstructObject = function(class, outer)
  return makeObject("PLACEHOLDER", class, {})
end

-- ============ fixture: a composite inventory window ============
local SLOT_CLASS = makeObject("UW_CompositeInventorySlot_C", "Class", {})
local PLAYER = makeObject("PlayerController", "Class", {})

local wrapBox = makeObject("ItemInventoryWrapBox", "Class", { children = {} })
local slotWidgets = {}
for i = 1, 5 do
  local slotTypeText = makeObject("SlotTypeText", "Class", {})
  slotTypeText._text = FText("Item")
  local slot = makeObject("Slot" .. i, SLOT_CLASS, {
    SlotTypeText = slotTypeText,
    SlotInfo = { ItemKey = "None" },
  })
  table.insert(slotWidgets, slot)
  table.insert(wrapBox._fields.children, slot)
end
-- vanilla slots show a label; the harness models the empty-slot default text
local window = makeObject("W_CompositeInventory_C_1", "Class", {
  ItemInventoryWrapBox = wrapBox,
  ItemSlotWidgets = makeArray(slotWidgets),
  SlotWidgetClass = SLOT_CLASS,
  SlotsWrapBox = nil,
})
window._owner = nil  -- real windows are plain UserWidgets without an owner
window._inViewport = true


-- ============ run the SINGLE-FILE bundle ============
local SINGLE = load(MOD_SOURCE, "single-file")
local failures = {}
local function expect(cond, msg) if not cond then table.insert(failures, msg) end end

-- the bundle registers its own require; fake engine globals are already set
local okBoot, errBoot = pcall(SINGLE)
expect(okBoot, "single-file bundle failed to boot: " .. tostring(errBoot))

-- the bundle's cache is local to it; grab the config through the public surface
local Config = { ExtraSlots = 5, RetryDelays = { 0, 60 } }

fireNewObject("/Script/MotorTown.MTCompositeInventoryWidget", window)
runDelayed(30)
local children = wrapBox._fields.children
expect(#children == 10, "bundle did not add 5 slots, grid has " .. #children)
for i = 6, 10 do
  local c = children[i]
  if c ~= nil then
    expect(c._fields.Visibility == 4, "clone " .. i .. " not self-hit-test-invisible")
    expect(c._fields.SlotTypeText ~= nil, "clone " .. i .. " has no caption")
  end
end
-- rebuild -> guard repairs
for i = #children, 6, -1 do table.remove(children, i) end
runDelayed(120)
expect(#children == 10, "bundle guard did not repair the grid, got " .. #children)

if #failures > 0 then
  print("FAILURES:")
  for _, f in ipairs(failures) do print("  - " .. f) end
  return 1
end
print("SINGLE-FILE CHECKS PASSED")
return 0
"""
)
sys.exit(0 if result == 0 else 1)

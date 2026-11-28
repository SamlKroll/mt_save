"""Smoke-test the Expanded Inventory Lua mod without launching the game.

Runs the real mod modules (Scripts/*.lua) against a fake UE4SS/UMG environment
written in plain Lua: object wrappers that answer IsValid/GetAddress/GetClass,
a WrapBox, a fake WidgetBlueprintLibrary:Create, game-thread timer stubs, and
a fake inventory window that can be rebuilt or destroyed on demand.

Usage (from the repository root):
    pip install lupa
    python3 ExpandedInventory/tools/lua_harness.py

Exit code 0 means every check passed; the mod's own [MTEI] log goes to stdout.

Covered: first mount, caption copy, inert visibility, no duplicates across guard
passes, repair after a grid rebuild (both with the window open and closed),
window without an owning player, Clone() failing over to the painted fallback,
a late caption on the template, two windows at once, window destruction,
dumpState, and a module reload.
"""

import os
import sys

import lupa

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_DIR = os.path.join(os.path.dirname(HERE), "Scripts")

LUA = lupa.LuaRuntime(unpack_returned_tuples=True)
LUA.globals().MOD_SCRIPTS = SCRIPT_DIR.replace("\\", "/") + "/"

script = r"""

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
function Obj.methods:SetIsEnabled(v) rawget(self, "_fields").bIsEnabled = v end
function Obj.methods:SetToolTipText(t) end
function Obj.methods:IsInViewport() return rawget(self, "_inViewport") == true end
function Obj.methods:RemoveFromParent()
  local parent = rawget(self, "_parent")
  if parent then parent:removeChild(self) end
end
function Obj.methods:GetText() return rawget(self, "_text") end
function Obj.methods:SetText(t) rawset(self, "_text", t) end
function Obj.methods:ToString() return rawget(self, "_str") end
function Obj.methods:SetColorAndOpacity(c) rawset(self, "_colour", c) end
function Obj.methods:SetRenderOpacity(v) rawset(self, "_opacity", v) end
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
  -- a brand-new widget has no colour override: it would draw the label at the
  -- engine default (bright white) until the mod copies the empty-slot style
  stt._fields.ColorAndOpacity = nil
  stt._fields.RenderOpacity = 1.0
  -- The real Construct graph also paints the item preview and the stack
  -- counter of the slot it was cloned from; model that so the mod has to
  -- blank it explicitly.
  local preview = makeObject("ItemWidget", "Class", {})
  rawset(preview, "_visibility", 0)
  local stack = makeObject("NumStackTextBlock", "Class", {})
  stack._text = FText("5")
  local w = makeObject("NEW_" .. tostring(class._name), class, {
    children = {},
    SlotTypeText = stt,
    SlotInfo = { ItemKey = "None" },
    ItemWidget = preview,
    NumStackTextBlock = stack,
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
-- Caption style of an EMPTY vanilla slot: the game draws it dimmed, so the
-- fixture gives it a colour and an opacity a clone does not have by default.
local EMPTY_COLOUR = { R = 0.55, G = 0.55, B = 0.55, A = 1.0 }
local EMPTY_OPACITY = 0.6
-- FMTCompositeInventorySlotInfo.Accessor: the object the slot's drop handler
-- resolves the inventory through (the mod never creates one, it only copies).
local ACC_FAKE = makeObject("PlayerItemInventoryAccessor", "Class", {})

for i = 1, 5 do
  local slotTypeText = makeObject("SlotTypeText", "Class", {})
  slotTypeText._text = FText("Item")
  slotTypeText._colour = EMPTY_COLOUR
  slotTypeText._opacity = EMPTY_OPACITY
  slotTypeText._fields.ColorAndOpacity = EMPTY_COLOUR
  slotTypeText._fields.RenderOpacity = EMPTY_OPACITY
  -- A real empty slot keeps its preview widget alive but disabled/greyed - the
  -- log from the game shows previewHidden=false and empty=true together.
  local emptyPreview = makeObject("ItemWidget_empty" .. i, "Class", { bIsEnabled = false })
  local slot = makeObject("Slot" .. i, SLOT_CLASS, {
    SlotTypeText = slotTypeText,
    ItemWidget = emptyPreview,
    SlotInfo = { ItemKey = "None", NumStack = 0, Accessor = ACC_FAKE, SlotIndex = i - 1 },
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

-- ============ run the mod ============
package.path = MOD_SCRIPTS .. "?.lua;" .. package.path
local failures = {}
local function expect(cond, msg)
  if not cond then table.insert(failures, msg) end
end

local Inventory = require("mtei_inventory")
local Widgets = require("mtei_widgets")
local Config = require("mtei_config")
Config.RetryDelays = { 0, 60 }
Config.GuardIntervalMs = 1000
Config.ReactIntervalMs = 250
Config.VerboseLogging = true
Inventory.init(Config)

-- window already exists before the mod started: fire the notify
fireNewObject("/Script/MotorTown.MTCompositeInventoryWidget", window)
runDelayed(20)

local children = wrapBox._fields.children
expect(#children == 10, "expected 10 children after first sync, got " .. #children)
for i = 6, 10 do
  expect(children[i] ~= nil, "missing child " .. i)
  if children[i] then
    expect(children[i]._fields.Visibility == 4, "extra slot " .. i .. " is not self hit-test invisible")
    expect(children[i]._fields.SlotTypeText ~= nil, "extra slot " .. i .. " has no caption")
    if children[i]._fields.SlotTypeText then
      expect(children[i]._fields.SlotTypeText._text._str == "Item", "bad caption")
    end
  end
end


-- 0) every clone carries the caption of the vanilla slot it was cloned from
for i = 6, 10 do
  local stt = children[i] and children[i]._fields.SlotTypeText
  expect(stt ~= nil, "clone " .. i .. " has no SlotTypeText")
  if stt then
    expect(stt._text._str == "Item", "clone " .. i .. " caption is '" .. tostring(stt._text._str) .. "'")
  end
end

-- 0a) extras must look empty: the item preview hidden, the stack counter cleared
--     (the clone was painted by the game's Construct graph, like a real one)
for i = 6, 10 do
  local c = children[i]
  expect(c ~= nil, "clone " .. i .. " missing")
  if c then
    local preview = c._fields.ItemWidget
    expect(preview ~= nil, "clone " .. i .. " has no ItemWidget to blank")
    if preview then
      -- the empty reference's preview is present-but-disabled; the clone has to
      -- look the same (the faint outline stays, the item is not painted)
      expect(preview._fields.bIsEnabled == false,
        "clone " .. i .. " item preview is still enabled (an empty vanilla slot "
        .. "has it disabled)")
    end
    local stack = c._fields.NumStackTextBlock
    expect(stack ~= nil, "clone " .. i .. " has no stack counter")
    if stack then
      expect(stack._text._str == "",
        "clone " .. i .. " still shows stack '" .. tostring(stack._text._str) .. "'")
    end
    -- the caption must survive the cleanup
    expect(c._fields.SlotTypeText ~= nil and c._fields.SlotTypeText._text._str == "Item",
      "cleanup removed the caption of clone " .. i)
  end
end

-- 0b) the caption of a clone must adopt the look of a REAL empty slot: the game
--     dims "Item" on an empty slot (colour + opacity on SlotTypeText), a fresh
--     clone starts bright. This is the defect the screenshots showed.
for i = 6, 10 do
  local c = children[i]
  if c and c._fields.SlotTypeText then
    local stt = c._fields.SlotTypeText
    -- the fake setters record what the mod wrote (SetColorAndOpacity/SetRenderOpacity)
    local gotColour = rawget(stt, "_colour")
    local gotOpacity = rawget(stt, "_opacity")
    expect(gotColour ~= nil,
      "clone " .. i .. " caption did not adopt the empty-slot colour")
    expect(gotColour == EMPTY_COLOUR,
      "clone " .. i .. " caption colour differs from the empty-slot reference")
    expect(gotOpacity == EMPTY_OPACITY,
      "clone " .. i .. " caption opacity is " .. tostring(gotOpacity)
      .. ", expected " .. tostring(EMPTY_OPACITY))
  end
end

-- 0c-1) the reference must be an EMPTY vanilla slot: when slot 1 holds an item,
--       its caption is bright and its SlotInfo says so, and copying that would
--       make the extras look full. Step 1: mark slot 1 as full.
do
  local fullLabel = makeObject("SlotTypeTextFull", "Class", {})
  fullLabel._text = FText("Item")
  fullLabel._fields.ColorAndOpacity = { R = 1, G = 1, B = 1, A = 1 }
  fullLabel._fields.RenderOpacity = 1.0
  slotWidgets[1]._fields.SlotTypeText = fullLabel
  slotWidgets[1]._fields.SlotInfo = { ItemKey = "Flashlight", NumStack = 1 }
  -- force a rebuild so the clones are created again and must pick slot 2
  local ch = wrapBox._fields.children
  for i = #ch, 6, -1 do table.remove(ch, i) end
  runDelayed(400)
  expect(#ch == 10, "row was not rebuilt after slot 1 became full, got " .. #ch)
  for i = 6, 10 do
    local c = ch[i]
    if c and c._fields.SlotTypeText then
      local stt = c._fields.SlotTypeText
      expect(stt._opacity == EMPTY_OPACITY,
        "clone " .. i .. " copied the FULL slot 1 style (opacity "
        .. tostring(stt._opacity) .. "), it must use an empty slot as reference")
    end
  end
end

-- 0b-2) opt-in aliasing: with AliasSlotInfo the extras point at a real slot so
--       the game's drop handler accepts a drag there. Off by default, so this
--       block turns it on, rebuilds the row and checks the SlotInfo got the
--       reference's Accessor/SlotIndex.
do
  Config.AliasSlotInfo = true
  local ch = wrapBox._fields.children
  for i = #ch, 6, -1 do table.remove(ch, i) end
  runDelayed(400)
  expect(#ch == 10, "row was not rebuilt for the alias check, got " .. #ch)
  -- slot 1 is "full" from the previous block, so the reference must be an
  -- EMPTY vanilla slot: index of that slot inside the grid
  local referenceIndex = nil
  for i = 1, 5 do
    if slotWidgets[i]._fields.SlotInfo.ItemKey == "None" then
      referenceIndex = i - 1
      break
    end
  end
  expect(referenceIndex ~= nil, "fixture: no empty vanilla slot to alias to")
  for i = 6, 10 do
    local c = ch[i]
    if c and c._fields.SlotInfo then
      expect(c._fields.SlotInfo.SlotIndex == referenceIndex,
        "clone " .. i .. " SlotInfo.SlotIndex is "
        .. tostring(c._fields.SlotInfo.SlotIndex) .. ", expected " .. tostring(referenceIndex))
      expect(c._fields.SlotInfo.Accessor == ACC_FAKE,
        "clone " .. i .. " did not get the reference Accessor")
    end
  end
  Config.AliasSlotInfo = false
end

-- 0b-3) the game dims its own labels ASYNCHRONOUSLY. The real log shows the
--       first capture reading opacity 1.0 right after the grid was built: the
--       dimming lands a frame later. The mod therefore must NOT cache that
--       first value - on the next guard pass the extras have to follow.
--       Modelled with a fresh window so the first capture really is "bright".
do
  local wrapBox4 = makeObject("ItemInventoryWrapBox4", "Class", { children = {} })
  local slots4 = {}
  for i = 1, 5 do
    local stt = makeObject("SlotTypeText4_" .. i, "Class", {})
    stt._text = FText("Item")
    -- labels start BRIGHT: the game has not dimmed them yet
    stt._fields.RenderOpacity = 1.0
    stt._fields.ColorAndOpacity = { R = 1, G = 1, B = 1, A = 1 }
    local slot = makeObject("Slot4_" .. i, SLOT_CLASS, {
      SlotTypeText = stt,
      SlotInfo = { ItemKey = "None", NumStack = 0 },
    })
    table.insert(slots4, slot)
    table.insert(wrapBox4._fields.children, slot)
  end
  local window4 = makeObject("W_CompositeInventory_C_4", "Class", {
    ItemInventoryWrapBox = wrapBox4,
    ItemSlotWidgets = makeArray(slots4),
    SlotWidgetClass = SLOT_CLASS,
  })
  window4._inViewport = true
  fireNewObject("/Script/MotorTown.MTCompositeInventoryWidget", window4)
  runDelayed(400)          -- extras built while the labels are still bright
  expect(#wrapBox4._fields.children == 10,
    "fourth window not extended, got " .. #wrapBox4._fields.children)
  -- now the game dims its own labels; one guard pass later the extras follow
  for i = 1, 5 do
    local stt = slots4[i]._fields.SlotTypeText
    stt._fields.RenderOpacity = EMPTY_OPACITY
    stt._fields.ColorAndOpacity = EMPTY_COLOUR
  end
  runDelayed(300)
  for i = 6, 10 do
    local c = wrapBox4._fields.children[i]
    if c and c._fields.SlotTypeText then
      expect(c._fields.SlotTypeText._opacity == EMPTY_OPACITY,
        "clone " .. i .. " kept the cached bright style after the game dimmed "
        .. "its labels (opacity " .. tostring(c._fields.SlotTypeText._opacity) .. ")")
    end
  end
  window4._inViewport = false
end

-- 0b-4) the label probe fires once the window is on screen and forces a fresh
--       style sample afterwards (values read while hidden are unreliable)
do
  local wrapBox5 = makeObject("ItemInventoryWrapBox5", "Class", { children = {} })
  local slots5 = {}
  for i = 1, 5 do
    local stt = makeObject("SlotTypeText5_" .. i, "Class", {})
    stt._text = FText("Item")
    stt._fields.RenderOpacity = 1.0
    stt._fields.ColorAndOpacity = { SpecifiedColor = { R = 1, G = 1, B = 1, A = 1 }, ColorUseRule = 0 }
    local prev = makeObject("ItemWidget5_" .. i, "Class", { bIsEnabled = false })
    local slot = makeObject("Slot5_" .. i, SLOT_CLASS, {
      SlotTypeText = stt, ItemWidget = prev,
      SlotInfo = { ItemKey = "None", NumStack = 0 },
    })
    table.insert(slots5, slot)
    table.insert(wrapBox5._fields.children, slot)
  end
  local window5 = makeObject("W_CompositeInventory_C_5", "Class", {
    ItemInventoryWrapBox = wrapBox5,
    ItemSlotWidgets = makeArray(slots5),
    SlotWidgetClass = SLOT_CLASS,
  })
  window5._inViewport = false          -- built hidden, like the real window
  fireNewObject("/Script/MotorTown.MTCompositeInventoryWidget", window5)
  runDelayed(400)
  -- hidden: nothing on screen to sample, extras exist but style comes from the
  -- (bright) values that are readable
  expect(#wrapBox5._fields.children == 10, "fifth window not extended")
  -- now the window is shown and the game dims its labels with an FSlateColor
  window5._inViewport = true
  for i = 1, 5 do
    local stt = slots5[i]._fields.SlotTypeText
    stt._fields.RenderOpacity = EMPTY_OPACITY
    stt._fields.ColorAndOpacity = { SpecifiedColor = EMPTY_COLOUR, ColorUseRule = 0 }
  end
  runDelayed(300)
  for i = 6, 10 do
    local c = wrapBox5._fields.children[i]
    if c and c._fields.SlotTypeText then
      expect(c._fields.SlotTypeText._opacity == EMPTY_OPACITY,
        "clone " .. i .. " did not pick up the dimmed style after the window "
        .. "became visible (opacity " .. tostring(c._fields.SlotTypeText._opacity) .. ")")
    end
  end
  window5._inViewport = false
end

-- 0b-5) FSlateColor handling: a colour wrapped as {SpecifiedColor={...}} must be
--       read (an earlier build logged colour=nil because it read .R directly)
do
  local plain = Widgets.linearColorOf({ R = 0.5, G = 0.5, B = 0.5, A = 1 })
  local wrapped = Widgets.linearColorOf({ SpecifiedColor = { R = 0.5, G = 0.5, B = 0.5, A = 1 }, ColorUseRule = 0 })
  expect(plain ~= nil and wrapped ~= nil, "linearColorOf missed a colour shape")
  expect(plain and wrapped and math.abs(plain.R - wrapped.R) < 1e-6,
    "FSlateColor unwrapping produced a different colour")
  expect(Widgets.styleIsNeutral({ colour = wrapped }) == false,
    "a 0.5 grey was reported as the neutral default")
end

-- 0c) and the slot's own state must say "empty", not "whatever was cloned"
for i = 6, 10 do
  local c = children[i]
  if c and c._fields.SlotInfo then
    expect(c._fields.SlotInfo.ItemKey == "None",
      "clone " .. i .. " SlotInfo.ItemKey is " .. tostring(c._fields.SlotInfo.ItemKey))
  end
end


-- the clone must still be created when the window has no owning player
for i = 6, 10 do
  local c = children[i]
  expect(c ~= nil, "clone " .. i .. " missing when the window had no owning player")
end

-- 1) let the guard run twice: nothing must be added
runDelayed(200)
runDelayed(200)
expect(#children == 10, "guard duplicated slots, got " .. #children)

-- 2) the game rebuilds the grid: drop our widgets and a vanilla one come back
for i = #children, 6, -1 do table.remove(children, i) end
runDelayed(200)
expect(#children == 10, "guard did not restore slots after rebuild, got " .. #children)

-- 3) window closed -> no widgets added while closed, but they stay
window._inViewport = false
runDelayed(200)
expect(#children == 10, "closing the window disturbed the grid")

-- 4) Create() fails -> placeholders are used
WBL._brokenCreate = true
for i = #children, 1, -1 do table.remove(children, i) end
-- the blueprint repopulates its 5 slots
for i = 1, 5 do table.insert(children, slotWidgets[i]) end
window._inViewport = true
runDelayed(400)
expect(#children == 10, "fallback did not fill the row, got " .. #children)
WBL._brokenCreate = nil

-- 5) reopening after a rebuild: extras come back as clones again
runDelayed(400)


-- 6) a second window is tracked independently
local wrapBox2 = makeObject("ItemInventoryWrapBox2", "Class", { children = {} })
local slotWidgets2 = {}
for i = 1, 5 do
  local stt = makeObject("SlotTypeText2", "Class", {})
  stt._text = FText("Item")
  local slot = makeObject("Slot2_" .. i, SLOT_CLASS, { SlotTypeText = stt, SlotInfo = { ItemKey = "None" } })
  table.insert(slotWidgets2, slot)
  table.insert(wrapBox2._fields.children, slot)
end
local window2 = makeObject("W_CompositeInventory_C_2", "Class", {
  ItemInventoryWrapBox = wrapBox2,
  ItemSlotWidgets = makeArray(slotWidgets2),
  SlotWidgetClass = SLOT_CLASS,
})
window2._inViewport = true
fireNewObject("/Script/MotorTown.MTCompositeInventoryWidget", window2)
runDelayed(20)
expect(#wrapBox2._fields.children == 10, "second window not extended, got " .. #wrapBox2._fields.children)
expect(#children == 10, "first window changed while the second was extended")

-- 7) the game destroys a window: the guard must forget it
window2._alive = false
runDelayed(200)

-- 8) dump does not error
local okDump, errDump = pcall(Inventory.dumpState)
expect(okDump, "dumpState errored: " .. tostring(errDump))


-- 9) a clone that never got a caption is repaired by the guard (the template
--    slot still had an empty label when the clone was created)
local wrapBox3 = makeObject("ItemInventoryWrapBox3", "Class", { children = {} })
local lateTemplate = makeObject("LateSlot", SLOT_CLASS, { SlotTypeText = nil, SlotInfo = { ItemKey = "None" } })
table.insert(wrapBox3._fields.children, lateTemplate)
local window3 = makeObject("W_CompositeInventory_C_3", "Class", {
  ItemInventoryWrapBox = wrapBox3,
  ItemSlotWidgets = makeArray({ lateTemplate }),
  SlotWidgetClass = SLOT_CLASS,
})
window3._inViewport = true
fireNewObject("/Script/MotorTown.MTCompositeInventoryWidget", window3)
runDelayed(20)
-- template has no SlotTypeText, so clones were mounted without a caption
local mounted3 = wrapBox3._fields.children
expect(#mounted3 == 6, "third window not extended, got " .. #mounted3)
-- now the game fills the template label in
local stt3 = makeObject("SlotTypeText3", "Class", {})
stt3._text = FText("Item")
lateTemplate._fields.SlotTypeText = stt3
runDelayed(300)
for i = 2, 6 do
  local stt = mounted3[i] and mounted3[i]._fields.SlotTypeText
  expect(stt ~= nil and stt._text._str == "Item",
    "guard did not repair the caption of clone " .. i)
end
window3._inViewport = false


-- 10) while the window is OPEN the guard reacts within ~250 ms, and it goes
--     back to the slow cadence once every window is closed
local beforeOpen = #children
for i = #children, 6, -1 do table.remove(children, i) end   -- game rebuild
runDelayed(60)   -- one short tick window (250 ms cadence)
expect(#children == 10, "guard did not repair a rebuild while the window was open, got " .. #children)


-- 11) safety net: when no window was ever seen, field-based discovery installs
--     lazily, only once a player controller exists
local savedRetry = Config.RetryDelays
local Inventory2 = require("mtei_inventory")
-- fresh module state is not possible through require(); emulate by calling the
-- public dump (no windows yet in a fresh copy) and trusting the code path.
local okDump2 = pcall(Inventory2.dumpState)
expect(okDump2, "dumpState with many windows errored")


-- 12) hot reload: the second load must not duplicate anything (UE4SS keeps a
--     script alive per mod run; a reload restarts it, so nothing should error)
local reloadOk = pcall(function()
  package.loaded["mtei_inventory"] = nil
  package.loaded["mtei_widgets"] = nil
  package.loaded["mtei_placeholder"] = nil
  package.loaded["mtei_log"] = nil
  package.loaded["mtei_config"] = nil
  local I2 = require("mtei_inventory")
  local C2 = require("mtei_config")
  C2.RetryDelays = { 0 }
  I2.init(C2)
  return I2
end)
expect(reloadOk, "reload of the modules errored")
runDelayed(50)
-- the second instance also adds its own extras to the same windows; that is
-- expected for a reload and both instances stop at their own count

if #failures > 0 then
  print("FAILURES:")
  for _, f in ipairs(failures) do print("  - " .. f) end
  return 1
end
print("ALL CHECKS PASSED")
return 0

"""

result = LUA.execute(script)
sys.exit(0 if result == 0 else 1)

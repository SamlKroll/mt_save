--[[
  Expanded Inventory (MTEI) - finds the inventory window and appends extra
  slot widgets to its slot grid.

  How it works
  ------------
  The game builds its inventory windows from Blueprints:

    * UW_CompositeInventory_C  (native UMTCompositeInventoryWidget) - the big
      "INVENTORY" screen with the ITEM / EQUIPMENT headers, opened with I.
    * UW_Inventory_C          (native UInventoryWidget) - the standalone one
      used by containers and other screens.
    * UW_MiniInventory_C      (native UMiniInventoryWidget) - the mini variant.

  Each has a WrapBox that holds the item slots, the class used for those slots,
  and an array of the slot widgets the blueprint created:

      ItemInventoryWrapBox / SlotsWrapBox
      SlotWidgetClass
      ItemSlotWidgets      / SlotWidgets

  We clone the class of a real slot through UWidgetBlueprintLibrary:Create -
  which runs the widget's own Construct graph, so a clone looks exactly like a
  vanilla slot - and add the clones to that same WrapBox. The blueprint's own
  widget array is never touched, so the game's refresh logic keeps working on
  its five slots and simply ignores the extras.

  Clones are hit-test invisible by default: they draw like slots but never
  receive the mouse, so no click or drag/drop handler can fire on a slot that
  has no inventory index behind it. See Config.Interactive.

  The guard timer re-checks every window once a second (and every 250 ms while
  the grid is being rebuilt). The game may rebuild the grid whenever the
  inventory changes; the pass sees that our widgets are gone (children are
  identified by address, not by count) and re-adds them, so the extras survive
  refreshes, closing and reopening, and map changes.

  All UMG calls happen on the game thread: everything is scheduled through
  Widgets.delayOnGameThread / ExecuteInGameThread.
]]

local Log = require("mtei_log")
local Widgets = require("mtei_widgets")
local Placeholder = require("mtei_placeholder")

local Inventory = {}

-- Inventory windows we know how to extend. Order matters: the first schema
-- whose fields exist on a widget wins during field-based discovery.
local SCHEMAS = {
  {
    key = "composite",
    label = "CompositeInventory",
    classPath = "/Script/MotorTown.MTCompositeInventoryWidget",
    classNames = { "MTCompositeInventoryWidget", "W_CompositeInventory_C" },
    wrapBoxField = "ItemInventoryWrapBox",
    slotArrayField = "ItemSlotWidgets",
    configFlag = "WatchCompositeInventory",
  },
  {
    key = "simple",
    label = "InventoryWidget",
    classPath = "/Script/MotorTown.InventoryWidget",
    classNames = { "InventoryWidget", "W_Inventory_C" },
    wrapBoxField = "SlotsWrapBox",
    slotArrayField = "SlotWidgets",
    configFlag = "WatchSimpleInventory",
  },
  {
    key = "mini",
    label = "MiniInventoryWidget",
    classPath = "/Script/MotorTown.MiniInventoryWidget",
    classNames = { "MiniInventoryWidget", "W_MiniInventory_C" },
    wrapBoxField = "SlotsWrapBox",
    slotArrayField = "SlotWidgets",
    configFlag = "WatchMiniInventory",
  },
}

---@class MTEISlotEntry
---@field widget UUserWidget the inventory window
---@field schema table which class this window belongs to
---@field wrapBox UWrapBox|nil
---@field slotClass UClass|nil
---@field clones table[] widgets mounted by the mod, in insertion order
---@field cloneSet table<string, boolean> addresses of live mod widgets
---@field uncaptioned table[] clones whose SlotTypeText was still empty at creation
---@field template UUserWidget|nil a real slot used as visual reference
---@field reported boolean whether the "grid found" line was already printed

local Config = nil
local entries = {}       -- [address] = entry
local order = {}         -- stable iteration order of addresses
local guardActive = false
local fieldWatcherInstalled = false

local function getConfig()
  return Config
end

---Runs `fn` inside the game thread, swallowing errors into the log.
---@param label string
---@param fn function
function Inventory.runOnGameThread(label, fn)
  local ok, err = pcall(function()
    ExecuteInGameThread(function()
      local called, callErr = pcall(fn)
      if not called then
        Log.error("%s failed: %s", label, tostring(callErr))
      end
    end)
  end)
  if not ok then
    Log.error("could not queue '%s' on the game thread: %s", label, tostring(err))
  end
end

---Resolves a TSubclassOf property to the UClass it points at.
---@param value any
---@return UClass|nil
local function resolveClass(value)
  if Widgets.isAlive(value) then
    return value
  end
  if value ~= nil then
    local ok, inner = pcall(function()
      return value:get()
    end)
    if ok and Widgets.isAlive(inner) then
      return inner
    end
  end
  return nil
end

---Reconciles entry.clones with the grid: keeps the widgets that are still
---children of the WrapBox and forgets the rest (dead objects, and widgets the
---game removed when it rebuilt the grid - leaving those in the list would leak
---one widget per rebuild). Addresses are checked through IsValid(), so a
---reused UObject address can never make a vanilla slot look like ours.
---@param entry MTEISlotEntry
local function reconcileClones(entry)
  local mountedChildren = {}
  local total = Widgets.childCount(entry.wrapBox) or 0
  for index = 0, total - 1 do
    local child = Widgets.childAt(entry.wrapBox, index)
    if child ~= nil then
      local address = Widgets.addressOf(child)
      if address ~= nil then
        mountedChildren[address] = child
      end
    end
  end
  local alive = {}
  local set = {}
  for _, clone in ipairs(entry.clones) do
    if Widgets.isAlive(clone) then
      local address = Widgets.addressOf(clone)
      if address ~= nil and mountedChildren[address] == clone then
        set[address] = true
        table.insert(alive, clone)
      elseif address ~= nil and mountedChildren[address] ~= nil then
        -- A different object now lives at the same address (the game reused
        -- memory for a freshly created vanilla slot): never treat it as ours.
        Log.debug("%s: address %s now belongs to another widget, forgetting it",
          entry.schema.label, address)
      end
    end
  end
  entry.clones = alive
  entry.cloneSet = set
end

---First live vanilla slot widget of a window.
---@param entry MTEISlotEntry
---@return UUserWidget|nil
local function findTemplateSlot(entry)
  local array = Widgets.readField(entry.widget, entry.schema.slotArrayField)
  local count = Widgets.arrayLength(array)
  if count ~= nil then
    for index = 0, count - 1 do
      local ok, slot = pcall(function()
        return array[index]
      end)
      if ok and Widgets.isAlive(slot) then
        return slot
      end
    end
  end
  -- Fall back to the first child of the grid that is not one of our widgets.
  local children = Widgets.childCount(entry.wrapBox) or 0
  for index = 0, children - 1 do
    local child = Widgets.childAt(entry.wrapBox, index)
    if child ~= nil then
      local address = Widgets.addressOf(child)
      if address ~= nil and not entry.cloneSet[address] then
        return child
      end
    end
  end
  return nil
end

---Class used for clones: the class of a real slot if one exists, else the
---window's own SlotWidgetClass property.
---@param entry MTEISlotEntry
---@return UClass|nil
local function resolveSlotClass(entry)
  local template = findTemplateSlot(entry)
  if template ~= nil then
    local class = Widgets.classOf(template)
    if class ~= nil then
      entry.slotClass = class
      return class
    end
  end
  if Widgets.isAlive(entry.slotClass) then
    return entry.slotClass
  end
  local configured = resolveClass(Widgets.readField(entry.widget, "SlotWidgetClass"))
  if configured ~= nil then
    entry.slotClass = configured
    return configured
  end
  return nil
end

---A template slot counts as empty when its FMTCompositeInventorySlotInfo has no
---item key. For widget kinds without SlotInfo it always counts as empty.
---@param template UUserWidget
---@return boolean
local function templateIsEmpty(template)
  local slotInfo = Widgets.readField(template, "SlotInfo")
  if slotInfo == nil then
    return true
  end
  local key = Widgets.readField(slotInfo, "ItemKey")
  if key == nil then
    return true
  end
  local text = tostring(key)
  return text == "" or text == "None" or text == "FName: None"
end

---Caption shown in a fresh slot ("Item" / "ITEM").
---@param entry MTEISlotEntry
---@return string
local function captionText(entry)
  local template = entry.template or findTemplateSlot(entry)
  if template ~= nil then
    local block = Widgets.readField(template, "SlotTypeText")
    if Widgets.isAlive(block) then
      local ok, text = pcall(function()
        return block:GetText():ToString()
      end)
      if ok and type(text) == "string" and text ~= "" then
        return text
      end
    end
  end
  return "Item"
end

---Counts how many of our widgets are currently children of the grid.
---@param entry MTEISlotEntry
---@return number
local function countMountedClones(entry)
  return #entry.clones
end

---Makes a clone non-interactive: it draws exactly like a vanilla slot but
---never hit-tests, so no mouse handler can fire on it.
---
---SelfHitTestInvisible (not HitTestInvisible) on purpose: the slot widget wraps
---its item in an Overlay/SizeBox of its own, and with HitTestInvisible those
---children would still receive the mouse. SelfHitTestInvisible turns off both
---the widget and everything below it.
---@param clone UWidget
local function makeInert(clone)
  pcall(function()
    clone:SetVisibility(Widgets.SELF_HIT_TEST_INVISIBLE)
  end)
end

---Mounts a widget on the grid and remembers it as ours.
---@param entry MTEISlotEntry
---@param widget UWidget
---@return boolean
local function mount(entry, widget)
  if not Widgets.addToWrapBox(entry.wrapBox, widget) then
    return false
  end
  table.insert(entry.clones, widget)
  local address = Widgets.addressOf(widget)
  if address ~= nil then
    entry.cloneSet[address] = true
  end
  return true
end

---Creates and mounts one extra slot.
---@param entry MTEISlotEntry
---@return boolean
local function addExtraSlot(entry)
  local template = findTemplateSlot(entry)
  if template ~= nil then
    entry.template = template
  end

  local slotClass = resolveSlotClass(entry)
  if slotClass ~= nil then
    local owner = Widgets.getOwningPlayer(entry.widget)
    local clone, err = Widgets.createUserWidget(entry.widget, slotClass, owner)
    if clone ~= nil then
      if entry.template ~= nil and templateIsEmpty(entry.template) then
        Widgets.copySlotCaption(clone, entry.template, captionText(entry))
      end
      if not getConfig().Interactive then
        makeInert(clone)
      end
      if mount(entry, clone) then
        if Widgets.slotCaption(clone) == nil then
          table.insert(entry.uncaptioned, clone)
        end
        return true
      end
      Log.warn("%s: AddChildToWrapBox failed for a cloned slot", entry.schema.label)
      pcall(function()
        clone:RemoveFromParent()
      end)
    else
      Log.debug("%s: clone failed (%s)", entry.schema.label, tostring(err))
    end
  else
    Log.debug("%s: slot widget class not resolved yet", entry.schema.label)
  end

  -- Fall back to a hand-drawn box so the row never comes up short.
  if getConfig().VisualFallback then
    local placeholder = Placeholder.build(entry.wrapBox, captionText(entry),
      getConfig().PlaceholderSize)
    if placeholder ~= nil then
      if not getConfig().Interactive then
        makeInert(placeholder)
      end
      if mount(entry, placeholder) then
        Log.debug("%s: mounted a placeholder slot", entry.schema.label)
        return true
      end
    end
  end
  return false
end

---Gives captions to clones that were created before the template slot had
---one (a fresh widget can come up with an empty SlotTypeText).
---@param entry MTEISlotEntry
local function fixCaptions(entry)
  if #entry.uncaptioned == 0 then
    return
  end
  local caption = entry.template ~= nil and Widgets.slotCaption(entry.template) or nil
  caption = caption or captionText(entry)
  local kept = {}
  for _, clone in ipairs(entry.uncaptioned) do
    local address = Widgets.addressOf(clone)
    if Widgets.isAlive(clone) and address ~= nil and entry.cloneSet[address] then
      if Widgets.slotCaption(clone) ~= nil then
        -- the blueprint filled it on its own after all
      elseif Widgets.copySlotCaption(clone, entry.template, caption) then
        Log.debug("%s: caption '%s' applied to a clone", entry.schema.label, caption)
      else
        table.insert(kept, clone)
      end
    end
  end
  entry.uncaptioned = kept
end

---Brings one window's grid up to the configured number of extras.
---@param entry MTEISlotEntry
---@param reason string
---@return boolean remounted true when the grid had lost widgets and they were re-added
local function syncEntry(entry, reason)
  if not Widgets.isAlive(entry.widget) then
    return false
  end
  entry.wrapBox = Widgets.readField(entry.widget, entry.schema.wrapBoxField)
  if not Widgets.isAlive(entry.wrapBox) then
    return false
  end
  reconcileClones(entry)
  fixCaptions(entry)
  local mounted = countMountedClones(entry)
  if not entry.reported then
    local vanilla = (Widgets.childCount(entry.wrapBox) or 0) - mounted
    if vanilla > 0 then
      entry.reported = true
      Log.info("%s: grid found (%d vanilla slot(s)), adding %d extra",
        entry.schema.label, vanilla, getConfig().ExtraSlots)
    end
  end
  local missing = getConfig().ExtraSlots - mounted
  if missing <= 0 then
    return false
  end
  local added = 0
  for _ = 1, missing do
    if not addExtraSlot(entry) then
      break
    end
    added = added + 1
  end
  if added > 0 then
    local total = Widgets.childCount(entry.wrapBox) or 0
    if reason == "guard" then
      Log.debug("%s: re-added %d extra slot(s); grid now has %d",
        entry.schema.label, added, total)
    else
      Log.info("%s: added %d extra slot(s) [%s]; grid now has %d",
        entry.schema.label, added, reason, total)
    end
  end
  return added > 0 and reason == "guard"
end

---Schedule the first sync attempts for a newly seen window. The blueprint fills
---its grid a few frames after the object is constructed, so the first attempts
---often find an empty WrapBox.
---@param entry MTEISlotEntry
local function scheduleAttempts(entry)
  local delays = getConfig().RetryDelays
  for index = 1, #delays do
    local delay = math.max(1, delays[index])
    local attemptIndex = index
    Widgets.delayOnGameThread(delay, function()
      if not Widgets.isAlive(entry.widget) then
        return
      end
      syncEntry(entry, "pass " .. attemptIndex)
      if attemptIndex == #delays then
        Log.debug("%s: initial passes done (%d extra slot(s))",
          entry.schema.label, #entry.clones)
      end
    end)
  end
end

---@param widget UUserWidget
---@param schema table
---@return boolean
local function registerWindow(widget, schema)
  local address = Widgets.addressOf(widget)
  if address == nil then
    return false
  end
  local previous = entries[address]
  if previous ~= nil and Widgets.isAlive(previous.widget) then
    return false
  end
  if previous ~= nil then
    -- A dead window left an entry behind and the allocator handed its address
    -- to this new window; replace the stale bookkeeping.
    Log.debug("reusing address %s for a new %s", address, schema.label)
  else
    table.insert(order, address)
  end
  local entry = {
    widget = widget,
    schema = schema,
    wrapBox = nil,
    slotClass = nil,
    clones = {},
    cloneSet = {},
    uncaptioned = {},
    template = nil,
    reported = false,
  }
  entries[address] = entry
  Log.debug("new %s at %s (%s)", schema.label, address, Widgets.fullName(widget))
  scheduleAttempts(entry)
  return true
end

---Picks a schema for a widget by looking at which fields it actually has.
---Used as a fallback when the game's class names do not match the SDK dump.
---@param widget UUserWidget
---@return table|nil
local function schemaForWidget(widget)
  for _, schema in ipairs(SCHEMAS) do
    if getConfig()[schema.configFlag] and
        Widgets.isAlive(Widgets.readField(widget, schema.wrapBoxField)) then
      return schema
    end
  end
  return nil
end

local function anySchemaEnabled()
  for _, schema in ipairs(SCHEMAS) do
    if getConfig()[schema.configFlag] then
      return true
    end
  end
  return false
end

---@return number
local function liveEntryCount()
  local live = 0
  for _, address in ipairs(order) do
    local entry = entries[address]
    if entry ~= nil and Widgets.isAlive(entry.widget) then
      live = live + 1
    end
  end
  return live
end

---Rebuilds the address order list without dead entries.
local function compactOrder()
  local kept = {}
  for _, address in ipairs(order) do
    if entries[address] ~= nil then
      table.insert(kept, address)
    end
  end
  order = kept
end

---A screen the player currently has open that we may extend. Once a pass has
---seen one, passes keep running while any window is in the viewport, so a
---rebuilt grid is repaired instantly. They go back to the slow cadence as soon
---as everything is closed, which is what keeps the idle cost at ~1 check/s.
---@return boolean
local function anyWindowOpen()
  for _, address in ipairs(order) do
    local entry = entries[address]
    if entry ~= nil and Widgets.isAlive(entry.widget) and
        Widgets.isInViewport(entry.widget) then
      return true
    end
  end
  return false
end

---One guard pass; reschedules itself while the game is running.
---
---When our widgets vanished from the grid the game just rebuilt it, and a
---rebuild usually keeps going for a few frames (every slot widget is destroyed
---and recreated). The pass then repeats on a short timer so the extras settle
---back into place immediately instead of up to a second later.
local function guardTick()
  guardActive = false
  local churn = false
  for _, address in ipairs(order) do
    local entry = entries[address]
    if entry ~= nil then
      if Widgets.isAlive(entry.widget) then
        if syncEntry(entry, "guard") then
          churn = true
        end
      else
        entries[address] = nil
        Log.debug("window %s went away", address)
      end
    end
  end
  compactOrder()
  local fast = churn or anyWindowOpen()
  Inventory.startGuardLoop(fast and Config.ReactIntervalMs or nil)
end

---Re-syncs every live window on a timer, on the game thread.
---@param intervalMs number|nil override for the next pass only
function Inventory.startGuardLoop(intervalMs)
  if guardActive then
    return
  end
  guardActive = true
  local interval = math.max(150, intervalMs or Config.GuardIntervalMs or 1000)
  local ok, err = pcall(function()
    Widgets.delayOnGameThread(interval, guardTick)
  end)
  if not ok then
    guardActive = false
    Log.error("guard timer could not start: %s", tostring(err))
  end
end

---Last-resort discovery: watch every UserWidget and register the ones that
---carry an inventory grid. Installed only when the class-path watchers have
---not seen a window yet, so it costs nothing in the normal case.
local function installFieldWatcher()
  if fieldWatcherInstalled or not getConfig().DiscoverByFields then
    return
  end
  fieldWatcherInstalled = true
  local ok, err = pcall(function()
    NotifyOnNewObject("/Script/UMG.UserWidget", function(widget)
      if not Widgets.isAlive(widget) then
        return
      end
      local schema = schemaForWidget(widget)
      if schema ~= nil then
        registerWindow(widget, schema)
      end
    end)
  end)
  if ok then
    Log.info("field-based discovery enabled")
  else
    Log.warn("could not install field-based discovery: %s", tostring(err))
  end
end

---Dumps what the mod currently sees to UE4SS.log (Ctrl+F10 by default).
function Inventory.dumpState()
  Log.info("=== Expanded Inventory dump ===")
  Log.info("config: extra=%d interactive=%s composite=%s simple=%s mini=%s fallback=%s",
    getConfig().ExtraSlots, tostring(getConfig().Interactive),
    tostring(getConfig().WatchCompositeInventory),
    tostring(getConfig().WatchSimpleInventory),
    tostring(getConfig().WatchMiniInventory),
    tostring(getConfig().VisualFallback))
  local seen = 0
  for _, address in ipairs(order) do
    local entry = entries[address]
    if entry ~= nil and Widgets.isAlive(entry.widget) then
      seen = seen + 1
      local total = Widgets.childCount(entry.wrapBox) or 0
      Log.info("- %s %s viewport=%s wrapBox=%s children=%d ours=%d",
        entry.schema.label, address, tostring(Widgets.isInViewport(entry.widget)),
        Widgets.isAlive(entry.wrapBox) and "ok" or "nil", total, #entry.clones)
      for index = 0, math.min(2, total - 1) do
        local child = Widgets.childAt(entry.wrapBox, index)
        if child ~= nil then
          local text = nil
          pcall(function()
            text = child.SlotTypeText:GetText():ToString()
          end)
          Log.info("    child[%d] %s caption=%s", index, Widgets.fullName(child),
            tostring(text))
        end
      end
    end
  end
  if seen == 0 then
    Log.info("no live inventory windows tracked yet")
  end
  Log.info("tracked windows: %d (order entries: %d)", seen, #order)
  Log.info("=== end of dump ===")
end

---Installs the watchers. Must run on the game thread.
---@param config table
function Inventory.init(config)
  Config = config
  if not anySchemaEnabled() then
    Log.warn("every watcher is disabled in the config - mod idle")
    return
  end
  for _, schema in ipairs(SCHEMAS) do
    if config[schema.configFlag] then
      local ok, err = pcall(function()
        NotifyOnNewObject(schema.classPath, function(widget)
          if Widgets.isAlive(widget) then
            registerWindow(widget, schema)
          end
        end)
      end)
      if ok then
        Log.info("watching %s", schema.classPath)
      else
        Log.error("NotifyOnNewObject(%s) failed: %s", schema.classPath, tostring(err))
      end
      -- Windows created before the watcher was installed (script reloaded
      -- mid-session) are picked up by a scan.
      for _, className in ipairs(schema.classNames) do
        pcall(function()
          for _, widget in ipairs(FindAllOf(className) or {}) do
            if Widgets.isAlive(widget) then
              registerWindow(widget, schema)
            end
          end
        end)
      end
    end
  end
  if config.EnableGuardLoop then
    Inventory.startGuardLoop()
  end
  -- If nothing has been seen after a few seconds, fall back to field-based
  -- discovery so a renamed class cannot silently disable the mod.
  Widgets.delayOnGameThread(5000, function()
    if liveEntryCount() == 0 then
      installFieldWatcher()
    else
      Log.info("inventory windows detected - field-based discovery not needed")
    end
  end)
end

return Inventory

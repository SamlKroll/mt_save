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
---@field templateCaption string|nil last known caption of a vanilla slot
---@field emptyStyle table|nil caption colour/opacity captured from an empty vanilla slot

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
      -- Still a child of the grid? (The address is the object pointer, so a
      -- match cannot belong to a different widget while the clone is alive.)
      if address ~= nil and mountedChildren[address] ~= nil then
        set[address] = true
        table.insert(alive, clone)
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

---A vanilla slot the mod never touched: the source of the caption text and,
---when it currently shows no item, the reference for how an empty slot looks.
---Ours are excluded by address.
---
---Two passes on purpose:
---  1. a slot whose item preview is *drawn as empty* - the strongest signal,
---     and the only one available in game (`SlotInfo` is not readable there);
---  2. the first vanilla slot, but only when its state really says "empty".
---A full slot is never returned for `wantEmpty`: copying its bright caption
---onto the extras is exactly the defect this lookup exists to avoid.
---@param entry MTEISlotEntry
---@param wantEmpty boolean|nil look for a slot that currently shows no item
---@return UUserWidget|nil
local function findVanillaSlot(entry, wantEmpty)
  local children = Widgets.childCount(entry.wrapBox) or 0
  local first = nil
  local hiddenPreview = nil
  local stateEmpty = nil
  for index = 0, children - 1 do
    local child = Widgets.childAt(entry.wrapBox, index)
    if child ~= nil then
      local address = Widgets.addressOf(child)
      if address ~= nil and not entry.cloneSet[address] then
        if first == nil then
          first = child
        end
        if wantEmpty and hiddenPreview == nil and
            Widgets.slotPreviewHidden(child) == true then
          hiddenPreview = child
        end
        if wantEmpty and stateEmpty == nil and Widgets.slotIsEmpty(child) and
            Widgets.slotItemState(child) ~= nil then
          stateEmpty = child
        end
      end
    end
  end
  if not wantEmpty then
    return first
  end
  return hiddenPreview or stateEmpty or nil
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


---Caption shown in a fresh slot ("Item" / "ITEM").
---@param entry MTEISlotEntry
---@return string
local function captionText(entry)
  local template = entry.template or findTemplateSlot(entry)
  local caption = Widgets.slotCaption(template)
  if caption ~= nil then
    return caption
  end
  return "Item"
end

---Writes the slot-type caption onto a slot: the template's own FText when it
---has one (already localized by the game), otherwise a literal.
---@param entry MTEISlotEntry
---@param widget UWidget
---@param template UUserWidget|nil
---@return boolean written
local function applyCaption(entry, widget, template)
  if not Widgets.isAlive(widget) then
    return false
  end
  local target = Widgets.readField(widget, "SlotTypeText")
  if not Widgets.isAlive(target) then
    return false
  end
  local text = Widgets.captionFText(template) or FText(entry.templateCaption or "Item")
  local ok, err = pcall(function()
    target:SetText(text)
  end)
  if not ok then
    Log.debug("%s: caption write failed (%s)", entry.schema.label, tostring(err))
    return false
  end
  return true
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

---Paints one of our slots like a real empty vanilla slot.
---
---Two parts: the caption's *style* (the colour/opacity that makes "Item" dim on
---an empty slot) and, when the class exposes it, the slot state the blueprint
---binds to. The style is re-read from a vanilla empty slot on every pass - not
---cached - because the game applies its own dimming asynchronously: a capture
---taken at the moment the window was first seen got opacity 1.0 (the dimming
---had not run yet), and caching that made the extras stay bright forever.
---@param entry MTEISlotEntry
---@param clone UUserWidget
---@return boolean applied
local function mirrorFromVanilla(entry, clone)
  local reference = findVanillaSlot(entry, true)
  if reference == nil then
    if not entry.noReferenceLogged then
      entry.noReferenceLogged = true
      Log.info("%s: no empty vanilla slot to take the caption style from " ..
        "(every slot holds an item) - extras keep the default look until one " ..
        "slot frees up", entry.schema.label)
    end
    return false
  end
  entry.noReferenceLogged = nil
  -- Publish the sampled empty slot so the preview/label mirroring can copy its
  -- exact widget state (Widgets.clearSlotContents reads it).
  Widgets.lastEmptyReference = reference

  -- Manual override wins: it is the escape hatch for a build that exposes
  -- neither the label's colour nor its opacity.
  local style = Widgets.manualStyle(getConfig().CaptionTint, getConfig().CaptionOpacity)
  local origin = "Config.CaptionTint"
  if style == nil then
    style = Widgets.captureEmptyStyle(reference)
    origin = "game"
  end

  local applied = false
  if style ~= nil then
    applied = Widgets.applySlotStyle(clone, style)
    -- Log once, and again whenever the values change (e.g. the game's own
    -- dimming lands a frame after the slots are built).
    local signature = tostring(style.opacity) .. Widgets.colourToString(style.colour)
    if entry.styleSignature ~= signature then
      entry.styleSignature = signature
      entry.emptyStyle = style
      Log.info("%s: caption style from %s: colour=%s opacity=%s%s",
        entry.schema.label, origin, Widgets.colourToString(style.colour),
        tostring(style.opacity),
        Widgets.styleIsNeutral(style)
          and " (looks like the widget default - if the extras stay bright, " ..
            "set Config.CaptionTint)" or "")
      Log.info("%s: reference slot %s", entry.schema.label,
        Widgets.describeSlot(reference))
    end
  end

  -- Every so often, while the window is really open, log what the game's own
  -- label looks like. The dimming is applied from the widget's paint/refresh
  -- path, so it only shows up once the window has been on screen - sampling it
  -- from a freshly built (still hidden) window reads the default white.
  if getConfig().LogLabelProbe and not entry.probeDone then
    local playerController = Widgets.getOwningPlayer(entry.widget)
    local onScreen = Widgets.isInViewport(entry.widget) or
      (playerController ~= nil and Widgets.isInViewport(playerController))
    if onScreen then
      entry.probeDone = true
      -- The values read while the window was hidden are unreliable (the game
      -- styles its slots from the paint/refresh path), so forget them: the next
      -- pass re-samples and re-applies.
      entry.styleSignature = nil
      local label = Widgets.readField(reference, "SlotTypeText")
      local preview = Widgets.readField(reference, "ItemWidget")
      Log.info("%s: label probe (window on screen) opacity=%s colour=%s " ..
        "previewEnabled=%s previewVisibility=%s", entry.schema.label,
        tostring(Widgets.readField(label, "RenderOpacity")),
        Widgets.colourToString(Widgets.readField(label, "ColorAndOpacity")),
        tostring(Widgets.readField(preview, "bIsEnabled")),
        tostring(Widgets.readField(preview, "Visibility")))
      Log.info("%s: reference slot %s", entry.schema.label,
        Widgets.describeSlot(reference))
    end
  end

  -- State fields are read fresh too: the reference can become full and then
  -- empty again between passes.
  Widgets.mirrorSlotState(clone, reference)
  -- Opt-in: point the clone at a real slot so the game's drop handler accepts
  -- a drag there. No new capacity - see Config.AliasSlotInfo and the docs.
  if getConfig().AliasSlotInfo then
    Widgets.aliasSlotState(clone, reference)
  end
  return applied
end

---Creates and mounts one extra slot.
---@param entry MTEISlotEntry
---@return boolean
local function addExtraSlot(entry)
  local template = findTemplateSlot(entry)
  if template ~= nil then
    entry.template = template
  end

  entry.templateCaption = captionText(entry)

  local slotClass = resolveSlotClass(entry)
  if slotClass ~= nil then
    local owner = Widgets.guessOwningPlayer(entry.widget)
    local clone, err = Widgets.createUserWidget(entry.widget, slotClass, owner)
    if clone ~= nil then
      -- The clone's own label is empty until the grid's refresh pass fills it.
      -- If that pass only ever runs for the blueprint's own slots (likely: our
      -- widgets are not in its array), the caption has to be copied here - the
      -- label is the same slot-type string on every slot of a grid, so the
      -- template's text is exactly what a fresh slot should show.
      applyCaption(entry, clone, entry.template)
      if getConfig().EmptySlots then
        -- The clone runs the game's Construct graph and therefore starts out
        -- painted like the slot it was cloned from. Blank it so the extras look
        -- like empty slots instead of copies of somebody else's items.
        Widgets.clearSlotContents(clone)
        -- Hiding the painting is not enough: the game styles the caption from
        -- the slot's own state, so a fresh clone draws "Item" bright white
        -- while a real empty slot draws it dimmed. Copy that state from a
        -- vanilla empty slot instead of inventing a colour.
        mirrorFromVanilla(entry, clone)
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
  local kept = {}
  for _, clone in ipairs(entry.uncaptioned) do
    local address = Widgets.addressOf(clone)
    if Widgets.isAlive(clone) and address ~= nil and entry.cloneSet[address] then
      if Widgets.slotCaption(clone) ~= nil then
        -- the blueprint filled it on its own after all
      elseif not applyCaption(entry, clone, entry.template) then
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
  if getConfig().EmptySlots then
    -- The game repaints slots whenever the inventory changes and may also
    -- rebuild them; keep the extras blank on every pass.
    for _, clone in ipairs(entry.clones) do
      if Widgets.isAlive(clone) then
        Widgets.clearSlotContents(clone)
        -- The game repaints slots on every inventory change, and the caption's
        -- "empty" styling is part of that pass; re-apply the reference look.
        mirrorFromVanilla(entry, clone)
      end
    end
  end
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
---not seen a window yet.
---
---It is deliberately dormant: the callback returns false until the player has
---opened a menu, because scanning every widget created during world load would
---cost real frames for nothing.
---@return boolean installed
local function installFieldWatcher()
  if fieldWatcherInstalled then
    return true
  end
  if not getConfig().DiscoverByFields then
    return false
  end
  fieldWatcherInstalled = true
  local armed = false
  -- Menus can only exist once a player controller does; that is a cheap
  -- liveness check the callback can afford on every created widget.
  local function playerControllerExists()
    local ok, found = pcall(function()
      return FindFirstOf("MotorTownPlayerController")
    end)
    return ok and Widgets.isAlive(found)
  end
  local ok, err = pcall(function()
    NotifyOnNewObject("/Script/UMG.UserWidget", function(widget)
      if not armed then
        if not playerControllerExists() then
          return false -- stay subscribed, do nothing
        end
        armed = true
      end
      if not Widgets.isAlive(widget) then
        return false
      end
      local schema = schemaForWidget(widget)
      if schema ~= nil then
        registerWindow(widget, schema)
      end
      return false
    end)
  end)
  if ok then
    Log.info("field-based discovery enabled")
    return true
  end
  fieldWatcherInstalled = false
  Log.warn("could not install field-based discovery: %s", tostring(err))
  return false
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
          local empty = Widgets.slotIsEmpty(child)
          local opacity = Widgets.readField(
            Widgets.readField(child, "SlotTypeText"), "RenderOpacity")
          Log.info("    child[%d] %s caption=%s empty=%s label opacity=%s",
            index, Widgets.fullName(child), tostring(text), tostring(empty),
            tostring(opacity))
        end
      end
      Log.info("    empty-slot style: %s", entry.emptyStyle ~= nil
        and ("captured from " .. tostring(entry.emptyStyle.source)) or "not captured yet")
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

  -- Detect a second copy having been mounted (module reloaded in place, or two
  -- installs side by side): the next windows would otherwise get 2x extras.
  local warningDelay = 3000
  Widgets.delayOnGameThread(warningDelay, function()
    for _, address in ipairs(order) do
      local entry = entries[address]
      if entry ~= nil and Widgets.isAlive(entry.widget) and
          Widgets.isAlive(entry.wrapBox) then
        local total = Widgets.childCount(entry.wrapBox) or 0
        local ours = #entry.clones
        if ours > 0 and total - ours > getConfig().ExtraSlots then
          Log.warn("%s: the grid has %d slot(s) but only %d of them belong to this "
            .. "copy of the mod; another copy of Expanded Inventory seems to be "
            .. "mounted (duplicate folder or a stale hot reload). Remove the "
            .. "extra copy.", entry.schema.label, total, ours)
        end
      end
    end
  end)
  -- Field-based discovery is a safety net for a renamed class, not the normal
  -- path: install it only once the player has actually opened a menu and the
  -- class-path watchers still saw nothing. Trying at a fixed delay after
  -- startup would fire before anyone touched the inventory.
  local discoveryReported = false
  local function checkDiscovery()
    if liveEntryCount() > 0 then
      if not discoveryReported then
        discoveryReported = true
        Log.info("inventory windows detected - field-based discovery not needed")
      end
      return
    end
    if not fieldWatcherInstalled and installFieldWatcher() then
      -- Give the watcher a moment, then say so if the game still is not
      -- matching: that is the one case where the log must be explicit.
      Widgets.delayOnGameThread(20000, function()
        if liveEntryCount() == 0 then
          Log.warn("still no inventory window found - open the inventory (I) "
            .. "and press Ctrl+F10, then report the log")
        end
      end)
    end
  end
  -- Retry a few times: NotifyOnNewObject only sees windows created after it
  -- was installed, and menu windows may be created lazily.
  local probes = { 8000, 20000, 45000, 90000 }
  for _, ms in ipairs(probes) do
    Widgets.delayOnGameThread(ms, checkDiscovery)
  end
end

return Inventory

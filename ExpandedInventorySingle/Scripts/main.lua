--[[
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

-- ---------------------------------------------------------------------------
-- mtei_config.lua - config-модуль: значения настроек
-- ---------------------------------------------------------------------------
MTEI_MODULES["mtei_config"] = function()
  --[[
    Expanded Inventory (MTEI) - user settings.

    Edit the values below, then restart the game (or reload the mod).
    Nothing here can break a save: the mod only adds decorative slot widgets to
    the inventory window, it never writes to the player's inventory data.
  ]]

  local Config = {}

  -- Version string, printed on startup.
  Config.Version = "0.1.0"

  ---How many extra slots to add to the bottom of the item grid.
  ---Set to 0 to disable the mod without removing the folder.
  Config.ExtraSlots = 5

  ---When false (recommended) the extra slots are identical to vanilla slots but
  ---never receive the mouse, so an item can never be dragged into a slot the
  ---server does not know about.
  ---Set to true only when experimenting: the vanilla drag/drop handlers will then
  ---run on these widgets with no inventory index behind them.
  Config.Interactive = false

  ---Manual override for the extra slots' caption colour and opacity.
  ---
  ---The mod copies the look of a real empty vanilla slot, and on the current game
  ---build that works: the log shows the game dimming its own labels (colour and
  ---opacity) a frame after the slots are built. If a future build exposes nothing
  ---readable, set these by hand - values are linear FLinearColor components, the
  ---same numbers the Unreal editor shows, e.g. a grey of 0.55 with opacity 0.6
  ---for a muted caption.
  ---Set CaptionTint = nil to go back to copying the game's own values.
  Config.CaptionTint = nil
  ---Render opacity applied together with CaptionTint (nil = leave untouched).
  Config.CaptionOpacity = nil

  ---Log one line describing the vanilla empty slot's label/preview state once the
  ---window is actually on screen. Only useful while diagnosing the caption look.
  Config.LogLabelProbe = true

  ---Point the extras at a real inventory slot (`SlotInfo.Accessor`/`SlotIndex`) so
  ---they accept drops. This does NOT create capacity: a drop into an extra slot
  ---lands in the real slot it points at, i.e. it behaves like a copy of slot 1..5.
  ---Off by default, because that is usually more confusing than useful.
  Config.AliasSlotInfo = false

  ---Add extras to the big inventory window (W_CompositeInventory - the one with
  ---the "ITEM" header, opened with I).
  Config.WatchCompositeInventory = true

  ---Add extras to the standalone inventory widget (W_Inventory) used by
  ---containers and other screens.
  Config.WatchSimpleInventory = true

  ---Also extend the mini inventory (W_MiniInventory), if the game uses it.
  Config.WatchMiniInventory = false

  ---Safety net for a future game patch that renames the window classes: instead
  ---of quietly doing nothing, the mod then starts inspecting every UserWidget for
  ---a known slot grid. It only arms after the player has opened a menu.
  Config.DiscoverByFields = true

  ---If a real slot widget cannot be cloned, draw a simple box in the same visual
  ---style instead of leaving the row short.
  Config.VisualFallback = true

  ---Edge length (slate units) of that fallback box.
  Config.PlaceholderSize = 76

  ---Hide the item icon and stack counter inside the extra slots.
  ---
  ---A cloned slot widget is built by the game's own Construct code, so it starts
  ---out showing exactly what the slot it was cloned from showed - a flashlight, a
  ---stack of 5 stars, and so on. Those are drawings, not real items: the items
  ---stay where they were, the copies just look confusing and cannot be moved.
  -- Keep this true unless you want the extras to mirror the first slot.
  Config.EmptySlots = true

  ---Print DEBUG-level lines (per-callback chatter) to UE4SS.log.
  Config.VerboseLogging = false

  ---Keep checking open windows so extras come back if the game rebuilds the grid.
  Config.EnableGuardLoop = true
  Config.GuardIntervalMs = 1000

  ---When the game rebuilds the grid (it does that on inventory changes) the
  ---extras are re-added immediately; the next passes then run this often until
  ---the grid settles.
  Config.ReactIntervalMs = 250

  ---Delays (ms) used while waiting for the game to finish building the window.
  ---The blueprint builds its slot widgets after the object is constructed, so the
  ---first attempt usually comes back empty and is retried.
  Config.RetryDelays = { 0, 60, 250, 750, 1500 }

  ---Ctrl+F10 in game dumps what the mod currently sees to UE4SS.log.
  Config.EnableDebugDumpKey = true

  return Config
end

-- ---------------------------------------------------------------------------
-- mtei_log.lua - логирование с префиксом [MTEI]
-- ---------------------------------------------------------------------------
MTEI_MODULES["mtei_log"] = function()
  --[[
    Expanded Inventory (MTEI) - logging helpers.

    Everything is printed through `print()` because UE4SS mirrors the Lua print
    stream into `ue4ss/UE4SS.log`. Lines are prefixed with `[MTEI]` so they are
    easy to grep out of a long log.
  ]]

  local Log = {}

  Log.PREFIX = "[MTEI] "

  local verbose = false

  ---Enable/disable DEBUG level messages.
  ---@param enabled boolean
  function Log.setVerbose(enabled)
    verbose = enabled == true
  end

  ---@return boolean
  function Log.isVerbose()
    return verbose
  end

  local function emit(level, fmt, ...)
    local message
    if select("#", ...) > 0 then
      -- Never let a bad format string take down a callback.
      local ok, formatted = pcall(string.format, fmt, ...)
      message = ok and formatted or tostring(fmt)
    else
      message = tostring(fmt)
    end
    print(Log.PREFIX .. level .. ": " .. message .. "\n")
  end

  function Log.info(fmt, ...) emit("INFO", fmt, ...) end
  function Log.warn(fmt, ...) emit("WARN", fmt, ...) end
  function Log.error(fmt, ...) emit("ERROR", fmt, ...) end

  function Log.debug(fmt, ...)
    if verbose then
      emit("DEBUG", fmt, ...)
    end
  end

  return Log
end

-- ---------------------------------------------------------------------------
-- mtei_widgets.lua - обёртки над UMG/UE4SS API
-- ---------------------------------------------------------------------------
MTEI_MODULES["mtei_widgets"] = function()
  --[[
    Expanded Inventory (MTEI) - UMG construction and introspection helpers.

    Every engine call is wrapped in pcall: a single changed property name in a
    future game build must degrade into a log line, never into a Lua error that
    kills the whole mod.
  ]]

  local Log = require("mtei_log")

  local Widgets = {}

  -- ESlateVisibility values (UMG_enums.lua).
  Widgets.VISIBLE = 0
  Widgets.COLLAPSED = 1
  Widgets.HIDDEN = 2
  Widgets.HIT_TEST_INVISIBLE = 3
  Widgets.SELF_HIT_TEST_INVISIBLE = 4

  ---@param obj any
  ---@return boolean
  function Widgets.isAlive(obj)
    if obj == nil then
      return false
    end
    local ok, valid = pcall(function()
      return obj:IsValid()
    end)
    return ok and valid == true
  end

  ---Stable identity for a UObject, used as a table key.
  ---@param obj any
  ---@return string|nil
  function Widgets.addressOf(obj)
    if not Widgets.isAlive(obj) then
      return nil
    end
    local ok, address = pcall(function()
      return obj:GetAddress()
    end)
    if ok and address ~= nil then
      return tostring(address)
    end
    return tostring(obj)
  end

  ---@param obj any
  ---@return string
  function Widgets.fullName(obj)
    local ok, name = pcall(function()
      return obj:GetFullName()
    end)
    if ok and type(name) == "string" then
      return name
    end
    return tostring(obj)
  end

  ---@param obj any
  ---@return UClass|nil
  function Widgets.classOf(obj)
    if not Widgets.isAlive(obj) then
      return nil
    end
    local ok, class = pcall(function()
      return obj:GetClass()
    end)
    if ok and Widgets.isAlive(class) then
      return class
    end
    return nil
  end

  ---Reads a UPROPERTY by name; returns nil when the field is missing.
  ---Works for UObjects and for struct wrappers (FMT* values have no IsValid), so
  ---callers own the "is this object still alive" check before calling.
  ---@param obj any
  ---@param fieldName string
  ---@return any
  function Widgets.readField(obj, fieldName)
    if obj == nil then
      return nil
    end
    local ok, value = pcall(function()
      return obj[fieldName]
    end)
    if ok then
      return value
    end
    return nil
  end

  local library = nil

  ---Default__WidgetBlueprintLibrary - the CDO that owns Create()/Brush helpers.
  ---@return UObject|nil
  local function getLibrary()
    if Widgets.isAlive(library) then
      return library
    end
    local ok, obj = pcall(function()
      return StaticFindObject("/Script/UMG.Default__WidgetBlueprintLibrary")
    end)
    if ok and Widgets.isAlive(obj) then
      library = obj
      return obj
    end
    return nil
  end

  ---Runs `fn` after `ms` milliseconds *on the game thread*.
  ---
  ---UE4SS gained explicit game-thread timers (`ExecuteInGameThreadWithDelay`)
  ---because the older `ExecuteWithDelay` fires on the mod's own thread. UMG must
  ---only be touched from the game thread, so prefer the former and wrap the
  ---latter when running on an older build.
  ---@param ms number
  ---@param fn function
  ---@return boolean scheduled
  function Widgets.delayOnGameThread(ms, fn)
    if type(ExecuteInGameThreadWithDelay) == "function" then
      local ok = pcall(function()
        ExecuteInGameThreadWithDelay(ms, fn)
      end)
      if ok then
        return true
      end
    end
    local ok = pcall(function()
      ExecuteWithDelay(ms, function()
        ExecuteInGameThread(fn)
      end)
    end)
    return ok
  end

  ---Creates a UserWidget-derived widget (a Blueprint class) through
  ---UWidgetBlueprintLibrary:Create, which - unlike StaticConstructObject - also
  ---runs the widget's own Construct/PreConstruct graph. That is what gives a
  ---cloned slot its normal look (placeholder text, borders, sizes).
  ---@param worldContext UObject live widget used as the world context
  ---@param class UClass class of the widget to create
  ---@param owner APlayerController|nil
  ---@return UUserWidget|nil, string|nil
  function Widgets.createUserWidget(worldContext, class, owner)
    if not Widgets.isAlive(class) then
      return nil, "invalid widget class"
    end
    if not Widgets.isAlive(worldContext) then
      return nil, "invalid world context"
    end
    local widgetLibrary = getLibrary()
    if widgetLibrary == nil then
      return nil, "WidgetBlueprintLibrary not found"
    end
    local ok, widget = pcall(function()
      return widgetLibrary:Create(worldContext, class, owner)
    end)
    if not ok then
      return nil, "Create() threw: " .. tostring(widget)
    end
    if not Widgets.isAlive(widget) then
      return nil, "Create() returned an invalid widget"
    end
    return widget, nil
  end

  ---@param panel UPanelWidget
  ---@param child UWidget
  ---@return boolean
  function Widgets.addToWrapBox(panel, child)
    if not Widgets.isAlive(panel) or not Widgets.isAlive(child) then
      return false
    end
    local ok, slot = pcall(function()
      return panel:AddChildToWrapBox(child)
    end)
    return ok and slot ~= nil
  end

  ---@param panel UPanelWidget
  ---@return number|nil
  function Widgets.childCount(panel)
    if not Widgets.isAlive(panel) then
      return nil
    end
    local ok, count = pcall(function()
      return panel:GetChildrenCount()
    end)
    if ok and type(count) == "number" then
      return count
    end
    return nil
  end

  ---@param panel UPanelWidget
  ---@param index number 0-based
  ---@return UWidget|nil
  function Widgets.childAt(panel, index)
    if not Widgets.isAlive(panel) then
      return nil
    end
    local ok, child = pcall(function()
      return panel:GetChildAt(index)
    end)
    if ok and Widgets.isAlive(child) then
      return child
    end
    return nil
  end

  ---@param array any TArray wrapper
  ---@return number|nil
  function Widgets.arrayLength(array)
    if array == nil then
      return nil
    end
    local ok, count = pcall(function()
      return array:GetArrayNum()
    end)
    if ok and type(count) == "number" then
      return count
    end
    local okLen, len = pcall(function()
      return #array
    end)
    if okLen and type(len) == "number" then
      return len
    end
    return nil
  end

  ---@param widget UWidget
  ---@return boolean
  function Widgets.isInViewport(widget)
    if not Widgets.isAlive(widget) then
      return false
    end
    local ok, result = pcall(function()
      return widget:IsInViewport()
    end)
    return ok and result == true
  end

  ---@param widget UUserWidget
  ---@return APlayerController|nil
  function Widgets.getOwningPlayer(widget)
    if not Widgets.isAlive(widget) then
      return nil
    end
    local ok, playerController = pcall(function()
      return widget:GetOwningPlayer()
    end)
    if ok and Widgets.isAlive(playerController) then
      return playerController
    end
    return nil
  end

  ---Owning player for a widget: the widget's own value when it has one (the
  ---inventory window is a plain UUserWidget, not always owned), otherwise the
  ---local player's controller.
  ---@param widget UUserWidget
  ---@return APlayerController|nil
  function Widgets.guessOwningPlayer(widget)
    local owner = Widgets.getOwningPlayer(widget)
    if owner ~= nil then
      return owner
    end
    -- UEHelpers ships with UE4SS but its Lua module is only loaded when the
    -- shared mod is enabled, so it is used when present and skipped otherwise.
    if type(UEHelpers) == "table" then
      local ok, playerController = pcall(function()
        local gameInstance = UEHelpers.GetGameInstance()
        if gameInstance == nil or not Widgets.isAlive(gameInstance) then
          return nil
        end
        local players = gameInstance.LocalPlayers
        if players ~= nil and #players > 0 and players[1] ~= nil then
          return players[1].PlayerController
        end
        return nil
      end)
      if ok and Widgets.isAlive(playerController) then
        return playerController
      end
      local okFallback, fallback = pcall(function()
        return UEHelpers.GetPlayerController()
      end)
      if okFallback and Widgets.isAlive(fallback) then
        return fallback
      end
    end
    -- No UEHelpers: ask the object array for the game's own controller class.
    local okFind, found = pcall(function()
      return FindFirstOf("MotorTownPlayerController")
    end)
    if okFind and Widgets.isAlive(found) then
      return found
    end
    return nil
  end

  ---Reads the caption of a vanilla slot ("Item" / "ITEM"). The block holds the
  ---slot type label, so it is the same string for every slot of one grid.
  ---@param template UUserWidget
  ---@return string|nil
  function Widgets.slotCaption(template)
    if not Widgets.isAlive(template) then
      return nil
    end
    local block = Widgets.readField(template, "SlotTypeText")
    if not Widgets.isAlive(block) then
      return nil
    end
    local ok, text = pcall(function()
      return block:GetText():ToString()
    end)
    if ok and type(text) == "string" and text ~= "" then
      return text
    end
    return nil
  end

  ---The template slot's label as an FText (already localized by the game), or
  ---nil when the template has no label yet.
  ---@param template UUserWidget|nil
  ---@return FText|nil
  function Widgets.captionFText(template)
    if not Widgets.isAlive(template) then
      return nil
    end
    local block = Widgets.readField(template, "SlotTypeText")
    if not Widgets.isAlive(block) then
      return nil
    end
    local ok, text = pcall(function()
      return block:GetText()
    end)
    if ok and text ~= nil then
      return text
    end
    return nil
  end

  -- Slot classes whose label state we can read back. Everything here is
  -- best-effort: a field a future build renamed simply yields nil and is skipped.
  local SLOT_STATE_FIELDS = { "ItemKey", "NumStack", "Key", "NumItems", "bIsEmpty" }

  ---String form of an FName/string/whatever a property returned.
  ---@param value any
  ---@return string|nil
  function Widgets.nameOf(value)
    if value == nil then
      return nil
    end
    if type(value) == "string" then
      return value
    end
    local ok, name = pcall(function()
      return value:ToString()
    end)
    if ok and type(name) == "string" then
      return name
    end
    return nil
  end

  ---Reads the item key a slot currently shows. Two shapes exist in the SDK:
  ---`SlotInfo` (FMTCompositeInventorySlotInfo: Accessor/SlotIndex/ItemKey/NumStack)
  ---and, on some builds, the same pair directly on the slot widget.
  ---@param slot UUserWidget|nil
  ---@return string|nil key raw name ("None" when empty), nil when unknown
  ---@return number|nil stack
  function Widgets.slotItemState(slot)
    if not Widgets.isAlive(slot) then
      return nil, nil
    end
    local info = Widgets.readField(slot, "SlotInfo")
    if info ~= nil then
      local key = Widgets.nameOf(Widgets.readField(info, "ItemKey"))
      local stack = Widgets.readField(info, "NumStack")
      if key ~= nil or type(stack) == "number" then
        return key, type(stack) == "number" and stack or nil
      end
    end
    local key = Widgets.nameOf(Widgets.readField(slot, "ItemKey"))
    local stack = Widgets.readField(slot, "NumStack")
    if key ~= nil or type(stack) == "number" then
      return key, type(stack) == "number" and stack or nil
    end
    return nil, nil
  end

  ---Is this slot currently showing no item?
  ---
  ---Three independent signals, because no single one is present everywhere:
  ---  * `SlotInfo.ItemKey` (the native composite slot) - "None" when empty;
  ---  * the item preview widget being hidden/collapsed (what an empty slot does);
  ---  * the stack counter reading 0/absent.
  ---@param slot UUserWidget|nil
  ---@return boolean
  function Widgets.slotIsEmpty(slot)
    if not Widgets.isAlive(slot) then
      return false
    end
    local key, stack = Widgets.slotItemState(slot)
    if key ~= nil and key ~= "" and key ~= "None" then
      return false
    end
    if type(stack) == "number" and stack > 0 then
      return false
    end
    if key ~= nil or type(stack) == "number" then
      return true
    end
    -- No state fields on this class: fall back to the preview being hidden.
    local preview = Widgets.readField(slot, "ItemWidget")
    if not Widgets.isAlive(preview) then
      return true
    end
    local ok, visibility = pcall(function()
      return preview.Visibility
    end)
    if ok and type(visibility) == "number" and
        (visibility == Widgets.COLLAPSED or visibility == Widgets.HIDDEN) then
      return true
    end
    return false
  end

  ---Is the item preview inside this slot currently invisible?
  ---
  ---This is the strongest "the slot is empty" signal available: an empty slot
  ---collapses (or hides) its ItemWidget, a filled one shows it. In game this was
  ---the only signal: `SlotInfo` is not exposed to UE4SS on the composite slot, so
  ---both keys and stack read back as nil.
  ---@param slot UUserWidget|nil
  ---@return boolean|nil true/false when the preview exists, nil when there is none
  function Widgets.slotPreviewHidden(slot)
    local preview = Widgets.readField(slot, "ItemWidget")
    if not Widgets.isAlive(preview) then
      return nil
    end
    local ok, visibility = pcall(function()
      return preview.Visibility
    end)
    if not ok or type(visibility) ~= "number" then
      return nil
    end
    return visibility == Widgets.COLLAPSED or visibility == Widgets.HIDDEN
  end

  ---Symptom dump for the log: what the mod can actually read off one slot.
  ---Answers "why was that slot taken as the empty reference?".
  ---@param slot UUserWidget|nil
  ---@return string
  function Widgets.describeSlot(slot)
    if not Widgets.isAlive(slot) then
      return "<invalid>"
    end
    local parts = {}
    local info = Widgets.readField(slot, "SlotInfo")
    parts[#parts + 1] = "SlotInfo=" .. (info ~= nil and "yes" or "no")
    if info ~= nil then
      local infoKey = Widgets.nameOf(Widgets.readField(info, "ItemKey"))
      local infoStack = Widgets.readField(info, "NumStack")
      local infoIndex = Widgets.readField(info, "SlotIndex")
      parts[#parts + 1] = "infoKey=" .. tostring(infoKey)
      parts[#parts + 1] = "infoStack=" .. tostring(infoStack)
      parts[#parts + 1] = "infoIndex=" .. tostring(infoIndex)
    end
    local key, stack = Widgets.slotItemState(slot)
    parts[#parts + 1] = "key=" .. tostring(key)
    parts[#parts + 1] = "stack=" .. tostring(stack)
    parts[#parts + 1] = "previewHidden=" .. tostring(Widgets.slotPreviewHidden(slot))
    local label = Widgets.readField(slot, "SlotTypeText")
    if Widgets.isAlive(label) then
      local opacity = Widgets.readField(label, "RenderOpacity")
      local colour = Widgets.readField(label, "ColorAndOpacity")
      parts[#parts + 1] = "labelOpacity=" .. tostring(opacity)
      local r, g, b, a = nil, nil, nil, nil
      if type(colour) == "table" then
        r, g, b, a = colour.R, colour.G, colour.B, colour.A
      end
      parts[#parts + 1] = string.format("labelColour=(%s,%s,%s,%s)",
        tostring(r), tostring(g), tostring(b), tostring(a))
    end
    parts[#parts + 1] = "empty=" .. tostring(Widgets.slotIsEmpty(slot))
    return table.concat(parts, " ")
  end

  ---Reads the "this slot is empty" look off a real vanilla slot.
  ---
  ---The caption of a vanilla slot is dimmed while the slot holds no item - that
  ---is the slot's own styling, done with the label's colour and/or opacity, and
  ---it is exactly what a clone does not get: our widgets are not in the game's
  ---`ItemSlotWidgets` array, so its refresh pass never runs on them and they keep
  ---the bright default. Instead of hardcoding a grey, the real value is read here
  ---and replayed onto the clones (see `applySlotStyle`).
  ---@param reference UUserWidget|nil a vanilla slot that is currently empty
  ---@return table|nil style { colour=any|nil, opacity=number|nil, text=FText|nil }
  function Widgets.captureEmptyStyle(reference)
    if not Widgets.isAlive(reference) then
      return nil
    end
    local style = {}
    local label = Widgets.readField(reference, "SlotTypeText")
    if Widgets.isAlive(label) then
      style.colour = Widgets.readField(label, "ColorAndOpacity")
      local opacity = Widgets.readField(label, "RenderOpacity")
      if type(opacity) == "number" then
        style.opacity = opacity
      end
      style.text = Widgets.captionFText(reference)
    end
    -- The slot's own RenderOpacity is deliberately NOT copied: the game animates
    -- it (slots fade in), so replaying a mid-animation value would freeze a
    -- half-transparent extra slot. Only the label's styling is stable.
    if style.colour == nil and style.opacity == nil then
      return nil
    end
    style.source = Widgets.fullName(reference)
    return style
  end

  ---The raw linear colour out of whatever a colour property returned.
  ---UTextBlock:ColorAndOpacity is an FSlateColor, i.e. { SpecifiedColor = {R,G,B,A},
  ---ColorUseRule = ... }, while some widgets expose a bare FLinearColor. Reading
  ---only `.R` off an FSlateColor yields nil, which is why an earlier build logged
  ---"colour=nil" even though the game does tint its labels.
  ---@param colour any
  ---@return table|nil {R,G,B,A}
  function Widgets.linearColorOf(colour)
    if type(colour) ~= "table" then
      return nil
    end
    local inner = colour.SpecifiedColor or colour
    if type(inner) ~= "table" then
      return nil
    end
    local r = tonumber(inner.R)
    local g = tonumber(inner.G)
    local b = tonumber(inner.B)
    if r == nil or g == nil or b == nil then
      return nil
    end
    return { R = r, G = g, B = b, A = tonumber(inner.A) or 1 }
  end

  ---"r,g,b,a" for a colour property value, "nil" when it could not be read.
  ---@param colour any
  ---@return string
  function Widgets.colourToString(colour)
    local linear = Widgets.linearColorOf(colour)
    if linear == nil then
      return "nil"
    end
    return string.format("(%.2f,%.2f,%.2f,%.2f)", linear.R, linear.G, linear.B, linear.A)
  end

  ---True when a captured style still looks like the widget's untouched default
  ---(opaque white label). Everything the game does to mark a slot as empty
  ---(a grey tint, a lower opacity) makes this false.
  ---@param style table|nil
  ---@return boolean
  function Widgets.styleIsNeutral(style)
    if style == nil then
      return true
    end
    local opaque = style.opacity == nil or math.abs(style.opacity - 1.0) < 0.01
    local white = true
    local linear = Widgets.linearColorOf(style.colour)
    if linear ~= nil then
      white = math.abs(linear.R - 1) < 0.02 and math.abs(linear.G - 1) < 0.02 and
        math.abs(linear.B - 1) < 0.02 and math.abs(linear.A - 1) < 0.02
    end
    return opaque and white
  end

  ---Optional manual override of the empty caption style (Config.CaptionTint).
  ---Used when the game exposes nothing readable on its own slots. Values are
  ---linear FLinearColor components, the same numbers the engine shows in the
  ---editor.
  ---@param tint table|nil { R, G, B, A } - nil/absent disables the override
  ---@param opacity number|nil render opacity for the label
  ---@return table|nil style
  function Widgets.manualStyle(tint, opacity)
    if type(tint) ~= "table" then
      return nil
    end
    local style = {
      -- SetColorAndOpacity takes an FSlateColor; an explicit SpecifiedColor makes
      -- it independent of the widget's ColorUseRule.
      colour = { SpecifiedColor = { R = tonumber(tint.R) or 1,
        G = tonumber(tint.G) or 1, B = tonumber(tint.B) or 1,
        A = tonumber(tint.A) or 1 }, ColorUseRule = 0 },
      source = "Config.CaptionTint",
    }
    if type(opacity) == "number" then
      style.opacity = opacity
    end
    return style
  end

  ---Replays a style captured by `captureEmptyStyle` onto one of our slots.
  ---@param clone UUserWidget|nil
  ---@param style table|nil
  ---@return boolean applied
  function Widgets.applySlotStyle(clone, style)
    if not Widgets.isAlive(clone) or style == nil then
      return false
    end
    local applied = false
    local label = Widgets.readField(clone, "SlotTypeText")
    if Widgets.isAlive(label) then
      if style.colour ~= nil then
        local ok = pcall(function()
          label:SetColorAndOpacity(style.colour)
        end)
        applied = applied or ok
      end
      if style.opacity ~= nil then
        local ok = pcall(function()
          label:SetRenderOpacity(style.opacity)
        end)
        applied = applied or ok
      end
      if style.text ~= nil then
        pcall(function()
          label:SetText(style.text)
        end)
      end
    end
    return applied
  end

  ---Points a clone's `SlotInfo` at a real inventory slot (its Accessor and its
  ---SlotIndex). The game's native drop/hover code works off that struct, so an
  ---aliased clone behaves like the slot it points at: dropping onto it performs a
  ---move to that real slot. It does NOT add capacity - there are still five
  ---indices - which is exactly why this is off by default.
  ---@param clone UUserWidget|nil
  ---@param reference UUserWidget|nil a vanilla slot to point at
  ---@return boolean aliased
  function Widgets.aliasSlotState(clone, reference)
    if not Widgets.isAlive(clone) or not Widgets.isAlive(reference) then
      return false
    end
    local cloneInfo = Widgets.readField(clone, "SlotInfo")
    local referenceInfo = Widgets.readField(reference, "SlotInfo")
    if cloneInfo == nil or referenceInfo == nil then
      return false
    end
    local aliased = false
    local accessor = Widgets.readField(referenceInfo, "Accessor")
    if accessor ~= nil then
      local ok = pcall(function()
        cloneInfo.Accessor = accessor
      end)
      aliased = aliased or ok
    end
    local index = Widgets.readField(referenceInfo, "SlotIndex")
    if type(index) == "number" then
      local ok = pcall(function()
        cloneInfo.SlotIndex = index
      end)
      aliased = aliased or ok
    end
    return aliased
  end

  ---Copies the state fields of an empty vanilla slot onto a clone (SlotInfo and
  ---same-named properties). Only useful on classes whose bindings re-run for the
  ---clone; the visual half is `applySlotStyle`.
  ---@param clone UUserWidget|nil
  ---@param reference UUserWidget|nil
  ---@return boolean mirrored
  function Widgets.mirrorSlotState(clone, reference)
    if not Widgets.isAlive(clone) or not Widgets.isAlive(reference) then
      return false
    end
    local mirrored = false
    local cloneInfo = Widgets.readField(clone, "SlotInfo")
    local referenceInfo = Widgets.readField(reference, "SlotInfo")
    if cloneInfo ~= nil and referenceInfo ~= nil then
      for _, fieldName in ipairs(SLOT_STATE_FIELDS) do
        local value = Widgets.readField(referenceInfo, fieldName)
        if value ~= nil then
          local ok = pcall(function()
            cloneInfo[fieldName] = value
          end)
          mirrored = mirrored or ok
        end
      end
    end
    for _, fieldName in ipairs(SLOT_STATE_FIELDS) do
      local value = Widgets.readField(reference, fieldName)
      if value ~= nil then
        local ok = pcall(function()
          clone[fieldName] = value
        end)
        mirrored = mirrored or ok
      end
    end
    return mirrored
  end

  ---Hides the item preview inside a slot widget, so a freshly created clone
  ---looks like an empty slot instead of repeating whatever the template slot
  ---happened to be showing (a cloned widget runs the game's own Construct graph,
  ---which paints the icon and the stack number of the slot it was cloned from).
  ---
  ---The slot's own label (`SlotTypeText`, the "Item" caption) is left alone: only
  ---the item preview and the stack counter are touched.
  ---@param slot UUserWidget|nil
  ---@return boolean true when something was hidden
  function Widgets.clearSlotContents(slot)
    if not Widgets.isAlive(slot) then
      return false
    end
    local hid = false
    -- The item preview is its own widget in both slot classes
    -- (UInventorySlotWidget::ItemWidget / UMiniInventorySlotWidget::ItemWidget).
    --
    -- How a real empty slot draws itself: the preview is NOT collapsed - it is
    -- present but greyed out ("SetIsEnabled(false)"), which is what paints the
    -- faint item outline seen in an empty slot, and the label is dimmed. Collapsing
    -- it (what earlier builds did) also removes that outline, which is a second
    -- visible difference from a vanilla slot.
    local preview = Widgets.readField(slot, "ItemWidget")
    if Widgets.isAlive(preview) then
      local mirrored = false
      -- Preferred: copy the exact state of the empty reference's preview, whatever
      -- it is (enabled/disabled, visible/hidden) - that is by definition the look
      -- of an empty slot in this build of the game.
      local referencePreview = Widgets.readField(Widgets.lastEmptyReference, "ItemWidget")
      if Widgets.isAlive(referencePreview) then
        local referenceEnabled = Widgets.readField(referencePreview, "bIsEnabled")
        if referenceEnabled ~= nil then
          pcall(function()
            preview:SetIsEnabled(referenceEnabled)
          end)
          mirrored = true
        end
        local referenceVisibility = Widgets.readField(referencePreview, "Visibility")
        if type(referenceVisibility) == "number" then
          pcall(function()
            preview:SetVisibility(referenceVisibility)
          end)
          mirrored = true
        end
      end
      if not mirrored then
        -- No reference sampled yet: grey the preview out instead of collapsing
        -- it, so the slot keeps the faint item outline an empty slot draws.
        pcall(function()
          preview:SetIsEnabled(false)
        end)
      end
      hid = true
    end
    -- Stack counter, when the class has one (the quickbar slot does).
    local stack = Widgets.readField(slot, "NumStackTextBlock")
    if Widgets.isAlive(stack) then
      local ok = pcall(function()
        stack:SetText(FText(""))
      end)
      if ok then
        hid = true
      end
    end
    -- Drag/selection highlight, when present: an empty slot must not glow.
    local highlight = Widgets.readField(slot, "HoldingHighlight")
    if Widgets.isAlive(highlight) then
      pcall(function()
        highlight:SetVisibility(Widgets.COLLAPSED)
      end)
    end
    return hid
  end

  return Widgets
end

-- ---------------------------------------------------------------------------
-- mtei_placeholder.lua - запасной нарисованный слот
-- ---------------------------------------------------------------------------
MTEI_MODULES["mtei_placeholder"] = function()
  --[[
    Expanded Inventory (MTEI) - last-resort visual slot.

    Used only when the game refuses to let us clone a real slot widget. Draws a
    plain bordered box with the "Item" caption, in the same shape as a vanilla
    slot, out of raw UMG widgets (no Blueprint graph involved).

    Layout:  SizeBox(76x76) -> Border(padding 6, dark fill) -> TextBlock("Item")
  ]]

  local Log = require("mtei_log")
  local Widgets = require("mtei_widgets")

  local Placeholder = {}

  -- EHorizontalAlignment / EVerticalAlignment / ETextJustify
  local H_CENTER = 2
  local V_CENTER = 2
  local JUSTIFY_CENTER = 1

  -- 1/255-style helpers kept explicit for readability.
  local FILL_COLOR = { R = 0.06, G = 0.06, B = 0.06, A = 0.62 }
  local TEXT_COLOR = { R = 0.62, G = 0.62, B = 0.62, A = 1.0 }

  ---Turns an FLinearColor table into the exact struct the Slate setters expect
  ---(named fields only, so no table is mistaken for a TArray).
  ---@param color table {R,G,B,A}
  ---@return table
  local function linearColor(color)
    return {
      R = color.R or 0,
      G = color.G or 0,
      B = color.B or 0,
      A = color.A or 1,
    }
  end

  ---@param classPath string
  ---@param outer UObject
  ---@return UObject|nil
  local function construct(classPath, outer)
    local okClass, class = pcall(function()
      return StaticFindObject(classPath)
    end)
    if not okClass or not Widgets.isAlive(class) then
      Log.debug("placeholder: class %s not found", classPath)
      return nil
    end
    local ok, widget = pcall(function()
      return StaticConstructObject(class, outer, 0, 0, 0, nil, false, false, nil)
    end)
    if not ok or not Widgets.isAlive(widget) then
      -- Some builds accept the short form only; try it once.
      local okShort, widgetShort = pcall(function()
        return StaticConstructObject(class, outer)
      end)
      if okShort and Widgets.isAlive(widgetShort) then
        return widgetShort
      end
      Log.debug("placeholder: could not construct %s", classPath)
      return nil
    end
    return widget
  end

  ---Builds the placeholder slot.
  ---@param outer UObject something that outlives the widget (the WrapBox)
  ---@param caption string text to show inside the box
  ---@param size number edge length in slate units
  ---@return UWidget|nil
  function Placeholder.build(outer, caption, size)
    if not Widgets.isAlive(outer) then
      return nil
    end
    size = size or 76
    local sizeBox = construct("/Script/UMG.SizeBox", outer)
    local border = construct("/Script/UMG.Border", outer)
    local label = construct("/Script/UMG.TextBlock", outer)
    if sizeBox == nil or border == nil or label == nil then
      return nil
    end
    pcall(function()
      label:SetText(FText(caption or "Item"))
    end)
    pcall(function()
      label:SetJustification(JUSTIFY_CENTER)
    end)
    pcall(function()
      label:SetColorAndOpacity({ SpecifiedColor = linearColor(TEXT_COLOR), ColorUseRule = 0 })
    end)
    pcall(function()
      border:SetPadding({ Left = 6, Top = 6, Right = 6, Bottom = 6 })
    end)
    pcall(function()
      border:SetBrushColor(linearColor(FILL_COLOR))
    end)
    pcall(function()
      border:SetHorizontalAlignment(H_CENTER)
      border:SetVerticalAlignment(V_CENTER)
    end)
    pcall(function()
      border:SetContent(label)
    end)
    pcall(function()
      sizeBox:SetWidthOverride(size)
      sizeBox:SetHeightOverride(size)
    end)
    pcall(function()
      sizeBox:SetContent(border)
    end)
    return sizeBox
  end

  return Placeholder
end

-- ---------------------------------------------------------------------------
-- mtei_inventory.lua - поиск окна, клонирование слотов, guard-цикл
-- ---------------------------------------------------------------------------
MTEI_MODULES["mtei_inventory"] = function()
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
end

-- ===========================================================================
--  Точка входа (тот же код, что в Scripts/main.lua исходников)
-- ===========================================================================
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

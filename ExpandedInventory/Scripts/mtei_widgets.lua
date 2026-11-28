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
  local preview = Widgets.readField(slot, "ItemWidget")
  if Widgets.isAlive(preview) then
    local ok = pcall(function()
      preview:SetVisibility(Widgets.COLLAPSED)
    end)
    if ok then
      hid = true
    end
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

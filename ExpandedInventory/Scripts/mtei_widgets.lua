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

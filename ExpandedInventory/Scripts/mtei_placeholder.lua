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

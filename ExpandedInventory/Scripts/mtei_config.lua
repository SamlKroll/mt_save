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

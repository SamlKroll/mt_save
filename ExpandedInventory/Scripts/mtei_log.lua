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

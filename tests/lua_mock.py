"""Run the Hyprland configuration against a strict stand-in for the ``hl`` API.

Uses the system's Lua library directly, so no Lua interpreter is needed. Only
the functions listed here exist; a misspelled name fails like it would in
Hyprland.
"""

from __future__ import annotations

import ctypes
import ctypes.util
from pathlib import Path

PRELUDE = r"""
local root = ...
local out = {}
local function show(value)
  if type(value) ~= "table" then return tostring(value) end
  if value.__call then return value.__call end
  local keys, parts = {}, {}
  for k in pairs(value) do keys[#keys + 1] = tostring(k) end
  table.sort(keys)
  for _, k in ipairs(keys) do
    local v = value[k]
    if v == nil then v = value[tonumber(k)] end
    parts[#parts + 1] = k .. "=" .. show(v)
  end
  return "{" .. table.concat(parts, ",") .. "}"
end
local function record(name, ...)
  local line = { name }
  for i = 1, select("#", ...) do line[#line + 1] = show((select(i, ...))) end
  out[#out + 1] = (table.concat(line, "\t"):gsub("\n", " "))
end
local callbacks = {}
local function api(name)
  return function(...) record(name, ...) end
end
local function dispatcher(name)
  return function(...)
    local args = {}
    for i = 1, select("#", ...) do args[#args + 1] = show((select(i, ...))) end
    return { __call = name .. "(" .. table.concat(args, ",") .. ")" }
  end
end
local function strict(prefix, members)
  return setmetatable(members, { __index = function(_, key)
    error("API khong ton tai: " .. prefix .. "." .. tostring(key), 2)
  end })
end
local window, workspace = {}, {}
local window_actions = {
  "close", "float", "fullscreen", "pseudo", "move", "cycle_next", "drag", "resize",
}
for _, n in ipairs(window_actions) do
  window[n] = dispatcher("window." .. n)
end
workspace.toggle_special = dispatcher("workspace.toggle_special")
local dsp = {
  window = strict("hl.dsp.window", window),
  workspace = strict("hl.dsp.workspace", workspace),
}
for _, n in ipairs({ "exec_cmd", "exit", "layout", "dpms", "focus" }) do dsp[n] = dispatcher(n) end
local members = { dsp = strict("hl.dsp", dsp) }
for _, n in ipairs({ "monitor", "env", "config", "curve", "animation", "gesture", "exec_cmd",
                     "bind", "window_rule", "layer_rule" }) do
  members[n] = api(n)
end
members.on = function(event, callback)
  record("on", event)
  callbacks[#callbacks + 1] = callback
end
hl = strict("hl", members)
local real_require = require
require = function(name)
  if name:sub(1, 1) == "/" then
    return assert(loadfile(root .. name .. ".lua"))()
  end
  return real_require(name)
end
assert(loadfile(root .. "/etc/skel/.config/hypr/hyprland.lua"))()
for _, callback in ipairs(callbacks) do callback() end
return table.concat(out, "\n")
"""


def load_library() -> ctypes.CDLL | None:
    names = [ctypes.util.find_library("lua5.4"), "liblua5.4.so.0", "liblua.so.5.4"]
    for name in filter(None, names):
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    return None


class Lua:
    def __init__(self, library: ctypes.CDLL) -> None:
        state = ctypes.c_void_p
        library.luaL_newstate.restype = state
        library.luaL_openlibs.argtypes = [state]
        library.luaL_loadstring.argtypes = [state, ctypes.c_char_p]
        library.lua_pushstring.argtypes = [state, ctypes.c_char_p]
        library.lua_pcallk.argtypes = [
            state, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ssize_t, ctypes.c_void_p,
        ]  # fmt: skip
        library.lua_tolstring.argtypes = [state, ctypes.c_int, ctypes.c_void_p]
        library.lua_tolstring.restype = ctypes.c_char_p
        library.lua_close.argtypes = [state]
        self.library = library

    def run(self, code: str, argument: str = "", *, execute: bool = True) -> str:
        """Compile (and optionally call) ``code``. Raises ``ValueError`` on errors."""
        library = self.library
        state = library.luaL_newstate()
        try:
            library.luaL_openlibs(state)
            if library.luaL_loadstring(state, code.encode()) != 0:
                raise ValueError(library.lua_tolstring(state, -1, None).decode())
            if not execute:
                return ""
            library.lua_pushstring(state, argument.encode())
            if library.lua_pcallk(state, 1, 1, 0, 0, None) != 0:
                raise ValueError(library.lua_tolstring(state, -1, None).decode())
            return (library.lua_tolstring(state, -1, None) or b"").decode()
        finally:
            library.lua_close(state)


def run_desktop_config(lua: Lua, common: Path) -> list[list[str]]:
    output = lua.run(PRELUDE, str(common))
    return [line.split("\t") for line in output.splitlines()]

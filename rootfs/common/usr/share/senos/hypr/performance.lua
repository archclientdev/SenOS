-- Hiệu ứng theo chế độ SenOS. Lệnh senos-mode ghi tên chế độ vào tệp trạng thái
-- rồi tải lại cấu hình. Muốn chỉnh riêng, đặt sau require trong hyprland.lua của bạn.

local state = os.getenv("XDG_STATE_HOME")
if not state or state == "" then
    state = (os.getenv("HOME") or "") .. "/.local/state"
end

local profile = ""
local file = io.open(state .. "/senos/profile", "r")
if file then
    profile = file:read("l") or ""
    file:close()
end

-- "beauty" (Đẹp) là cấu hình trong look.lua, không cần đổi gì.
local changes = {
    light = {
        decoration = { blur = { enabled = false }, shadow = { enabled = false } },
    },
    saver = {
        decoration = { blur = { enabled = false }, shadow = { enabled = false }, inactive_opacity = 1.0 },
        animations = { enabled = false },
    },
    game = {
        general    = { gaps_in = 0, gaps_out = 0, border_size = 1 },
        decoration = { rounding = 0, blur = { enabled = false }, shadow = { enabled = false }, inactive_opacity = 1.0 },
        animations = { enabled = false },
        -- Đồng bộ tần số quét khi cửa sổ toàn màn hình (màn hình có hỗ trợ).
        misc       = { vrr = 2 },
    },
}

if changes[profile] then
    hl.config(changes[profile])
end

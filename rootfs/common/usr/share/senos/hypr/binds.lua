-- Phím tắt. Bảng tóm tắt hiển thị bằng Super + /  (xem keys.txt).

local mod = "SUPER"

local function run(command)
    return hl.dsp.exec_cmd(command)
end

-- Ứng dụng
hl.bind(mod .. " + Return", run("kitty"))
hl.bind(mod .. " + Space",  run("senos-launcher"))
hl.bind(mod .. " + E",      run("thunar"))
hl.bind(mod .. " + B",      run("chromium"))
hl.bind(mod .. " + A",      run("senos-android open"))
hl.bind(mod .. " + G",      run("senos-android play"))
hl.bind(mod .. " + I",      run("test -d /run/archiso && senos-install gui"))

-- Hệ thống
hl.bind(mod .. " + N",      run("swaync-client -t -sw"))
hl.bind(mod .. " + L",      run("senos-lock"))
hl.bind(mod .. " + X",      run("senos-power"))
hl.bind(mod .. " + C",      run("senos-clipboard"))
hl.bind(mod .. " + slash",  run("senos-keys"))
hl.bind(mod .. " + O",      run("senos-mode menu"))
hl.bind(mod .. " + SHIFT + G", run("senos-mode toggle-game"))
hl.bind("Print",            run("senos-screenshot screen"))
hl.bind("SHIFT + Print",    run("senos-screenshot area"))

-- Cửa sổ
hl.bind(mod .. " + Q",         hl.dsp.window.close())
hl.bind(mod .. " + F",         hl.dsp.window.fullscreen())
hl.bind(mod .. " + V",         hl.dsp.window.float({ action = "toggle" }))
hl.bind(mod .. " + P",         hl.dsp.window.pseudo())
hl.bind(mod .. " + J",         hl.dsp.layout("togglesplit"))
hl.bind(mod .. " + SHIFT + M", hl.dsp.exit())
hl.bind("ALT + Tab",           hl.dsp.window.cycle_next())

for _, direction in ipairs({ "left", "right", "up", "down" }) do
    hl.bind(mod .. " + " .. direction,         hl.dsp.focus({ direction = direction }))
    hl.bind(mod .. " + SHIFT + " .. direction, hl.dsp.window.move({ direction = direction }))
end

-- Không gian làm việc 1 đến 10 (phím 0 là số 10)
for index = 1, 10 do
    local key = index % 10
    hl.bind(mod .. " + " .. key,         hl.dsp.focus({ workspace = index }))
    hl.bind(mod .. " + SHIFT + " .. key, hl.dsp.window.move({ workspace = index }))
end

hl.bind(mod .. " + S",         hl.dsp.workspace.toggle_special("magic"))
hl.bind(mod .. " + SHIFT + S", hl.dsp.window.move({ workspace = "special:magic" }))
hl.bind(mod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mod .. " + mouse_up",   hl.dsp.focus({ workspace = "e-1" }))

-- Giữ Super rồi kéo chuột trái để di chuyển, chuột phải để đổi cỡ
hl.bind(mod .. " + mouse:272", hl.dsp.window.drag(),   { mouse = true })
hl.bind(mod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- Phím đa phương tiện trên laptop
local held = { locked = true, repeating = true }
hl.bind("XF86AudioRaiseVolume",  run("wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+"), held)
hl.bind("XF86AudioLowerVolume",  run("wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-"),      held)
hl.bind("XF86AudioMute",         run("wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle"),     held)
hl.bind("XF86AudioMicMute",      run("wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle"),   held)
hl.bind("XF86MonBrightnessUp",   run("brightnessctl -e4 -n2 set 5%+"),                  held)
hl.bind("XF86MonBrightnessDown", run("brightnessctl -e4 -n2 set 5%-"),                  held)

local locked = { locked = true }
hl.bind("XF86AudioNext",  run("playerctl next"),       locked)
hl.bind("XF86AudioPause", run("playerctl play-pause"), locked)
hl.bind("XF86AudioPlay",  run("playerctl play-pause"), locked)
hl.bind("XF86AudioPrev",  run("playerctl previous"),   locked)

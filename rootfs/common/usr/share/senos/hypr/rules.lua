-- Quy tắc cho cửa sổ và lớp giao diện.

hl.window_rule({
    name           = "senos-ignore-maximize",
    match          = { class = ".*" },
    suppress_event = "maximize",
})

hl.window_rule({
    name  = "senos-xwayland-drag-fix",
    match = {
        class      = "^$",
        title      = "^$",
        xwayland   = true,
        float      = true,
        fullscreen = false,
        pin        = false,
    },
    no_focus = true,
})

-- Cửa sổ của SenOS và các hộp thoại cài đặt nổi ở giữa màn hình.
hl.window_rule({
    name   = "senos-app-windows",
    match  = { title = "^SenOS (Cài đặt|Cài gói)$" },
    float  = true,
    center = true,
})

hl.window_rule({
    name   = "senos-settings-dialogs",
    match  = { class = "^(org.pulseaudio.pavucontrol|blueman-manager|nm-connection-editor)$" },
    float  = true,
    center = true,
})

-- Không tắt màn hình khi đang xem hoặc chơi toàn màn hình.
hl.window_rule({
    name         = "senos-idle-inhibit",
    match        = { class = ".*" },
    idle_inhibit = "fullscreen",
})

for _, namespace in ipairs({ "waybar", "launcher", "swaync-control-center", "swaync-notification-window" }) do
    hl.layer_rule({
        name         = "senos-blur-" .. namespace,
        match        = { namespace = "^" .. namespace .. "$" },
        blur         = true,
        ignore_alpha = 0.2,
    })
end

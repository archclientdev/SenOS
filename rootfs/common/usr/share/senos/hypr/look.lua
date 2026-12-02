-- Màn hình, biến môi trường, màu sắc và hiệu ứng.

hl.monitor({
    output   = "",
    mode     = "preferred",
    position = "auto",
    scale    = "auto",
})

hl.env("XCURSOR_SIZE", "24")
hl.env("HYPRCURSOR_SIZE", "24")
hl.env("QT_QPA_PLATFORM", "wayland;xcb")
-- Bộ gõ tiếng Việt (fcitx5 + Unikey)
hl.env("XMODIFIERS", "@im=fcitx")
hl.env("QT_IM_MODULE", "fcitx")

local nvidia = io.open("/proc/driver/nvidia/version", "r")
if nvidia then
    nvidia:close()
    hl.env("LIBVA_DRIVER_NAME", "nvidia")
    hl.env("__GLX_VENDOR_LIBRARY_NAME", "nvidia")
end

hl.config({
    general = {
        gaps_in     = 5,
        gaps_out    = 12,
        border_size = 2,
        col = {
            -- Cánh sen, nhụy vàng, lá xanh
            active_border   = { colors = { "rgba(f891b4ee)", "rgba(f5d06fee)", "rgba(74cf9dee)" }, angle = 45 },
            inactive_border = "rgba(2b616499)",
        },
        resize_on_border = true,
        allow_tearing    = false,
        layout           = "dwindle",
    },

    decoration = {
        rounding         = 14,
        rounding_power   = 2.4,
        active_opacity   = 1.0,
        inactive_opacity = 0.97,
        shadow = {
            enabled      = true,
            range        = 18,
            render_power = 3,
            color        = "rgba(02111366)",
        },
        blur = {
            enabled  = true,
            size     = 6,
            passes   = 2,
            vibrancy = 0.17,
        },
    },

    animations = {
        enabled = true,
    },

    dwindle = {
        preserve_split = true,
    },

    misc = {
        force_default_wallpaper = 0,
        disable_hyprland_logo   = true,
    },
})

-- Chuyển động mềm, ngắn: mở như cánh hoa, đóng nhanh.
hl.curve("senOut",    { type = "bezier", points = { { 0.22, 1 }, { 0.36, 1 } } })
hl.curve("senInOut",  { type = "bezier", points = { { 0.65, 0.05 }, { 0.36, 1 } } })
hl.curve("senLinear", { type = "bezier", points = { { 0, 0 }, { 1, 1 } } })

hl.animation({ leaf = "global",     enabled = true, speed = 8,   bezier = "default" })
hl.animation({ leaf = "border",     enabled = true, speed = 5,   bezier = "senOut" })
hl.animation({ leaf = "windows",    enabled = true, speed = 4,   bezier = "senOut" })
hl.animation({ leaf = "windowsIn",  enabled = true, speed = 4,   bezier = "senOut",    style = "popin 85%" })
hl.animation({ leaf = "windowsOut", enabled = true, speed = 1.6, bezier = "senLinear", style = "popin 90%" })
hl.animation({ leaf = "fade",       enabled = true, speed = 3,   bezier = "senOut" })
hl.animation({ leaf = "layers",     enabled = true, speed = 3.5, bezier = "senOut",    style = "fade" })
hl.animation({ leaf = "workspaces", enabled = true, speed = 4,   bezier = "senInOut",  style = "slide" })

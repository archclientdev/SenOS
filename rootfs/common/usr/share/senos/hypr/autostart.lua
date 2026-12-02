-- Những chương trình chạy khi desktop khởi động.

hl.on("hyprland.start", function()
    hl.exec_cmd("dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE")
    hl.exec_cmd("systemctl --user start hyprpolkitagent")
    hl.exec_cmd("senos-wallpaper")
    hl.exec_cmd("senos-bar")
    -- Chọn chế độ theo máy, tự đổi khi cắm hoặc rút sạc
    hl.exec_cmd("senos-mode watch")
    hl.exec_cmd("senos-notifications")
    -- Android: đợi tải xong lần đầu rồi chuẩn bị sẵn (máy đủ RAM, không dùng pin)
    hl.exec_cmd("senos-android autostart")
    hl.exec_cmd("nm-applet --indicator")
    hl.exec_cmd("blueman-applet")
    hl.exec_cmd("fcitx5 -d --replace")
    hl.exec_cmd("wl-paste --watch cliphist store")
    -- USB: mở trình cài đặt. Máy đã cài: tự khóa màn hình khi rảnh.
    hl.exec_cmd("senos-session")
end)

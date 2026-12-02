# Phiên USB: tự vào desktop trên màn hình đầu tiên. Thoát desktop sẽ về dòng lệnh.
if [ -d /run/archiso ] && [ "$(id -un)" = sen ] && [ "$(tty)" = /dev/tty1 ] &&
    [ -z "${WAYLAND_DISPLAY:-}" ]; then
    start-hyprland
    echo "Desktop đã đóng. Gõ start-hyprland để mở lại, hoặc sudo senos-install để cài đặt."
fi

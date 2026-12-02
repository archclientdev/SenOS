# Kiểm thử

## Chạy

```bash
make check   # ruff, mypy --strict, pytest
make ui      # điều khiển hai cửa sổ ứng dụng bằng trình duyệt thật
```

## Đã kiểm tra tự động

- Chế độ SenOS: cách chọn theo máy và pin, áp dụng, cấu hình Hyprland đọc đúng chế độ.
- Android tự chuẩn bị: tệp trạng thái, dịch vụ nền (thử lại hay dừng hẳn), tự khởi động, đăng ký CH Play.
- `senos-optimize`, `senos-game`: xác nhận, đường lui khi lỗi, giữ nguyên nhân cũ.
- Chọn ổ đĩa an toàn, kiểm tra cấu hình, kế hoạch cài đặt.
- Toàn bộ quá trình cài trên hệ thống giả lập (lệnh được ghi lại thay vì chạy), gồm cả khi lỗi.
- Đọc APK/XAPK, kể cả tệp hỏng và tệp cố tình nguy hiểm; cài đặt với Waydroid và adb giả.
- Bảo mật của máy chủ giao diện.
- Cấu hình Hyprland chạy với API giả lập; mọi chương trình được gọi đều có trong danh sách gói.
- Dựng profile ISO từ một bản `releng` thu nhỏ.
- Giao diện: đi hết các bước ở chế độ xem thử.

## CHƯA được kiểm tra

Những mục này cần Arch Linux hoặc phần cứng thật và **chưa được thử** khi phát triển 0.3.2:

- Tạo ISO bằng `mkarchiso`, khởi động ISO.
- Cài lên ổ đĩa thật hoặc ảo, khởi động hệ thống đã cài.
- Hyprland, Waybar, thông báo, khóa màn hình chạy thật (cấu hình viết theo tài liệu).
- Waydroid, CH Play, cài APK/XAPK thật.
- ShellCheck (chạy trong GitHub Actions), tên gói và xung đột tệp (job Arch trong GitHub Actions).
- Phần cứng: Wi-Fi, Bluetooth, âm thanh, GPU, tay cầm, ngủ và thức.

## Danh sách thử thủ công cho bản phát hành

1. ISO khởi động trong QEMU UEFI, desktop và trình cài đặt tự mở.
2. Nối Wi-Fi, cài lên đĩa ảo với ext4, khởi động lại, đăng nhập.
3. Lặp lại với Btrfs; thử nút khởi động lại và cài bằng dòng lệnh.
4. Trên desktop: dock, workspace, thông báo, khóa màn hình, chụp màn hình, gõ tiếng Việt.
5. `fastfetch`, `neofetch`, `sudo pacman -Syu` rồi kiểm tra `/etc/os-release`.
6. `sudo senos-android setup`, đăng ký CH Play, cài một APK và một XAPK.
7. Đăng nhập vài lần xem thanh trạng thái luôn hiện; rút, cắm sạc; thử Super + O và Chơi game.
8. Máy vừa cài: sau lần khởi động đầu có thông báo "Đang chuẩn bị Android", rồi "Android đã sẵn sàng"; thử rút mạng giữa chừng. Xem `systemctl status senos-android-provision`.
9. Trên máy ảo đã cài: bật bộ lập lịch, `senos-optimize cachyos enable`, khởi động lại, rồi gỡ.

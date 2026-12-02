# Phần cứng

SenOS dùng driver của nhân Linux và Arch. Bảng dưới là **những gì được cài sẵn**, không phải danh
sách thiết bị đã thử.

| Thiết bị | Thành phần | Ghi chú |
| --- | --- | --- |
| Wi-Fi, dây mạng | NetworkManager, linux-firmware | Một số card Broadcom cần `broadcom-wl-dkms` |
| Mạng di động | ModemManager | |
| Bluetooth | BlueZ, Blueman | |
| Âm thanh, tai nghe | PipeWire, WirePlumber, SOF firmware | Chọn đầu ra bằng pavucontrol |
| Intel GPU | Mesa, vulkan-intel, intel-media-driver | |
| AMD GPU | Mesa, vulkan-radeon | |
| NVIDIA | `nvidia-open-dkms` khi chọn lúc cài | Dành cho GTX 16xx, RTX trở lên. Card cũ dùng nouveau |
| Chuột, bàn phím, touchpad | libinput | Cuộn tự nhiên, vuốt 3 ngón đổi không gian |
| Tay cầm | Driver trong nhân (xpad, hid-playstation, hid-nintendo) | Xbox qua Bluetooth có thể cần `xpadneo` (AUR). Thử bằng `jstest` |
| Pin, nguồn | power-profiles-daemon, upower | |
| Firmware | fwupd, microcode Intel và AMD | `fwupdmgr refresh && fwupdmgr update` |

## Tối ưu

Nhân `linux-zen`, `fstrim.timer` và các tinh chỉnh bộ nhớ, ổ đĩa, game, pin được mô tả trong
[PERFORMANCE.md](PERFORMANCE.md).

## Chưa hỗ trợ

Secure Boot, BIOS đời cũ (Legacy), máy ARM, in ấn (cài thêm `cups` nếu cần).

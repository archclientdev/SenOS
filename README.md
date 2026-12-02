<p align="center">
  <img src="assets/social-preview.png" alt="SenOS: Arch Linux, Hyprland và Android" width="100%">
</p>

<p align="center">
  <a href="https://github.com/archclientdev/SenOS/actions/workflows/ci.yml"><img alt="Kiểm tra" src="https://github.com/archclientdev/SenOS/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/archclientdev/SenOS/releases"><img alt="Bản phát hành" src="https://img.shields.io/github/v/release/archclientdev/SenOS?include_prereleases&color=f891b4"></a>
  <a href="LICENSE"><img alt="Giấy phép" src="https://img.shields.io/github/license/archclientdev/SenOS?color=74cf9d"></a>
  <img alt="Trạng thái: thử nghiệm" src="https://img.shields.io/badge/status-experimental-f5d06f">
  <img alt="Nền Arch Linux" src="https://img.shields.io/badge/base-Arch%20Linux-1793d1?logo=archlinux&logoColor=white">
  <img alt="Desktop Hyprland" src="https://img.shields.io/badge/desktop-Hyprland-58e1ff">
</p>

**SenOS** là hệ điều hành cho PC và laptop: nền **Arch Linux**, desktop **Hyprland** thiết kế riêng
và **Android chạy trong Waydroid** để mở ứng dụng APK, XAPK, APKS, APKM.

[Cài đặt](docs/INSTALL.md) · [Tạo ISO](docs/BUILD.md) · [Android](docs/ANDROID.md) ·
[Tối ưu](docs/PERFORMANCE.md) · [Phím tắt](docs/KEYBINDINGS.md) · [Kiểm thử](docs/TESTING.md)

> **Trạng thái: bản 0.3.2, thử nghiệm.** Mã nguồn có kiểm thử tự động, nhưng **ISO chưa từng
> được tạo và khởi động thử**, việc cài lên ổ thật và chạy Android thật cũng chưa được thử.
> Hãy tạo ISO bằng GitHub Actions và thử trong máy ảo trước khi cài lên máy có dữ liệu.
> Chi tiết: [docs/TESTING.md](docs/TESTING.md).

## Có gì trong SenOS

| Phần | Nội dung |
| --- | --- |
| Desktop | Hyprland cấu hình bằng Lua, thanh trạng thái, dock, thông báo, màn hình khóa, hình nền hoa sen |
| Trình cài đặt | Ứng dụng đồ họa và dòng lệnh, phải gõ câu xác nhận trước khi xóa ổ đĩa |
| Android | Waydroid, tự tải ở nền sau lần khởi động đầu, mở CH Play, cửa sổ cài gói APK, XAPK, APKS, APKM |
| Arch Linux | `pacman` và kho gói Arch như bình thường, nhân `linux-zen` |
| Tối ưu | Chế độ tự đổi theo máy và pin, zram, tinh chỉnh tham khảo CachyOS, kho CachyOS tùy chọn |
| Phần cứng | Wi-Fi, dây mạng, Bluetooth, âm thanh PipeWire, touchpad, tay cầm, driver Intel, AMD, NVIDIA |
| Nhận diện | `fastfetch` và `neofetch` với logo SenOS, terminal Kitty cùng bảng màu |
| Tiếng Việt | Bộ gõ Unikey (fcitx5), giao diện công cụ SenOS bằng tiếng Việt |

## Giao diện trình cài đặt

| Kiểm tra máy | Xác nhận xóa ổ đĩa |
| --- | --- |
| ![Kiểm tra máy](docs/images/installer-1-checks.png) | ![Xác nhận](docs/images/installer-4-confirm.png) |

| Đang cài | Cài gói Android |
| --- | --- |
| ![Tiến trình](docs/images/installer-5-progress.png) | ![Cài gói](docs/images/package-1-confirm.png) |

## Đưa dự án lên GitHub

Nên dùng Git hoặc GitHub Desktop. Kéo thả trên trang web giới hạn 100 tệp mỗi lần và dễ bỏ sót
thư mục ẩn `.github`.

```bash
unzip SenOS-0.3.2.zip
cd SenOS
git init
git add -A
git commit -m "SenOS 0.3.2"
git branch -M main
git remote add origin https://github.com/archclientdev/SenOS.git
git push -u origin main
```

Repo `archclientdev/SenOS` phải trống (không chọn thêm README hay giấy phép khi tạo).
Sau khi đẩy mã, đặt mô tả, chủ đề và ảnh xem trước cho kho: [docs/GITHUB.md](docs/GITHUB.md).

## Đưa ISO vào Releases

Đẩy một thẻ bắt đầu bằng `v`. GitHub Actions dựng ISO rồi tự đính tệp `.iso` và `.sha256` vào mục
**Releases** (khoảng 20 đến 40 phút):

```bash
git tag v0.3.2
git push origin v0.3.2
```

Lần dựng đầu chưa từng chạy thật nên có thể lỗi. Khi đó mở lần chạy bị đỏ trong tab **Actions**,
chép phần log báo lỗi gửi cho người hỗ trợ để sửa.

## Tạo tệp ISO

Trên GitHub: tab **Actions**, chọn **Tạo ISO**, bấm **Run workflow**, đợi xong rồi tải mục
`senos-iso`. Trên máy Arch Linux:

```bash
sudo pacman -S --needed archiso grub python
sudo bash scripts/build-iso.sh
```

Cách ghi USB và cài đặt: [docs/INSTALL.md](docs/INSTALL.md).

## Xem thử trình cài đặt (không đụng vào ổ đĩa)

Cần Linux, Python 3.12 trở lên và Chromium:

```bash
make demo
```

## Yêu cầu máy

- CPU x86_64, khởi động **UEFI**, tắt **Secure Boot**
- RAM từ 4 GB (tối thiểu 2 GB), ổ đĩa từ 32 GB
- Có Internet khi cài (gói được tải từ kho Arch)

## Giới hạn cần biết

- Trình cài đặt **xóa toàn bộ ổ đĩa được chọn**. Chưa hỗ trợ cài song song với Windows.
- Android chạy trong Waydroid, không phải điện thoại: không có SIM, một số ứng dụng ngân hàng
  hoặc game chống gian lận sẽ từ chối chạy, ứng dụng chỉ có mã ARM cần lớp dịch riêng.
- Dịch vụ Google không đi kèm ISO. Bạn tự tải khi thiết lập và đăng ký thiết bị với Google.
- Waydroid chưa tăng tốc đồ họa được trên driver NVIDIA.

## Tài liệu

[Cài đặt](docs/INSTALL.md) · [Tạo ISO](docs/BUILD.md) · [Android](docs/ANDROID.md) ·
[Tối ưu](docs/PERFORMANCE.md) ·
[Phần cứng](docs/HARDWARE.md) · [Phím tắt](docs/KEYBINDINGS.md) ·
[Kiến trúc](docs/ARCHITECTURE.md) · [Kiểm thử](docs/TESTING.md) · [Lộ trình](docs/ROADMAP.md) ·
[Quản lý kho GitHub](docs/GITHUB.md) · [Quy tắc ứng xử](CODE_OF_CONDUCT.md) ·
[Đóng góp](CONTRIBUTING.md) · [Bảo mật](SECURITY.md) · [Thay đổi](CHANGELOG.md)

## Giấy phép và ghi công

SenOS phát hành theo [GPL-3.0-or-later](LICENSE). Dự án đứng trên công sức của Arch Linux và
archiso, Hyprland, Waybar, SwayNotificationCenter, fuzzel, kitty, Waydroid, LineageOS, CachyOS
(nguồn tham khảo tinh chỉnh) và nhiều dự án khác. SenOS không liên kết với Arch Linux hay Google. Android, Google Play và CH Play là
nhãn hiệu của Google.

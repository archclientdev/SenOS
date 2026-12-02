# Nhật ký thay đổi

## 0.3.2

Chỉ sửa phần trình bày kho GitHub, không đổi hành vi của hệ điều hành.

- README mới: ảnh banner, huy hiệu, địa chỉ kho `archclientdev/SenOS`.
- `assets/social-preview.png` (1280x640) làm ảnh xem trước khi chia sẻ link.
- `scripts/setup-github.sh` đặt mô tả, 20 chủ đề và vài cài đặt kho bằng `gh`; hướng dẫn trong
  `docs/GITHUB.md`.
- Thêm `.github/dependabot.yml`, `CODEOWNERS`, mẫu đề xuất tính năng, `CODE_OF_CONDUCT.md`.

## 0.3.1

- Đẩy thẻ `v*` thì workflow **Tạo ISO** tự đính ISO và `.sha256` vào Releases (bản thử nghiệm).
  ISO từ 2 GiB trở lên được chia phần. Workflow này chưa từng chạy thật.

## 0.3.0

Android liền với desktop. Chưa được thử trên máy thật.

- Android tự được tải và chuẩn bị ở nền sau lần khởi động đầu (dịch vụ
  `senos-android-provision`), thử lại khi mất mạng, không cần gõ lệnh `setup`.
- Bấm Android hoặc CH Play khi chưa xong: hiện thông báo nói rõ đang ở bước nào thay cho cửa sổ
  terminal.
- `senos-android autostart`: khi đăng nhập, đợi tải xong rồi báo; máy từ 8 GB RAM và không dùng pin
  thì khởi động sẵn Android. Tắt bằng `senos-android keep-ready off`.
- `senos-android register` (mục **Đăng ký CH Play**): hỏi mật khẩu bằng cửa sổ, chép Android ID và
  mở trang đăng ký của Google.

## 0.2.0

Tối ưu hiệu năng. Chưa được đo hay thử trên máy thật.

- Chế độ SenOS (`senos-mode`): Tự động, Đẹp, Nhẹ, Tiết kiệm pin, Chơi game. Chỉnh hiệu ứng
  Hyprland và chế độ điện, tự đổi khi cắm hoặc rút sạc.
- `senos-game`: giữ chế độ hiệu năng trong lúc game chạy.
- `senos-optimize`: xem trạng thái, chọn bộ lập lịch sched-ext, bật hoặc gỡ kho và nhân CachyOS.
- Tinh chỉnh máy đã cài, tham khảo CachyOS: zram bằng RAM, tắt zswap, bộ nhớ, ghi đĩa, tắt máy
  nhanh, `ntsync`, và MGLRU chống đơ.

## 0.1.0

Bản đầu tiên, thử nghiệm.

- Desktop Hyprland (cấu hình Lua): thanh trạng thái, dock, thông báo, khóa màn hình, hình nền.
- Trình cài đặt đồ họa và dòng lệnh cho máy UEFI, ext4 hoặc Btrfs, bắt buộc gõ câu xác nhận.
- `senos-pkg`: xem và cài APK, XAPK, APKS, APKM vào Waydroid.
- `senos-android`: thiết lập Android, CH Play, đăng ký thiết bị, chẩn đoán.
- Logo fastfetch, hình nền và biểu tượng riêng.
- Dựng ISO từ profile `releng` của archiso, có GitHub Actions.

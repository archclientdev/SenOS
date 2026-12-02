# Kiến trúc

```text
src/senos/
  common/      chạy lệnh không qua shell, đọc phần cứng
  installer/   ổ đĩa → cấu hình → kế hoạch → bộ máy thực thi; giao diện CLI và web
  pkg/         đọc APK/XAPK, cài vào Waydroid
  android/     điều khiển Waydroid và adb, tự chuẩn bị Android ở nền (provision, background)
  mode/        chế độ SenOS: chọn theo máy và pin, áp vào Hyprland và nguồn điện
  optimize/    trạng thái hiệu năng, sched-ext, kho và nhân CachyOS tùy chọn
  webui/       máy chủ cục bộ và cửa sổ Chromium dùng chung
rootfs/
  common/      tệp cho cả USB và máy đã cài
  live/        chỉ cho USB
  installed/   chỉ cho máy đã cài
packages/      danh sách gói
scripts/       dựng ISO, vẽ hình, kiểm tra
tests/         kiểm thử
```

## Trình cài đặt

- `disks.py` là nơi duy nhất quyết định ổ nào được xóa: không phải USB cài đặt, không đang gắn,
  không thuộc LVM/RAID/mã hóa đang mở, từ 32 GB.
- `plan.py` biến lựa chọn thành danh sách hành động. Xem trước và cài thật dùng chung kế hoạch.
- `service.py` bắt buộc: đã xem tóm tắt đúng ổ đó, gõ đúng câu xác nhận, qua kiểm tra máy, không
  có trình cài đặt khác đang chạy.
- `VerifyDisk` đọc lại ổ ngay trước lệnh xóa đầu tiên (đường dẫn, dung lượng, số seri).
- `engine.py` chạy hành động, báo tiến độ, che mật khẩu, gỡ phân vùng khi lỗi.
- Hệ thống mới được cài bằng `pacstrap` từ kho Arch, sau đó chép tệp SenOS theo `manifest.json`.

## Giao diện

Ứng dụng đồ họa là máy chủ HTTP nhỏ bằng thư viện chuẩn, mở trong cửa sổ Chromium. Khi cài đặt,
máy chủ chạy bằng root còn trình duyệt chạy bằng người dùng thường. Xem [SECURITY.md](../SECURITY.md).

## Desktop và cập nhật

Cấu hình SenOS nằm trong `/usr/share/senos`, người dùng ghi đè trong `~/.config`. Hook pacman
`90-senos-system.hook` áp lại nhận diện khi gói `filesystem` được cập nhật.

## Bảng màu "đầm sen lúc bình minh"

| Tên | Mã | Dùng cho |
| --- | --- | --- |
| Nước sâu | `#08262a` | nền thanh, terminal |
| Mặt đầm | `#0d3236` | nền ứng dụng |
| Cánh sen | `#f891b4` | điểm nhấn |
| Nhụy | `#f5d06f` | không gian đang chọn |
| Lá | `#74cf9d` | trạng thái tốt |
| Sương | `#edf8f4` | chữ |

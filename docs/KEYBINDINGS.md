# Phím tắt

Trên máy, bấm **Super + /** để xem bảng này. Super là phím Windows.

| Phím | Tác dụng |
| --- | --- |
| Super + Enter | Mở terminal |
| Super + Space | Mở danh sách ứng dụng |
| Super + E | Trình quản lý tệp |
| Super + B | Trình duyệt web |
| Super + A | Mở Android |
| Super + G | Mở CH Play |
| Super + I | Cài SenOS (chỉ trên USB) |
| Super + Q | Đóng cửa sổ |
| Super + F | Toàn màn hình |
| Super + V | Cửa sổ nổi hoặc chia ô |
| Super + P | Giữ tỉ lệ cửa sổ (pseudo) |
| Super + J | Đổi hướng chia ô |
| Super + mũi tên | Chuyển cửa sổ đang chọn |
| Super + Shift + mũi tên | Di chuyển cửa sổ |
| Super + 1..0 | Đổi không gian làm việc |
| Super + Shift + 1..0 | Đưa cửa sổ sang không gian khác |
| Super + S | Ngăn kéo ẩn |
| Super + Shift + S | Cất cửa sổ vào ngăn kéo |
| Super + chuột trái | Kéo cửa sổ |
| Super + chuột phải | Đổi kích thước cửa sổ |
| Super + N | Bảng thông báo và cài đặt nhanh |
| Super + C | Lịch sử sao chép |
| Super + O | Chọn chế độ: Đẹp, Nhẹ, Tiết kiệm pin, Chơi game |
| Super + Shift + G | Bật hoặc tắt chế độ Chơi game |
| Super + L | Khóa màn hình |
| Super + X | Menu nguồn |
| Super + Shift + M | Thoát desktop |
| Print | Chụp toàn màn hình |
| Shift + Print | Chụp một vùng |
| Alt + Tab | Chuyển cửa sổ |
| Vuốt 3 ngón ngang | Đổi không gian làm việc |

## Tùy chỉnh

Thêm vào `~/.config/hypr/hyprland.lua`, phía sau dòng `require`:

```lua
hl.bind("SUPER + T", hl.dsp.exec_cmd("mousepad"))
```

Muốn đổi thanh trạng thái, màn hình khóa hay menu, chép tệp từ `/usr/share/senos/` vào thư
mục tương ứng trong `~/.config/` rồi sửa bản chép.

# Đóng góp cho SenOS

## Chuẩn bị

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
playwright install chromium     # chỉ cần cho make ui
make check                      # ruff, mypy, pytest
```

Kiểm tra cấu hình Hyprland cần thư viện Lua 5.4 (Ubuntu: `liblua5.4-0`, Arch: `lua`).

## Quy ước

- Công cụ hệ thống chỉ dùng thư viện chuẩn của Python, kiểu dữ liệu đầy đủ (`mypy --strict`).
- Không bao giờ ghép lệnh thành chuỗi shell. Mọi lệnh đi qua `senos.common.runner.Runner`.
- Không đặt tệp vào đường dẫn thuộc một gói Arch. Đặt trong `/usr/share/senos` và dùng script bọc.
- Tệp cần quyền chạy phải khai trong `rootfs/permissions.list`.
- Thay đổi hành vi cần có kiểm thử. Thay đổi trình cài đặt cần thử thêm trong máy ảo.
- Chữ trong giao diện: tiếng Việt, ngắn, nói rõ chuyện gì xảy ra và cần làm gì.

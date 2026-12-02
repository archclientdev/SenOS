# Cài đặt SenOS

> Trình cài đặt **xóa toàn bộ ổ đĩa bạn chọn**. Hãy sao lưu trước. Bản 0.3.2 chưa được thử trên
> máy thật, nên hãy thử trong máy ảo hoặc máy không có dữ liệu quan trọng.

## 1. Ghi USB (từ 8 GB)

Tạo hoặc tải ISO theo [BUILD.md](BUILD.md), kiểm tra bằng `sha256sum -c senos-*.sha256`.

- Windows: Rufus (chọn chế độ **DD Image**) hoặc balenaEtcher.
- Linux: `sudo dd if=senos-0.3.2-x86_64.iso of=/dev/sdX bs=4M status=progress oflag=sync`
  (thay `sdX` bằng đúng ổ USB, kiểm tra bằng `lsblk`).

## 2. Chỉnh BIOS

Tắt **Secure Boot**, dùng chế độ **UEFI** (tắt CSM/Legacy), chọn khởi động từ USB.

## 3. Trên USB

USB tự đăng nhập, mở desktop và trình cài đặt. Nối Wi-Fi bằng biểu tượng mạng trên thanh trên
hoặc lệnh `nmtui`. Tài khoản USB là `sen` / `sen`.

## 4. Cài bằng ứng dụng

1. **Kiểm tra máy**: quyền, UEFI, bộ nhớ, mạng, ổ đĩa, pin.
2. **Chọn ổ đĩa**: ổ đang dùng và USB cài đặt bị khóa.
3. **Tài khoản**: tên đăng nhập, mật khẩu, ngôn ngữ, múi giờ, hệ thống tệp.
4. **Xác nhận**: xem phân vùng sẽ bị xóa, gõ đúng câu như `CAI SENOS nvme0n1`.
5. Đợi tải và cài, rồi bấm khởi động lại và rút USB.

## Cài bằng dòng lệnh

```bash
sudo senos-install              # hỏi từng bước, cũng phải gõ câu xác nhận
sudo senos-install list-disks   # chỉ xem danh sách ổ
senos-install --demo            # xem thử, không thay đổi gì
```

Nếu desktop không mở (thường do máy ảo thiếu 3D), bạn vẫn cài được bằng dòng lệnh.

## Ổ đĩa sau khi cài

| Phân vùng | Dung lượng | Định dạng |
| --- | --- | --- |
| Khởi động (`/boot`) | 1 GB | FAT32 |
| Hệ thống (`/`) | phần còn lại | ext4, hoặc Btrfs với `@`, `@home`, `@log`, `@pkg` |

Không tạo phân vùng swap, SenOS dùng zram (nén trong RAM). Tài khoản root bị khóa, dùng `sudo`.

## Khi cài lỗi

Nhật ký ở `/var/log/senos-install.log` trên USB. Sửa nguyên nhân (thường là mạng), mở lại trình
cài đặt và thử lại.

## Cập nhật

```bash
sudo pacman -Syu
```

Gói Arch được cập nhật bình thường. Các tệp giao diện của SenOS chưa có kênh cập nhật riêng.

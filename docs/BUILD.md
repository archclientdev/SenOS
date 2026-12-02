# Tạo tệp ISO

## Bằng GitHub Actions

1. Đưa mã nguồn lên GitHub.
2. Tab **Actions** → **Tạo ISO** → **Run workflow**.
3. Khi xong, tải mục **senos-iso** ở cuối trang của lần chạy. Bên trong có tệp `.iso` và `.sha256`.

Đẩy thẻ bắt đầu bằng `v` (ví dụ `git tag v0.3.2 && git push origin v0.3.2`) cũng tạo ISO và tự đính
vào mục **Releases** (đánh dấu bản thử nghiệm). ISO từ 2 GiB trở lên được chia thành nhiều phần vì
GitHub giới hạn mỗi tệp 2 GiB; ghép lại bằng `cat senos-*.iso.part* > senos.iso`.

## Trên Arch Linux

```bash
sudo pacman -S --needed archiso grub python
sudo bash scripts/build-iso.sh
```

Kết quả nằm ở `out/`. Cần khoảng 20 GB trống và mạng. Thêm `--prepare-only` để chỉ dựng
profile vào `build/profile` mà không cần root.

## Thử trong máy ảo (QEMU)

Hyprland cần tăng tốc 3D, vì vậy dùng `virtio-vga-gl`. Cần các gói `qemu-full` và `edk2-ovmf`.

```bash
qemu-img create -f qcow2 senos-test.qcow2 64G
cp /usr/share/edk2/x64/OVMF_VARS.4m.fd vars.fd
qemu-system-x86_64 -enable-kvm -cpu host -smp 4 -m 6G \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/edk2/x64/OVMF_CODE.4m.fd \
  -drive if=pflash,format=raw,file=vars.fd \
  -device virtio-vga-gl -display gtk,gl=on \
  -drive file=senos-test.qcow2,if=virtio \
  -cdrom out/senos-0.3.2-x86_64.iso \
  -nic user,model=virtio-net-pci
```

## ISO được dựng thế nào

`scripts/assemble_profile.py` chép profile `releng` của gói archiso, rồi:

1. Chép `rootfs/common` và `rootfs/live` vào hệ thống USB, `src/senos` vào `/usr/lib/senos`.
2. Cất `rootfs/installed` để trình cài đặt chép sang máy đích, ghi `manifest.json`.
3. Gộp danh sách gói trong `packages/`.
4. Thêm tên ISO và quyền tệp vào `profiledef.sh`.
5. Bật NetworkManager và Bluetooth, tắt iwd, systemd-networkd, sshd và cloud-init.

USB khởi động bằng nhân `linux` của archiso. Máy sau khi cài dùng `linux-zen`.

## Khi build lỗi

- `exists in filesystem`: một tệp trong `rootfs/` trùng với tệp của gói Arch. Chạy
  `python3 scripts/check_arch_packages.py` trên Arch để tìm.
- `target not found`: một gói đã đổi tên. Sửa trong `packages/`.
- Còn thư mục `build/work` từ lần trước: script tự xóa nếu không còn gì đang gắn bên trong.

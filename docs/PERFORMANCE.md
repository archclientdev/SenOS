# Tối ưu trong SenOS

Chưa có số đo hiệu năng nào của SenOS. Các giá trị dưới đây lấy từ tài liệu và cấu hình đã được
công bố, nhưng **chưa được thử trên máy chạy SenOS**.

## Chế độ SenOS

Một công tắc chỉnh cùng lúc hiệu ứng desktop và chế độ điện của CPU.

| Chế độ | Desktop | CPU | Khi **Tự động** chọn |
| --- | --- | --- | --- |
| Đẹp | Kính mờ, đổ bóng, chuyển động đầy đủ | Cân bằng | Đủ RAM, đang cắm điện hoặc máy bàn |
| Nhẹ | Bỏ kính mờ và đổ bóng | Cân bằng | RAM dưới 4,5 GB, máy ảo, hoặc đang dùng pin |
| Tiết kiệm pin | Tắt hiệu ứng và chuyển động | Tiết kiệm | Đang dùng pin và còn từ 30% trở xuống |
| Chơi game | Tắt hiệu ứng, bỏ khoảng hở, bật VRR khi toàn màn hình | Hiệu năng | Chỉ khi bạn chọn |

Mặc định là Tự động: cắm hoặc rút sạc là đổi, không chạy vòng lặp hỏi pin liên tục.

- **Super + O** hoặc bấm biểu tượng trên thanh trạng thái: chọn chế độ.
- **Super + Shift + G** hoặc bấm chuột phải vào biểu tượng: bật, tắt Chơi game.
- Dòng lệnh: `senos-mode status`, `senos-mode set game`, `senos-mode set auto`.

Chế độ bạn chọn được giữ lại sau khi khởi động lại. Thiết lập Hyprland của riêng bạn trong
`~/.config/hypr/hyprland.lua`, đặt sau dòng `require`, được ưu tiên hơn chế độ. Máy không có hồ sơ
điện "performance" sẽ dùng "balanced".

## Chạy game ở hiệu năng cao

`senos-game <lệnh>` giữ CPU ở chế độ hiệu năng trong lúc chương trình chạy rồi tự trả lại.
Trong Steam, đặt tùy chọn khởi chạy là `senos-game %command%`.

## Tinh chỉnh sẵn trên máy đã cài

Các tệp nằm trong `rootfs/installed/etc/`. Muốn đổi, tạo tệp cùng loại trong `/etc` có tên xếp
sau (ví dụ `/etc/sysctl.d/99-cua-toi.conf`).

| Phần | Thiết lập | Tác dụng mong đợi | Tham khảo |
| --- | --- | --- | --- |
| zram | Bằng dung lượng RAM, nén zstd | Chứa được nhiều chương trình hơn | CachyOS |
| zswap | Tắt (tham số nhân) | Không nén hai lần | ArchWiki |
| Tráo đổi | `swappiness=150`, `page-cluster=0` | Hợp với zram | CachyOS, ArchWiki |
| Vùng đệm bộ nhớ | `watermark_scale_factor=125`, tắt `watermark_boost` | Ít khựng khi thiếu RAM | ArchWiki |
| Chống đơ | MGLRU `min_ttl_ms=1000` | Đóng bớt chương trình thay vì đơ cả máy | Tài liệu nhân Linux |
| Trang nhớ lớn | `defer+madvise`, `max_ptes_none=409` | Ít khựng, ít phình bộ nhớ | CachyOS |
| Ghi đĩa | `dirty_bytes` 256 MB, nền 64 MB | Chép tệp lớn không làm máy đứng | CachyOS |
| Bộ lập lịch ổ đĩa | NVMe: none, SSD: mq-deadline, ổ cơ: bfq | Hợp từng loại ổ | CachyOS |
| Btrfs | Nén `zstd:1`, `noatime` | Tiết kiệm chỗ, bớt ghi | |
| Khởi động, tắt máy | Chờ dịch vụ dừng tối đa 10 giây, tắt watchdog | Tắt máy nhanh hơn | CachyOS |
| Game Windows | Nạp `ntsync` | Đồng bộ nhanh hơn cho Wine, Proton đời mới | CachyOS |
| AMD đời cũ | GCN 1, 2 dùng `amdgpu` | Có Vulkan đầy đủ hơn | CachyOS |
| Nhật ký, tệp sự cố | Tối đa 200 MB, xóa tệp sự cố sau 3 ngày | Đỡ tốn ổ đĩa | CachyOS |
| Biên dịch gói | Dùng mọi nhân CPU | Cài gói AUR nhanh hơn | ArchWiki |

## Tùy chọn: kho và nhân CachyOS

SenOS **không bật sẵn**. Kho của CachyOS chứa gói biên dịch riêng cho CPU đời mới (x86-64-v3, v4,
Zen 4 trở lên) và nhân `linux-cachyos` với bộ lập lịch BORE. Mức tăng tốc là
[công bố của CachyOS](https://wiki.cachyos.org/cachyos_repositories/why_cachyos_repo), SenOS chưa
đo lại.

```bash
senos-optimize status                     # xem mức CPU và trạng thái hiện tại
sudo senos-optimize cachyos enable        # thêm kho và cài nhân CachyOS
sudo senos-optimize cachyos enable --no-kernel
sudo senos-optimize cachyos disable       # trở về như cũ
```

Điều cần biết trước khi bật:

- Lệnh tải và chạy
  [script chính thức của CachyOS](https://wiki.cachyos.org/cachyos_repositories/how_to_add_cachyos_repo/)
  bằng quyền root. Bạn đang tin tưởng CachyOS như tin tưởng gói của họ.
- Script thêm khóa ký, kho mới, thay `pacman` bằng bản của CachyOS và cập nhật cả hệ thống.
  Hãy sao lưu trước.
- Nhân `linux-zen` vẫn còn trong menu khởi động (mục **SenOS**). Nếu nhân mới lỗi, chẳng hạn
  driver NVIDIA không dựng được, hãy chọn mục đó.
- Phải gõ đúng `THEM CACHYOS` (hoặc `GO CACHYOS` khi gỡ). Không chạy được trên USB.

## Tùy chọn: bộ lập lịch sched-ext

```bash
senos-optimize scheduler list
sudo senos-optimize scheduler lavd        # hoặc bpfland, flash
sudo senos-optimize scheduler off         # về bộ lập lịch của nhân
```

Dùng gói `scx-scheds` và `scx-tools` của Arch, chạy được trên `linux-zen`, không cần kho CachyOS.

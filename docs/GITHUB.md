# Quản lý kho GitHub

Dành cho người duy trì kho `archclientdev/SenOS`. Những gì GitHub chỉ lưu ở phía máy chủ (mô tả,
chủ đề, ảnh xem trước) không nằm trong mã nguồn, nên đặt bằng một lệnh hoặc bằng tay.

## Đặt mô tả và chủ đề (topics)

```bash
gh auth login                      # một lần, tài khoản có quyền quản trị kho
bash scripts/setup-github.sh       # hoặc: bash scripts/setup-github.sh chủ/kho
```

Script đặt mô tả, 20 chủ đề, tắt wiki và projects (chưa dùng), bật xóa nhánh sau khi gộp pull
request và bật **báo lỗ hổng riêng tư** mà [SECURITY.md](../SECURITY.md) nhắc tới. Chạy lại nhiều
lần không sao. Nếu không dùng `gh`, vào trang kho, bấm bánh răng cạnh **About** rồi dán:

- Mô tả: `Hệ điều hành nền Arch Linux, desktop Hyprland và Android (Waydroid) để mở APK, XAPK. Bản thử nghiệm.`
- Chủ đề: `arch-linux` `archiso` `hyprland` `wayland` `waybar` `waydroid` `android` `apk`
  `linux-distribution` `linux-desktop` `operating-system` `iso` `installer` `vietnamese` `vietnam`
  `performance` `zram` `linux-zen` `fcitx5` `python`

## Ảnh xem trước khi chia sẻ

GitHub không cho đặt ảnh này bằng API. Vào **Settings → General → Social preview → Upload an
image** và chọn [assets/social-preview.png](../assets/social-preview.png) (1280×640). Ảnh này hiện
khi dán link kho lên Facebook, Zalo, Discord, Telegram.

## Tạo bản phát hành có ISO

```bash
git tag v0.3.2
git push origin v0.3.2
```

Workflow **Tạo ISO** dựng ISO rồi tạo bản phát hành đánh dấu *pre-release* kèm tệp `.iso` và
`.sha256`. Workflow tự xin quyền `contents: write` cho riêng bước này. Nếu tổ chức chủ kho khóa
quyền của `GITHUB_TOKEN` ở mức chỉ đọc, bật lại ở **Settings → Actions → General → Workflow
permissions**.

Lần chạy đầu của GitHub Actions trên kho mới có thể cần bấm **Enable** ở tab **Actions**.

## Có trong kho

| Tệp | Việc |
| --- | --- |
| `.github/workflows/ci.yml` | Chạy kiểm thử trên Python 3.12, 3.13, 3.14 cho mỗi lần đẩy mã |
| `.github/workflows/build-iso.yml` | Tạo ISO, đính vào Releases khi đẩy thẻ `v*` |
| `.github/dependabot.yml` | Mỗi tháng đề xuất nâng phiên bản GitHub Actions và gói Python |
| `.github/CODEOWNERS` | Mọi thay đổi cần người duy trì xem |
| `.github/ISSUE_TEMPLATE/` | Mẫu báo lỗi, đề xuất tính năng, đường báo lỗ hổng riêng |
| `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SECURITY.md` | Quy tắc cho người đóng góp |

## Chưa làm, cần bạn quyết

- Bảo vệ nhánh `main` (Settings → Branches): bắt buộc CI xanh trước khi gộp. Chỉ nên bật sau khi
  CI đã chạy xanh ít nhất một lần.
- Bật **Discussions** nếu muốn có chỗ hỏi đáp tách khỏi issue.

#!/usr/bin/env bash
# Đặt mô tả, chủ đề (topics) và vài cài đặt cho kho GitHub của SenOS.
# Cần: gh (https://cli.github.com) đã đăng nhập bằng `gh auth login` với quyền quản trị kho.
#
#   bash scripts/setup-github.sh [chủ/kho]
#
# Ảnh xem trước khi chia sẻ (assets/social-preview.png) GitHub không cho đặt bằng API: vào
# Settings -> General -> Social preview -> Upload an image.
set -euo pipefail

repo="${1:-archclientdev/SenOS}"
description="Hệ điều hành nền Arch Linux, desktop Hyprland và Android (Waydroid) để mở APK, XAPK. Bản thử nghiệm."
topics=(
  arch-linux archiso hyprland wayland waybar waydroid android apk
  linux-distribution linux-desktop operating-system iso installer
  vietnamese vietnam performance zram linux-zen fcitx5 python
)

if ! command -v gh >/dev/null 2>&1; then
  echo "Chưa cài gh. Xem https://cli.github.com" >&2
  exit 1
fi
if ! gh auth status >/dev/null 2>&1; then
  echo "gh chưa đăng nhập. Chạy: gh auth login" >&2
  exit 1
fi

topic_args=()
for topic in "${topics[@]}"; do
  topic_args+=(--add-topic "$topic")
done

gh repo edit "$repo" \
  --description "$description" \
  --enable-issues \
  --enable-wiki=false \
  --enable-projects=false \
  --delete-branch-on-merge \
  "${topic_args[@]}"

# Cho phép người dùng báo lỗ hổng riêng tư (SECURITY.md nhắc tới mục này).
gh api --method PUT "repos/$repo/private-vulnerability-reporting" >/dev/null \
  || echo "Không bật được báo lỗ hổng riêng tư (cần quyền quản trị). Bật tay trong Settings -> Security." >&2

echo "Xong. Xem kết quả: https://github.com/$repo"
echo "Còn một bước làm tay: tải assets/social-preview.png lên Settings -> General -> Social preview."

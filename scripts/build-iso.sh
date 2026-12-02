#!/usr/bin/env bash
# Tạo tệp ISO của SenOS. Cần Arch Linux, quyền root và gói "archiso".
#   sudo bash scripts/build-iso.sh             tạo out/senos-<phiên bản>-x86_64.iso
#   bash scripts/build-iso.sh --prepare-only   chỉ dựng profile để kiểm tra
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
releng=/usr/share/archiso/configs/releng
profile="$root/build/profile"
work="$root/build/work"
out="$root/out"
prepare_only=0

die() {
    echo "Lỗi: $*" >&2
    exit 1
}

usage() {
    cat <<USAGE
Dùng: $0 [tùy chọn]
  --prepare-only    chỉ dựng profile, không gọi mkarchiso
  --releng DIR      profile releng của archiso (mặc định $releng)
  --work DIR        thư mục làm việc (mặc định $work)
  --out DIR         nơi lưu tệp ISO (mặc định $out)
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --prepare-only)
            prepare_only=1
            shift
            ;;
        --releng | --work | --out)
            [[ $# -ge 2 ]] || die "$1 cần một thư mục"
            case "$1" in
                --releng) releng=$2 ;;
                --work) work=$2 ;;
                --out) out=$2 ;;
            esac
            shift 2
            ;;
        -h | --help)
            usage
            exit 0
            ;;
        *) die "Không hiểu tùy chọn: $1" ;;
    esac
done

[[ -d $releng ]] || die "Không tìm thấy $releng. Hãy cài: sudo pacman -S archiso"

if ((!prepare_only)); then
    ((EUID == 0)) || die "mkarchiso cần quyền root. Hãy chạy bằng sudo"
    command -v mkarchiso >/dev/null || die "Thiếu mkarchiso. Hãy cài: sudo pacman -S archiso"
fi

python3 "$root/scripts/assemble_profile.py" --releng "$releng" --out "$profile"

if ((prepare_only)); then
    exit 0
fi

work=$(realpath -m -- "$work")
out=$(realpath -m -- "$out")

# mkarchiso bỏ qua các bước đã làm, nên thư mục làm việc cũ phải được xóa.
# Chỉ xóa thư mục do chính script này tạo và không còn gì được gắn bên trong.
if [[ -e $work ]]; then
    [[ -d $work && (-f $work/.senos-work || -z $(ls -A -- "$work")) ]] ||
        die "$work đã có dữ liệu không do SenOS tạo, không xóa"
    if findmnt --raw --noheadings --output TARGET |
        awk -v prefix="$work/" 'index($0, prefix) == 1 { found = 1 } END { exit !found }'; then
        die "Vẫn còn phân vùng đang gắn trong $work. Hãy khởi động lại rồi thử lại"
    fi
    rm -rf --one-file-system -- "$work"
fi
mkdir -p -- "$work" "$out"
touch -- "$work/.senos-work"

mkarchiso -v -r -w "$work" -o "$out" "$profile"

version=$(<"$root/VERSION")
iso="senos-${version}-x86_64.iso"
[[ -f $out/$iso ]] || die "mkarchiso không tạo ra $iso"
(cd -- "$out" && sha256sum -- "$iso" >"$iso.sha256")
echo "Xong: $out/$iso"

# Bảo mật

## Báo lỗ hổng

Dùng mục **Security → Report a vulnerability** của kho GitHub (cần bật *Private vulnerability
reporting* trong phần cài đặt kho). Đừng đăng chi tiết khai thác trong issue công khai.

## Những điều SenOS cố gắng bảo đảm

- Phần cài đặt chạy bằng root chỉ nghe trên `127.0.0.1`, mỗi lần chạy có mã phiên ngẫu nhiên,
  kiểm tra `Host` và `Origin`, chỉ nhận JSON.
- Mã phiên đi qua tệp quyền `0600`, không nằm trên dòng lệnh.
- Mật khẩu chỉ truyền qua đầu vào chuẩn của `chpasswd` và được che trong nhật ký.
- Tệp APK và XAPK được coi là không đáng tin: giới hạn kích thước, kiểm tra tên gói, không dùng
  đường dẫn trong tệp nén.

## Điều cần biết

- USB chạy thử có tài khoản `sen` / `sen` dùng `sudo` không cần mật khẩu. SSH bị tắt.
- Chưa hỗ trợ Secure Boot và mã hóa ổ đĩa.
- Cài một ứng dụng Android nghĩa là bạn tin ứng dụng đó. SenOS không quét mã độc.

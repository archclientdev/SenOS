# Android trên SenOS

Android chạy trong [Waydroid](https://docs.waydro.id), dùng chung nhân Linux (`linux-zen` có
binder). Hình ảnh mặc định dựa trên Android 13.

## Lần đầu: SenOS tự lo

Cài SenOS với ô **Cài lớp Android** được chọn (mặc định), bạn **không phải gõ lệnh**:

1. Sau lần khởi động đầu, khi máy có mạng, dịch vụ `senos-android-provision` tải hình ảnh Android
   (khoảng 1 GB, kèm dịch vụ Google) ở nền. Mất mạng giữa chừng thì tự thử lại sau 5 phút.
2. Khi đăng nhập, desktop báo **Đang chuẩn bị Android**, rồi **Android đã sẵn sàng** khi xong.
3. Mở Android bằng nút trên dock hoặc **Super + A**, CH Play bằng **Super + G**. Bấm khi chưa xong
   thì hiện thông báo nói đang ở bước nào.

Xem tiến độ: `senos-android status`, `systemctl status senos-android-provision`. Máy từ 8 GB RAM
và không chạy bằng pin sẽ được khởi động sẵn Android lúc đăng nhập, nên mở ứng dụng nhanh hơn.
Không muốn vậy: `senos-android keep-ready off`.

Cách làm tay (máy cài không kèm Android, hoặc muốn bản không có Google):

```bash
sudo senos-android setup             # kèm dịch vụ Google (GAPPS)
sudo senos-android setup --vanilla   # không kèm Google
```

## CH Play

Google yêu cầu đăng ký thiết bị không được chứng nhận. Bấm **Đăng ký CH Play** trong menu ứng dụng
(hoặc `senos-android register`):

1. Mở Android một lần và đợi vài phút.
2. Nhập mật khẩu khi được hỏi. SenOS đọc Android ID, chép vào bộ nhớ tạm và mở
   <https://www.google.com/android/uncertified>.
3. Dán mã vào trang đó, đăng nhập Google.
4. Đợi một lúc, chạy `senos-android stop` rồi mở lại Android.

Cách tay: `sudo senos-android certify` in Android ID.

## Cài tệp APK, XAPK, APKS, APKM

Bấm đúp tệp trong trình quản lý tệp, hoặc:

```bash
senos-pkg info ung-dung.xapk      # xem thông tin, quyền, cảnh báo
senos-pkg install ung-dung.xapk
```

Gói nhiều phần hoặc có dữ liệu OBB cần ADB: trong Android vào **Cài đặt → Giới thiệu**, chạm 7
lần vào **Số bản dựng**, bật **Gỡ lỗi USB**, rồi bấm **Cho phép** khi được hỏi. APK đơn cài được
mà không cần ADB, nhưng SenOS chỉ báo thành công khi thấy ứng dụng thật sự xuất hiện.

Tệp `.apks` do bundletool tạo (có `toc.pb`) có thể không chọn được tự động; khi đó dùng bundletool.

## Ứng dụng chỉ có mã ARM

Máy x86 cần lớp dịch (libndk thường hợp CPU AMD, libhoudini thường hợp Intel). Đây là thành phần
độc quyền, SenOS không kèm. Cộng đồng có công cụ như `casualsnek/waydroid_script`; đó là phần
mềm bên thứ ba, hãy đọc kỹ và tự cân nhắc trước khi chạy.

## Tùy chọn và chẩn đoán

```bash
senos-android desktop-mode on   # mỗi ứng dụng một cửa sổ
senos-android status
senos-android apps
senos-android doctor
```

## Không làm được

- Không có SIM, gọi điện, SMS và nhiều cảm biến.
- Ứng dụng yêu cầu thiết bị được chứng nhận (Play Integrity) có thể từ chối chạy.
- Chưa tăng tốc đồ họa trên driver NVIDIA.

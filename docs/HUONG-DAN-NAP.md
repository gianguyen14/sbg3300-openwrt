# Hướng dẫn nạp OpenWrt cho SBG3300-N000

Bản này **chưa chạy thử trên máy thật**. Nó mới qua các test T0–T5 trên máy build.

## Chọn file

| Trang web đang mở | File nạp |
|---|---|
| Trang cứu máy của CFE (giữ reset lúc bật nguồn, địa chỉ `192.168.1.1`) | `sbg3300-openwrt-cfe.w` |
| Trang quản trị của firmware Zyxel gốc | `sbg3300-openwrt-tagged.bin` |
| OpenWrt đang chạy (System → Backup / Flash Firmware) | `sbg3300-openwrt-sysupgrade.bin` |

Mã `cferam.000` trong firmware gốc từ chối file kiểu tag (cả `.bin` gốc) với dòng
`Image is not a valid NAND flash image`. Nếu trang cứu máy từ chối file `.w`,
thử file `-tagged.bin`: các ảnh OpenWrt trước đây của máy này là kiểu tag.

## Trước khi nạp

1. Tạo file cứu máy từ firmware gốc: `python3 tools/pack.py recovery stock-recovery.w`.
   Để sẵn file này trên máy tính.
2. Máy có hai bank. Mỗi lần nạp qua CFE ghi vào bank **không** phải bank vừa chạy,
   nên lần nạp đầu còn giữ bản cũ. **Lần nạp thứ hai sẽ ghi đè bản cũ.**

## Nạp

1. Cắm máy tính vào cổng LAN, đặt IP tĩnh `192.168.1.100/24`.
2. Giữ reset, bật nguồn, giữ khoảng 5 giây.
3. Mở `http://192.168.1.1`, tải file lên, chờ ít nhất 3 phút, không rút điện.
4. Vào lại `http://192.168.1.1`. Tài khoản `root`, chưa có mật khẩu: đặt ngay.
5. Nếu LAN không lên: SSH và web đều bị chặn ở WAN theo mặc định, nên hãy
   nạp `stock-recovery.w` bằng trang CFE.

## Gửi lại kết quả (T6)

```sh
dmesg | grep -iE 'b53|switch|hsspi|bcma|b43|nand|ubi|wfi|cferam' > /tmp/t6.txt
cat /proc/mtd >> /tmp/t6.txt; ip link >> /tmp/t6.txt; wifi status >> /tmp/t6.txt
```

Xóa địa chỉ MAC trước khi đăng công khai.

## Cổng và LED

- DSL (cáp đồng) không được hỗ trợ.
- Tên `lan1`–`lan4` có thể ngược thứ tự so với chữ in trên vỏ; màu LED là suy đoán.
- Wi-Fi 2,4 GHz dùng driver `b43`, chỉ có tốc độ chuẩn g (tối đa 54 Mbps) và mặc định tắt.

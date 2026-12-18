# Hướng dẫn nạp OpenWrt cho SBG3300-N000

Bản này đã boot trên một máy thật. Wi-Fi có bản vá mới nhưng chưa thử trên máy; các cổng còn
đang kiểm tra.

## Chọn file

| Đang ở đâu | File nạp |
|---|---|
| Trang trắng chỉ có nút chọn file (giữ reset lúc bật nguồn) | `sbg3300-openwrt-recovery.bin` |
| OpenWrt đang chạy (System → Backup / Flash Firmware) | `sbg3300-openwrt-sysupgrade.bin` |
| Muốn quay về firmware Zyxel, từ trang trắng | `V1.01(AADY.9)C0.bin` gốc |

Trang trắng là của bootloader Zyxel nằm ở block 0 của NAND. Cả file OpenWrt lẫn
file gốc đều không ghi vào đó, nên luôn nạp lại được bằng cách giữ reset.

## Trước khi nạp

1. Để sẵn file gốc `V1.01(AADY.9)C0.bin` trên máy tính.
2. Máy có hai bank và mỗi lần nạp ghi vào bank đang không chạy. Nạp OpenWrt lần
   thứ hai sẽ ghi đè bản Zyxel còn trong máy.

## Nạp

1. Cắm máy tính vào cổng LAN, đặt IP tĩnh `192.168.1.100/24`.
2. Giữ reset, bật nguồn, giữ khoảng 5 giây.
3. Mở `http://192.168.1.1`, tải file lên, chờ ít nhất 3 phút, không rút điện.
4. Vào lại `http://192.168.1.1`. Tài khoản `root`, chưa có mật khẩu: đặt ngay.
5. Nếu LAN không lên: SSH và web bị chặn ở WAN theo mặc định, nên hãy giữ reset
   để vào lại trang trắng và nạp file gốc.

## Gửi lại kết quả (T6)

```sh
dmesg | grep -iE 'b53|switch|hsspi|bcma|b43|nand|ubi|wfi|cferam' > /tmp/t6.txt
cat /proc/mtd >> /tmp/t6.txt; ip link >> /tmp/t6.txt
```

Xóa địa chỉ MAC trước khi đăng công khai.

## Cổng và LED

- DSL (cáp đồng) không được hỗ trợ.
- Tên `lan1`–`lan4` có thể ngược thứ tự so với chữ in trên vỏ; màu LED là suy đoán.
- Wi-Fi: từ beta3, `b43` có bản vá cho radio 2057 rev 12 và firmware lõi rev 22 lấy từ
  firmware gốc; chưa thử trên máy thật.
  Wi-Fi tắt sẵn. Bật: `[ -s /etc/config/wireless ] || wifi config`, rồi
  `uci set wireless.radio0.disabled=0; uci commit wireless; wifi`.
  Beta1 và beta2 không chạy Wi-Fi.

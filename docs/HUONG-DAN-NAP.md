# Hướng dẫn nạp OpenWrt cho SBG3300-N000

Bản này đã chạy trên một máy thật: boot, SSH qua LAN và Wi-Fi (từ beta4). WAN và LAN 2–4
còn đang kiểm tra.

> **Không dùng beta1–beta6.** Các bản đó boot được một lần, lần bật sau
> bootloader xoá tag của bank ([chi tiết](BOOTLOADER.md)). Trang trắng vẫn vào
> được để nạp bản mới hoặc file gốc.
>
> Máy đang chạy bản cũ đó thì **đừng sysupgrade**: sysupgrade không ghi lại khối
> tag, lỗi vẫn còn. Nạp `sbg3300-openwrt-recovery.bin` qua trang trắng.

## Bank 1 và bank 2

Mỗi lần nạp qua trang trắng ghi vào bank còn lại. Trên máy thử, khi OpenWrt chạy
ở **bank 2** thì các khối UBI nó xoá bị trống luôn, gồm cả bảng volume, và lần
bật sau máy lặp. Nguyên nhân Linux ghi không tới flash ở bank này chưa rõ. Trước
beta9 (beta7, beta8) đều bị.

Xem đang ở bank nào: `dmesg | grep mstc`. Với `image sequence A and B`, B lớn hơn
A là bank 2.

Từ beta9, khi chạy ở bank 2 firmware giữ bank đó **chỉ đọc**: cài đặt không được
lưu qua lần khởi động lại và `sysupgrade` bị từ chối. Muốn dùng bình thường, nạp
`sbg3300-openwrt-recovery.bin` thêm một lần qua trang trắng để sang bank 1.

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
2. Máy có hai bank và mỗi lần nạp ghi vào bank còn lại. Nạp OpenWrt lần thứ hai
   sẽ ghi đè bản Zyxel còn trong máy.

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
- Wi-Fi 2,4 GHz chạy từ beta4 (beta1–beta3 không chạy), chỉ 802.11g, tối đa 54 Mbit/s.
  Wi-Fi tắt sẵn và chưa có mật khẩu. Bật kèm mật khẩu WPA2:
  `[ -s /etc/config/wireless ] || wifi config`, rồi
  `uci set wireless.default_radio0.encryption=psk2; uci set wireless.default_radio0.key='matkhau';`
  `uci set wireless.radio0.disabled=0; uci commit wireless; wifi`.

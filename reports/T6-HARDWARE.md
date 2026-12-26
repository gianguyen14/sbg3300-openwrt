# T6: OpenWrt v2.0.0-beta1 trên SBG3300-N000 thật (18/12/2026)

Chủ máy nạp `sbg3300-openwrt-recovery.bin` qua trang trắng (giữ reset), máy boot vào OpenWrt,
SSH ở LAN được. Trích kết quả chủ máy gửi; đã bỏ địa chỉ MAC.

## Boot và NAND: đạt

```
mtd0: 00020000 00020000 "cferom"
mtd1: 07ac0000 00020000 "wfi"
mtd2: 00040000 00020000 "cferam"
mtd3: 01660000 00020000 "firmware"
mtd4: 00500000 00020000 "kernel"
mtd5: 01160000 00020000 "ubi"
mtd6: 01940000 00020000 "img2"
mtd7: 00400000 00020000 "data"
```

- Bank bị giới hạn ở `rootfsLen` như bản vá 0003: `firmware` dài 0x1660000.
- `ubi` dài 0x1160000, đúng con số T5.5 dự đoán trên mô hình.
- `cferom` và `data` tách riêng, không bị ghi.

## Wi-Fi: không chạy, do driver b43 chưa hỗ trợ radio này

```
bcma-sprom bcm6362-sprom: patching SPROM with 31 fixups...
bcma-sprom bcm6362-sprom: registered SPROM for [0:0]
bcma-host-soc-bcm6362 10004000.wlan: bus0: Found chip with id 0x6362, rev 0x01 and package 0x00
bcma-host-soc-bcm6362 10004000.wlan: bus0: Core 1 found: IEEE 802.11 (manuf 0x4BF, id 0x812, rev 0x16, class 0x0)
bcma-host-soc-bcm6362 10004000.wlan: bus0: Bus registered
b43-phy0: Broadcom 6362 WLAN found (core revision 22)
b43-phy0: Found PHY: Analog 9, Type 4 (N), Revision 8
b43-phy0 ERROR: FOUND UNSUPPORTED RADIO (Manuf 0x17F, ID 0x2057, Revision 12, Version 0)
b43 bcma0:1: probe with driver b43 failed with error -122
```

- Đạt: bus WLAN trên SoC (bản vá 0001), SROM và các bản vá SROM, nhận lõi 802.11 rev 22.
- Không đạt: b43 trong backports 7.2 chỉ có bảng khởi tạo cho radio 2057 rev 8, 9 và 14
  (`main.c`, `radio_2057.c`). Radio của máy là rev 12, nên driver dừng ở bước nhận radio.
- T4.5 chỉ kiểm tra file driver có trong rootfs, nên không bắt được lỗi này.

### Sửa (bản vá 0004, cho beta2)

wl.ko gốc (`/lib/modules/2.6.30/extra/wl.ko`, có tên hàm) chọn bảng riêng cho BCM6362 radio rev 12:
`regs_2057_rev12`, `chan_info_nphyrev8_2057_rev12`, và bảng gain PA ngoài
`nphy_tpc_txgain_epa_2057rev7` (SPROM gốc: FEM2G extpa_gain = 3). Chạy wl gốc với rev 8 và rev 12
trên mô hình thanh ghi: phần khởi tạo PHY, rcal và hiệu chuẩn định kỳ ghi giống hệt nhau; chỉ
bảng khởi tạo radio, bảng kênh và 12 lệnh ghi radio sau bảng kênh là khác.

- Bản vá 0004 thêm đúng ba điểm đó vào b43. Các bảng là dữ liệu của Broadcom nên không nằm
  trong Git: `tools/b43_stock_tables.py` sinh chúng lúc build từ firmware gốc.
- T5.6–T5.8 chạy b43.ko của bản build và wl.ko gốc trên cùng mô hình: bảng khởi tạo
  (37 lệnh ghi), 14 kênh 2,4 GHz (476 lệnh ghi radio) và bảng gain trùng nhau.
- Lõi 802.11 rev 22 cần `ucode22_mimo.fw`, `n0initvals22.fw`, `n0bsinitvals22.fw`; beta1 không có.
- Chưa kiểm: chạy trên máy thật, công suất phát thực, hiệu chuẩn (b43 làm khác wl ở nhiều chỗ,
  kể cả khi radio là rev 8).

## Beta2 (18/12/2026): radio được nhận, microcode không chạy

```
b43-phy0: Found Radio: Manuf 0x17F, ID 0x2057, Revision 12, Version 0
ieee80211 phy0: Selected rate control algorithm 'minstrel_ht'
b43-phy0 ERROR: Microcode not responding
```

- Đạt: b43 nhận radio rev 12, đăng ký `phy0`, tạo được `phy0-ap0`.
- Không đạt: microcode không báo sẵn sàng. Nguyên nhân: ba file rev 22 trong gói broadcom-wl
  5.100.138 chỉ là chỗ trống (`ucode22_mimo.fw` có 4 byte 0). Beta2 thêm chúng vào danh sách
  lõi nên đã chép nguyên chỗ trống đó; T4.5 lúc ấy chỉ kiểm có file.
- Sửa (beta3): lấy ba mảng `d11ucode22_mimo` (38352 byte), `d11n0initvals22`,
  `d11n0bsinitvals22` từ wl.ko gốc (bản 6.30.102.7), chuyển như b43-fwcutter. Cách chuyển
  được đối chiếu với 105 file fwcutter cắt từ broadcom-wl 5.100.138: trùng từng byte.
  T4.5 giờ giải ngược từng file trong rootfs và so với mảng gốc; mẫu "chỗ trống" bị chặn.

## Beta3 (18/12/2026): microcode chạy, AP bật

```
b43-phy0: Found Radio: Manuf 0x17F, ID 0x2057, Revision 12, Version 0
b43-phy0: Loading firmware version 784.2 (2014-05-09 02:20:03)
hostapd: phy0-ap0: interface state UNINITIALIZED->ENABLED
hostapd: phy0-ap0: AP-ENABLED
iw: type AP, channel 1 (2412 MHz), width: 20 MHz (no HT), txpower 20.00 dBm
```

- Đạt: microcode lõi rev 22 lấy từ wl.ko gốc chạy (b43 đọc ra bản 784.2), hostapd bật AP.
- Chưa kiểm: thiết bị khác thấy và kết nối được không, tốc độ, độ ổn định. AP đang chạy
  không mã hóa và không HT (b43 không khai báo 802.11n, nên chỉ có 802.11g, tối đa 54 Mbit/s).

Sau đó (chủ máy, 18/12): điện thoại không thấy SSID, đèn WLAN nháy liên tục. Chưa có kết quả
dò mạng nên chưa biết chiều thu có chạy không.

## Beta4: thêm các bước khởi tạo còn thiếu so với wl gốc — Wi-Fi chạy

Bản vá 0005 (bcma) và 0006 (b43), đối chiếu với wl.ko gốc cho mạch có LNA ngoài
(SPROM gốc: word 0x5d = 0x0202 → elna2g = 2; boardflags 0x3200 có BFL_EXTLNA):

- RX gain control cho LNA ngoài (b43 bỏ trống `gain_ctl_workarounds_rev7`), bảng rx2tx,
  bảng AUX ADC, độ trễ tx2rx 0x46, HOSTF5 |= 0x1100. T5.9 so trạng thái radio/PHY/bảng sau
  bước workarounds: 4 radio, 48 PHY, 152 mục bảng trùng wl gốc.
- `b43_mac_switch_freq` cho BCM6362 (TSF_CLK_FRAC): T5.10 trùng wl gốc ở cả 3 spurmode.
- Không ghi CHIPCTL |= 0x40 trên 6362; thêm 6362 vào spuravoid PLL của bcma; thứ tự bật điều
  khiển công suất phát cho PHY rev ≥ 7. Ba điểm này chưa có test so với wl gốc.
- Phần lớn thay đổi là chiều thu.

Trên máy thật (chủ máy, 19/12/2026): Wi-Fi chạy được với beta4. Chưa đo tốc độ, tầm phủ, độ
ổn định lâu dài; chưa có log `station dump`.

## Cổng (beta2)

- `lan1`: có link, máy tính của chủ máy cắm vào đây. `lan2`–`lan4`, `wan`: không có cáp.
- Còn thiếu: cổng nào in trên vỏ ứng với `lan1`, và WAN khi cắm modem.

## Chưa có số liệu

LED, nút, USB.

## 26/12/2026: beta8, Wi-Fi 802.11n

Chủ máy nạp beta8 và gửi kết quả từ router.

- `iw phy`: HT TX/RX MCS 0–15.
- Một thiết bị đang kết nối: `tx bitrate 78.0 MBit/s MCS 12` (hai luồng),
  `rx bitrate 72.2 MBit/s MCS 7 short GI`; `tx retries 40`, `tx failed 19`.

Đây là tốc độ liên kết của một lần đọc, chưa phải thông lượng. Chưa đo iperf3,
tầm sóng, độ ổn định khi chạy lâu; chưa thử lần bật lại.

## 26/12/2026: lặp khởi động sau `reboot`

Chủ máy reboot khi đang chạy beta8 và máy lặp khoảng 30 giây một vòng, rút nguồn
cũng không hết. Sau đó nạp beta7 và gửi dump flash.

- beta7 nằm ở bank 1, beta8 ở bank 2. Chạy trình ghi flash của chính bootloader
  trong giả lập cho đúng thứ tự đó và ghi đủ mọi khối.
- So với dump, bank 2 thiếu đúng 7 khối UBI (cả hai khối bảng volume và 5 khối
  trống), trong khi không có dữ liệu nào Linux ghi ở bank này.
- Suy ra: khi chạy ở bank 2, lệnh xoá có tác dụng còn lệnh ghi không tới flash.
  Chưa đo trực tiếp và chưa biết vì sao.

beta9 đặt các phân vùng của bank 2 là chỉ đọc khi chạy từ đó (T3.8). Chưa thử
trên máy thật.

## 26/12/2026: nguyên nhân lặp khởi động và bản sửa

Suy luận "chỉ hỏng ở bank 2" ở mục trên là sai. Chủ máy chạy một bản ghi log và gửi kết quả:

- Máy ở bank 1 (`image sequence 26 and 25`), Wi-Fi chưa bật, vẫn lặp ngay lần reboot đầu.
- `Bad block table not found`: bảng khối hỏng Linux ghi ở các lần chạy trước cũng mất.

Nguyên nhân: bootloader xoá mọi khối thiếu dấu JFFS2 mỗi lần bật
([chi tiết](../docs/BOOTLOADER.md#bootloader-xoá-khối-không-có-dấu)). Chủ máy nạp bản sửa
(chính là file của beta10), reboot, máy lên bình thường. Chưa thử reboot nhiều lần liên tiếp,
rút điện và `sysupgrade`.

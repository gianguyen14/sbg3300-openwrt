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

## Chưa có số liệu

Cổng LAN 1–4, WAN, LED, nút, USB.

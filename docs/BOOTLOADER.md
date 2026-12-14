# Bootloader thật của SBG3300-N000

**Bootloader trong máy không phải `cferam.000` trong file firmware.**

| | Trong máy (block 0) | `cferam.000` trong file .bin |
|---|---|---|
| Nguồn gốc | Zyxel/MitraStar, 1.0.38-112.118, build 01/2015 | mẫu Broadcom, build 04/06/2012 |
| Biết board `963168MXH_17A` | có | không |
| Đọc nút reset, chờ gói Multiboot | có | không |
| Nhận ảnh | kiểu tag (`.bin`) | chỉ WFI trên NAND |

## Bằng chứng

- [Log serial của một SBG3300](https://jirkabalhar.cz/posts/hack-router/zyxel-sbg3300-bootlog.html):
  `Checking Reset button on EXT INTR 0`, `Booting from latest image (0xb8040000)`.
- [Log nạp của VMG8924-B10A](https://pastebin.com/KkaCpzxv), cùng phiên bản CFE:
  `Flashing root file system and kernel at 0xbc000000`, rồi boot ở `0xbc020000`.
  Khối tag nằm ở đầu bank, JFFS2 ở khối kế tiếp.
- Máy của chủ dự án: rootfs ở `0x04020000`, và các ảnh OpenWrt kiểu tag đã boot.
- Kernel gốc: `0x8021f15c` đọc tag ở đầu bank, `0x8021f2f8` chọn bank có số thứ tự
  trong tag lớn hơn.
- Mã GPL của Zyxel P8702N (`flashFsKernelImage`, `MSTC_MODIFY`): ghi tag + thân vào
  bank đang không chạy, tăng số thứ tự, chỉ xóa phần được ghi.

Mã máy của bootloader trong máy không có sẵn để chạy thử. Mô hình ở
`tools/stockproof/bootbase.py` ghép các phần trên lại.

## Hai lỗi của OpenWrt tìm ra nhờ điều này (bản vá 0003)

1. `brcm,wfi-split` chọn bank theo tên `cferam.XXX`. Bootloader này không đổi tên,
   nên sau khi cả hai bank có OpenWrt, kernel luôn gắn rootfs của bank 1.
2. Phần sau ảnh không được xóa. Khối UBI của lần cài trước sẽ lẫn vào UBI mới.
   Bank nay bị giới hạn ở `rootfsLen`.

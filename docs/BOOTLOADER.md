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

Mã máy của bootloader không có trong firmware của Zyxel, chỉ lấy được bằng cách
dump `mtd0` từ máy. Mô hình ở `tools/stockproof/bootbase.py` ghép các phần trên
lại; `tools/stockproof/devcfe.py` chạy thẳng mã đã dump (test T3.7, truyền
`--cferom mtd0.bin`). File dump không đưa vào Git.

## Kiểm CRC lúc boot: lỗi "lần bật sau mất máy" của beta1–beta6

Đọc từ mã bootloader trong máy (hàm ở `0x80608214`):

- Mỗi lần boot, nếu trường CRC rootfs (tag + 220) khác 0, nó tính CRC trên đủ
  `rootfsLen` byte của bank trên flash.
- Sai thì nó in `Linux file system CRC error`, **xoá khối tag của bank đó** rồi
  thử bank còn lại một lần.

`rootfsLen` phủ cả vùng UBI, mà OpenWrt ghi vào UBI ngay lần chạy đầu. File của
beta1–beta6 có CRC rootfs, nên lần bật sau bank bị coi là hỏng. Nếu bank kia là
firmware Zyxel thì máy về firmware Zyxel; nếu cũng là một bản beta đã từng chạy
thì không còn gì để boot, chỉ còn trang trắng.

Đối chiếu trên dump NAND của một máy sau lần chạy đầu: từ offset `0x540000`
(đầu UBI) flash khác file đã nạp, trước đó giống hệt; ghép UBI gốc vào thì ra
đúng CRC ghi trong tag.

Cách sửa: `tools/pack.py` ghi CRC rootfs bằng 0. CRC cả ảnh (tag + 216) vẫn giữ,
trang upload dùng nó để kiểm file.

## Hai lỗi của OpenWrt tìm ra nhờ điều này (bản vá 0003)

1. `brcm,wfi-split` chọn bank theo tên `cferam.XXX`. Bootloader này không đổi tên,
   nên sau khi cả hai bank có OpenWrt, kernel luôn gắn rootfs của bank 1.
2. Phần sau ảnh không được xóa. Khối UBI của lần cài trước sẽ lẫn vào UBI mới.
   Bank nay bị giới hạn ở `rootfsLen`.

## Bootloader xoá khối không có dấu

Mỗi lần bật, hàm khởi tạo NAND của bootloader (`0x80614124` gọi `0x806134cc`) đọc
OOB trang đầu của **mọi khối trên chip**. Khối không hỏng mà thiếu dấu "clean
marker" của JFFS2 thì bị xoá, rồi được ghi dấu.

| Byte OOB | 0–1 | 2–5 | 6–8 | 9–12 |
|---|---|---|---|---|
| Nội dung | dấu khối hỏng | `19 85 20 03` | ECC | `00 00 00 08` |

Linux không ghi dấu này, nên sau khi reboot mọi thứ nó đã ghi đều mất: bảng volume
UBI, cài đặt, bảng khối hỏng. Kernel không gắn được UBI và máy lặp khởi động, ở cả
hai bank.

Từ beta10, driver `brcmnand` ghi dấu cùng trang đầu của khối khi device tree có
`brcm,cfe-cleanmarker`. T3.8 chạy hàm ghi đã biên dịch rồi cho mã bootloader quét lại.

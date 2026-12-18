# MỤC TIÊU: firmware OpenWrt hoàn chỉnh cho Zyxel SBG3300-N000

Build được một firmware OpenWrt hoàn chỉnh, cài bền vào NAND, và vượt qua mọi bài test ở mức sâu nhất có thể.
**Mỗi bài test phải có minh chứng lấy từ firmware gốc** `V1.01(AADY.9)C0.bin`. Test chỉ kiểm lại điều mình tự giả định thì không tính.

Vì sao phải có luật này: `tools/check-sbg3300-integrated-dtb.py` trong repo viết cứng `switch@1e` dưới MDIO. Nó báo PASS trong khi firmware gốc dùng HS-SPI.

## Tình trạng ngày 19/12/2026

- T0–T5: **41/41 PASS** trên `v2.0.0-beta4` (gồm cả `T5.11`–`T5.13`), xem `reports/EVIDENCE.md`. Hai lần build sạch `beta4` cho SHA-256 giống hệt (`sbg3300-openwrt-recovery.bin`: `3002c30f21d386772985c054af23705b2bcabd583a8bbc88d1e7797db5fe1984`, `sbg3300-openwrt-sysupgrade.bin`: `e67426aafeacbe3f6f4eb759ed3a21e56e5c140a56240915faab2eeeda83deb1`).
- T6 (máy thật): đã xác nhận boot từ NAND, SSH qua LAN, `lan1` có link, và Wi-Fi 2,4 GHz chạy trên `v2.0.0-beta4` (xem `reports/T6-HARDWARE.md`). Các mục T6/T7 còn lại (WAN, LAN 2–4, thứ tự cổng, WPA2/RSSI, LED/nút/USB, tải 24 giờ, 20 lần bật nguồn, 10 lần `sysupgrade`, cứu máy về bản gốc) xem `docs/VIEC-CON-LAI.md`; thu log bằng `tools/collect-t6-log.sh`.

## 1. Thế nào là "hoàn chỉnh"

| Phần | Đạt khi |
|---|---|
| Khởi động | Tự boot từ NAND 20 lần bật nguồn liên tiếp |
| WAN, LAN1–4 | Đủ 5 cổng, đúng số in trên vỏ, 1 Gbps, chạy tải 30 phút không lỗi CRC |
| Wi-Fi | BCM435F phát AP WPA2, dùng hiệu chỉnh SROM của máy |
| Lưu trữ | Cấu hình còn nguyên sau khi tắt nguồn; `sysupgrade` hai chiều chạy được |
| Cứu máy | Sau mỗi lần nạp, giữ reset khi bật nguồn vẫn vào được web CFE |
| LED, nút, USB | Đúng màu, đúng cổng, đúng chức năng |
| LuCI, SSH | Vào được từ LAN; phía WAN đóng |

**Cổng DSL (cáp đồng) được bỏ qua** theo quyết định của chủ máy ngày 14/12/2026 vì không dùng. Không được ghi "đã hỗ trợ DSL".

## 2. Nguồn chuẩn

| Tệp | SHA-256 |
|---|---|
| `V1.01_AADY.9_C0.bin` | `3b994309aec554c858d8129c17ff1966b11ec33cb9f3e77914bcf211f0310b79` |
| `cferam.000` | `01b37819acd7dd9fb4bb5ae1f41bf76a713c18f3bf36ce18d62a5ddad05684b9` |
| `vmlinux.lz` | `24c6c77d40632bc7193101b8a9c808ac1f971f7470936822d2e598aecdc720ee` |
| `bcm_enet.ko` | `915dbdeb8b69ee096055ace6f8727571af8abcd77b74e55a1a5d86c98ed6c8c7` |
| `wl.ko` | `3cba18a04ec30f675d041383d98dc93846c9c7e3256ea649b108950bc41b6bb6` |
| `etc/wlan/bcm6362_map.bin` | `7560b9397280eb0582c215cc79106d4436cb75568c21bb5e88bbc679a74a11ff` |

Mã Broadcom trên mạng, DTS của máy khác và báo cáo cũ chỉ để gợi ý. Khi mâu thuẫn, firmware gốc thắng.

## 3. Luật cho mọi bài test

1. **Đọc từ bản gốc lúc chạy.** Test kiểm SHA-256, tự trích giá trị từ firmware gốc, rồi mới so với bản build. Không chép sẵn đáp án vào test.
2. **Ghi rõ minh chứng.** In ra tệp, offset hoặc địa chỉ, giá trị gốc, giá trị bản build.
3. **Phải biết báo sai.** Mỗi test kèm ít nhất một mẫu cố ý làm hỏng và phải FAIL với mẫu đó.
4. **Kiểm đúng tệp sẽ nạp.** Mở chính file cuối cùng ra kiểm, không chỉ kiểm mã nguồn.
5. **Không có minh chứng thì ghi `CHƯA CHỨNG MINH`**, không ghi PASS, không bỏ qua im lặng.
6. **Không sửa test cho xanh.** Chỉ đổi đáp án khi có minh chứng mới từ firmware gốc.
7. **Điều firmware gốc không nói được** (độ trễ RGMII thật, sóng Wi-Fi, độ ổn định) phải đo trên máy thật và so với chính máy đó khi chạy bản gốc.

## 4. Minh chứng đã có

`vmlinux.bin` là `vmlinux.lz` đã giải nén, nạp ở `0x80020000`. Offset trong `cferam.000` = địa chỉ − `0x80601000` + 12.

| Mã | Firmware gốc cho thấy | Vị trí | Bản build phải |
|---|---|---|---|
| E1 | Switch ngoài kiểu `0x0008`, port map `0x1e` | `vmlinux.bin` `0x408f14`, `0x408f1c` | Có đúng một BCM53125 với 4 cổng 1–4 |
| E2 | Kiểu 8–15 đi HS-SPI, chip select = kiểu − 8 | `bcm_enet.ko`, `get_ext_switch_access_info` | Đặt switch ở `&hsspi`, `reg = <0>`; không có `switch@1e` |
| E3 | 781000 Hz, SPI mode 3 | `bcm_enet.ko`, `bcm63xx_enet_probe+0x220` | Có `spi-max-frequency`, `spi-cpol`, `spi-cpha` khớp |
| E4 | Switch trong kiểu `0x0006`, map `0x58` (cổng 3, 4, 6) | `vmlinux.bin` `0x408edc`, `0x408ee4` | Cổng 6 nối switch ngoài; WAN là cổng 3 |
| E5 | CFE chấp nhận switch ID `0x53115` hoặc `0x53125` | `cferam.000` `0x8060ff80` | Log boot báo BCM53125 |
| E6 | CFE đặt cổng IMP 1 Gbps full duplex | `cferam.000` `0x8060ffb4` | `fixed-link` hai đầu 1000/full |
| E7 | Giữ reset khoảng 5 giây thì dừng ở CFE, IP `192.168.1.1` | `cferam.000` `0x80604050` | Giữ nguyên `cferam.000` |
| E8 | Bootloader trong máy (block 0, của Zyxel) nhận ảnh kiểu tag, ghi tag ở đầu bank, JFFS2 ở khối kế. `cferam.000` trong file chỉ là CFE mẫu, không biết board này | log serial công khai, kernel gốc `0x8021f15c`/`0x8021f2f8`, ảnh đã boot trên máy; xem `docs/BOOTLOADER.md` | File nạp giống khuôn `.bin` gốc, chỉ khác thân và CRC |
| E9 | Web CFE ghi vào bank không phải bank vừa boot | `cferam.000` `0x80609c88` | Kế hoạch nạp luôn chừa một bank tốt |
| E10 | JFFS2 gốc bắt đầu ở `0x20000`, có `cferam.000` và `vmlinux.lz`, CRC thân `fa13f3d1` | File `.bin`, đầu tag offset 216 | Ảnh có đủ hai tệp đúng tên; `cferam.000` trùng SHA-256 |
| E11 | SROM rev 8, big-endian, 220 từ dữ liệu + 4 từ 0, MAC trống | `bcm6362_map.bin` | SROM cho b43 dài 440 byte, MAC lấy từ máy |

E8 và E9 đã được xác nhận bằng cách **chạy chính mã `cferam.000`** trong giả lập (`tools/stockproof/cfe_emu.py`), chưa quan sát trên thiết bị. Riêng E9: ý nghĩa của byte `0x80600fff` (bank vừa boot) là suy luận. E7 mới chỉ đọc từ mã máy.

Log máy thật ghi `rootfs` ở `0x4020000`, khác bảng CFE tạo cho NVRAM mới (`rootfs2` ở `0x3d80000`). Đó là bank 2 ở `0x4000000` cộng một khối chứa tag: file `.bin` gốc được ghi thẳng xuống bank. Giả lập với bảng NVRAM này cho thấy `cferam.000` giữ nguyên bảng của máy và boot được (test T3.6). Vì vậy OpenWrt phải **tìm bank bằng cách quét**, không viết cứng offset của `rootfs2`.

**Còn mở:** máy thật đã nhận các ảnh OpenWrt kiểu tag trước đây, trong khi web của `cferam.000` từ chối kiểu này. Boot ROM trong block 0 không có trong file gốc nên chưa biết trang nào đã nhận. Vì vậy mỗi bản phát hành có **cả hai định dạng**.

Chạy test: `python3 -I tools/proof.py --level T0`.

## 5. Các mức test, phải qua lần lượt

| Mức | Nội dung | Mẫu hỏng bắt buộc bị chặn |
|---|---|---|
| **T0 Nguồn chuẩn** | SHA-256, CRC tag và thân, trích lại đủ E1–E11 | Firmware gốc bị đổi 1 byte |
| **T1 Cấu hình** | DTB trong file cuối khớp E1–E6; kernel có `b53_spi`, HSSPI, patch RGMII 110 | DTB MDIO ngày 13/12; DTB dùng GPIO 2, 5, 6 làm LED (trùng chân NAND) |
| **T2 File nạp** | Giải ngược file: tag, JFFS2, tên tệp, CRC, kích thước | Thiếu `cferam.000`; sai CRC; đưa ảnh WFI vào |
| **T3 Nạp và boot** | Mô hình bootloader: kernel gốc chọn bank, mã CFE gốc tìm và giải nén kernel, trình ghi theo mã GPL Zyxel. Đối chứng: `.bin` gốc phải nạp và boot được | Tất cả mẫu hỏng ở T2; mất điện giữa lúc ghi; khối hỏng |
| **T4 Phần mềm** | QEMU MIPS big-endian chạy rootfs: LuCI, SSH, tường lửa, giữ cấu hình, `sysupgrade`. Không thay cho test phần cứng | SSH mở ở WAN bằng mật khẩu trống |
| **T5 Giao tiếp phần cứng** | So chuỗi lệnh SPI tới switch và bước bật Wi-Fi của driver mới với `bcm_enet.ko`, `wl.ko` | Sai byte lệnh, sai chip select, sai thứ tự bật |
| **T6 Máy thật, chạy từ RAM** | Không ghi NAND từ OpenWrt: nhận switch, 5 cổng, Wi-Fi, USB, LED, nút, tải 24 giờ. So với cùng máy chạy bản gốc | Rút dây, tắt nguồn đột ngột |
| **T7 Máy thật, cài NAND** | 20 lần bật nguồn, 10 lần nâng cấp, quay về bản gốc, vào cứu máy sau mỗi lần | Nạp ảnh lỗi ở bank phụ rồi cứu lại |

T0–T5 chạy tự động trên máy build. T6, T7 cần bạn thao tác; kết quả phải kèm log thật.
Web CFE luôn ghi ảnh tải lên vào NAND, kể cả khi OpenWrt sau đó chỉ chạy từ RAM.

## 6. Thứ tự làm

1. Viết bộ trích minh chứng và T0.
2. File cứu máy là chính `V1.01(AADY.9)C0.bin`; cho qua T2 và T3 làm đối chứng.
3. Sửa LAN sang HS-SPI, thay các test MDIO, qua T1 và T5.
4. Viết lại bộ đóng gói và phần nạp kernel (hiện không có trong repo), qua T2 và T3.
5. Chạy T6 với ảnh RAM.
6. Wi-Fi: thử PR OpenWrt #27492 với SROM của máy.
7. Bật NAND sau khi đọc được bảng phân vùng thật từ NVRAM; rồi mới làm `sysupgrade` và T7.

## 7. Giới hạn an toàn

- Không nạp file nào chưa qua T0–T3. Người dùng là người bấm nạp.
- Không nạp OpenWrt hai lần liên tiếp khi chưa có file cứu máy đã kiểm: lần thứ hai có thể ghi đè bản gốc cuối cùng.
- Không ghi vào block 0 (CFE ROM) và vùng NVRAM. CFE ROM không có trong file firmware, nên chưa kiểm được hành vi của nó.
- Không dùng bảng phân vùng hay `sysupgrade.bin` của nhánh `nondsl`: offset chưa được xác minh.

## 8. Chỉ được báo "xong" khi

- Build sạch từ commit đã ghim, hai lần cho ra cùng SHA-256.
- T0–T7 đều PASS, không còn mục nào ghi `CHƯA CHỨNG MINH`.
- Có `reports/EVIDENCE.md`: mỗi test một dòng gồm mã minh chứng, vị trí trong firmware gốc, giá trị hai bên, kết quả mẫu hỏng, và log.

Nếu còn thiếu, ghi đúng mức đã đạt, ví dụ "qua T3, chưa thử máy thật".

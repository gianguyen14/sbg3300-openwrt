# Bảng minh chứng

Sinh tự động bởi `tools/proof.py` ngày 14/12/2026. Không sửa tay.

- firmware gốc: `3b994309aec554c858d8129c17ff1966b11ec33cb9f3e77914bcf211f0310b79`
- file nạp: `8432ce4d90fb855d6641c212d20369baee47ca4d0edb6579d16d754abdabdfd5`
- DTB: `91d5f6a589a2f44b58b22ea91000e6338fe1653bca99b5a1bfc0070e56d20be6`
- vmlinux: `a502aa18cdf2b95fa75b8d6ad08a13f549ace5f97a7f4cfa89f6d9ea07530e75`

Kết quả: 33 PASS, 0 FAIL, 0 CHƯA CHỨNG MINH.

| Mức | Mã | Nội dung | Kết quả | Vị trí trong firmware gốc | Giá trị gốc | Bản build | Mẫu hỏng bị chặn |
|---|---|---|---|---|---|---|---|
| T0 | T0.1 | Đúng firmware gốc, CRC tag và thân hợp lệ (E10) | **PASS** | tag offset 216 và 236 | ['3b994309aec5', '0x4cc2272f', '0xfa13f3d1'] | ['3b994309aec5', '0x4cc2272f', '0xfa13f3d1'] | ✔ đổi 1 byte trong rootfs gốc |
| T0 | T0.2 | JFFS2 gốc đọc trọn, không lỗi CRC (E10) | **PASS** | payload từ 0x20000 | 16871 node, có cferam.000 và vmlinux.lz | 0 node lỗi CRC | ✔ đổi 1 byte dữ liệu cferam |
| T0 | T0.3 | Switch ngoài: kiểu bus và cổng, kernel và driver gốc thống nhất (E1, E2) | **PASS** | vmlinux 0x408f14, 0x408f1c; get_ext_switch_access_info | kiểu 0x8, map 0x1e | hs-spi CS0, cổng→PHY {1: 1, 2: 2, 3: 3, 4: 4} | ✔ coi kiểu switch là MDIO (0) |
| T0 | T0.4 | Switch trong: MMAP, cổng WAN và cổng nối switch ngoài (E4) | **PASS** | vmlinux 0x408edc, 0x408ee4 | kiểu 0x6, map 0x58 | mmap, cổng [3, 4, 6], cổng 3→PHY 4 | ✔ port map của board khác (0x1f) |
| T0 | T0.5 | Tham số SPI: chạy đoạn probe gốc (E3) | **PASS** | bcm_enet.ko bcm63xx_enet_probe+0x230 | BcmSpiReserveSlave2 | 781000 Hz, mode 3, ctrl 0x20000000 | ✔ mode 0 thay vì 3 |
| T0 | T0.6 | Driver gốc đọc được ID 53125 qua mô hình SPI (E2, E5) | **PASS** | bcm_enet.ko bcmsw_spi_rreg; cferam.000 lui/ori 0x5311x | CFE chấp nhận 0x53115, 0x53125 | 0x53125 qua dây [('60fe', 1), ('61ff02', 0), ('6030', 1), ('60fe', 1), ('60f0', 4)] | ✔ chip trả ID lạ |
| T0 | T0.7 | Bảng phân vùng do mã CFE gốc tính (E9) | **PASS** | cferam.000 0x80602d9c (chạy giả lập) | {'boot': '0x0+0x20000', 'rootfs1': '0x20000+0x3d60000', 'rootfs2': '0x3d80000+0x3d60000',… | data trên máy thật 0x7b00000+0x400000 | ✔ data đặt ở 0x16c0000 như nhánh nondsl |
| T0 | T0.8 | SROM Wi-Fi gốc rev 8, big-endian, 220 từ (E11) | **PASS** | etc/wlan/bcm6362_map.bin | 448 byte | sign 0x5372, rev 8, đuôi (0, 0, 0, 0) | ✔ đảo thứ tự byte |
| T2 | T2.1 | File nạp đúng khuôn .bin của Zyxel: chỉ thân và CRC khác bản gốc (E8, log máy) | **PASS** | tag gốc; cferam.000 0x8060904c | bản gốc được nhận: True | được nhận: True , 12 byte đầu khác, đuôi giống: True | ✔ đổi 1 byte trong đầu tag<br>✔ đổi 1 byte trong thân<br>✔ ảnh kiểu WFI (.w) của OpenWrt |
| T2 | T2.2 | JFFS2 có cferam.000 gốc và vmlinux.lz, không node nào lỗi CRC (E10) | **PASS** | payload gốc, inode cferam.000 | 01b37819acd7dd9f | 01b37819acd7dd9f, ['1-openwrt', '2-openwrt', 'cferam.000', 'vmlinux.lz'], 0 node lỗi | ✔ thiếu cferam.000<br>✔ cferam.000 bị đổi 1 byte |
| T2 | T2.3 | Đầu vmlinux.lz: kiểu nén như bản Zyxel, địa chỉ nạp như ảnh đã boot trên máy (E8, vmlinux.lz gốc) | **PASS** | vmlinux.lz gốc, byte 12..16 (LZMA lc/lp/pb, từ điển 4 MiB) | ('6d00004000', '0x82000000', '0x82000000') | ('6d00004000', '0x82000000', '0x82000000') | ✔ từ điển LZMA 8 MiB (mặc định của OpenWrt) |
| T3 | T3.1 | Nạp từ bản gốc: boot đúng OpenWrt, bản gốc và block 0 còn nguyên (kernel gốc 0x8021f2f8, log máy) | **PASS** | log máy: JFFS2 ở 0x4020000 | JFFS2 0x4020000 | bank 2, JFFS2 0x4020000, entry 0x82000000, kernel 11887142 byte đúng; bản gốc nguyên: Tru… | ✔ vmlinux.lz hỏng, mọi CRC của file đúng<br>✔ thiếu vmlinux.lz |
| T3 | T3.2 | Mất điện ở 12 thời điểm: bootloader và bản cũ không bị đụng, nạp lại được (mã GPL Zyxel, kernel gốc) | **PASS** | thứ tự ghi tag rồi thân | 366 thao tác NAND | 12/12 lần cứu được bằng cách nạp lại | ✔ trình ghi xóa block 0 |
| T3 | T3.3 | NAND có khối hỏng ở cả hai bank vẫn nạp và boot (kernel gốc 0x80240864) | **PASS** | trình ghi bỏ qua khối hỏng | khối hỏng [2, 9, 100, 512, 514, 530, 600] | bank 2, JFFS2 0x4040000, entry 0x82000000, kernel 11887142 byte đúng | ✔ toàn bộ bank 2 hỏng |
| T3 | T3.4 | Cứu máy: từ OpenWrt ở cả hai bank, nạp .bin gốc là về firmware Zyxel (E8) | **PASS** | vmlinux gốc | entry 0x8035c520 | entry 0x8035c520, khớp: True | ✔ file cứu máy hỏng 1 byte |
| T3 | T3.5 | Phần tự dời chép kernel + DTB về 0x80010000 nguyên vẹn (E8) | **PASS** | CFE giải nén tới 0x82000000 | nhảy vào 0x80010000 | pc 0x80010000, kernel 11807968 byte, DTB đúng: True | ✔ kernel khác với vmlinux đã build<br>✔ DTB khác |
| T1 | T1.1 | Switch LAN: đúng bus, chip select, tốc độ, mode và đủ 4 cổng (E1, E2, E3) | **PASS** | vmlinux 0x408f14, 0x408f1c; bcm63xx_enet_probe+0x230 | ('hs-spi', 0, 781000, 3, [1, 2, 3, 4]) | ('hs-spi', 0, 781000, 3, [1, 2, 3, 4]) | ✔ chip select 1<br>✔ dùng MDIO (bản ngày 13/12)<br>✔ SPI 25 MHz |
| T1 | T1.2 | WAN ở cổng 3/PHY4; hai switch nối nhau 1 Gbps full duplex (E4, E6) | **PASS** | vmlinux 0x408ee4; cferam.000 0x8060ffb4 | cổng [3, 4, 6], cổng 3→PHY 4 | wan=[3], PHY 4, nối qua port@6, [(1000, True), (1000, True)] | ✔ đường nối 100 Mbps |
| T1 | T1.3 | Phân vùng NAND không chạm boot, data, BBT; ECC như log máy (E9, log máy) | **PASS** | cferam.000 0x80602d9c; log máy: ECC 15/512, data 0x7b00000 | {'boot': '0x0+0x20000', 'rootfs1': '0x20000+0x3d60000', 'rootfs2': '0x3d80000+0x3d60000',… | {'cferom': '0x0+0x20000 ro', 'wfi': '0x20000+0x7ac0000', 'data': '0x7b00000+0x400000 ro'} | ✔ vùng ghi lấn sang data |
| T1 | T1.4 | LED và nút đúng GPIO, đúng mức, không trùng chân NAND (bảng board) | **PASS** | vmlinux, bảng board 0x408e78..0x408f58 (số, nối tiếp, mức thấp) | [(2, True, True), (5, True, True), (6, True, True), (7, True, False), (8, False, True), (… | [(2, True, True), (5, True, True), (6, True, True), (7, True, False), (8, False, True), (… | ✔ LED nguồn ở GPIO 2 (chân NAND) |
| T1 | T1.5 | SROM Wi-Fi: gói chung + bản vá trong DTB = đúng bản Zyxel (E11) | **PASS** | etc/wlan/bcm6362_map.bin | 220 từ | 31 từ được vá, còn lệch [] | ✔ sai một hệ số công suất |
| T1 | T1.6 | Địa chỉ MAC đọc đúng chỗ CFE gốc đọc (cferam.000) | **PASS** | cferam.000 0x80605668, 0x806056d0 | 0x6a0 | 0x6a0 | ✔ lệch 4 byte |
| T1 | T1.7 | Kernel có đủ driver và bản vá cần thiết (E1, E6, E9, E11) | **PASS** | suy ra từ E1, E9 | đủ | thiếu: không | ✔ tắt driver switch qua SPI |
| T4 | T4.1 | Boot tới shell; mạng mặc định đúng cổng của máy (E4, bảng board) | **PASS** | cổng ngoài 1–4 là LAN, cổng trong 3 là WAN | ('zyxel,sbg3300-n000', ['lan1', 'lan2', 'lan3', 'lan4'], 'wan') | ('zyxel,sbg3300-n000', ['lan1', 'lan2', 'lan3', 'lan4'], 'wan') | ✔ WAN đặt nhầm cổng |
| T4 | T4.2 | LuCI và SSH mở ở LAN, bị tường lửa chặn ở WAN (yêu cầu an toàn) | **PASS** | không so với bản gốc | LAN mở, WAN chặn | {'lan80': b'HTTP/1.0 403 Forbidd', 'lan22': b'SSH-2.0-dropbear\r\n\x00\x00', 'wan80': Non… | ✔ mở WAN cho SSH mật khẩu trống |
| T4 | T4.3 | sysupgrade nhận đúng ảnh, từ chối ảnh lạ và ảnh hỏng (E9) | **PASS** | tên máy trong metadata | nhận / từ chối / từ chối | (0, 1, 1) | ✔ bỏ kiểm tra tên máy |
| T4 | T4.4 | Cấu hình còn nguyên sau khi khởi động lại (yêu cầu dùng thật) | **PASS** | không so với bản gốc | GiuLai | GiuLai | ✔ không lưu cấu hình |
| T4 | T4.5 | Rootfs có đủ driver Wi-Fi, firmware b43 và SROM (E11) | **PASS** | chip 435f, SROM rev 8 | đủ | thiếu không, 8 ucode | ✔ thiếu bcma.ko |
| T5 | T5.1 | Đọc ID switch: byte trên dây SPI của OpenWrt trùng driver gốc (E1, E2, E5) | **PASS** | bcm_enet.ko extsw_rreg_wrap → bcmsw_spi_rreg | 0x53125 [('60fe', 1), ('61ff02', 0), ('6030', 1), ('60fe', 1), ('60f0', 4)] | 0x53125 [('60fe', 1), ('61ff02', 0), ('6030', 1), ('60fe', 1), ('60f0', 4)] | ✔ chip trả ID khác<br>✔ coi switch gốc là MDIO |
| T5 | T5.2 | Ghi thanh ghi 8/16/32 bit: byte trên dây trùng driver gốc (E2) | **PASS** | bcm_enet.ko extsw_wreg_wrap → bcmsw_spi_wreg | [('0x0', '0x8', '1c'), ('0x31', '0x10', '3412'), ('0x2', '0x30', 'd4c3b2a1')] | [('0x0', '0x8', '1c'), ('0x31', '0x10', '3412'), ('0x2', '0x30', 'd4c3b2a1')] | ✔ sai 1 bit dữ liệu |
| T5 | T5.3 | Driver b53 nhận ra BCM53125 (bước bản MDIO cũ thất bại) (E5) | **PASS** | cferam.000 0x8060ff80 | 0x53125 | mã trả về 0, chip_id 0x53125 | ✔ bus chết, đọc toàn 0xff |
| T5 | T5.4 | Trình tự bật nguồn Wi-Fi trùng từng bước với kernel gốc (kernel gốc) | **PASS** | vmlinux 0x80471fe8..0x80472070 | [('clk', 32), ('reset', 18432), ('reset', 0), ('0x0', 5), ('0x10', 3), ('0x0', 4), ('0x0'… | [('clk', 32), ('reset', 18432), ('reset', 0), ('0x0', 5), ('0x10', 3), ('0x0', 4), ('0x0'… | ✔ đảo thứ tự hai bước cuối |
| T5 | T5.5 | Kernel gắn đúng rootfs của bank vừa boot qua 4 lần nạp liên tiếp (kernel gốc 0x8021f2f8) | **PASS** | chọn theo số thứ tự trong tag | ubi = JFFS2 + 0x540000, hết ở cuối ảnh | ['bank 2: ubi 0x4560000+0x1160000', 'bank 1: ubi 0x580000+0x1160000', 'bank 2: ubi 0x4560… | ✔ chọn bank theo tên cferam.000 (mã OpenWrt chưa vá)<br>✔ ảnh không có UBI |

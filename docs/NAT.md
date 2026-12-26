# Tăng tốc NAT trên SBG3300-N000

## Firmware gốc làm thế nào

- Flow cache của Broadcom nằm sẵn trong kernel 2.6.30 (`blog`/`fcache`).
- `/etc/profile` nạp `bcm_bpm.ko` (bộ đệm), `bcmfap.ko` (lõi FAP, hai CPU 4Ke)
  rồi mới tới `bcm_enet.ko`. Công cụ điều khiển: `/bin/fcctl`, `/bin/fapctl`.
- Microcode FAP nằm trong `bcmfap.ko`.
- Dump NAND của máy không giúp thêm: phân vùng `data` trống, còn NVRAM không có
  gì cần cho bước này.

## Có sẵn: flow offloading bằng phần mềm

Firmware đã có `kmod-nft-offload`. Mặc định đang tắt, bật bằng:

```sh
uci set firewall.@defaults[0].flow_offloading='1'
uci commit firewall && /etc/init.d/firewall restart
```

Chưa đo tốc độ trên máy này.

## Phần cứng (FAP): chưa dùng được

Driver ở nhánh `feat/sbg3300-fap-hnat` (bản vá 0007, có trong beta5/beta6) chưa
chạy thử trên máy. Đọc mã và đối chiếu với kernel, DTB đã build thì thấy đường
offload sai ở ít nhất ba chỗ:

1. **Tag của switch trong.** Driver ghi tag 4 byte chèn trước địa chỉ MAC. BCM63268
   dùng tag `BRCM_LEGACY`: 6 byte, ethertype `0x8874`, nằm sau địa chỉ nguồn
   (`b53_get_tag_protocol`, `tag_brcm.c`).
2. **Nhận ra switch ngoài.** Driver xét `ds->index > 0`. Máy này có hai cây DSA
   (`dsa,member` là `<0 0>` và `<1 0>`), cả hai switch đều có index 0, nên gói ra
   `lan1`–`lan4` bị gắn tag cho switch trong.
3. **Độ dài header đầu vào.** Luôn xoá 18 byte. Thực tế gói từ WAN có 20 byte, gói
   từ LAN còn thêm 4 byte tag của BCM53125.

Test T5.14–T5.16 vẫn PASS vì chúng chỉ so từng lệnh và thông điệp với mã gốc,
không kiểm một gói tin đi từ đầu đến cuối. Nhánh đó cũng còn lỗi
[mất máy ở lần bật sau](BOOTLOADER.md).

Chưa biết, và chỉ máy thật trả lời được:

- FAP có khởi động được với driver này không (`ready: 1`, `keepalive` tăng).
- Microcode FAP có đọc được gói mang hai tag DSA như trên không.
- Thứ tự lệnh chèn/xoá header trong `cmdList` có đúng với phần cứng không.

# OpenWrt cho Zyxel SBG3300-N000

Bản port OpenWrt (Linux 6.18) cho Zyxel SBG3300-N000, board `963168MXH_17A`,
chip Broadcom BCM63168D0.

> ⚠️ **Không dùng beta1–beta6**: lần bật thứ hai máy không lên được bản OpenWrt nữa
> ([nguyên nhân và cách sửa](docs/BOOTLOADER.md)).
>
> ⚠️ **Không dùng beta7–beta9**: máy lặp khởi động sau khi reboot, vì bootloader xoá mọi
> khối NAND do Linux ghi. Đã sửa từ beta10 và thử trên máy thật
> ([nguyên nhân](docs/BOOTLOADER.md#bootloader-xoá-khối-không-có-dấu)).
>
> ⚠️ **Mới thử trên một máy thật**: boot, SSH qua LAN và Wi-Fi (từ beta4) chạy được. WAN và
> LAN 2–4 chưa thử. Giữ sẵn firmware gốc của Zyxel để cứu máy.

## Phần nào có, phần nào không

| Phần | Trạng thái |
|---|---|
| LAN 1–4 (BCM53125 qua HS-SPI), WAN Ethernet | `lan1` có link trên máy thật; LAN 2–4 và WAN chưa thử |
| Wi-Fi 2,4 GHz | **chạy trên máy thật từ beta4**; chỉ 802.11g (tối đa 54 Mbit/s), chưa đo tốc độ và độ ổn định (`reports/T6-HARDWARE.md`) |
| Boot qua trang trắng, NAND | chạy trên máy thật |
| sysupgrade, LED, nút Reset/WPS, USB | đã port, chưa thử trên máy |
| DSL (cổng cáp đồng) | không hỗ trợ |

## Dùng

- [Hướng dẫn nạp](docs/HUONG-DAN-NAP.md)
- [Dự phòng 4G qua iPhone, báo Telegram](docs/DU-PHONG-4G.md)
- [Bootloader trong máy và định dạng file nạp](docs/BOOTLOADER.md)
- File nạp nằm ở trang Releases.

## Tự build

```sh
SBG3300_STOCK='V1.01(AADY.9)C0.bin' tools/build-firmware.sh
python3 -I tools/proof.py --dir builds/stockproven --out reports/EVIDENCE.md
```

Cần `unicorn` và `pyelftools` cho Python. Script ghim sẵn commit của OpenWrt và
các feed. `cferam.000` được trích từ firmware gốc lúc build, không lưu trong Git.

## Vì sao tin được các test

Đáp án của test lấy bằng cách chạy chính mã máy trong firmware gốc của Zyxel,
không chép tay. Mỗi test phải cho firmware gốc qua và phải chặn được ít nhất một
mẫu cố ý làm hỏng. Danh sách đầy đủ ở [goal.md](goal.md).

## Tài liệu nghiên cứu cũ

[STATUS.md](STATUS.md), [HARDWARE.md](HARDWARE.md), [NAND-MAP.md](NAND-MAP.md),
[SWITCH-PORT.md](SWITCH-PORT.md), [WIFI-PORT.md](WIFI-PORT.md),
[DSL-PORT.md](DSL-PORT.md), [HANDOFF-HERMES.md](HANDOFF-HERMES.md),
[AGENTS.md](AGENTS.md). Chỗ nào mâu thuẫn với `goal.md` thì theo `goal.md`.

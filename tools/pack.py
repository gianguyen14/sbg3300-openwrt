#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Đóng gói file nạp cho SBG3300 từ firmware gốc của người dùng.

  pack.py cferam   <ra>          trích cferam.000
  pack.py tagged   <vao.w> <ra>  bọc ảnh OpenWrt theo khuôn file .bin gốc của Zyxel

Trang upload của bootloader (giữ reset khi bật nguồn) nhận file kiểu tag này.
File cứu máy chính là V1.01(AADY.9)C0.bin, không cần tạo gì thêm.
"""
import os
import struct
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stockproof.stock import PAYLOAD_OFF, Stock, bcm_crc  # noqa: E402

WFI = struct.pack(">4I", 0x5732, 0x63268, 3, 0)


def unwfi(image):
    body, crc, tail = image[:-20], image[-20:-16], image[-16:]
    if tail != WFI or struct.unpack(">I", crc)[0] != bcm_crc(body):
        raise SystemExit("ảnh WFI sai chip, sai loại flash hoặc sai CRC")
    return body


def tagged(stock, body):
    """Cùng độ dài với bản gốc, nên mọi trường kích thước trong tag giữ nguyên."""
    total = stock.tag["total"]
    if len(body) > total:
        raise SystemExit(f"ảnh {len(body)} byte lớn hơn bản gốc {total} byte")
    body = body.ljust(total, b"\xff")
    head = bytearray(stock.data[:PAYLOAD_OFF])
    # 216: CRC cả ảnh, trang upload kiểm. 220: CRC rootfs, bootloader kiểm mỗi
    # lần boot trên đủ rootfsLen byte. Phần đó chứa UBI mà OpenWrt ghi ngay lần
    # chạy đầu, nên phải để 0 (bootloader bỏ qua); để nguyên thì lần bật sau nó
    # xoá tag của bank này.
    head[216:224] = struct.pack(">II", bcm_crc(body), 0)
    head[236:240] = struct.pack(">I", bcm_crc(bytes(head[:236])))
    return bytes(head) + body + stock.data[PAYLOAD_OFF + total:]


def main(a):
    s = Stock()
    if a[:1] == ["cferam"] and len(a) == 2:
        out = s.cferam
    elif a[:1] == ["tagged"] and len(a) == 3:
        with open(a[1], "rb") as f:
            out = tagged(s, unwfi(f.read()))
    else:
        raise SystemExit(__doc__)
    with open(a[-1], "wb") as f:
        f.write(out)


if __name__ == "__main__":
    main(sys.argv[1:])

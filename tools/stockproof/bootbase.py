# SPDX-License-Identifier: GPL-2.0-or-later
"""Mô hình bootloader Zyxel/MitraStar nằm cố định ở block 0 của máy.

Mã máy của nó KHÔNG có trong file firmware. `cferam.000` trong file chỉ là CFE
mẫu của Broadcom (không biết board 963168MXH_17A). Vì thế:
  - chọn bank: chạy hàm getBootImageTag của kernel gốc (0x8021f2f8);
  - tìm và giải nén vmlinux.lz: chạy mã cferam.000, cùng họ CFE;
  - trình ghi: viết theo mã GPL của Zyxel (flashFsKernelImage, MSTC_MODIFY),
    khớp log máy thật: ghi ở 0xbc000000, boot ở 0xbc020000 và 0xb8040000.
"""
import struct

from .cfe_emu import (BLK, FLASH_SIZE, LIVE_LAYOUT, NVRAM_LEN, NVRAM_OFF, Cfe, Nand,
                      make_nvram)
from .kmod import Machine
from .stock import PAYLOAD_OFF, TAG_LEN, bcm_crc

FLASH_BASE, IMAGE_BASE = 0xB8000000, 0xBFC00000
BANK_START = {1: BLK, 2: FLASH_SIZE // 2}
GET_TAG, GET_BOOT_TAG = 0x8021F15C, 0x8021F2F8


def num(tag, off, n):
    return int(tag[off:off + n].split(b"\0")[0] or b"0")


class _Raw:
    type, sh, syms = 2, [], []


class StockKernel:
    """Hàm đọc tag của kernel gốc, chạy trên NAND ảo."""

    def __init__(self, stock, nand, nvram):
        load, _, code = stock.vmlinux
        m = self.m = Machine(_Raw())
        m.w(load, code)
        nv = m.alloc(NVRAM_LEN)

        def info(mm):
            p = mm.args(1)[0]
            mm.w(p, bytes(84))
            mm.w32(p + 32, BLK)         # flash_rootfs_start_offset
            return 0

        def read(mm):
            b, off, buf, n = mm.args(4)
            d = nand.read(b, off, n)
            if d is None:
                return -1
            mm.w(buf, d)
            return n

        def readnv(mm):
            mm.w(nv, nvram())
            return nv
        for a, f in {
                0x80240584: lambda mm: FLASH_BASE + mm.args(1)[0] * BLK,
                0x802405F0: lambda mm: 4,
                0x802405CC: lambda mm: FLASH_SIZE,
                0x8024053C: lambda mm: FLASH_SIZE // BLK,
                0x80240560: lambda mm: BLK,
                0x802405A8: lambda mm: ((mm.args(1)[0] - FLASH_BASE) & 0xFFFFFFFF) // BLK,
                0x802404F4: read, 0x80222F68: info, 0x8021E978: readnv,
                0x800A2700: lambda mm: 0, 0x8035FC80: lambda mm: 0}.items():
            m.hook(a, f)

    def tag(self, bank):
        """(tag, khối chứa tag) hoặc None; CRC do chính kernel gốc kiểm."""
        p = self.m.call(GET_TAG, bank)
        return (self.m.r(p, TAG_LEN), self.m.r32(p + TAG_LEN)) if p else None

    def boot_tag(self):
        p = self.m.call(GET_BOOT_TAG)
        return (self.m.r(p, TAG_LEN), self.m.r32(p + TAG_LEN)) if p else None


class Device:
    """Máy ảo: bootloader ở block 0, hai bank, mỗi bank = khối tag + JFFS2."""

    def __init__(self, stock, bad=()):
        self.s, self.n = stock, Nand(bad)
        self.n.data[NVRAM_OFF:NVRAM_OFF + NVRAM_LEN] = make_nvram(layout=LIVE_LAYOUT)
        self.k = StockKernel(stock, self.n, lambda: bytes(
            self.n.data[NVRAM_OFF:NVRAM_OFF + NVRAM_LEN]))
        self.why = ""

    def accepts(self, f):
        """Kiểm tag và CRC như bộ nạp: hàm kiểm tag chạy từ mã gốc."""
        c = Cfe(self.s.cferam, Nand())
        c.w(0x84000000, f[:TAG_LEN])
        if c.call(0x8060904C, 0x84000000, 1) == -1:
            self.why = "tag bị từ chối"
        elif f[44:57] != b"963168MXH_17A" or f[4:8] != b"MSTC":
            self.why = "sai board hoặc sai hãng"
        elif num(f, 106, 10) + num(f, 128, 10) != num(f, 62, 10) or \
                bcm_crc(f[PAYLOAD_OFF:PAYLOAD_OFF + num(f, 62, 10)]) != \
                struct.unpack_from(">I", f, 216)[0]:
            self.why = "CRC ảnh sai"
        else:
            return True
        return False

    def bank_of(self, blk):
        return 2 if blk >= BANK_START[2] // BLK else 1

    def flash(self, f, cut=None):
        self.n.written.clear()
        self.n.erased.clear()
        if not self.accepts(f):
            return False
        cur = self.k.boot_tag()
        bank = 2 if cur and self.bank_of(cur[1]) == 1 else 1
        seqs = [num(t[0], 138, 4) for t in (self.k.tag(1), self.k.tag(2)) if t]
        blk = BANK_START[bank] // BLK
        while blk in self.n.bad:
            blk += 1
        size = num(f, 106, 10) + num(f, 128, 10) + PAYLOAD_OFF
        if f[206] == 1:                 # ImageDefault gắn phía sau
            size += 32 + num(f, size + 5, 10)
        t = bytearray(f[:TAG_LEN])
        t[94:106] = str(IMAGE_BASE + (blk + 1) * BLK).encode().ljust(12, b"\0")
        t[138:142] = str(max(seqs, default=0) + 1).encode().ljust(4, b"\0")
        t[236:240] = struct.pack(">I", bcm_crc(bytes(t[:236])))
        img = bytes(t) + f[TAG_LEN:size]
        self.n.cut_after = None if cut is None else self.n.ops + cut
        try:
            o = 0
            while o < len(img):
                self.n.erase(blk)
                if self.n.write(blk, 0, img[o:o + BLK]) > 0:
                    o += BLK
                blk += 1
        finally:
            self.n.cut_after = None
        return True

    def rootfs_crc_ok(self, tag, blk):
        """Phép kiểm lúc boot của bootloader trên máy (0x806084a8): bỏ qua khi
        trường CRC rootfs bằng 0; T3.7 kiểm bằng chính mã đó."""
        want, = struct.unpack_from(">I", tag, 220)
        if not want:
            return True
        size, data, b = num(tag, 106, 10), bytearray(), blk + 1
        while len(data) < size:     # trình ghi bỏ qua khối hỏng, đọc lại cũng vậy
            if b not in self.n.bad:
                data += self.n.data[b * BLK:(b + 1) * BLK]
            b += 1
        return bcm_crc(bytes(data[:size])) == want

    def boot(self):
        """(CPU, entry, bank, offset JFFS2) khi nhảy vào kernel, hoặc None."""
        cur = self.k.boot_tag()
        if cur and not self.rootfs_crc_ok(*cur):
            # bootloader xoá khối tag của bank hỏng rồi chỉ thử bank kia một lần
            self.n.data[cur[1] * BLK:(cur[1] + 1) * BLK] = b"\xff" * BLK
            cur = self.k.boot_tag()
            if cur and not self.rootfs_crc_ok(*cur):
                self.why = "CRC rootfs sai ở cả hai bank"
                return None
        if not cur:
            self.why = "không bank nào có tag hợp lệ"
            return None
        bank, view = self.bank_of(cur[1]), Nand(self.n.bad)
        view.data[:] = self.n.data
        o, e = (BANK_START[2], 0x7B00000) if bank == 1 else (BLK, BANK_START[2])
        view.data[o:e] = b"\xff" * (e - o)      # chỉ cho CFE thấy bank đã chọn
        c = Cfe(self.s.cferam, view, bank)
        r = c.boot()
        self.why = c.text.strip()[-90:]
        return (c, r[0], bank, (cur[1] + 1) * BLK) if r else None

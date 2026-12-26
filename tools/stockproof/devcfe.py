# SPDX-License-Identifier: GPL-2.0-or-later
"""Chạy mã bootloader lấy từ chính máy (dump mtd0) trên CPU MIPS giả lập.

Đây là CFE nằm ở block 0, không có trong file firmware của Zyxel nên không
được đưa vào Git; test nhận nó qua `--cferom`. Chỉ truy cập NAND, LED, printf,
giải nén và lệnh nhảy vào kernel được thay thế. Đọc tag, chọn bank, kiểm CRC,
quét JFFS2 tìm vmlinux.lz và xử lý khi CRC sai là mã của máy.
"""
import lzma
import struct

from unicorn import UC_ARCH_MIPS, UC_HOOK_CODE, UC_MODE_BIG_ENDIAN, UC_MODE_MIPS32, Uc, UcError
from unicorn import mips_const as M

from .cfe_emu import BLK, FLASH_SIZE, RAM

STAGE2 = 0x37D4                 # dòng LZMA của tầng hai trong block 0
LOAD = 0x80601000
F_BOOT_NAND = 0x80608214        # (địa chỉ rootfs của tag mới nhất, cho thử bank kia)
F_LAUNCH = 0x80608184
FLASH = 0xB8000000
G_WORKBUF = 0x80636840
G_PARTINFO = 0x806368A8         # FLASH_PARTITION_INFO; +32 = rootfs start offset
WORKBUF, STACK, RET = 0x81000000, 0x80F00000, 0x80500000


def stage2(cferom):
    return lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(cferom[STAGE2:])


class Boot:
    """Một lần bật máy. `nand` là 128 MiB; khối bị bootloader xoá ghi vào đó."""

    def __init__(self, cferom, nand):
        self.nand, self.erased, self.log, self.kernel = bytearray(nand), [], [], None
        u = self.u = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN)
        u.mem_map(0, RAM)
        u.mem_write(LOAD & 0x1FFFFFFF, stage2(cferom))
        self.w32(G_WORKBUF, WORKBUF)
        self.w32(G_PARTINFO + 32, BLK)
        self.hooks = {
            0x80615D8C: self._printf,
            0x8060396C: lambda *a: 4,                        # NAND
            0x8060385C: lambda *a: FLASH_SIZE // BLK,
            0x80603894: lambda *a: BLK,
            0x80603934: lambda *a: FLASH_SIZE,
            0x806038CC: lambda b, *a: FLASH + b * BLK,
            0x80603C10: lambda a, *_: (a - FLASH) // BLK,
            0x806037EC: self._read_block,                    # (khối, off, đệm, dài)
            0x80603138: self._read_addr,                     # (đệm, địa chỉ, dài)
            0x806037B4: self._erase,
            0x80604A98: lambda *a: 0, 0x80604A38: lambda *a: 0,   # LED
            0x80623CD0: self._unlzma,
            F_LAUNCH: self._launch,
        }
        for a in self.hooks:
            u.hook_add(UC_HOOK_CODE, self._code, begin=a, end=a)

    def w32(self, a, v):
        self.u.mem_write(a & 0x1FFFFFFF, struct.pack(">I", v))

    def r(self, a, n):
        return bytes(self.u.mem_read(a & 0x1FFFFFFF, n))

    def _code(self, u, addr, size, _):
        a = [u.reg_read(M.UC_MIPS_REG_4 + i) for i in range(4)]
        v = self.hooks[addr](*a)
        u.reg_write(M.UC_MIPS_REG_2, (v or 0) & 0xFFFFFFFF)
        u.reg_write(M.UC_MIPS_REG_PC, u.reg_read(M.UC_MIPS_REG_31))

    def _printf(self, fmt, *a):
        s = self.r(fmt, 160).split(b"\0")[0].decode("latin1").strip()
        self.log.append(s)

    def _read_block(self, blk, off, buf, n):
        o = blk * BLK + off
        self.u.mem_write(buf & 0x1FFFFFFF, bytes(self.nand[o:o + n]))
        return n

    def _read_addr(self, buf, addr, n, *_):
        o = addr - FLASH if addr >= FLASH else addr
        self.u.mem_write(buf & 0x1FFFFFFF, bytes(self.nand[o:o + n]))
        return n

    def _erase(self, blk, *_):
        self.erased.append(blk)
        self.nand[blk * BLK:(blk + 1) * BLK] = b"\xff" * BLK

    def _unlzma(self, src, length, dst, limit):
        self.kernel = (dst, self.r(src, length))
        return 0

    def _launch(self, *_):
        self.log.append("<nhảy vào kernel>")
        self.u.emu_stop()

    def run(self, rootfs_addr):
        u = self.u
        u.reg_write(M.UC_MIPS_REG_4, rootfs_addr)
        u.reg_write(M.UC_MIPS_REG_5, 1)
        u.reg_write(M.UC_MIPS_REG_29, STACK)
        u.reg_write(M.UC_MIPS_REG_31, RET)
        try:
            u.emu_start(F_BOOT_NAND, RET, count=2_000_000_000)
        except UcError as e:
            raise RuntimeError(f"{e} tại {u.reg_read(M.UC_MIPS_REG_PC):#x}; {self.log}") from e
        return self.log[-1:] == ["<nhảy vào kernel>"]

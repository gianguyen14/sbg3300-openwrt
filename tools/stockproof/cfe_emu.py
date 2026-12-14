# SPDX-License-Identifier: GPL-2.0-or-later
"""Chạy mã máy thật của cferam.000 (CFE gốc) trên CPU MIPS giả lập.

Chỉ 8 hàm của driver NAND (bảng flash_device_info) được thay bằng NAND ảo.
Phân loại file tải lên, kiểm CRC, chọn bank, ghi, tìm kernel và giải LZMA
đều do mã gốc thực hiện.
"""
import struct

from unicorn import (UC_ARCH_MIPS, UC_HOOK_CODE, UC_HOOK_MEM_INVALID,
                     UC_MODE_BIG_ENDIAN, UC_MODE_MIPS32, Uc, UcError)
from unicorn import mips_const as M

from .stock import bcm_crc

LOAD = 0x80601000 - 12          # tệp có 12 byte đầu (load, entry, length)
RAM = 128 << 20
CHIP_ID = 0x632680D0            # BCM63268 D0
BLK, PAGE = 0x20000, 2048
FLASH_SIZE = 128 << 20

# Địa chỉ hàm/biến trong cferam.000 của V1.01(AADY.9)C0
F_PRINTF = 0x8061332C
F_SLEEP = 0x806150C0
F_CLASSIFY = 0x8060D298         # sau khi tách thân HTTP: phân loại ảnh
F_CLASSIFY_END = 0x8060D36C
F_DO_FLASH = 0x8060D544         # gọi hàm ghi theo loại ảnh
F_WHOLE = 0x806096DC
F_TAGGED = 0x8060A124
F_BOOT = 0x80606F30             # chọn bank rồi nạp vmlinux.lz
F_FIND_CFERAM = 0x80609138
F_PARTS = 0x80602D9C            # tạo/kiểm bảng phân vùng trong NVRAM
F_NVRAM_GET = 0x80608C08
F_NVRAM_SET = 0x80608C6C
F_REBOOT = 0x80603C68
F_JUMP = 0x8060BC38             # nhảy vào kernel
G_FLASH = 0x8062D77C            # con trỏ flash_device_info
G_NANDINFO = 0x8062C708
G_IMG_PTR, G_IMG_LEN, G_IMG_TYPE = 0x8062DF08, 0x8062DF0C, 0x8062DF10
G_WORKBUF = 0x8062D6E0          # con trỏ bộ đệm đọc khối
G_HEAP = 0x8062D6E4
G_POOL = 0x8062E9B8
F_KMEMINIT = 0x80612800
HEAP_LEN = 0x100000              # lui a2,0x10 tại 0x8060b9cc
G_BOOT_BANK = 0x80600FFF
G_SEQ_CACHE = (0x8062DDDC, 0x8062DCDC)
G_BOOT_SEL = 0x8062E9A4         # bootline p=: '0' = ảnh mới nhất, '1' = ảnh trước
G_PARM_LEN = 0x8062DCD8
G_FORCED = 0x80600FF4

RET = 0x80500000                # địa chỉ trả về giả
SCRATCH = 0x80300000
IMG = 0x84000000

NVRAM_OFF, NVRAM_LEN = 0x580, 1024


class PowerCut(Exception):
    """Mô phỏng mất điện giữa lúc ghi."""


class CfeHang(Exception):
    pass


class Nand:
    """NAND ảo: 1024 khối, ghi chỉ kéo bit 1 -> 0, có khối hỏng."""

    def __init__(self, bad=()):
        self.data = bytearray(b"\xff") * FLASH_SIZE
        self.bad = set(bad)
        self.erased, self.written = [], []
        self.cut_after = None           # mất điện sau N thao tác
        self.ops = 0

    def _tick(self):
        self.ops += 1
        if self.cut_after is not None and self.ops > self.cut_after:
            raise PowerCut

    def erase(self, b):
        self._tick()
        if b in self.bad:
            return -1
        self.erased.append(b)
        self.data[b * BLK:(b + 1) * BLK] = b"\xff" * BLK
        return 1

    def write(self, b, off, buf):
        self._tick()
        if b in self.bad:
            return -1
        self.written.append(b)
        o = b * BLK + off
        cur = self.data[o:o + len(buf)]
        if cur.count(0xFF) == len(cur):
            self.data[o:o + len(buf)] = buf
        else:
            self.data[o:o + len(buf)] = bytes(x & y for x, y in zip(cur, buf))
        return len(buf)

    def read(self, b, off, n):
        if b in self.bad:
            return None
        return bytes(self.data[b * BLK + off:b * BLK + off + n])


# Bố cục trên máy thật: rootfs2 ở giữa chip (log: rootfs 0x4020000 = bank + khối tag)
LIVE_LAYOUT = ((0, 0x20000), (0x20000, 0x3FE0000), (0x4000000, 0x3AE0000),
               (0x7B00000, 0x400000), (0x7F00000, 0x100000))


def make_nvram(board=b"963168MXH_17A", layout=None):
    """NVRAM tối thiểu hợp lệ (không chứa MAC/serial thật)."""
    nv = bytearray(NVRAM_LEN)
    struct.pack_into(">I", nv, 0, 6)
    line = b"e=192.168.1.1:ffffff00 h=192.168.1.100 g= r=f f=vmlinux i=bcm963xx_fs_kernel d=1 p=0 "
    nv[4:4 + len(line)] = line
    nv[260:260 + len(board)] = board
    for i, (off, size) in enumerate(layout or ()):
        struct.pack_into(">I", nv, 592 + 4 * i, off // 1024)
        struct.pack_into(">I", nv, 612 + 4 * i, size // 1024)
    struct.pack_into(">I", nv, NVRAM_LEN - 4, 0)
    struct.pack_into(">I", nv, NVRAM_LEN - 4, bcm_crc(bytes(nv)))
    return bytes(nv)


class Cfe:
    def __init__(self, cferam, nand, boot_bank=1, boot_sel="0"):
        self.nand, self.log, self.jumped = nand, [], None
        self.rebooted = False
        self.calls = []
        u = self.u = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN)
        u.mem_map(0, RAM)
        u.mem_map(0x10000000, 0x10000)
        self.w(LOAD, cferam)
        self.w32(0xB0000000, CHIP_ID)
        self.w32(G_FLASH, G_NANDINFO)
        # Như mã khởi động 0x80601108..0x80601158: heap ngay sau BSS, rồi
        # 8 KiB stack, rồi bộ đệm nạp.
        heap, = struct.unpack_from(">I", cferam, 0x80601024 - LOAD)
        self.heap, self.workbuf = heap, heap + HEAP_LEN + 0x2000
        self.stack = heap + HEAP_LEN + 0x1FF8
        self.w32(G_HEAP, heap)
        self.w32(G_WORKBUF, self.workbuf)
        self.w8(G_BOOT_BANK, boot_bank)
        self.w8(G_BOOT_SEL, ord(boot_sel))
        self.fn = {}
        tbl = struct.unpack(">8I", self.r(G_NANDINFO + 36, 32))
        for a, f in zip(tbl, (self._erase, self._read, self._write, self._nsec,
                              self._secsize, self._memptr, self._getblk,
                              self._total)):
            self.fn[a] = f
        self.fn[F_PRINTF] = self._printf
        self.fn[F_SLEEP] = lambda *a: 0
        self.fn[F_REBOOT] = self._reboot
        self.fn[F_JUMP] = self._jump
        for a in set(self.fn) | self.trace:
            u.hook_add(UC_HOOK_CODE, self._code, begin=a, end=a)
        u.hook_add(UC_HOOK_MEM_INVALID, self._inv)
        self.fault = None
        self.call(F_KMEMINIT, G_POOL, heap, HEAP_LEN)

    # --- truy cập bộ nhớ -------------------------------------------------
    @staticmethod
    def pa(a):
        return a & 0x1FFFFFFF

    def r(self, a, n):
        return bytes(self.u.mem_read(self.pa(a), n))

    def w(self, a, b):
        self.u.mem_write(self.pa(a), bytes(b))

    def r32(self, a):
        return struct.unpack(">I", self.r(a, 4))[0]

    def w32(self, a, v):
        self.w(a, struct.pack(">I", v & 0xFFFFFFFF))

    def w8(self, a, v):
        self.w(a, bytes([v]))

    def cstr(self, a, n=512):
        return self.r(a, n).split(b"\0", 1)[0].decode("latin1")

    # --- NAND ảo ---------------------------------------------------------
    def _erase(self, b, *_):
        return self.nand.erase(b)

    def _read(self, b, off, buf, n):
        d = self.nand.read(b, off, n)
        if d is None:
            return 0
        self.w(buf, d)
        return n

    def _write(self, b, off, buf, n):
        r = self.nand.write(b, off, self.r(buf, n))
        return 0 if r < 0 else r

    def _nsec(self, *_):
        return FLASH_SIZE // BLK

    def _secsize(self, *_):
        return BLK

    def _memptr(self, b, *_):
        return 0xB8000000 + b * BLK

    def _getblk(self, a, *_):
        return ((a - 0xB8000000) & 0xFFFFFFFF) // BLK

    def _total(self, *_):
        return FLASH_SIZE

    # --- hàm hệ thống ----------------------------------------------------
    def _printf(self, fmt, a1, a2, a3):
        u, f = self.u, self.cstr(fmt)
        sp = u.reg_read(M.UC_MIPS_REG_29)
        args = [a1, a2, a3] + list(struct.unpack(">4I", self.r(sp + 16, 16)))
        out, i = "", 0
        while i < len(f):
            if f[i] != "%":
                out += f[i]
                i += 1
                continue
            j = i + 1
            while f[j] in "0123456789.-l":
                j += 1
            spec = f[i:j + 1].replace("l", "")
            c = f[j]
            if c == "%":
                out += "%"
            else:
                v = args.pop(0)
                if c == "s":
                    v = self.cstr(v)
                elif c == "d" and v & 0x80000000:
                    v -= 1 << 32
                elif c == "p":
                    spec = "%08x"
                elif c == "u":
                    spec = spec[:-1] + "d"
                elif c == "c":
                    v = chr(v & 0xFF)
                out += spec % v
            i = j + 1
        self.log.append(out)
        return len(out)

    def _reboot(self, *_):
        self.rebooted = True
        self.u.emu_stop()
        return 0

    def _jump(self, entry, *_):
        self.jumped = entry
        self.u.emu_stop()
        return 0

    def _code(self, u, addr, size, _):
        if addr in self.trace:
            self.calls.append(addr)
        f = self.fn.get(addr)
        if f is None:
            return
        a = [u.reg_read(M.UC_MIPS_REG_4 + i) for i in range(4)]
        try:
            v = f(*[x & 0xFFFFFFFF for x in a])
        except PowerCut as e:
            self.exc = e
            u.emu_stop()
            return
        u.reg_write(M.UC_MIPS_REG_2, v & 0xFFFFFFFF)
        u.reg_write(M.UC_MIPS_REG_PC, u.reg_read(M.UC_MIPS_REG_31))

    trace = {F_WHOLE, F_TAGGED, F_BOOT}

    def _inv(self, u, access, addr, size, value, _):
        self.fault = (access, addr, u.reg_read(M.UC_MIPS_REG_PC))
        return False

    # --- gọi mã gốc ------------------------------------------------------
    def run(self, start, until, args=(), limit=None):
        u = self.u
        self.exc = None
        for i, v in enumerate(args):
            u.reg_write(M.UC_MIPS_REG_4 + i, v & 0xFFFFFFFF)
        u.reg_write(M.UC_MIPS_REG_29, self.stack)
        u.reg_write(M.UC_MIPS_REG_31, RET)
        try:
            u.emu_start(start, until, count=limit or 0)
        except UcError as e:
            raise CfeHang(f"{e}; fault={self.fault}; "
                          f"pc={u.reg_read(M.UC_MIPS_REG_PC):#x}") from e
        if self.exc:
            raise self.exc
        v = u.reg_read(M.UC_MIPS_REG_2)
        return v - (1 << 32) if v & 0x80000000 else v

    def call(self, fn, *args):
        return self.run(fn, RET, args)

    @property
    def text(self):
        return "".join(self.log)

    def upload(self, image):
        """Nạp `image` như trang web CFE nhận được. Trả (loại, đã ghi?)."""
        self.w(IMG, image)
        self.w32(G_IMG_PTR, IMG)
        self.w32(G_IMG_LEN, len(image))
        self.w32(G_IMG_TYPE, 0)
        self.run(F_CLASSIFY, F_CLASSIFY_END)
        kind = self.r32(G_IMG_TYPE)
        before = len(self.nand.written)
        self.call(F_DO_FLASH)
        return kind, len(self.nand.written) > before

    def partitions(self):
        """Bảng phân vùng do chính CFE tính, đơn vị byte."""
        self.call(F_NVRAM_GET, SCRATCH)
        self.call(F_PARTS, SCRATCH)
        off = struct.unpack(">5I", self.r(SCRATCH + 592, 20))
        siz = struct.unpack(">5I", self.r(SCRATCH + 612, 20))
        return {n: (o * 1024, s * 1024) for n, o, s in
                zip(("boot", "rootfs1", "rootfs2", "data", "bbt"), off, siz)}

    def boot(self):
        """Boot bằng mã CFE gốc; trả (entry, địa chỉ nạp, tham số)."""
        for a in G_SEQ_CACHE:
            self.w(a, bytes(256))
        self.w32(G_PARM_LEN, 0)
        self.call(F_BOOT)
        if self.jumped is None:
            return None
        e = self.jumped
        p = self.r(e - 8, 8)
        params = None
        if p[:4] == b"BLPM":
            ptr, = struct.unpack(">I", p[4:])
            raw = self.r(ptr, e - 8 - ptr)
            params = [x.decode() for x in raw.split(b"\0") if x]
        return e, params

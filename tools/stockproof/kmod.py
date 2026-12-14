# SPDX-License-Identifier: GPL-2.0-or-later
"""Nạp module .ko / vmlinux ELF MIPS big-endian vào CPU giả lập và gọi hàm."""
import struct

from unicorn import (UC_ARCH_MIPS, UC_HOOK_CODE, UC_HOOK_MEM_INVALID,
                     UC_MODE_BIG_ENDIAN, UC_MODE_MIPS32, Uc, UcError)
from unicorn import mips_const as M

RAM = 256 << 20
MODULE_BASE = 0x81000000
STUBS = 0x8F000000
STACK = 0x8EFF0000
HEAP = 0x8C000000
RET = 0x8EFFFF00


class Elf:
    def __init__(self, data):
        self.d = data
        self.type, = struct.unpack_from(">H", data, 16)
        shoff, = struct.unpack_from(">I", data, 32)
        es, n, sx = struct.unpack_from(">HHH", data, 46)
        self.sh = [struct.unpack_from(">10I", data, shoff + i * es) for i in range(n)]
        self.names = [self._s(self.sh[sx][4] + h[0]) for h in self.sh]
        self.syms = []
        for h in self.sh:
            if h[1] == 2:
                st = self.sh[h[6]][4]
                for o in range(h[4], h[4] + h[5], 16):
                    nm, val, sz, info, _, shn = struct.unpack_from(">IIIBBH", data, o)
                    self.syms.append((self._s(st + nm), val, sz, info & 15, shn))

    def _s(self, o):
        return self.d[o:self.d.index(b"\0", o)].decode("latin1")

    def sym(self, name):
        for s in self.syms:
            if s[0] == name and s[4]:
                return s
        raise KeyError(name)


class Machine:
    """CPU + RAM; hàm ngoài được thay bằng hàm Python."""

    def __init__(self, elf, base=MODULE_BASE):
        u = self.u = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN)
        u.mem_map(0, RAM)
        self.elf, self.ext, self.heap = elf, {}, HEAP
        self.unknown = []
        self.exc = None
        self.addr = [0] * len(elf.sh)
        if elf.type == 1:
            self._load_rel(base)
        else:
            for h in elf.sh:
                if h[2] & 2 and h[1] != 8:
                    self.w(h[3], elf.d[h[4]:h[4] + h[5]])
        u.hook_add(UC_HOOK_CODE, self._stub, begin=STUBS, end=STUBS + 0xFFFFF)
        u.hook_add(UC_HOOK_MEM_INVALID, self._inv)
        self.fault = None

    def pa(self, a):
        return a & 0x1FFFFFFF

    def r(self, a, n):
        return bytes(self.u.mem_read(self.pa(a), n))

    def w(self, a, b):
        self.u.mem_write(self.pa(a), bytes(b))

    def r32(self, a):
        return struct.unpack(">I", self.r(a, 4))[0]

    def w32(self, a, v):
        self.w(a, struct.pack(">I", v & 0xFFFFFFFF))

    def alloc(self, n):
        a = self.heap
        self.heap += (n + 31) & ~31
        return a

    def _stubaddr(self, name):
        if name not in self.ext:
            self.ext[name] = [STUBS + len(self.ext) * 16, None]
        return self.ext[name][0]

    def stub(self, name, fn):
        """Gắn hàm Python cho một ký hiệu (ngoài hoặc trong module)."""
        if name in self.ext:
            self.ext[name][1] = fn
            return
        try:
            a = self.symaddr(name)
        except KeyError:
            return
        self.hook(a, fn)

    def hook(self, a, fn):
        """Thay hàm ở địa chỉ `a` bằng hàm Python."""
        self.u.hook_add(UC_HOOK_CODE, lambda u, ad, sz, _: self._call(fn),
                        begin=a, end=a)

    def symaddr(self, name):
        s = self.elf.sym(name)
        return (self.addr[s[4]] + s[1]) if self.elf.type == 1 else s[1]

    def _load_rel(self, base):
        e, a = self.elf, base
        for i, h in enumerate(e.sh):
            if h[2] & 2:
                al = max(h[8], 16)
                a = (a + al - 1) & ~(al - 1)
                self.addr[i] = a
                if h[1] != 8:
                    self.w(a, e.d[h[4]:h[4] + h[5]])
                a += h[5]

        def sval(k):
            s = e.syms[k]
            if s[4] == 0:
                return self._stubaddr(s[0])
            return (self.addr[s[4]] + s[1]) & 0xFFFFFFFF if s[4] < 0xFF00 else s[1]

        for h in e.sh:
            if h[1] != 9 or not self.addr[h[7]]:
                continue
            tgt, his = self.addr[h[7]], []
            for o in range(h[4], h[4] + h[5], 8):
                off, info = struct.unpack_from(">II", e.d, o)
                p, v, t = tgt + off, sval(info >> 8), info & 255
                w = self.r32(p)
                if t == 2:
                    self.w32(p, w + v)
                elif t == 4:
                    tg = (((w & 0x3FFFFFF) << 2) + v) & 0x0FFFFFFF
                    self.w32(p, (w & 0xFC000000) | (tg >> 2))
                elif t == 5:
                    his.append((p, w, v))
                elif t == 6:
                    lo = (w & 0xFFFF) - ((w & 0x8000) << 1)
                    for hp, hw, hv in his:
                        x = ((hw & 0xFFFF) << 16) + lo + hv
                        self.w32(hp, (hw & 0xFFFF0000) | (((x + 0x8000) >> 16) & 0xFFFF))
                    his = []
                    self.w32(p, (w & 0xFFFF0000) | ((lo + v) & 0xFFFF))
                else:
                    raise ValueError(f"relocation {t}")

    def args(self, n):
        u = self.u
        a = [u.reg_read(M.UC_MIPS_REG_4 + i) & 0xFFFFFFFF for i in range(4)]
        if n > 4:
            sp = u.reg_read(M.UC_MIPS_REG_29)
            a += struct.unpack(f">{n - 4}I", self.r(sp + 16, 4 * (n - 4)))
        return a[:n]

    def _call(self, fn):
        u = self.u
        try:
            v = fn(self)
        except Exception as e:      # không nuốt lỗi trong callback
            self.exc = e
            u.emu_stop()
            return
        u.reg_write(M.UC_MIPS_REG_2, (v or 0) & 0xFFFFFFFF)
        u.reg_write(M.UC_MIPS_REG_PC, u.reg_read(M.UC_MIPS_REG_31))

    def _stub(self, u, addr, size, _):
        i = (addr - STUBS) // 16
        name = list(self.ext)[i]
        fn = self.ext[name][1]
        if fn is None:
            self.unknown.append(name)
            fn = lambda m: 0
        self._call(fn)

    def _inv(self, u, access, addr, size, value, _):
        self.fault = (access, hex(addr), hex(u.reg_read(M.UC_MIPS_REG_PC)))
        return False

    def call(self, target, *args, until=RET, limit=50_000_000):
        u = self.u
        a = self.symaddr(target) if isinstance(target, str) else target
        self.exc = None
        u.reg_write(M.UC_MIPS_REG_29, STACK - 256)
        for i, v in enumerate(args):
            if i < 4:
                u.reg_write(M.UC_MIPS_REG_4 + i, v & 0xFFFFFFFF)
            else:
                self.w32(STACK - 256 + 16 + 4 * (i - 4), v)
        u.reg_write(M.UC_MIPS_REG_31, RET)
        u.reg_write(M.UC_MIPS_REG_25, a)
        try:
            u.emu_start(a, until, count=limit)
        except UcError as e:
            raise RuntimeError(f"{e}; fault={self.fault}") from e
        if self.exc:
            raise self.exc
        return u.reg_read(M.UC_MIPS_REG_2) & 0xFFFFFFFF


class B53SpiSlave:
    """Mô hình chip BCM531x5 ở chế độ SPI, ghi lại byte trên dây."""

    def __init__(self, regs=None):
        self.regs = dict(regs or {})        # (page, reg) -> bytes (LE trên dây)
        self.page, self.cmd, self.wire, self.writes = 0, None, [], []
        self.data = b""

    def xfer(self, tx, nrx):
        """Một lần kéo CS: gửi tx rồi nhận nrx byte."""
        tx = bytes(tx)
        self.wire.append((tx.hex(), nrx))
        op, reg = tx[0], tx[1]
        if op & 0xF0 != 0x60:
            raise ValueError(f"mã lệnh SPI lạ {op:#x}")
        if op & 1:                                  # ghi
            if reg == 0xFF:
                self.page = tx[2]
            else:
                self.regs[(self.page, reg)] = tx[2:]
                self.writes.append((self.page, reg, tx[2:]))
            return b""
        if reg == 0xFE:                             # trạng thái
            return bytes([0x20 if self.cmd is not None else 0x00])[:nrx]
        if reg == 0xF0:                             # cổng dữ liệu
            out = self.data[:nrx].ljust(nrx, b"\0")
            self.data = self.data[nrx:]
            return out
        self.cmd = reg
        self.data = self.regs.get((self.page, reg), bytes(8))
        return self.data[:1].ljust(nrx, b"\0")

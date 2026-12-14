# SPDX-License-Identifier: GPL-2.0-or-later
"""Rút sự thật phần cứng trực tiếp từ firmware gốc (không có hằng số đáp án)."""
import struct
from functools import cached_property

from .cfe_emu import NVRAM_LEN, NVRAM_OFF, Cfe, Nand, make_nvram
from .kmod import B53SpiSlave, Elf, Machine

ENET_KO = "lib/modules/2.6.30/extra/bcm_enet.ko"
WL_KO = "lib/modules/2.6.30/extra/wl.ko"
WL_MAP = "etc/wlan/bcm6362_map.bin"
# Mã trường trong bảng board: suy ra từ thứ tự giá trị, được kiểm chéo ở T0
ID_BOARD, ID_MAC0, ID_MAC1 = 0x00, 0x20, 0x21
ID_PHYADDR, ID_CFG, ID_MAP, ID_PHY0 = 0x22, 0x23, 0x24, 0x25
BUS = {1: "ls-spi", 2: "mdio", 3: "mmap", 4: "hs-spi"}


class Oracle:
    def __init__(self, stock):
        self.s = stock

    @cached_property
    def board_table(self):
        """[(offset, id, value)] của đúng board ghi trong tag firmware."""
        load, _, k = self.s.vmlinux
        name = self.s.tag["board"].encode() + b"\0"
        p = k.find(name)
        while p >= 0:
            t = k.find(struct.pack(">II", 0, load + p))
            if t >= 0:
                out, o = [], t
                while True:
                    i, v = struct.unpack_from(">II", k, o)
                    if out and i == 0:
                        return out
                    out.append((o, i, v))
                    o += 8
            p = k.find(name, p + 1)
        raise LookupError("không thấy bảng board")

    def _mac(self, first):
        out, on = {"phy": {}}, False
        for o, i, v in self.board_table:
            if i in (ID_MAC0, ID_MAC1, 0x30):
                on = i == first
                continue
            if not on:
                continue
            if i == ID_CFG:
                out["type"], out["type_off"] = v >> 16, o + 4
            elif i == ID_MAP:
                out["map"], out["map_off"] = v, o + 4
            elif ID_PHY0 <= i < ID_PHY0 + 8:
                out["phy"][i - ID_PHY0] = v
        out["ports"] = [b for b in range(16) if out["map"] >> b & 1]
        return out

    @cached_property
    def intsw(self):
        return self._mac(ID_MAC0)

    @cached_property
    def extsw(self):
        return self._mac(ID_MAC1)

    @cached_property
    def enet(self):
        return Elf(self.s.file(ENET_KO))

    def access(self, typ):
        """Cho driver gốc giải mã kiểu bus của switch: (bus, chip select)."""
        m = Machine(self.enet)
        a, b = m.alloc(4), m.alloc(4)
        m.w32(b, 0xFFFFFFFF)
        m.call("get_ext_switch_access_info", typ, a, b)
        cs = m.r32(b)
        return BUS[m.r32(a)], None if cs == 0xFFFFFFFF else cs

    @cached_property
    def spi_params(self):
        """Chạy đoạn probe gốc tới lệnh đặt chỗ SPI và lấy tham số."""
        m, got = Machine(self.enet), {}

        def reserve(mm):
            bus, ss, hz, mode, ctrl = mm.args(5)
            got.update(hz=hz, mode=mode, ctrl=ctrl)
            mm.u.emu_stop()
        m.stub("BcmSpiReserveSlave2", reserve)
        s = self.enet.sym("bcm63xx_enet_probe")
        base = m.addr[s[4]] + s[1]
        # tìm lệnh lui v0,%hi(BcmSpiReserveSlave2) rồi lùi về đầu khối
        tgt = m.ext["BcmSpiReserveSlave2"][0]
        hi = (tgt + 0x8000) >> 16
        for pc in range(base, base + s[2], 4):
            if m.r32(pc) == 0x3C020000 | hi and \
                    m.r32(pc + 8) == 0x24420000 | (tgt & 0xFFFF):
                break
        else:
            raise LookupError("không thấy lời gọi BcmSpiReserveSlave2")
        got["offset"] = pc - base
        m.call(pc - 16)
        return got

    def spi_wire(self, op, page, reg, data=None, length=4, regs=None, cs=0):
        """Byte trên dây SPI do chính driver gốc phát ra."""
        m, chip = Machine(self.enet), B53SpiSlave(regs)

        def sync(mm):
            tx, rx, pre, n, bus, ss = mm.args(6)
            if pre:
                mm.w(rx, chip.xfer(mm.r(tx, pre), n))
            else:
                chip.xfer(mm.r(tx, n), 0)
            chip.cs = ss
            return 0
        m.stub("BcmSpiSyncTrans", sync)
        buf = m.alloc(16)
        if op == "read":
            m.call("bcmsw_spi_rreg", 1, cs, 0, page, reg, buf, length)
            return chip, m.r(buf, length)
        m.w(buf, data)
        m.call("bcmsw_spi_wreg", 1, cs, 0, page, reg, buf, len(data))
        return chip, None

    @cached_property
    def partitions(self):
        n = Nand()
        n.data[NVRAM_OFF:NVRAM_OFF + NVRAM_LEN] = make_nvram()
        return Cfe(self.s.cferam, n).partitions()

    def gpio(self, v):
        """Giá trị GPIO của bảng board: (số, nối tiếp?, mức tích cực thấp?)."""
        return v >> 16 & 0x3FFF, bool(v >> 16 & 0x4000), bool(v >> 16 & 0x8000)

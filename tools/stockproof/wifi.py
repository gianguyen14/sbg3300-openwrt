# SPDX-License-Identifier: GPL-2.0-or-later
"""Chạy phần PHY của wl.ko gốc và b43.ko của bản build trên cùng mô hình thanh ghi.

Mỗi bên ghi lại lệnh ghi radio ('R', địa chỉ, giá trị), PHY ('P', ...) và bảng.
Hàm đọc trả giá trị đã ghi trước đó (0 nếu chưa ghi), nên hai bên đi cùng
nhánh khi phần cứng giống nhau.
"""
import struct

from unicorn import UC_HOOK_CODE

from .kmod import Elf, Machine

WL = "lib/modules/2.6.30/extra/wl.ko"
WL_MAP = "etc/wlan/bcm6362_map.bin"
CHIP = 0x6362
PHY_REV = 8                 # D11 core rev 22 → N-PHY rev 8 (dmesg máy thật)

# vị trí trường trong wl gốc (phy_info_t / shared_phy_t), đọc từ mã
# wlc_phy_shared_attach, wlc_phy_txpower_ipa_upd, wlc_phy_switch_radio_nphy
PI_SH, PI_NPHY, PI_PHYREV, PI_RADIOREV = 28, 168, 192, 200
PI_BW, PI_EXTPA2G, PI_IPA2G = 222, 317, 19020
SH_CHIP, SH_CHIPREV, SH_CHIPPKG, SH_SROMREV = 40, 44, 48, 52
SH_BOARDREV, SH_BOARDFLAGS, SH_BOARDFLAGS2 = 72, 80, 84


def board(stock):
    """Thông số board trong SPROM gốc (/etc/wlan/bcm6362_map.bin, từ 16 bit big-endian)."""
    d = stock.file(WL_MAP)
    w = lambda o: struct.unpack_from(">H", d, o)[0]   # noqa: E731
    return {"boardrev": w(0x82), "boardflags": w(0x84) | w(0x86) << 16,
            "boardflags2": w(0x88) | w(0x8A) << 16, "extpa2g": (w(0xAE) >> 1) & 3,
            "elna2g": w(0xBA) & 0xFF, "elna5g": w(0xBA) >> 8}


def _regs(m, log, names):
    """Gắn hàm đọc/ghi/mask/set/maskset cho một kho thanh ghi."""
    def add(kind, store, rd, wr, mod=None, and_=None, or_=None, maskset=None):
        def get(mm):
            return store.get(mm.args(2)[1] & 0xFFFF, 0)

        def put(a, v):
            a &= 0xFFFF
            store[a] = v & 0xFFFF
            log.append((kind, a, store[a]))

        def w(mm):
            _, a, v = mm.args(3)
            put(a, v)

        def md(mm):                                     # (a, mask, val)
            _, a, k, v = mm.args(4)
            put(a, store.get(a & 0xFFFF, 0) & ~k | v & k)

        def an(mm):
            _, a, v = mm.args(3)
            put(a, store.get(a & 0xFFFF, 0) & v)

        def orr(mm):
            _, a, v = mm.args(3)
            put(a, store.get(a & 0xFFFF, 0) | v)

        def ms(mm):                                     # (a, mask, set)
            _, a, k, v = mm.args(4)
            put(a, store.get(a & 0xFFFF, 0) & k | v)
        for n, f in ((rd, get), (wr, w), (mod, md), (and_, an), (or_, orr), (maskset, ms)):
            if n:
                names[n] = f
    return add


def _common(m):
    def memset(mm):
        a, c, n = mm.args(3)
        mm.w(a, bytes([c & 0xFF]) * n)
        return a

    def memcpy(mm):
        d, s, n = mm.args(3)
        mm.w(d, mm.r(s, n))
        return d

    def kmalloc(mm):
        n = mm.args(1)[0]
        a = mm.alloc(n)
        mm.w(a, bytes(n))
        return a
    for n, f in (("memset", memset), ("memcpy", memcpy), ("memmove", memcpy),
                 ("__kmalloc", kmalloc), ("kfree", lambda mm: 0)):
        m._stubaddr(n)
        m.ext[n][1] = f


def _span(m, fn, log):
    """Ghi lại (đầu, cuối) chỉ số log của mỗi lần hàm `fn` chạy."""
    spans, ra = [], []
    entry = m.symaddr(fn)

    def enter(u, a, s, _):
        from unicorn import mips_const as M
        r = u.reg_read(M.UC_MIPS_REG_31)
        ra.append(len(log))
        h = []

        def leave(u2, a2, s2, _2):
            spans.append((ra.pop(), len(log)))
            u2.hook_del(h[0])
        h.append(u.hook_add(UC_HOOK_CODE, leave, begin=r, end=r))
    m.u.hook_add(UC_HOOK_CODE, enter, begin=entry, end=entry)
    return spans


class StockWl:
    """wl.ko gốc, chip BCM6362, PHY rev 8."""
    _elf = {}

    def __init__(self, stock, radiorev, ipa=False):
        data = stock.file(WL)
        e = self._elf.setdefault(id(stock), Elf(data))
        m = self.m = Machine(e)
        b = board(stock)
        self.log, self.radio, self.phy, self.tab, self.mhf = [], {}, {}, {}, {}
        pi, sh = self.pi, self.sh = m.alloc(0x20000), m.alloc(0x1000)
        pi_nphy = m.alloc(0x10000)
        m.w(pi, bytes(0x20000))
        m.w(sh, bytes(0x1000))
        m.w(pi_nphy, bytes(0x10000))
        m.w32(pi + PI_SH, sh)
        m.w32(pi + PI_NPHY, pi_nphy)
        m.w(pi_nphy + 658, bytes([b["elna2g"], b["elna5g"]]))
        m.w32(pi + PI_PHYREV, PHY_REV)
        m.w(pi + PI_RADIOREV, bytes([radiorev]))
        m.w(pi + PI_BW, b"\x10\x00")                   # 20 MHz
        m.w(pi + PI_EXTPA2G, bytes([2 if ipa else b["extpa2g"]]))
        m.w(pi + PI_IPA2G, bytes([int(ipa)]))
        for off, v in ((SH_CHIP, CHIP), (SH_CHIPREV, 1), (SH_CHIPPKG, 0), (SH_SROMREV, 8),
                       (SH_BOARDREV, b["boardrev"]), (SH_BOARDFLAGS, b["boardflags"]),
                       (SH_BOARDFLAGS2, b["boardflags2"])):
            m.w32(sh + off, v)
        names = {}
        add = _regs(m, self.log, names)
        add("R", self.radio, "read_radio_reg", "write_radio_reg", mod="mod_radio_reg",
            and_="and_radio_reg", or_="or_radio_reg")
        add("P", self.phy, "phy_reg_read", "phy_reg_write", mod="phy_reg_mod",
            and_="phy_reg_and", or_="phy_reg_or")

        def tw(tid, off, n, width, data):
            sz = width // 8
            v = tuple(int.from_bytes(m.r(data + i * sz, sz), "big") for i in range(n))
            for i, x in enumerate(v):
                self.tab[(tid, off + i)] = x
            self.log.append(("T", tid, off, v))

        def tr(tid, off, n, width, data):
            sz = width // 8
            for i in range(n):
                m.w(data + i * sz, self.tab.get((tid, off + i), 0).to_bytes(sz, "big"))

        def nphy(f):
            def g(mm):
                _, tid, n, off, width, data = mm.args(6)
                f(tid, off, n, width, data)
            return g

        def info(f):
            def g(mm):
                ptr, n, tid, off, width = struct.unpack(">5I", mm.r(mm.args(2)[1], 20))
                f(tid, off, n, width, ptr)
            return g
        names.update({"wlc_phy_table_write_nphy": nphy(tw), "wlc_phy_table_read_nphy": nphy(tr),
                      "wlc_phy_write_table": info(tw), "wlc_phy_read_table": info(tr)})
        def mhf(mm):
            _, idx, mask, val, _ = mm.args(5)
            idx &= 0xFF
            self.mhf[idx] = (self.mhf.get(idx, 0) & ~mask) | (val & mask)
            return 0
        names["wlapi_bmac_mhf"] = mhf
        for n in ("osl_delay", "wlc_phyreg_enter", "wlc_phyreg_exit", "wlc_radioreg_enter",
                  "wlc_radioreg_exit", "wlapi_bmac_bw_set"):
            names[n] = lambda mm: 0
        for n, f in names.items():
            m.stub(n, f)
        _common(m)
        self.init_spans = _span(m, "wlc_phy_init_radio_regs_allbands", self.log)

    def call(self, fn, *args):
        s = len(self.log)
        r = self.m.call(fn, self.pi, *args, limit=200_000_000)
        return r, self.log[s:]

    def up(self):
        """Bật radio rồi khởi tạo PHY, như wlc_phy_init lần đầu."""
        self.call("wlc_phy_switch_radio_nphy", 1)
        self.call("wlc_phy_init_nphy")
        return self

    def channel(self, ch):
        return self.call("wlc_phy_chanspec_set_nphy", 0x1000 | ch)[1]     # 2,4 GHz, 20 MHz


class B43:
    """b43.ko của bản build; vị trí trường lấy từ offsets_b43.o."""

    def __init__(self, ko, types, radiorev, ipa=False, poke=(), sprom_vals=None, chip_id=CHIP):
        m = self.m = Machine(Elf(ko))
        o = types.offs
        self.log, self.radio, self.phy, self.tab, self.mmio, self.shm = [], {}, {}, {}, {}, {}

        def new(n):
            a = m.alloc(n)
            m.w(a, bytes(n))
            return a
        szd = dict(zip(("wldev", "phyn", "hw", "wl", "bus", "sprom"),
                       o("sz", "b43_wldev", "b43_phy_n", "ieee80211_hw", "b43_wl",
                         "b43_bus_dev", "ssb_sprom")))
        self.dev, self.wl, self.hw = new(szd["wldev"]), new(szd["wl"]), new(szd["hw"])
        self.phyn, self.bus, self.chan = new(szd["phyn"]), new(szd["bus"]), new(64)
        self.sprom = sprom = new(szd["sprom"])
        if sprom_vals:
            bfl_o, el2_o, el5_o = o("ssb_sprom", "boardflags_lo", "elna2g", "elna5g")
            m.w(sprom + bfl_o, (sprom_vals.get("boardflags_lo", 0) & 0xFFFF).to_bytes(2, "big"))
            m.w(sprom + el2_o, bytes([sprom_vals.get("elna2g", 0) & 0xFF]))
            m.w(sprom + el5_o, bytes([sprom_vals.get("elna5g", 0) & 0xFF]))
        d_dev, d_wl, d_phy = o("b43_wldev", "dev", "wl", "phy")
        p_type, p_rev, p_rver, p_rrev, p_n = o("b43_phy", "type", "rev", "radio_ver", "radio_rev", "n")
        m.w32(self.dev + d_dev, self.bus)
        m.w32(self.dev + d_wl, self.wl)
        ph = self.dev + d_phy
        m.w(ph + p_type, bytes([4]))                   # B43_PHYTYPE_N
        m.w(ph + p_rev, bytes([PHY_REV]))
        m.w(ph + p_rver, (0x2057).to_bytes(2, "big"))
        m.w(ph + p_rrev, bytes([radiorev]))
        m.w32(ph + p_n, self.phyn)
        m.w(self.phyn + o("b43_phy_n", "ipa2g_on")[0], bytes([int(ipa)]))
        m.w32(self.wl + o("b43_wl", "hw")[0], self.hw)
        hc, hwidth = o("ieee80211_hw", "chan", "width")
        m.w32(self.hw + hc, self.chan)
        m.w32(self.hw + hwidth, 1)                     # NL80211_CHAN_WIDTH_20
        cid, csp = o("b43_bus_dev", "chip_id", "bus_sprom")
        m.w(self.bus + cid, chip_id.to_bytes(2, "big"))
        m.w32(self.bus + csp, sprom)
        self.c_band, self.c_freq, self.c_hw = o("ieee80211_channel", "band", "center_freq", "hw_value")
        names = {}
        add = _regs(m, self.log, names)
        add("R", self.radio, "b43_radio_read", "b43_radio_write", and_="b43_radio_mask",
            or_="b43_radio_set", maskset="b43_radio_maskset")
        add("P", self.phy, "b43_phy_read", "b43_phy_write", and_="b43_phy_mask",
            or_="b43_phy_set", maskset="b43_phy_maskset")

        def nsz(off):
            return {0x10000000: 1, 0x20000000: 2, 0x30000000: 4}.get(off & 0xF0000000, 4)

        def ntw(mm):
            _, off, v = mm.args(3)
            k = ((off >> 10) & 0x3F, off & 0x3FF)
            self.tab[k] = v
            self.log.append(("T", k[0], k[1], (v,)))

        def ntwb(mm):
            _, off, n, data = mm.args(4)
            tid, idx, sz = (off >> 10) & 0x3F, off & 0x3FF, nsz(off)
            vals = tuple(int.from_bytes(m.r(data + i * sz, sz), "big") for i in range(n))
            for i, x in enumerate(vals):
                self.tab[(tid, idx + i)] = x
            self.log.append(("T", tid, idx, vals))

        def ntr(mm):
            _, off = mm.args(2)
            return self.tab.get(((off >> 10) & 0x3F, off & 0x3FF), 0)

        def ntrb(mm):
            _, off, n, data = mm.args(4)
            tid, idx, sz = (off >> 10) & 0x3F, off & 0x3FF, nsz(off)
            for i in range(n):
                m.w(data + i * sz, self.tab.get((tid, idx + i), 0).to_bytes(sz, "big"))

        def shm_r16(mm):
            _, routing, off = mm.args(3)
            return self.shm.get((routing & 0xFFFF, off & 0xFFFF), 0)

        def shm_w16(mm):
            _, routing, off, val = mm.args(4)
            self.shm[(routing & 0xFFFF, off & 0xFFFF)] = val & 0xFFFF

        names.update({"b43_ntab_write": ntw, "b43_ntab_write_bulk": ntwb,
                      "b43_ntab_read": ntr, "b43_ntab_read_bulk": ntrb,
                      "b43_shm_read16": shm_r16, "b43_shm_write16": shm_w16,
                      "__udelay": lambda mm: 0, "usleep_range_state": lambda mm: 0})
        for n, f in names.items():
            m.stub(n, f)

        def r16(mm):
            return self.mmio.get(mm.args(2)[1] & 0xFFFF, 0)

        def w16(mm):
            _, a, v = mm.args(3)
            self.mmio[a & 0xFFFF] = v
        for n, f in (("read16", r16), ("read32", r16), ("write16", w16), ("write32", w16)):
            m.w32(self.bus + o("b43_bus_dev", n)[0], m._stubaddr("bus_" + n))
            m.ext["bus_" + n][1] = f
        m._stubaddr("cfg80211_get_chandef_type")
        m.ext["cfg80211_get_chandef_type"][1] = lambda mm: 1      # NL80211_CHAN_HT20
        _common(m)
        for sym, off, val in poke:                      # mẫu hỏng: sửa dữ liệu trong module
            m.w(m.symaddr(sym) + off, val)

    def call(self, fn, *args):
        s = len(self.log)
        r = self.m.call(fn, self.dev, *args, limit=200_000_000)
        return r, self.log[s:]

    def channel(self, ch):
        freq = 2484 if ch == 14 else 2407 + 5 * ch
        self.m.w32(self.chan + self.c_band, 0)          # NL80211_BAND_2GHZ
        self.m.w32(self.chan + self.c_freq, freq)
        self.m.w(self.chan + self.c_hw, ch.to_bytes(2, "big"))
        r, log = self.call("b43_nphy_op_switch_channel", ch)
        if r:
            raise RuntimeError(f"b43 không đặt được kênh {ch}: {r - (1 << 32)}")
        return log

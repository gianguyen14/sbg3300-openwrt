# SPDX-License-Identifier: GPL-2.0-or-later
"""T5.6–T5.14: b43 của bản build lập trình radio 2057 rev 12 giống wl.ko gốc.

Máy thật báo radio 0x2057 rev 12, PA ngoài (FEM2G extpa_gain 3 trong SPROM gốc).
Hai driver chạy trên cùng mô hình thanh ghi; so lệnh ghi radio từng bước.
"""
import struct

from unicorn import UC_HOOK_MEM_WRITE

from .checks_hw import Types  # noqa: F401  (ctx.b43types là Types)
from .framework import Row, check, mutant
from .kmod import Elf, Machine
from .wifi import B43, CHIP, StockWl, board

REV = 12
CHANNELS = range(1, 15)
# Thanh ghi 5 GHz trong bảng kênh của wl; bảng kênh 2,4 GHz của b43 không có
# trường cho chúng (b43 rev 8 có sẵn cũng vậy). wl ghi 0 vào chúng ở 2,4 GHz.
REG_5G = {0x043: "LOGEN_MX5G_TUNE", 0x04A: "LOGEN_INDBUF5G_TUNE",
          0x070: "PGA_BOOST_TUNE_CORE0", 0x073: "TXMIX5G_BOOST_TUNE_CORE0",
          0x074: "PAD5G_TUNE_MISC_PUS_CORE0", 0x0A0: "LNA5G_TUNE_CORE0",
          0x0F5: "PGA_BOOST_TUNE_CORE1", 0x0F8: "TXMIX5G_BOOST_TUNE_CORE1",
          0x0F9: "PAD5G_TUNE_MISC_PUS_CORE1", 0x125: "LNA5G_TUNE_CORE1"}
_cache = {}


def stock(x):
    """Lệnh ghi của wl gốc: bảng khởi tạo radio, ghi radio mỗi kênh, bảng gain ePA."""
    k = id(x.stock)
    if k not in _cache:
        w = StockWl(x.stock, REV)
        w.call("wlc_phy_switch_radio_nphy", 1)
        (a, b), = w.init_spans
        init = [e[1:] for e in w.log[a:b] if e[0] == "R"]
        w.call("wlc_phy_init_nphy")
        chans = {c: [e[1:] for e in w.channel(c) if e[0] == "R"] for c in CHANNELS}
        p, _ = w.call("wlc_phy_get_epa_gaintbl_nphy")
        _cache[k] = init, chans, w.m.r(p, 512)
    return _cache[k]


def b43(x, **kw):
    return B43(x.b43, x.b43types, getattr(x, "rev", REV), poke=getattr(x, "poke", ()), **kw)


def fmt(log):
    return [f"{a:#05x}={v:#04x}" for a, v in log]


@check("T5", "T5.6", "b43 nạp bảng khởi tạo radio 2057 rev 12 giống wl gốc",
       "wl.ko gốc", ["b43", "b43types"])
def t5_radio_init(x):
    init, _, _ = stock(x)
    _, log = b43(x).call("r2057_upload_inittabs")
    got = [e[1:] for e in log if e[0] == "R"]
    return Row("wl.ko: wlc_phy_switch_radio_nphy → wlc_phy_init_radio_regs_allbands(regs_2057_rev12)",
               f"{len(init)} lệnh ghi {fmt(init[:3])}…", f"{len(got)} lệnh ghi {fmt(got[:3])}…",
               bool(init) and got == init)


@mutant(t5_radio_init, "một giá trị trong bảng khởi tạo sai")
def _(x):
    x.poke = [("r2057_rev12_init", 2, b"\x00\x5a")]


@mutant(t5_radio_init, "dùng bảng của rev 8")
def _(x):
    x.rev = 8


@check("T5", "T5.7", "b43 đặt kênh 1–14 (2,4 GHz) với đúng lệnh ghi radio như wl gốc",
       "wl.ko gốc", ["b43", "b43types"])
def t5_channels(x):
    _, chans, _ = stock(x)
    dev, bad, n = b43(x, ipa=getattr(x, "ipa", False)), [], 0
    for c in CHANNELS:
        if any(v for a, v in chans[c] if a in REG_5G):
            raise ValueError(f"wl ghi giá trị khác 0 vào thanh ghi 5 GHz ở kênh {c}")
        want = [e for e in chans[c] if e[0] not in REG_5G]
        got = [e[1:] for e in dev.channel(c) if e[0] == "R"]
        n += len(got)
        if got != want:
            bad.append((c, fmt(want), fmt(got)))
    return Row("wl.ko: wlc_phy_chanspec_set_nphy(0x1001…0x100e), bỏ 10 thanh ghi 5 GHz (wl ghi 0)",
               f"{sum(len(v) for v in chans.values())} lệnh ghi radio trên 14 kênh",
               f"{n} lệnh ghi radio" + (f"; khác ở kênh {[b[0] for b in bad]}: {bad[0][1:]}" if bad else ""),
               not bad)


@mutant(t5_channels, "một byte bảng kênh 1 sai")
def _(x):
    x.poke = [("b43_nphy_chantab_phy_rev8_radio_rev12", 2, b"\xaa")]


@mutant(t5_channels, "dùng bảng kênh và trình tự của rev 8")
def _(x):
    x.rev = 8


@mutant(t5_channels, "thiếu 12 lệnh ghi riêng của rev 12 (nhánh PA trong)")
def _(x):
    x.ipa = True


@check("T5", "T5.8", "b43 chọn bảng gain phát PA ngoài 2,4 GHz giống wl gốc",
       "wl.ko gốc", ["b43", "b43types"])
def t5_epa_gain(x):
    _, _, want = stock(x)
    dev = b43(x)
    p, _ = dev.call("b43_nphy_get_tx_gain_table")
    got = dev.m.r(p, 512) if p else b""
    return Row("wl.ko: wlc_phy_get_epa_gaintbl_nphy → nphy_tpc_txgain_epa_2057rev7",
               f"128 từ, đầu {want[:8].hex()}", f"{len(got) // 4} từ, đầu {got[:8].hex()}",
               got == want)


@mutant(t5_epa_gain, "một mức gain sai")
def _(x):
    x.poke = [("b43_ntab_tx_gain_epa_2057_rev7_2g", 40, b"\x00\x00\x00\x00")]


@mutant(t5_epa_gain, "radio rev khác (không có bảng)")
def _(x):
    x.rev = 9


def _seed_workarounds(obj):
    """Đặt giá trị khởi đầu khác 0 cho BCAP/SCAP, INITGAIN và rfseq để kiểm RMW."""
    obj.radio[0x16B] = 0x05                      # R2057_RCCAL_BCAP_VAL
    obj.radio[0x16A] = 0x07                      # R2057_RCCAL_SCAP_VAL
    obj.phy[0x020] = obj.phy[0x2A7] = 0x0007     # INITGAIN_A (lna1 = 3)
    obj.phy[0x021] = obj.phy[0x2A8] = 0x0712     # INITGAIN_B (hpvga2 = 7, low = 0x12)
    obj.phy[0x023] = obj.phy[0x2AA] = 0x0005     # CLIP_HIGAIN_B (giữ 4 bit thấp)
    obj.tab[(7, 0x106)] = obj.tab[(7, 0x107)] = 0x7343


@check("T5", "T5.9", "b43 lập trình workarounds, RX gainctrl (eLNA), AUX ADC và HOSTF5 giống wl gốc",
       "wl.ko gốc", ["b43", "b43types"])
def t5_workarounds(x):
    b = board(x.stock)
    w = StockWl(x.stock, REV)
    _seed_workarounds(w)
    w.call("wlc_phy_workarounds_nphy")

    sp = {"boardflags_lo": getattr(x, "bfl_lo", b["boardflags"] & 0xFFFF),
          "elna2g": getattr(x, "elna2g", b["elna2g"]), "elna5g": b["elna5g"]}
    dev = b43(x, sprom_vals=sp)
    _seed_workarounds(dev)
    dev.call("b43_nphy_workarounds_rev7plus")

    # 0x0b0/0x0b1 được b43_nphy_workarounds() ghi ngay trước khi gọi bản rev7plus
    w_phy = {k: v for k, v in w.phy.items() if k not in (0x0B0, 0x0B1)}
    rdiff = {k: (w.radio.get(k), dev.radio.get(k)) for k in set(w.radio) | set(dev.radio)
             if w.radio.get(k) != dev.radio.get(k)}
    pdiff = {k: (w_phy.get(k), dev.phy.get(k)) for k in set(w_phy) | set(dev.phy)
             if w_phy.get(k) != dev.phy.get(k)}
    tdiff = {k: (w.tab.get(k), dev.tab.get(k)) for k in set(w.tab) | set(dev.tab)
             if w.tab.get(k) != dev.tab.get(k)}
    w_hf5 = w.mhf.get(4, 0)
    b_hf5 = dev.shm.get((1, 0x00D4), 0)          # B43_SHM_SHARED=1, B43_SHM_SH_HOSTF5=0x00d4
    ok = not rdiff and not pdiff and not tdiff and b_hf5 == w_hf5
    msg = (f"{len(dev.radio)} radio, {len(dev.phy)} PHY, {len(dev.tab)} mục bảng, "
           f"HOSTF5={b_hf5:#06x}")
    if not ok:
        msg += f" (khác R={len(rdiff)} P={len(pdiff)} T={len(tdiff)} HF5={b_hf5:#x}!={w_hf5:#x})"
    return Row("wl.ko: wlc_phy_workarounds_nphy + gainctrl + backoff_initgain_elna + elna_gainctrl",
               f"{len(w.radio)} radio, {len(w_phy)} PHY, {len(w.tab)} mục bảng, HOSTF5={w_hf5:#06x}",
               msg, ok)


@mutant(t5_workarounds, "thiếu elna2g trong SPROM (elna2g = 0)")
def _(x):
    x.elna2g = 0


@mutant(t5_workarounds, "thiếu cờ BFL_EXTLNA trong SPROM")
def _(x):
    x.bfl_lo = 0


@mutant(t5_workarounds, "dùng nhánh radio rev 8")
def _(x):
    x.rev = 8


@check("T5", "T5.10", "b43 đặt TSF_CLK_FRAC cho BCM6362 (spurmode 0/1/2) giống wl gốc",
       "wl.ko gốc", ["b43", "b43types"])
def t5_macfreq(x):
    w = StockWl(x.stock, REV)
    hw, sih, osh, regs = (w.m.alloc(256), w.m.alloc(128), w.m.alloc(16), w.m.alloc(0x1000))
    for a, n in ((hw, 256), (sih, 128), (osh, 16), (regs, 0x1000)):
        w.m.w(a, bytes(n))
    w.m.w32(hw + 8, osh)
    w.m.w32(hw + 120, sih)
    w.m.w32(hw + 132, regs)
    w.m.w32(sih + 60, CHIP)

    want, got = {}, {}
    dev = b43(x, chip_id=getattr(x, "chip_id", CHIP))
    for mode in (0, 1, 2):
        w.m.w(regs + 0x62E, bytes(4))
        w.m.call("wlc_bmac_switch_macfreq", hw, mode, limit=1_000_000)
        want[mode] = (int.from_bytes(w.m.r(regs + 0x62E, 2), "big"),
                      int.from_bytes(w.m.r(regs + 0x630, 2), "big"))
        dev.mmio.clear()
        dev.call("b43_mac_switch_freq", mode)
        got[mode] = (dev.mmio.get(0x62E, 0), dev.mmio.get(0x630, 0))
    fmtm = lambda d: {k: (hex(v[0]), hex(v[1])) for k, v in d.items()}   # noqa: E731
    return Row("wl.ko: wlc_bmac_switch_macfreq(0/1/2) → TSF_CLK_FRAC_LOW/HIGH (0x62e/0x630)",
               fmtm(want), fmtm(got), got == want and all(v[0] for v in want.values()))


@mutant(t5_macfreq, "thiếu nhánh chip_id 0x6362")
def _(x):
    x.chip_id = 0x4321


@check("T5", "T5.11", "b43 không ghi BCMA_CC_CHIPCTL (0x654) trên BCM6362, giống wl gốc",
       "wl.ko gốc", ["b43", "b43types", "types"])
def t5_no_chipctl(x):
    b = board(x.stock)
    w = StockWl(x.stock, REV)
    w.m.w32(w.sh + 40, getattr(x, "stock_chip", CHIP))   # SH_CHIP
    w.m.w32(w.sh + 12, w.m.alloc(64))                    # sh->sih
    wl_cc = []
    w.m.stub("si_pmu_chipcontrol", lambda mm: wl_cc.append(("pmu_cc", *mm.args(4)[1:])) or 0)
    w.m.stub("si_corereg", lambda mm: wl_cc.append(("corereg", *mm.args(5)[1:])) or 0)
    w.m.stub("si_pmu_regcontrol", lambda mm: 0)
    w.m.stub("si_pmu_gband_spurwar", lambda mm: 0)
    w.call("wlc_phy_init_nphy")

    sp = {"boardflags_lo": b["boardflags"] & 0xFFFF,
          "elna2g": b["elna2g"], "elna5g": b["elna5g"]}
    dev = b43(x, sprom_vals=sp, chip_id=getattr(x, "chip_id", CHIP))
    o, ko = x.b43types.offs, x.types.offs
    # Gắn B43_BUS_BCMA (1) + bcma_device/bcma_bus/bcma_host_ops để ghi nhận mọi ghi CC_CHIPCTL
    bdev = dev.m.alloc(ko("sz", "bcma_device")[0])
    bbus = dev.m.alloc(ko("sz", "bcma_bus")[0])
    bops = dev.m.alloc(ko("sz", "bcma_host_ops")[0])
    for a, n in ((bdev, ko("sz", "bcma_device")[0]),
                 (bbus, ko("sz", "bcma_bus")[0]),
                 (bops, ko("sz", "bcma_host_ops")[0])):
        dev.m.w(a, bytes(n))
    dev.m.w32(bdev + ko("bcma_device", "bus")[0], bbus)
    dev.m.w32(bbus + ko("bcma_bus", "ops")[0], bops)
    cc_off = ko("bcma_bus", "drv_cc")[0]
    dev.m.w32(bbus + cc_off + ko("bcma_drv_cc", "core")[0], bdev)
    b43_cc = []

    def cc_r32(mm):
        return 0

    def cc_w32(mm):
        _, off, val = mm.args(3)
        b43_cc.append((off & 0xFFFF, val & 0xFFFFFFFF))
        return 0
    dev.m.w32(bops + ko("bcma_host_ops", "read32")[0], dev.m._stubaddr("cc_r32"))
    dev.m.w32(bops + ko("bcma_host_ops", "write32")[0], dev.m._stubaddr("cc_w32"))
    dev.m.ext["cc_r32"][1], dev.m.ext["cc_w32"][1] = cc_r32, cc_w32
    bt_o, bd_o = o("b43_bus_dev", "bus_type", "bdev")
    dev.m.w32(dev.bus + bt_o, 1)                         # B43_BUS_BCMA
    dev.m.w32(dev.bus + bd_o, bdev)
    d_phy = o("b43_wldev", "phy")[0]
    p_chandef = o("b43_phy", "chandef")[0]
    hc = o("ieee80211_hw", "chan")[0]
    dev.m.w32(dev.dev + d_phy + p_chandef, dev.hw + hc)
    dev.m.w32(dev.chan + dev.c_band, 0)
    dev.m.w32(dev.chan + dev.c_freq, 2412)
    dev.m.w(dev.chan + dev.c_hw, (1).to_bytes(2, "big"))
    for fn in ("msleep", "b43_mac_phy_clock_set", "b43_phy_force_clock",
               "b43_mac_switch_freq", "bcma_pmu_spuravoid_pllupdate",
               "b43_hf_read", "b43_hf_write", "b43_ppr_get_max",
               "__b43err", "__b43warn", "__b43dbg", "__b43info", "_printk"):
        dev.m.stub(fn, lambda mm: 0)
    dev.m.stub("__kmalloc_noprof", lambda mm: mm.alloc(mm.args(1)[0]))
    dev.call("b43_nphy_op_prepare_structs")
    dev.call("b43_nphy_op_init")
    b43_chipctl = [(hex(a), hex(v)) for a, v in b43_cc if a == 0x0654]
    return Row("wl.ko: wlc_phy_init_nphy (si_pmu_chipcontrol/si_corereg) trên 0x6362",
               f"{len(wl_cc)} lần ghi CHIPCTL: {wl_cc}",
               f"{len(b43_chipctl)} lần ghi BCMA_CC_CHIPCTL (0x654): {b43_chipctl}",
               len(wl_cc) == 0 and len(b43_chipctl) == 0)


@mutant(t5_no_chipctl, "bỏ điều kiện chip_id != 0x6362 (chạy như 0x43224)")
def _(x):
    x.chip_id = 0x43224


@mutant(t5_no_chipctl, "wl gốc trên chip 0x5357 (có ghi CHIPCTL)")
def _(x):
    x.stock_chip = 0x5357


@check("T5", "T5.12", "bcma_pmu_spuravoid_pllupdate (6362B0) ghi PLL giống si_pmu_spuravoid gốc",
       "wl.ko gốc", ["bcma", "types"])
def t5_pmu_spuravoid(x):
    # Chạy si_pmu_spuravoid(sih, osh, mode) của wl.ko gốc trên mô hình thanh ghi PMU/PLL
    w = StockWl(x.stock, REV)
    sih, osh, cc = w.m.alloc(128), w.m.alloc(16), w.m.alloc(0x1000)
    for a, n in ((sih, 128), (osh, 16), (cc, 0x1000)):
        w.m.w(a, bytes(n))
    w.m.w32(sih + 60, CHIP)
    w.m.w32(sih + 64, 1)                                 # 6362B0 (rev 1)
    w.m.stub("si_switch_core", lambda mm: cc)
    w.m.stub("si_restore_core", lambda mm: 0)
    w_pll, w_cur, w_ops = {}, [0], []

    def wl_wr(u, access, addr, size, val, _):
        off = addr - (cc & 0x1FFFFFFF)
        if off == 0x660:
            w_cur[0] = val & 0xFFFFFFFF
            w.m.w32(cc + 0x664, w_pll.get(w_cur[0], 0))
        elif off == 0x664:
            w_pll[w_cur[0]] = val & 0xFFFFFFFF
            w_ops.append(("PLL", w_cur[0], val & 0xFFFFFFFF))
        elif off == 0x600:
            w_ops.append(("PMUCTL", val & 0xFFFFFFFF))
    w.m.u.hook_add(UC_HOOK_MEM_WRITE, wl_wr, begin=cc & 0x1FFFFFFF, end=(cc & 0x1FFFFFFF) + 0x700)

    want = {}
    for mode in (0, 1, 2):
        w_pll.clear()
        w_pll.update({0: 0x11100010, 2: 0x03000A08})
        w.m.w32(cc + 0x600, 0x00000010)
        w.m.w32(cc + 0x664, 0)
        w_ops.clear()
        w.m.call("si_pmu_spuravoid", sih, osh, mode, limit=2_000_000)
        want[mode] = list(w_ops)

    # Chạy bcma_pmu_spuravoid_pllupdate(cc, mode) trong bcma.ko của bản build
    m = Machine(Elf(x.bcma))
    ko = x.types.offs
    bdev = m.alloc(ko("sz", "bcma_device")[0])
    bbus = m.alloc(ko("sz", "bcma_bus")[0])
    bops = m.alloc(ko("sz", "bcma_host_ops")[0])
    for a, n in ((bdev, ko("sz", "bcma_device")[0]),
                 (bbus, ko("sz", "bcma_bus")[0]),
                 (bops, ko("sz", "bcma_host_ops")[0])):
        m.w(a, bytes(n))
    m.w32(bdev + ko("bcma_device", "bus")[0], bbus)
    m.w32(bbus + ko("bcma_bus", "ops")[0], bops)
    m.w(bbus + ko("bcma_bus", "chip_id")[0], getattr(x, "chip_id", CHIP).to_bytes(2, "big"))
    m.w(bbus + ko("bcma_bus", "chip_rev")[0], bytes([getattr(x, "chip_rev", 1)]))
    cc_ptr = bbus + ko("bcma_bus", "drv_cc")[0]
    m.w32(cc_ptr + ko("bcma_drv_cc", "core")[0], bdev)
    m.w32(cc_ptr + ko("bcma_drv_cc", "pmu_core")[0], bdev)
    b_pll, b_cur, b_pmuctl, b_ops = {}, [0], [0], []

    def br32(mm):
        off = mm.args(2)[1] & 0xFFFF
        if off == 0x664:
            return b_pll.get(b_cur[0], 0)
        if off == 0x600:
            return b_pmuctl[0]
        return 0

    def bw32(mm):
        _, off, val = mm.args(3)
        off, val = off & 0xFFFF, val & 0xFFFFFFFF
        if off == 0x660:
            b_cur[0] = val
        elif off == 0x664:
            b_pll[b_cur[0]] = val
            b_ops.append(("PLL", b_cur[0], val))
        elif off == 0x600:
            b_pmuctl[0] = val
            b_ops.append(("PMUCTL", val))
        return 0
    m.w32(bops + ko("bcma_host_ops", "read32")[0], m._stubaddr("br32"))
    m.w32(bops + ko("bcma_host_ops", "write32")[0], m._stubaddr("bw32"))
    m.ext["br32"][1], m.ext["bw32"][1] = br32, bw32
    m.stub("_printk", lambda mm: 0)

    got = {}
    for mode in (0, 1, 2):
        b_pll.clear()
        b_pll.update({0: 0x11100010, 2: 0x03000A08})
        b_pmuctl[0] = 0x00000010
        b_ops.clear()
        m.call("bcma_pmu_spuravoid_pllupdate", cc_ptr, mode, limit=2_000_000)
        got[mode] = list(b_ops)
    return Row("wl.ko: si_pmu_spuravoid(6362B0, spurmode=0/1/2)",
               {k: [(e[0], hex(e[-1])) for e in v] for k, v in want.items()},
               {k: [(e[0], hex(e[-1])) for e in v] for k, v in got.items()},
               got == want and all(len(v) == 3 for v in want.values()))


@mutant(t5_pmu_spuravoid, "thiếu nhánh chip_id 0x6362")
def _(x):
    x.chip_id = 0x4321


@mutant(t5_pmu_spuravoid, "chip rev 0 (6362A0 không dùng nhánh 6362B0)")
def _(x):
    x.chip_rev = 0


@check("T5", "T5.13", "b43 bật TXPCTL_CMD cho PHY rev ≥ 7 đúng thứ tự như wl gốc",
       "wl.ko gốc", ["b43", "b43types"])
def t5_txpwr_order(x):
    # Cả hai bên bắt đầu với TXPCTL_CMD đã bật (0xe019) và có tx_pwr_idx đã lưu (0x2a, 0x3b)
    w = StockWl(x.stock, REV)
    pi_nphy = w.m.r32(w.pi + 168)
    w.m.w(pi_nphy + 499, bytes([0x2A, 0x3B]))            # tx_pwr_idx[0..1]
    w.phy[0x1E7], w.phy[0x222] = 0xE019, 0x0019
    _, wlog = w.call("wlc_phy_txpwrctrl_enable_nphy", 1)
    want = [(hex(e[1]), hex(e[2])) for e in wlog if e[0] == "P" and e[1] in (0x1E7, 0x222)]

    dev = b43(x)
    o = x.b43types.offs
    d_phy = o("b43_wldev", "phy")[0]
    p_rev = o("b43_phy", "rev")[0]
    dev.m.w(dev.dev + d_phy + p_rev, bytes([getattr(x, "phy_rev", 8)]))
    dev.m.w(dev.phyn + o("b43_phy_n", "tx_pwr_idx")[0], bytes([0x2A, 0x3B]))
    dev.phy[0x1E7], dev.phy[0x222] = 0xE019, 0x0019
    _, blog = dev.call("b43_nphy_tx_power_ctrl", 1)
    got = [(hex(e[1]), hex(e[2])) for e in blog if e[0] == "P" and e[1] in (0x1E7, 0x222)]
    return Row("wl.ko: wlc_phy_txpwrctrl_enable_nphy(1) trên PHY rev 8 (tắt 0xc000 → ghi idx → bật 0xe000)",
               want, got, got == want and len(want) == 4)


@mutant(t5_txpwr_order, "dùng thứ tự cũ của PHY rev < 7 (bật 0xe000 trước khi ghi tx_pwr_idx)")
def _(x):
    x.phy_rev = 6


# --- Thu sóng thô (T5.14) ---
SMPL_REGS = {0x15C: 0x200, 0x492: 2, 0x4F0: 0, 0x62E: 0x8889, 0x630: 8, 0x120: 0x04020403}
SMPL_CUR = 0x700            # nơi phần cứng giả dừng ghi khi có kích hoạt
SMPL_FIRST = 0x400          # b43 chừa phần đầu bộ nhớ cho khuôn beacon


def _smpl_hw(reg, trigger, ticks=5):
    """Phần cứng giả: sau vài lần chờ thì thu xong."""
    n = [0]

    def tick():
        n[0] += 1
        if n[0] == ticks:
            reg[0x556] = SMPL_CUR if trigger else reg[0x554]
            if trigger:
                reg[0x492] &= ~0x30
    return tick


def stock_samples(x, trigger, mode, pre, post):
    w = StockWl(x.stock, REV)
    m, log = w.m, []
    regs, osh, args, out = (m.alloc(n) for n in (0x1000, 64, 64, 256))
    for a, n in ((regs, 0x1000), (osh, 64), (args, 64)):
        m.w(a, bytes(n))
    m.w32(w.pi + 176, regs)
    m.w32(w.sh + 8, osh)
    m.w(osh + 2, b"\1")                                 # nhánh bus không cần sync
    m.w(w.pi + 218, struct.pack(">H", 0x1006))          # kênh 6, 20 MHz

    class Regs(dict):                                   # thanh ghi 16 bit nằm ở địa chỉ ^ 2
        def __getitem__(s, a):
            return int.from_bytes(m.r(regs + (a ^ 2), 2), "big")

        def __setitem__(s, a, v):
            m.w(regs + (a ^ 2), struct.pack(">H", v & 0xFFFF))
    reg = Regs()
    for a, v in SMPL_REGS.items():
        if a in (0x15C, 0x120):
            m.w32(regs + a, v)
        else:
            reg[a] = v
    tick, base = _smpl_hw(reg, trigger), regs & 0x1FFFFFFF

    def wr(u, _, a, size, v, _2):
        o = (a & 0x1FFFFFFF) - base
        if 0 <= o < 0x1000:
            log.append(("M", o ^ 2 if size == 2 else o, v & ((1 << 8 * size) - 1)))
    m.u.hook_add(UC_HOOK_MEM_WRITE, wr)

    def delay(mm):
        if mm.args(1)[0] == 10:
            tick()
    m.stub("osl_delay", delay)
    m.stub("wlapi_bmac_write_shm", lambda mm: log.append(("S", mm.args(3)[1], mm.args(3)[2] & 0xFFFF)))

    def phy_array(mm):
        _, p, n = mm.args(3)
        for i in range(0, n, 4):
            _, a, k, v = struct.unpack(">4H", m.r(p + i * 2, 8))
            w.phy[a] = w.phy.get(a, 0) & ~k | v & k
            w.log.append(("P", a, w.phy[a]))
    m.stub("phy_reg_write_array", phy_array)
    m.w(args + 12, struct.pack(">bxHH", trigger, 1000, mode))
    m.w32(args + 20, pre)
    m.w32(args + 24, post)
    r, plog = w.call("wlc_phy_sample_collect_nphy", args, out)
    phy = [e[2] for e in plog if e[:2] == ("P", 0x34A)]
    return r, log, (phy[0], phy[-2], phy[-1])


def b43_samples(x, trigger, mode, pre, post):
    b = b43(x)
    m, reg, log, phy, o = b.m, b.mmio, [], [], x.b43types.offs
    reg.update(SMPL_REGS)
    tick = _smpl_hw(reg, trigger)
    m.w(b.bus + o("b43_bus_dev", "core_rev")[0], bytes([getattr(x, "core_rev", 22)]))

    def rd(mm):
        a = mm.args(2)[1] & 0xFFFF
        if a == 0x134:                                  # mỗi ô nhớ chứa số thứ tự của nó
            reg[0x130] += 4
            return (reg[0x130] >> 2) - 1
        if a == 0x492 and trigger:
            tick()
        return reg.get(a, 0)

    def wr(bits):
        def f(mm):
            _, a, v = mm.args(3)
            reg[a & 0xFFFF] = v & ((1 << bits) - 1)
            if a & 0xFFFF != 0x130:
                log.append(("M", a & 0xFFFF, reg[a & 0xFFFF]))
        return f
    for n, f in (("read16", rd), ("read32", rd), ("write16", wr(16)), ("write32", wr(32))):
        m.ext["bus_" + n][1] = f
    m.stub("__udelay", lambda mm: tick())
    m.stub("b43_shm_write16", lambda mm: log.append(("S", mm.args(4)[2], mm.args(4)[3] & 0xFFFF)))
    m.stub("b43_phy_write", lambda mm: phy.append(mm.args(3)[2]) if mm.args(3)[1] == 0x34A else None)
    size, = o("sz", "b43_nphy_samples")
    names = ("trigger", "mode", "pre", "post", "timeout", "buf", "size", "count")
    f = dict(zip(names, o("b43_nphy_samples", *names)))
    s, buf = m.alloc(size), m.alloc(8192 * 4)
    m.w(s, bytes(size))
    m.w(s + f["trigger"], bytes([trigger]))
    m.w(s + f["mode"], bytes([mode]))
    m.w(s + f["pre"], struct.pack(">H", pre))
    m.w(s + f["post"], struct.pack(">H", post))
    for k, v in (("timeout", 1000), ("buf", buf), ("size", 8192)):
        m.w32(s + f[k], v)
    r, _ = b.call("b43_nphy_sample_collect", s)
    n = m.r32(s + f["count"])
    return r, log, tuple(phy), list(struct.unpack(f">{n}I", m.r(buf, 4 * n)))


def _smpl_norm(log, first, stop_full):
    """Từng thanh ghi nhận lần lượt giá trị nào; con trỏ tính từ đầu vùng thu."""
    out = {}
    for kind, a, v in log:
        if a == 0x552 or (a == 0x554 and v != stop_full):
            v -= first
        seq = out.setdefault((kind, a), [])
        if not seq or seq[-1] != v:
            seq.append(v)
    return out


SMPL_CASES = ((0, 1, 0, 20), (0, 2, 0, 20), (0, 3, 0, 100), (4, 1, 100, 5), (1, 1, 5, 150))


@check("T5", "T5.14", "b43 thu sóng thô hai ăng-ten với đúng lệnh ghi như wl gốc, đọc mẫu đúng thứ tự",
       "wl.ko gốc", ["b43", "b43types"])
def t5_samples(x):
    want, got, order = {}, {}, True
    for c in SMPL_CASES:
        r, log, phy = stock_samples(x, *c)
        a = _smpl_norm(log, 0, 0x1FFF)
        if c[0]:                                        # b43 tắt kích hoạt khi xong, wl để nguyên
            a[("S", 0x6E4)].append(0)
        want[c] = r, phy, a
        r, log, phy, data = b43_samples(x, *c)
        got[c] = r, phy, _smpl_norm(log, SMPL_FIRST, 0x1FFF)
        n = 40 * (c[2] + c[3])
        end, ring = SMPL_CUR if c[0] else SMPL_FIRST + n, 0x2000 - SMPL_FIRST
        order &= data == [SMPL_FIRST + (end - n - SMPL_FIRST + i) % ring for i in range(n)]

    def show(d):
        r, phy, regs = d[SMPL_CASES[3]]
        return {"ret": r, "phy 0x34a": [hex(v) for v in phy],
                **{f"{k}{a:#x}": [hex(v) for v in s] for (k, a), s in sorted(regs.items())}}
    return Row("wl.ko: wlc_phy_sample_collect_nphy, 5 kiểu thu (in kiểu kích hoạt 4, trước 100 µs, sau 5 µs)",
               show(want), {**show(got), "thứ tự mẫu": "đúng" if order else "sai"},
               got == want and order)


@mutant(t5_samples, "lõi MAC đời cũ hơn 22, không có bộ thu")
def _(x):
    x.core_rev = 16

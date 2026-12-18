# SPDX-License-Identifier: GPL-2.0-or-later
"""T5.6–T5.8: b43 của bản build lập trình radio 2057 rev 12 giống wl.ko gốc.

Máy thật báo radio 0x2057 rev 12, PA ngoài (FEM2G extpa_gain 3 trong SPROM gốc).
Hai driver chạy trên cùng mô hình thanh ghi; so lệnh ghi radio từng bước.
"""
from .checks_hw import Types  # noqa: F401  (ctx.b43types là Types)
from .framework import Row, check, mutant
from .wifi import B43, StockWl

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

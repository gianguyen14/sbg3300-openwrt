#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Sinh bảng radio 2057 rev 12 và firmware lõi rev 22 cho b43 từ wl.ko gốc của Zyxel.

Bảng là dữ liệu của Broadcom, nên không lưu trong Git: lúc build, script này đọc
firmware gốc của người dùng và viết một bản vá mac80211 thêm hai header.

Quy tắc chuyển đã được kiểm bằng chính các bảng b43 đang có (tests/test_b43_tables.py):
  - bảng khởi tạo = các mục có cờ do_init, như wlc_phy_init_radio_regs_allbands ghi;
  - bảng kênh 2,4 GHz = 18 byte radio + 6 thanh ghi PHY của mục có tần số < 3000;
  - bảng công suất phát = 128 từ 32 bit, nguyên văn.

Firmware b43 cho lõi 802.11 rev 22 (ucode22_mimo, n0initvals22, n0bsinitvals22) cũng lấy
từ wl.ko gốc (bản 6.30.102.7): bộ broadcom-wl 5.100.138 của OpenWrt chỉ có chỗ trống cho
rev 22. Cách chuyển giống b43-fwcutter; đã đối chiếu với 105 file fwcutter cắt từ 5.100.138.

  b43_stock_tables.py <ra.patch> [<thư mục firmware b43>]
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stockproof.kmod import Elf  # noqa: E402
from stockproof.stock import Stock  # noqa: E402

WL = "lib/modules/2.6.30/extra/wl.ko"
B43 = "drivers/net/wireless/broadcom/b43/"
# vị trí 18 byte 2,4 GHz trong 28 byte radio của chan_info_nphy_radio2057
CHAN_2G = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15, 19, 21, 22, 26)
CHAN_FIELDS = ("vcocal_countval0", "vcocal_countval1", "rfpll_refmaster_sparextalsize",
               "rfpll_loopfilter_r1", "rfpll_loopfilter_c2", "rfpll_loopfilter_c1",
               "cp_kpd_idac", "rfpll_mmd0", "rfpll_mmd1", "vcobuf_tune",
               "logen_mx2g_tune", "logen_indbuf2g_tune", "txmix2g_tune_boost_pu_core0",
               "pad2g_tune_pus_core0", "lna2g_tune_core0", "txmix2g_tune_boost_pu_core1",
               "pad2g_tune_pus_core1", "lna2g_tune_core1")
PHY_FIELDS = ("phy_bw1a", "phy_bw2", "phy_bw3", "phy_bw4", "phy_bw5", "phy_bw6")


class Wl:
    def __init__(self, data):
        self.e = Elf(data)
        rel = {}
        for h in self.e.sh:
            if h[1] == 9:
                rel.setdefault(h[7], []).extend(
                    struct.unpack_from(">I", data, o)[0] for o in range(h[4], h[4] + h[5], 8))
        self.rel = rel

    def obj(self, name):
        _, val, size, typ, shn = self.e.sym(name)
        if typ != 1:
            raise ValueError(f"{name} không phải dữ liệu")
        if any(val <= r < val + size for r in self.rel.get(shn, ())):
            raise ValueError(f"{name} có con trỏ, không phải bảng số")
        off = self.e.sh[shn][4] + val
        return self.e.d[off:off + size]


def init_table(wl, name):
    """Các mục (địa chỉ, giá trị) có cờ do_init, đến 0xffff."""
    d, out = wl.obj(name), []
    for i in range(0, len(d), 6):
        addr, val, do = struct.unpack_from(">HHB", d, i)
        if addr == 0xFFFF:
            break
        if do:
            out.append((addr, val))
    return out


def chan_table_2g(wl, name):
    """(tần số, 18 byte radio, 6 thanh ghi PHY) cho các kênh 2,4 GHz."""
    d, out = wl.obj(name), []
    for i in range(0, len(d), 44):
        e = struct.unpack_from(">HH28B6H", d, i)
        if e[1] < 3000:
            out.append((e[1], [e[2 + k] for k in CHAN_2G], list(e[30:36])))
    return out


def gain_table(wl, name):
    d = wl.obj(name)
    return list(struct.unpack(f">{len(d) // 4}I", d))


FIRMWARE = {"ucode22_mimo.fw": "d11ucode22_mimo", "n0initvals22.fw": "d11n0initvals22",
            "n0bsinitvals22.fw": "d11n0bsinitvals22"}


def fw_ucode(d, end=">"):
    """Mảng u32 microcode → file b43: 'u', ver 1, cỡ byte, rồi các từ big-endian."""
    w = struct.unpack(f"{end}{len(d) // 4}I", d)
    return b"u\x01\0\0" + struct.pack(">I", len(d)) + struct.pack(f">{len(w)}I", *w)


def fw_initvals(d, end=">"):
    """{u16 addr, u16 size, u32 value} đến addr 0xffff → struct b43_iv (bit 0x8000 = 32 bit)."""
    out = []
    for i in range(0, len(d), 8):
        a, sz, v = struct.unpack_from(f"{end}HHI", d, i)
        if a == 0xFFFF:
            break
        if sz == 4:
            out.append(struct.pack(">HI", a | 0x8000, v))
        elif sz == 2:
            out.append(struct.pack(">HH", a, v))
        else:
            raise ValueError(f"initval cỡ {sz}")
    else:
        raise ValueError("initvals không có mục kết thúc")
    return b"i\x01\0\0" + struct.pack(">I", len(out)) + b"".join(out)


def firmware(stock):
    wl = Wl(stock.file(WL))
    return {f: (fw_ucode if f.startswith("ucode") else fw_initvals)(wl.obj(s))
            for f, s in FIRMWARE.items()}


def tables(stock):
    wl = Wl(stock.file(WL))
    return {
        "init": init_table(wl, "regs_2057_rev12"),
        "chan": chan_table_2g(wl, "chan_info_nphyrev8_2057_rev12"),
        "epa": gain_table(wl, "nphy_tpc_txgain_epa_2057rev7"),
    }


def c_init(rows):
    s = "static u16 r2057_rev12_init[][2] = {\n"
    for i in range(0, len(rows), 4):
        s += "\t" + " ".join(f"{{ 0x{a:04x}, 0x{v:04x} }}," for a, v in rows[i:i + 4]) + "\n"
    return s + "};\n"


def c_chan(rows):
    s = ("static const struct b43_nphy_chantabent_rev7_2g "
         "b43_nphy_chantab_phy_rev8_radio_rev12[] = {\n")
    for freq, radio, phy in rows:
        s += f"\t{{\n\t\t.freq = {freq},\n"
        s += "".join(f"\t\t.radio_{n} = 0x{v:02x},\n" for n, v in zip(CHAN_FIELDS, radio))
        s += "".join(f"\t\t.phy_regs.{n} = 0x{v:04x},\n" for n, v in zip(PHY_FIELDS, phy))
        s += "\t},\n"
    return s + "};\n"


def c_gain(rows):
    s = "static const u32 b43_ntab_tx_gain_epa_2057_rev7_2g[] = {\n"
    for i in range(0, len(rows), 4):
        s += "\t" + " ".join(f"0x{v:08x}," for v in rows[i:i + 4]) + "\n"
    return s + "};\n"


HEAD = ("/* SPDX-License-Identifier: GPL-2.0-or-later */\n"
        "/* Sinh lúc build bởi tools/b43_stock_tables.py từ {src} trong firmware\n"
        " * gốc của Zyxel SBG3300-N000. Không phân phối riêng tệp này. */\n")


def new_file(path, text):
    lines = text.splitlines()
    return (f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n" +
            "".join(f"+{x}\n" for x in lines))


def patch(t):
    radio = HEAD.format(src="regs_2057_rev12, chan_info_nphyrev8_2057_rev12") + \
        "\n" + c_init(t["init"]) + "\n" + c_chan(t["chan"])
    gain = HEAD.format(src="nphy_tpc_txgain_epa_2057rev7") + "\n" + c_gain(t["epa"])
    return ("From: tools/b43_stock_tables.py\n"
            "Subject: [PATCH] b43: radio 2057 rev 12 and BCM6362 ePA tables from stock wl\n\n"
            "Generated from the owner's stock firmware at build time; not in git.\n---\n" +
            new_file(B43 + "radio_2057_rev12.h", radio) +
            new_file(B43 + "tables_nphy_epa_6362.h", gain))


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    stock = Stock()
    t = tables(stock)
    if len(t["chan"]) != 14 or len(t["epa"]) != 128 or not t["init"]:
        sys.exit(f"bảng lạ: {[(k, len(v)) for k, v in t.items()]}")
    with open(sys.argv[1], "w") as f:
        f.write(patch(t))
    if len(sys.argv) == 3:
        os.makedirs(sys.argv[2], exist_ok=True)
        for name, data in firmware(stock).items():
            with open(os.path.join(sys.argv[2], name), "wb") as f:
                f.write(data)


if __name__ == "__main__":
    main()

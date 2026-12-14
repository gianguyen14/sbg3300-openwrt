# SPDX-License-Identifier: GPL-2.0-or-later
"""T1: cấu hình trong bản build khớp phần cứng mà firmware gốc mô tả."""
import os
import re
import struct

from .cfe_emu import LIVE_LAYOUT, NVRAM_OFF
from .fdt import Fdt
from .framework import Row, check, mutant
from .oracle import WL_MAP

# Mã trường LED trong bảng board (thứ tự enum bp_id, mã 0x03 và 0x23 làm mốc)
LEDS = {0x0B: "wps", 0x0C: "wan", 0x0D: "internet", 0x0E: "internet đỏ",
        0x0F: "nguồn", 0x10: "báo lỗi", 0x16: "usb1", 0x18: "usb2"}
BTN_RESET, BTN_WPS = 0x1B, 0x1C         # số ngắt ngoài


def edit(x, old, new, count=1):
    """Sửa thẳng bytes trong DTB (cùng độ dài)."""
    if len(old) != len(new) or x.dtb.count(old) < 1:
        raise NameError("mẫu hỏng không áp được vào DTB")
    x.dtb = x.dtb.replace(old, new, count)


def switch(f):
    s = f.compat("brcm,bcm53125")
    if len(s) != 1:
        raise ValueError(f"{len(s)} switch BCM53125")
    return s[0]


def ports(f, sw):
    return {f.cells(p, "reg")[0]: p for p in f.kids(sw + "/ports")}


@check("T1", "T1.1", "Switch LAN: đúng bus, chip select, tốc độ, mode và đủ 4 cổng",
       "E1, E2, E3", ["dtb"])
def t1_lan(x):
    f, o = Fdt(x.dtb), x.oracle
    e, sp = o.extsw, o.spi_params
    bus, cs = o.access(e["type"])
    sw = switch(f)
    ctl = sw.rpartition("/")[0]
    n = f.nodes[sw]
    got = ("hs-spi" if b"brcm,bcm6328-hsspi" in f.nodes[ctl].get("compatible", b"") else "khác",
           f.cells(sw, "reg")[0], f.cells(sw, "spi-max-frequency")[0],
           ("spi-cpol" in n) * 2 + ("spi-cpha" in n),
           sorted(p for p in ports(f, sw) if p != 8))
    want = (bus, cs, sp["hz"], sp["mode"], e["ports"])
    names = sorted(f.text(p, "label") for r, p in ports(f, sw).items() if r != 8)
    return Row(f"vmlinux {e['type_off']:#x}, {e['map_off']:#x}; bcm63xx_enet_probe+{sp['offset']:#x}",
               want, got, got == want and names == ["lan1", "lan2", "lan3", "lan4"])


@mutant(t1_lan, "chip select 1")
def _(x):
    sw = switch(Fdt(x.dtb))
    f = Fdt(x.dtb)
    f.nodes[sw]["reg"] = None
    # reg = <0> đứng ngay sau compatible của switch
    i = x.dtb.index(b"brcm,bcm53125\0")
    j = x.dtb.index(struct.pack(">I", 0), x.dtb.index(struct.pack(">II", 3, 4), i) + 12)
    x.dtb = x.dtb[:j] + struct.pack(">I", 1) + x.dtb[j + 4:]


@mutant(t1_lan, "dùng MDIO (bản ngày 13/12)")
def _(x):
    edit(x, b"brcm,bcm6328-hsspi\0", b"brcm,bcm6368-mdio\0\0")


@mutant(t1_lan, "SPI 25 MHz")
def _(x):
    edit(x, struct.pack(">I", 781000), struct.pack(">I", 25000000))


@check("T1", "T1.2", "WAN ở cổng 3/PHY4; hai switch nối nhau 1 Gbps full duplex",
       "E4, E6", ["dtb"])
def t1_wan(x):
    f, o = Fdt(x.dtb), x.oracle
    i = o.intsw
    s0 = f.compat("brcm,bcm63268-switch")[0]
    p = ports(f, s0)
    wan = [r for r, n in p.items() if f.text(n, "label") == "wan"]
    phy = f.cells(f.ref(p[3], "phy-handle"), "reg")[0]
    ext = ports(f, switch(f))
    up = f.ref(ext[8], "ethernet")
    links = [(f.cells(q + "/fixed-link", "speed")[0],
              "full-duplex" in f.nodes[q + "/fixed-link"]) for q in (ext[8], p[6])]
    ok = wan == [3] and phy == i["phy"][3] and up == p[6] and set(wan + [6]) <= set(i["ports"]) \
        and links == [(1000, True)] * 2
    return Row(f"vmlinux {i['map_off']:#x}; cferam.000 0x8060ffb4",
               f"cổng {i['ports']}, cổng 3→PHY {i['phy'][3]}",
               f"wan={wan}, PHY {phy}, nối qua {up.rsplit('/', 1)[1]}, {links}", ok)


@mutant(t1_wan, "đường nối 100 Mbps")
def _(x):
    edit(x, struct.pack(">I", 1000), struct.pack(">I", 100))


@check("T1", "T1.3", "Phân vùng NAND không chạm boot, data, BBT; ECC như log máy",
       "E9, log máy", ["dtb"])
def t1_nand(x):
    f = Fdt(x.dtb)
    cs = f.compat("brcm,nandcs")[0]
    parts = {f.text(p, "label"): (f.cells(p, "reg"), "read-only" in f.nodes[p])
             for p in f.kids(cs + "/partitions")}
    (wo, ws), wro = parts["wfi"]
    emu = x.oracle.partitions
    need_lo = min(emu["rootfs1"][0], LIVE_LAYOUT[1][0])
    data = emu["data"]
    ok = parts["cferom"] == ((0, emu["boot"][1]), True) and parts["data"] == (data, True) \
        and wo == need_lo and wo + ws <= data[0] and not wro \
        and wo + ws // 2 <= min(emu["rootfs2"][0], LIVE_LAYOUT[2][0]) \
        and f.cells(cs, "nand-ecc-strength") == (15,) and f.cells(cs, "nand-ecc-step-size") == (512,)
    return Row("cferam.000 0x80602d9c; log máy: ECC 15/512, data 0x7b00000",
               {k: f"{a:#x}+{b:#x}" for k, (a, b) in emu.items()},
               {k: f"{v[0][0]:#x}+{v[0][1]:#x}{' ro' if v[1] else ''}" for k, v in parts.items()}, ok)


@mutant(t1_nand, "vùng ghi lấn sang data")
def _(x):
    edit(x, struct.pack(">II", 0x20000, 0x7AC0000), struct.pack(">II", 0x20000, 0x7EC0000))


@check("T1", "T1.4", "LED và nút đúng GPIO, đúng mức, không trùng chân NAND", "bảng board",
       ["dtb"])
def t1_led(x):
    f, o = Fdt(x.dtb), x.oracle
    tab = {}
    for _, i, v in o.board_table:
        tab.setdefault(i, v)
    want = {o.gpio(tab[i]) for i in LEDS}
    got = set()
    gpios = []
    for p in f.kids("/leds"):
        _, num, flag = f.cells(p, "gpios")
        got.add((num, False, bool(flag & 1)))
        gpios.append(num)
    for p in f.kids(f.compat("brcm,bcm6328-leds")[0]):
        got.add((f.cells(p, "reg")[0], True, "active-low" in f.nodes[p]))
    keys = {f.text(p, "label"): f.cells(p, "gpios") for p in f.kids("/keys")}
    # ngắt ngoài n của chip này nằm ở GPIO 32+n
    btn = {"reset": 32 + (tab[BTN_RESET] >> 16), "wps": 32 + (tab[BTN_WPS] >> 16)}
    ok = got == want and {k: v[1] for k, v in keys.items()} == btn and \
        all(v[2] == 1 for v in keys.values()) and \
        not set(gpios) & {*range(2, 8), *range(24, 32)}
    return Row("vmlinux, bảng board 0x408e78..0x408f58 (số, nối tiếp, mức thấp)",
               sorted(want) + sorted(btn.items()),
               sorted(got) + sorted((k, v[1]) for k, v in keys.items()), ok)


@mutant(t1_led, "LED nguồn ở GPIO 2 (chân NAND)")
def _(x):
    edit(x, struct.pack(">II", 20, 1), struct.pack(">II", 2, 1))


@check("T1", "T1.5", "SROM Wi-Fi: gói chung + bản vá trong DTB = đúng bản Zyxel", "E11",
       ["dtb", "rootfs"])
def t1_srom(x):
    f = Fdt(x.dtb)
    n = f.compat("brcm,bcma-sprom")[0]
    with open(os.path.join(x.rootfs, "lib/firmware", f.text(n, "brcm,sprom")), "rb") as h:
        w = list(struct.unpack(">220H", h.read()))
    fix = f.cells(n, "brcm,sprom-fixups")
    for i in range(0, len(fix), 2):
        w[fix[i]] = fix[i + 1]
    want = struct.unpack(">220H", x.stock.file(WL_MAP)[:440])
    diff = [i for i in range(220) if w[i] != want[i]]
    return Row(WL_MAP, "220 từ", f"{len(fix) // 2} từ được vá, còn lệch {diff}", not diff)


@mutant(t1_srom, "sai một hệ số công suất")
def _(x):
    edit(x, struct.pack(">II", 97, 0xFE59), struct.pack(">II", 97, 0xFE5A))


def mac_offset(x):
    """Offset MAC = chỗ hàm in cấu hình của CFE đọc, trừ đầu cấu trúc NVRAM."""
    c, b = x.stock.cferam, 0x80601000 - 12
    u = lambda a: struct.unpack_from(">I", c, a - b)[0]
    base, first = u(0x80605668), u(0x806056D0)
    if base >> 16 != 0x27A4 or first >> 16 != 0x93A6:
        raise LookupError("mã CFE khác dự kiến")
    return NVRAM_OFF + (first & 0xFFFF) - (base & 0xFFFF)


@check("T1", "T1.6", "Địa chỉ MAC đọc đúng chỗ CFE gốc đọc", "cferam.000", ["dtb"])
def t1_mac(x):
    f = Fdt(x.dtb)
    eth = f.compat("brcm,bcm63268-enetsw")[0]
    got = f.cells(f.ref(eth, "nvmem-cells"), "reg")
    want = (mac_offset(x), 6)
    return Row("cferam.000 0x80605668, 0x806056d0", hex(want[0]), hex(got[0]), got == want)


@mutant(t1_mac, "lệch 4 byte")
def _(x):
    edit(x, struct.pack(">II", 0x6A0, 6), struct.pack(">II", 0x6A4, 6), 9)


@check("T1", "T1.7", "Kernel có đủ driver và bản vá cần thiết", "E1, E6, E9, E11",
       ["config", "vmlinux"])
def t1_cfg(x):
    need = ["B53_SPI_DRIVER", "B53_MMAP_DRIVER", "SPI_BCM63XX_HSSPI", "BCM6368_ENETSW",
            "MTD_RAW_NAND", "MTD_NAND_BRCMNAND", "MTD_SPLIT_BCM_WFI_FW", "MTD_UBI"]
    miss = [n for n in need if not re.search(rf"^CONFIG_{n}=y$", x.config, re.M)]
    strs = {b"bcm-wfi-split-fw": "bộ chia bank", b"brcm,bcm6328-hsspi": "HS-SPI",
            b"brcm,bcm53125": "switch 53125"}
    miss += [v for k, v in strs.items() if k not in x.vmlinux]
    return Row("suy ra từ E1, E9", "đủ", f"thiếu: {miss or 'không'}", not miss)


@mutant(t1_cfg, "tắt driver switch qua SPI")
def _(x):
    x.config = x.config.replace("CONFIG_B53_SPI_DRIVER=y", "# CONFIG_B53_SPI_DRIVER is not set")

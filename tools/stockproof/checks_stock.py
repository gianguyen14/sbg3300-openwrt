# SPDX-License-Identifier: GPL-2.0-or-later
"""T0: nguồn chuẩn. Trích lại từng minh chứng và kiểm chéo giữa các tệp gốc."""
import struct

from .framework import Row, check, mutant
from .oracle import WL_MAP, Oracle
from .stock import STOCK_SHA256, Jffs2, Stock, bcm_crc, sha256


def _flip(data, off):
    b = bytearray(data)
    b[off] ^= 0x40
    return bytes(b)


@check("T0", "T0.1", "Đúng firmware gốc, CRC tag và thân hợp lệ", "E10")
def t0_crc(x):
    d, t = x.stock_bytes, x.stock.tag
    got = (sha256(d), bcm_crc(d[:236]), bcm_crc(d[0x20000:0x20000 + t["total"]]))
    want = (STOCK_SHA256, t["header_crc"], t["image_crc"])
    return Row("tag offset 216 và 236", [want[0][:12]] + [hex(v) for v in want[1:]],
               [got[0][:12]] + [hex(v) for v in got[1:]], got == want)


@mutant(t0_crc, "đổi 1 byte trong rootfs gốc")
def _(x):
    x.stock_bytes = _flip(x.stock_bytes, 0x500000)


@check("T0", "T0.2", "JFFS2 gốc đọc trọn, không lỗi CRC", "E10")
def t0_jffs2(x):
    fs = Jffs2(x.stock_bytes[0x20000:0x20000 + x.stock.tag["total"]])
    ok = fs.nodes > 10000 and fs.bad == 0 and {"cferam.000", "vmlinux.lz"} <= set(fs.names())
    return Row("payload từ 0x20000", f"{fs.nodes} node, có cferam.000 và vmlinux.lz",
               f"{fs.bad} node lỗi CRC", ok)


@mutant(t0_jffs2, "đổi 1 byte dữ liệu cferam")
def _(x):
    x.stock_bytes = _flip(x.stock_bytes, 0x22000)


@check("T0", "T0.3", "Switch ngoài: kiểu bus và cổng, kernel và driver gốc thống nhất", "E1, E2")
def t0_extsw(x):
    o = x.oracle
    e = o.extsw
    bus, cs = o.access(x.force_type if getattr(x, "force_type", None) is not None else e["type"])
    phys = {p: e["phy"][p] for p in e["ports"]}
    ok = bus == "hs-spi" and cs == 0 and e["ports"] == [1, 2, 3, 4] and \
        phys == {1: 1, 2: 2, 3: 3, 4: 4}
    return Row(f"vmlinux {e['type_off']:#x}, {e['map_off']:#x}; get_ext_switch_access_info",
               f"kiểu {e['type']:#x}, map {e['map']:#x}", f"{bus} CS{cs}, cổng→PHY {phys}", ok)


@mutant(t0_extsw, "coi kiểu switch là MDIO (0)")
def _(x):
    x.force_type = 0


@check("T0", "T0.4", "Switch trong: MMAP, cổng WAN và cổng nối switch ngoài", "E4")
def t0_intsw(x):
    i = x.oracle.intsw
    bus, _ = x.oracle.access(i["type"])
    pm = getattr(x, "force_map", i["map"])
    ports = [b for b in range(16) if pm >> b & 1]
    ok = bus == "mmap" and ports == [3, 4, 6] and i["phy"][3] == 4
    return Row(f"vmlinux {i['type_off']:#x}, {i['map_off']:#x}",
               f"kiểu {i['type']:#x}, map {i['map']:#x}", f"{bus}, cổng {ports}, cổng 3→PHY {i['phy'][3]}", ok)


@mutant(t0_intsw, "port map của board khác (0x1f)")
def _(x):
    x.force_map = 0x1F


@check("T0", "T0.5", "Tham số SPI: chạy đoạn probe gốc", "E3")
def t0_spi(x):
    p = getattr(x, "force_spi", None) or x.oracle.spi_params
    ok = p["hz"] == 781000 and p["mode"] == 3
    return Row(f"bcm_enet.ko bcm63xx_enet_probe+{p['offset']:#x}",
               "BcmSpiReserveSlave2", f"{p['hz']} Hz, mode {p['mode']}, ctrl {p['ctrl']:#x}", ok)


@mutant(t0_spi, "mode 0 thay vì 3")
def _(x):
    x.force_spi = dict(x.oracle.spi_params, mode=0)


@check("T0", "T0.6", "Driver gốc đọc được ID 53125 qua mô hình SPI", "E2, E5")
def t0_id(x):
    raw = struct.pack("<I", getattr(x, "force_id", 0x53125))
    chip, got = x.oracle.spi_wire("read", 2, 0x30, regs={(2, 0x30): raw})
    # CFE gốc so ID với hai hằng số trong mã máy của nó
    c = x.stock.cferam
    ids = {0x53115, 0x53125}
    pat = [struct.pack(">II", 0x3C030005, 0x34630000 | (i & 0xFFFF)) for i in ids]
    in_cfe = all(p in c for p in pat)
    val = struct.unpack("<I", got)[0]
    return Row("bcm_enet.ko bcmsw_spi_rreg; cferam.000 lui/ori 0x5311x",
               "CFE chấp nhận " + ", ".join(hex(i) for i in sorted(ids)),
               f"{val:#x} qua dây {chip.wire}", in_cfe and val in ids)


@mutant(t0_id, "chip trả ID lạ")
def _(x):
    x.force_id = 0x53134


@check("T0", "T0.7", "Bảng phân vùng do mã CFE gốc tính", "E9")
def t0_parts(x):
    p = dict(x.oracle.partitions)
    if getattr(x, "force_data", None):
        p["data"] = (x.force_data, p["data"][1])
    # Log máy thật (NAND-MAP.md): data 0x07b00000..0x07f00000
    live = (0x07B00000, 0x00400000)
    return Row("cferam.000 0x80602d9c (chạy giả lập)",
               {k: f"{a:#x}+{b:#x}" for k, (a, b) in p.items()},
               f"data trên máy thật {live[0]:#x}+{live[1]:#x}", p["data"] == live)


@mutant(t0_parts, "data đặt ở 0x16c0000 như nhánh nondsl")
def _(x):
    x.force_data = 0x16C0000


@check("T0", "T0.8", "SROM Wi-Fi gốc rev 8, big-endian, 220 từ", "E11")
def t0_srom(x):
    d = getattr(x, "force_map_bin", None) or x.stock.file(WL_MAP)
    w = struct.unpack(f">{len(d) // 2}H", d)
    ok = w[64] == 0x5372 and w[219] & 0xFF == 8 and w[220:] == (0, 0, 0, 0)
    return Row(WL_MAP, f"{len(d)} byte", f"sign {w[64]:#x}, rev {w[219] & 0xff}, đuôi {w[220:]}", ok)


@mutant(t0_srom, "đảo thứ tự byte")
def _(x):
    d = x.stock.file(WL_MAP)
    x.force_map_bin = b"".join(d[i:i + 2][::-1] for i in range(0, len(d), 2))

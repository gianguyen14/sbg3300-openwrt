# SPDX-License-Identifier: GPL-2.0-or-later
"""T5: chạy driver gốc và driver OpenWrt, so thao tác phần cứng hai bên."""
import io
import struct

from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE

from .cfe_emu import BLK
from .checks_image import TOTAL, body, installed, retag
from .fdt import Fdt
from .framework import Row, check, mutant
from .kmod import B53SpiSlave, Elf, Machine

ID53125 = 0x53125


# --- offset cấu trúc kernel lấy từ DWARF của chính bản build ----------------
class Types:
    def __init__(self, data):
        self.dw = ELFFile(io.BytesIO(data)).get_dwarf_info()
        self.cache = {}

    def offs(self, struct_name, *members):
        if struct_name not in self.cache:
            for cu in self.dw.iter_CUs():
                for d in cu.iter_DIEs():
                    n = d.attributes.get("DW_AT_name")
                    if d.tag == "DW_TAG_structure_type" and n and \
                            n.value == struct_name.encode() and d.has_children:
                        self.cache[struct_name] = {
                            c.attributes["DW_AT_name"].value.decode():
                            c.attributes["DW_AT_data_member_location"].value
                            for c in d.iter_children()
                            if c.tag == "DW_TAG_member" and "DW_AT_name" in c.attributes
                            and "DW_AT_data_member_location" in c.attributes}
                        self.cache[struct_name][None] = d.attributes["DW_AT_byte_size"].value
                        break
                else:
                    continue
                break
            else:
                raise LookupError(f"không có DWARF cho {struct_name}")
        return [self.cache[struct_name][m] for m in members]


def linux_chip(x, regs=None):
    """vmlinux của bản build nói chuyện với mô hình BCM53125 qua SPI."""
    m, chip = Machine(x.velf), B53SpiSlave(regs)
    tx_o, len_o, list_o = x.types.offs("spi_transfer", "tx_buf", "len", "transfer_list")

    def wtr(mm):
        _, tx, ntx, rx, nrx = mm.args(5)
        mm.w(rx, chip.xfer(mm.r(tx, ntx), nrx))
        return 0

    def sync(mm):
        _, msg = mm.args(2)
        t = mm.r32(msg) - list_o
        chip.xfer(mm.r(mm.r32(t + tx_o), mm.r32(t + len_o)), 0)
        return 0
    m.stub("spi_write_then_read", wtr)
    m.stub("spi_sync", sync)
    for f in ("_printk", "_dev_info", "_dev_err", "_dev_warn", "usleep_range_state",
              "mutex_lock", "mutex_unlock"):
        m.stub(f, lambda mm: 0)
    return m, chip


def b53_dev(x, m):
    d = m.alloc(8192)
    ops, priv, cid = x.types.offs("b53_device", "ops", "priv", "chip_id")
    m.w32(d + ops, m.symaddr("b53_spi_ops"))
    m.w32(d + priv, m.alloc(4096))
    return d, cid


def stock_wrap(x, op, page, reg, value, n):
    """Gọi extsw_{r,w}reg_wrap của bcm_enet.ko, kiểu bus lấy từ bảng board."""
    o = x.oracle
    typ = getattr(x, "force_type", None)
    m = Machine(o.enet)
    chip = B53SpiSlave({(page, reg): value.to_bytes(n, "little")})

    def sync(mm):
        tx, rx, pre, k, _, ss = mm.args(6)
        chip.cs = ss
        if pre:
            mm.w(rx, chip.xfer(mm.r(tx, pre), k))
        else:
            chip.xfer(mm.r(tx, k), 0)
        return 0
    m.stub("BcmSpiSyncTrans", sync)
    # chỉ cần các trường mà extsw_rreg đọc: [dev+232] -> kiểu bus, bus, CS
    a, b = m.alloc(4), m.alloc(4)
    m.call("get_ext_switch_access_info", o.extsw["type"] if typ is None else typ, a, b)
    dev, info = m.alloc(1024), m.alloc(64)
    m.w32(m.symaddr("pVnetDev0_g"), dev)
    m.w32(dev + 232, info)
    m.w32(info + 8, m.r32(a))
    m.w32(info + 16, 1)
    m.w32(info + 20, m.r32(b))
    buf = m.alloc(16)
    m.w(buf, value.to_bytes(n, "big") if op == "w" else bytes(n))
    m.call(f"extsw_{op}reg_wrap", page, reg, buf, n)
    return chip, int.from_bytes(m.r(buf, n), "big")


@check("T5", "T5.1", "Đọc ID switch: byte trên dây SPI của OpenWrt trùng driver gốc",
       "E1, E2, E5", ["velf", "types"])
def t5_read(x):
    s, sv = stock_wrap(x, "r", 2, 0x30, ID53125, 4)
    m, chip = linux_chip(x, {(2, 0x30): struct.pack("<I", getattr(x, "chip_id", ID53125))})
    d, _ = b53_dev(x, m)
    v = m.alloc(8)
    m.call("b53_spi_read32", d, 2, 0x30, v)
    # bản gốc không đọc lại trạng thái sau lệnh đọc khi dữ liệu đã sẵn sàng
    got = m.r32(v)
    return Row("bcm_enet.ko extsw_rreg_wrap → bcmsw_spi_rreg", f"{sv:#x} {s.wire}",
               f"{got:#x} {chip.wire}", got == sv == ID53125 and chip.wire == s.wire)


@mutant(t5_read, "chip trả ID khác")
def _(x):
    x.chip_id = 0x53134


@mutant(t5_read, "coi switch gốc là MDIO")
def _(x):
    x.force_type = 0


@check("T5", "T5.2", "Ghi thanh ghi 8/16/32 bit: byte trên dây trùng driver gốc",
       "E2", ["velf", "types"])
def t5_write(x):
    out = []
    for n, page, reg, val in ((1, 0, 0x08, 0x1C), (2, 0x31, 0x10, 0x1234), (4, 2, 0x30, 0xA1B2C3D4)):
        s, _ = stock_wrap(x, "w", page, reg, val, n)
        m, chip = linux_chip(x)
        d, _ = b53_dev(x, m)
        m.call(f"b53_spi_write{8 * n}", d, page, reg, val ^ getattr(x, "corrupt", 0))
        out.append((s.writes, chip.writes, s.wire == chip.wire))
    return Row("bcm_enet.ko extsw_wreg_wrap → bcmsw_spi_wreg",
               [(hex(p), hex(r), b.hex()) for a in out for p, r, b in a[0]],
               [(hex(p), hex(r), b.hex()) for a in out for p, r, b in a[1]],
               all(a[0] == a[1] and a[2] for a in out))


@mutant(t5_write, "sai 1 bit dữ liệu")
def _(x):
    x.corrupt = 1


@check("T5", "T5.3", "Driver b53 nhận ra BCM53125 (bước bản MDIO cũ thất bại)",
       "E5", ["velf", "types"])
def t5_detect(x):
    cid = getattr(x, "chip_id", ID53125)
    raw = struct.pack("<I", cid)
    m, chip = linux_chip(x, {(2, 0x30): raw})
    d, off = b53_dev(x, m)
    r = m.call("b53_switch_detect", d)
    return Row("cferam.000 0x8060ff80", "0x53125", f"mã trả về {r}, chip_id {m.r32(d + off):#x}",
               r == 0 and m.r32(d + off) == ID53125)


@mutant(t5_detect, "bus chết, đọc toàn 0xff")
def _(x):
    x.chip_id = 0xFFFFFFFF


# --- Wi-Fi -----------------------------------------------------------------
SHIM = 0x10007000


def mmio(m, log):
    m.u.mem_map(0x10000000, 0x800000)
    m.w32(0xB0000010, 0xFFFFFFFF)

    def hook(u, acc, addr, size, value, _):
        if addr >= 0x10000000 and addr < 0x10800000:
            log.append((addr, value & 0xFFFFFFFF))
    m.u.hook_add(UC_HOOK_MEM_WRITE, hook)


def stock_wlan(x):
    """Đoạn bật WLAN trong hàm khởi động board của kernel gốc."""
    load, _, k = x.stock.vmlinux
    start, end = 0x80471FA8, 0x80472070
    if k[0x8047206C - load:][:4] != struct.pack(">I", 0xAE220010):
        raise LookupError("mã kernel gốc khác dự kiến")

    class Raw:
        type, sh, syms = 2, [], []
    m, log = Machine(Raw()), []
    m.w(load, k)
    mmio(m, log)
    m.w32(0xB0000004, 0)
    m.u.hook_add(UC_HOOK_CODE, lambda u, a, s, _: m._call(lambda mm: 0),
                 begin=0x80187250, end=0x80187250)      # mdelay/udelay
    m.call(start, until=end)
    ev = []
    for a, v in log:
        if a == 0x10000004:
            ev.append(("clk", v))
        elif a == 0x10000010:
            ev.append(("reset", ~v & 0xFFFFFFFF))
        elif SHIM <= a < SHIM + 0x100:
            ev.append((hex(a - SHIM), v))
    return ev


def linux_wlan(x):
    f = Fdt(x.dtb)
    n = f.compat("brcm,bcm6362-wlan-bus-axi")[0]
    clk = 1 << f.cells(n, "clocks")[1]
    r = f.cells(n, "resets")
    rst = (1 << r[1]) | (1 << r[3])
    m, log = Machine(Elf(x.bcma)), []
    mmio(m, log)
    ev, seen = [], [0]

    def flush():
        for a, v in log[seen[0]:]:
            if SHIM <= a < SHIM + 0x100:
                ev.append((hex(a - SHIM), v))
        seen[0] = len(log)

    def event(*e):
        def fn(mm):
            flush()
            ev.append(e)
            return 0
        return fn
    regs = f.cells(n, "reg")
    names = f.nodes[n]["reg-names"].split(b"\0")

    def ioremap(mm):
        _, name = mm.args(2)
        i = names.index(mm.r(name, 32).split(b"\0")[0])
        return regs[2 * i] | 0xA0000000

    def iow(mm):
        v, a = mm.args(2)
        mm.w32(a, v)
        log.append((a & 0x1FFFFFFF, v))
    m.stub("devm_kmalloc", lambda mm: mm.alloc(mm.args(2)[1]))
    m.stub("devm_platform_ioremap_resource_byname", ioremap)
    m.stub("devm_clk_get", lambda mm: 0x8C000000)
    m.stub("__devm_reset_control_bulk_get", lambda mm: 0)
    m.stub("clk_prepare", event("clk", clk))
    m.stub("clk_enable", lambda mm: 0)
    m.stub("reset_control_bulk_assert", event("reset", rst))
    m.stub("reset_control_bulk_deassert", event("reset", 0))
    m.stub("iowrite32be", iow)
    m.stub("ioread32be", lambda mm: mm.r32(mm.args(1)[0]))

    def stop(mm):
        mm.u.emu_stop()
    m.stub("bcma_init_bus", stop)
    pdev = m.alloc(1024)
    m.call("bcma_host_soc_bcm6362_probe", pdev)
    flush()
    return ev


@check("T5", "T5.4", "Trình tự bật nguồn Wi-Fi trùng từng bước với kernel gốc",
       "kernel gốc", ["bcma", "dtb"])
def t5_wlan(x):
    s, w = stock_wlan(x), linux_wlan(x)
    if getattr(x, "swap", False):
        w[-1], w[-2] = w[-2], w[-1]
    return Row("vmlinux 0x80471fe8..0x80472070", s, w, s == w and len(s) == 8)


@mutant(t5_wlan, "đảo thứ tự hai bước cuối")
def _(x):
    x.swap = True


# --- bộ chia phân vùng -----------------------------------------------------
def split(x, dev):
    """Chạy parser wfi-split trong vmlinux trên NAND mà CFE gốc vừa ghi."""
    m, f = Machine(x.velf), Fdt(x.dtb)
    part = f.compat("brcm,wfi-split")[0]
    base, size = f.cells(part, "reg")
    so, eo = x.types.offs("mtd_info", "size", "erasesize")
    no, po, oo, mo = x.types.offs("mtd_partition", "name", "size", "offset", "mask_flags")
    mtd = m.alloc(4096)
    m.w(mtd + so, struct.pack(">Q", size))
    m.w32(mtd + eo, BLK)

    def read(mm):
        _, _, hi, lo, n, ret, buf = mm.args(7)
        o = base + (hi << 32 | lo)
        mm.w(buf, bytes(dev.n.data[o:o + n]))
        mm.w32(ret, n)
        return 0

    def zalloc(mm):
        n = mm.args(1)[0]
        a = mm.alloc(n)
        mm.w(a, bytes(n))
        return a
    m.stub("mtd_read", read)
    m.stub("_printk", lambda mm: 0)
    m.stub("kfree", lambda mm: 0)
    for g in ("__kmalloc_noprof", "__kmalloc_cache_noprof"):
        m.stub(g, (lambda mm: zalloc(mm)) if g == "__kmalloc_noprof" else
               (lambda mm: mm.alloc(mm.args(3)[2])))

    def dup(mm):
        s, n = mm.args(2)
        a = mm.alloc(n + 1)
        mm.w(a, mm.r(s, n) + b"\0")
        return a
    m.stub("kstrndup", dup)
    m.stub("of_property_read_string", lambda mm: -22)
    m.stub("of_property_read_variable_u32_array", lambda mm: -22)
    out = m.alloc(4)
    n = m.call("mtdsplit_parse_bcm_wfi_split", mtd, out, 0)
    if n & 0x80000000 or not n:
        return {}
    psz, = x.types.offs("mtd_partition", None)
    res = {}
    for i in range(n):
        p = m.r32(out) + i * psz
        nm = m.r(m.r32(p + no), 16).split(b"\0")[0].decode()
        s_, o_ = struct.unpack(">Q", m.r(p + po, 8))[0], struct.unpack(">Q", m.r(p + oo, 8))[0]
        res[nm] = (base + o_, s_)
    return res


@check("T5", "T5.5", "Kernel gắn đúng rootfs của bank vừa boot qua 4 lần nạp liên tiếp",
       "kernel gốc 0x8021f2f8", ["velf", "types", "image", "dtb"])
def t5_split(x):
    out, ok = [], True
    ubi = body(x.image).find(b"UBI#")
    d = installed(x)
    for i in range(4):
        # rác UBI của lần cài trước nằm ngoài phần được ghi
        d.n.data[0x3C00000:0x3C00004] = d.n.data[0x7A00000:0x7A00004] = b"UBI#"
        d.flash(x.image)
        r = d.boot()
        p = split(x, d)
        if getattr(x, "old_rule", False):       # luật cũ: hòa tên thì lấy bank 1
            r = (*r[:2], 1, 2 * BLK)
        a, n = p.get("ubi", (0, 0))
        ok &= a == r[3] + ubi and a + n == r[3] + TOTAL
        out.append(f"bank {r[2]}: ubi {a:#x}+{n:#x}")
    return Row("chọn theo số thứ tự trong tag", f"ubi = JFFS2 + {ubi:#x}, hết ở cuối ảnh", out, ok)


@mutant(t5_split, "chọn bank theo tên cferam.000 (mã OpenWrt chưa vá)")
def _(x):
    x.old_rule = True


@mutant(t5_split, "ảnh không có UBI")
def _(x):
    x.image = retag(x.image, body(x.image).replace(b"UBI#", b"XBI#"))

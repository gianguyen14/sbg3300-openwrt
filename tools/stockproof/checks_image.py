# SPDX-License-Identifier: GPL-2.0-or-later
"""T2: giải ngược file nạp. T3: nạp và boot nó bằng chính mã cferam.000 gốc."""
import struct

from unicorn import UcError
from unicorn import mips_const as M

from .cfe_emu import (BLK, LIVE_LAYOUT, NVRAM_LEN, NVRAM_OFF, Cfe, Nand, PowerCut,
                      make_nvram)
from .framework import Row, check, mutant
from .stock import PAYLOAD_OFF, Jffs2, bcm_crc, lzma_raw, sha256

TRAILER = struct.Struct(">5I")


def wfi(payload):
    return payload + TRAILER.pack(bcm_crc(payload), 0x5732, 0x63268, 3, 0)


def flip(data, off):
    b = bytearray(data)
    b[off] ^= 1
    return bytes(b)


def kernel_of(payload):
    """(nạp, entry, dữ liệu đã giải nén) của vmlinux.lz."""
    lz = Jffs2(payload).read("vmlinux.lz")
    load, entry, n = struct.unpack_from(">III", lz)
    if n != len(lz) - 12:
        raise ValueError("độ dài trong đầu vmlinux.lz sai")
    return load, entry, lzma_raw(lz[12:])


def break_kernel(image):
    """Đổi 1 byte trong vmlinux.lz nhưng giữ CRC WFI đúng."""
    p = bytearray(image[:-20])
    lz = Jffs2(bytes(p)).read("vmlinux.lz")
    o = p.find(lz[2000:2064])
    p[o] ^= 0x10
    return wfi(bytes(p))


def drop_name(image, name):
    """Đổi tên tệp trong JFFS2 để CFE không tìm thấy."""
    return wfi(image[:-20].replace(name, b"x" + name[1:]))


# --- T2 --------------------------------------------------------------------
@check("T2", "T2.1", "Đuôi WFI đúng loại CFE gốc chấp nhận", "E8", ["image"])
def t2_wfi(x):
    crc, ver, chip, ftype, flags = TRAILER.unpack(x.image[-20:])
    n = Nand()
    n.data[NVRAM_OFF:NVRAM_OFF + NVRAM_LEN] = make_nvram()
    c = Cfe(x.stock.cferam, n)
    want = wfi(x.stock.payload)         # đối chứng: payload gốc phải được nhận
    ok_ctl = c.upload(want) == (2, True)
    got = (hex(ver), hex(chip), ftype, flags, crc == bcm_crc(x.image[:-20]))
    return Row("cferam.000 0x8060d2b4..0x8060d32c, 0x806096dc",
               f"payload gốc + WFI được nhận: {ok_ctl}", got,
               ok_ctl and got == ("0x5732", "0x63268", 3, 0, True))


@mutant(t2_wfi, "sai CRC")
def _(x):
    x.image = flip(x.image, 1000)


@mutant(t2_wfi, "file .bin gốc không có đuôi WFI")
def _(x):
    x.image = x.stock_bytes


@check("T2", "T2.2", "JFFS2 có đúng cferam.000 gốc và vmlinux.lz", "E10", ["image"])
def t2_files(x):
    fs = Jffs2(x.image[:-20])
    names = set(fs.names())
    got = sha256(fs.read("cferam.000")) if "cferam.000" in names else "thiếu"
    want = sha256(x.stock.cferam)
    return Row("payload gốc, inode cferam.000", want[:16],
               f"{got[:16]}, {sorted(names)}, {fs.bad} node lỗi",
               got == want and "vmlinux.lz" in names and fs.bad == 0)


@mutant(t2_files, "thiếu cferam.000")
def _(x):
    x.image = drop_name(x.image, b"cferam.000")


@mutant(t2_files, "cferam.000 bị đổi 1 byte")
def _(x):
    o = x.image.find(x.stock.cferam[4096:4160])
    x.image = wfi(flip(x.image[:-20], o))


@check("T2", "T2.3", "Ảnh vừa một bank, chia hết cho khối 128 KiB", "E9", ["image"])
def t2_size(x):
    room = min(x.oracle.partitions["rootfs1"][1], x.oracle.partitions["rootfs2"][1])
    n = len(x.image) - 20
    return Row("cferam.000 0x80602d9c", f"bank {room:#x}", f"ảnh {n:#x}",
               0 < n <= room and n % BLK == 0)


@mutant(t2_size, "ảnh lớn hơn bank")
def _(x):
    x.image = bytes(62 << 20)


@check("T2", "T2.4", "Bản nạp qua web gốc: giống khuôn file .bin, chỉ đổi thân và CRC",
       "E10", ["tagged", "image"])
def t2_tagged(x):
    s, d, t = x.stock_bytes, x.tagged, x.stock.tag["total"]
    crc = {*range(216, 224), *range(236, 240)}
    diff = [i for i in range(PAYLOAD_OFF) if s[i] != d[i]]
    body = d[PAYLOAD_OFF:PAYLOAD_OFF + t]
    c = Cfe(x.stock.cferam, Nand())     # hàm kiểm tag của mã gốc
    c.w(0x84000000, d[:256])
    tag_ok = c.call(0x8060904C, 0x84000000, 0) != -1
    img = x.image[:-20]
    ok = len(d) == len(s) and set(diff) <= crc and tag_ok and \
        bcm_crc(body) == struct.unpack_from(">I", d, 216)[0] and \
        body.startswith(img) and set(body[len(img):]) <= {0xFF} and \
        d[PAYLOAD_OFF + t:] == x.stock.trailer
    return Row("đầu tag, cferam.000 0x8060904c", f"{len(s)} byte, tag hợp lệ",
               f"{len(d)} byte, tag hợp lệ: {tag_ok}, {len(diff)} byte đầu khác", ok)


@mutant(t2_tagged, "đổi 1 byte trong đầu tag")
def _(x):
    x.tagged = flip(x.tagged, 50)


# --- T3 --------------------------------------------------------------------
class Device:
    """Máy ảo: NAND 128 MiB đã có bản gốc ở một bank.

    live=True: như máy thật, bank 2 ở 0x4000000 chứa nguyên file .bin ghi
    thẳng (khối tag đứng trước JFFS2), khớp log boot rootfs 0x4020000.
    """

    def __init__(self, stock, bad=(), live=False, raw=None):
        self.s, self.n = stock, Nand(bad)
        self.n.data[NVRAM_OFF:NVRAM_OFF + NVRAM_LEN] = make_nvram(
            layout=LIVE_LAYOUT if live else None)
        self.bank = 1
        if live:
            raw = raw or stock.data
            end = PAYLOAD_OFF + stock.tag["total"]
            self.n.data[0x4000000:0x4000000 + end] = raw[:end]
            self.bank = 2
            return
        if self.flash(wfi(stock.payload)) != (2, True):
            raise RuntimeError("không cài được bản gốc làm nền")

    def flash(self, image, cut=None):
        c = Cfe(self.s.cferam, self.n, self.bank)
        self.n.written.clear()
        self.n.erased.clear()
        self.n.cut_after = None if cut is None else self.n.ops + cut
        try:
            return c.upload(image)
        finally:
            self.n.cut_after = None
            self.text = c.text

    def boot(self):
        """Trả (CPU, entry, offset bank) sau khi CFE nhảy vào kernel."""
        c = Cfe(self.s.cferam, self.n, self.bank)
        r = c.boot()
        self.text = c.text
        if not r:
            return None
        off = None
        for p in r[1] or []:
            if p.startswith("NAND_RFS_OFS="):
                off = int(p.split("=")[1]) * 1024
        if off is None:
            i = c.text.rfind("(0x")
            off = int(c.text[i + 1:i + 11], 16) - 0xB8000000
        self.bank = 1 if off < 0x3000000 else 2
        return c, r[0], off


def check_running(x, dev, image):
    """CFE nạp đúng kernel trong `image` và nó tự dời về đúng chỗ?"""
    r = dev.boot()
    if not r:
        return False, "CFE không boot: " + dev.text.strip()[-80:]
    c, entry, off = r
    if off // BLK not in dev.n.written and off // BLK + 1 not in dev.n.written:
        return False, f"CFE vẫn boot bank cũ {off:#x}"
    load, ent, k = kernel_of(image[:-20])
    if (entry, c.r(load, len(k))) != (ent, k):
        return False, f"boot nhầm bản khác ở {off:#x}"
    return True, f"bank {off:#x}, entry {entry:#x}, kernel {len(k)} byte đúng"


@check("T3", "T3.1", "Mã CFE gốc nhận, ghi và boot ảnh; bản gốc ở bank kia còn nguyên",
       "E8, E9", ["image"])
def t3_flash(x):
    d = Device(x.stock)
    base = d.boot()
    if not base:
        raise RuntimeError("đối chứng hỏng: bản gốc không boot")
    old = base[2]
    blocks = len(x.stock.payload) // BLK
    keep = bytes(d.n.data[old:old + blocks * BLK])
    boot0 = bytes(d.n.data[:BLK])
    res = d.flash(x.image)
    touched = (min(d.n.written), max(d.n.written)) if d.n.written else None
    ok, why = check_running(x, d, x.image) if res == (2, True) else (False, d.text[-90:])
    same = keep == bytes(d.n.data[old:old + blocks * BLK])
    nv = boot0 == bytes(d.n.data[:BLK])
    return Row("cferam.000 0x806096dc, 0x80606f30 (chạy giả lập)",
               f"bản gốc boot từ {old:#x}", f"{why}; khối ghi {touched}; "
               f"bản gốc nguyên: {same}; block 0 nguyên: {nv}", ok and same and nv)


@mutant(t3_flash, "đưa nguyên .bin gốc vào web CFE")
def _(x):
    x.image = x.stock_bytes


@mutant(t3_flash, "vmlinux.lz hỏng, CRC WFI đúng")
def _(x):
    x.image = break_kernel(x.image)


@mutant(t3_flash, "thiếu vmlinux.lz")
def _(x):
    x.image = drop_name(x.image, b"vmlinux.lz")


@check("T3", "T3.2", "Mất điện ở 12 thời điểm khi ghi: luôn còn một bản boot được",
       "E9", ["image"])
def t3_power(x):
    d = Device(x.stock)
    d.boot()
    total0 = d.n.ops
    snap, bank = bytes(d.n.data), d.bank
    d.flash(x.image)
    ops = d.n.ops - total0
    res = []
    for i in range(12):
        d.n.data[:] = snap
        d.bank = bank
        cut = getattr(x, "force_cut", None) or max(1, ops * (2 * i + 1) // 24)
        try:
            d.flash(x.image, cut)
            res.append("ghi xong")
        except PowerCut:
            if getattr(x, "wipe_other", False):
                d.n.data[BLK:] = b"\xff" * (len(d.n.data) - BLK)
            r = d.boot()
            res.append("boot" if r else "CHẾT")
    return Row("thứ tự xóa/ghi trong 0x80609c88", f"{ops} thao tác NAND",
               f"{res.count('boot')}/12 boot lại được", res.count("boot") == 12)


@mutant(t3_power, "trình ghi xóa cả hai bank")
def _(x):
    x.wipe_other = True


@check("T3", "T3.3", "NAND có khối hỏng ở cả hai bank vẫn nạp và boot", "E9", ["image"])
def t3_bad(x):
    n = (len(x.image) - 20) // BLK
    parts = x.oracle.partitions
    bad = []
    for p in ("rootfs1", "rootfs2"):
        b = parts[p][0] // BLK
        bad += [b + 1, b + 7, b + n // 2]
    if getattr(x, "all_bad", False):
        bad = range(1, 1000)
    d = Device(x.stock, bad)
    d.boot()
    res = d.flash(x.image)
    ok, why = check_running(x, d, x.image) if res == (2, True) else (False, d.text[-90:])
    return Row("cferam.000 0x80609c88", f"khối hỏng {list(bad)[:6]}", why, ok)


@mutant(t3_bad, "toàn bộ bank đều hỏng")
def _(x):
    x.all_bad = True


@check("T3", "T3.4", "Từ OpenWrt quay về bản gốc bằng file cứu máy WFI", "E8, E9", ["image"])
def t3_back(x):
    d = Device(x.stock)
    d.boot()
    for _ in range(2):                  # OpenWrt ở cả hai bank
        if d.flash(x.image) != (2, True) or not d.boot():
            return Row("", "", "nạp OpenWrt hỏng", False)
    rec = getattr(x, "force_recovery", None) or wfi(x.stock.payload)
    d.flash(rec)
    r = d.boot()
    load, ent, k = x.stock.vmlinux
    ok = bool(r) and r[1] == ent and r[0].r(load, len(k)) == k
    return Row("vmlinux gốc", f"entry {ent:#x}", f"entry {r[1] if r else 0:#x}, khớp: {ok}", ok)


@mutant(t3_back, "cứu máy bằng .bin gốc không có đuôi WFI")
def _(x):
    x.force_recovery = x.stock_bytes


@check("T3", "T3.5", "Phần tự dời chép kernel + DTB về 0x80010000 nguyên vẹn",
       "E8", ["image", "vmlinux", "dtb"])
def t3_reloc(x):
    d = Device(x.stock)
    d.boot()
    d.flash(x.image)
    c, entry, _ = d.boot()
    u, target = c.u, 0x80010000
    try:
        u.emu_start(entry, target, count=200_000_000)
    except UcError as e:
        return Row("", "", f"dừng: {e}", False)
    pc = u.reg_read(M.UC_MIPS_REG_PC) & 0xFFFFFFFF
    v, ok, size = x.vmlinux, pc == target, 0
    phoff, = struct.unpack_from(">I", v, 28)
    es, n = struct.unpack_from(">HH", v, 42)
    for i in range(n):
        t, off, va, pa, fs, ms, fl, al = struct.unpack_from(">8I", v, phoff + i * es)
        if t == 1 and fs:
            ok &= c.r(va, fs) == v[off:off + fs]
            size = max(size, va + fs - target)
    tail = c.r(target + size, 4096 + len(x.dtb))
    dtb_ok = x.dtb in tail or x.dtb in c.r(target, size + len(x.dtb) + 4096)
    return Row("CFE giải nén tới 0x81000000", "nhảy vào 0x80010000",
               f"pc {pc:#x}, kernel {size} byte, DTB đúng: {dtb_ok}", ok and dtb_ok)


@mutant(t3_reloc, "kernel khác với vmlinux đã build")
def _(x):
    x.vmlinux = flip(x.vmlinux, len(x.vmlinux) // 4)


@mutant(t3_reloc, "DTB khác")
def _(x):
    x.dtb = flip(x.dtb, 100)


@check("T3", "T3.6", "Bố cục máy thật (bank 2 ở 0x4000000, có khối tag): nạp và boot",
       "E9, log máy", ["image"])
def t3_live(x):
    d = Device(x.stock, live=True)
    c = Cfe(x.stock.cferam, d.n, 2)
    kept = {k: v for k, v in zip(("boot", "rootfs1", "rootfs2", "data", "bbt"), LIVE_LAYOUT)} \
        == c.partitions()
    r = d.boot()
    if not r or r[2] != 0x4000000:
        return Row("", "", "bản gốc ghi thẳng không boot", False)
    res = d.flash(x.image)
    ok, why = check_running(x, d, x.image) if res == (2, True) else (False, d.text[-90:])
    keep = bytes(d.n.data[0x4020000:0x4020000 + len(x.stock.payload)]) == x.stock.payload
    return Row("log: rootfs 0x04020000..0x056c0000, data 0x07b00000",
               f"CFE giữ bảng NVRAM của máy: {kept}", f"{why}; bản gốc nguyên: {keep}",
               ok and keep and kept)


@mutant(t3_live, "ảnh sai chip ID")
def _(x):
    b = bytearray(x.image)
    b[-12:-8] = struct.pack(">I", 0x6362)
    x.image = bytes(b)


@check("T3", "T3.7", "Bản .bin kiểu tag ghi thẳng vào bank 2 vẫn boot bằng CFE gốc",
       "E10, log máy", ["tagged", "image"])
def t3_raw(x):
    d = Device(x.stock, live=True, raw=x.tagged)
    d.n.written[:] = [0x4000000 // BLK]
    ok, why = check_running(x, d, x.image)
    return Row("log: rootfs 0x04020000 = bank 2 + khối tag", "bản gốc nằm đúng kiểu này", why, ok)


@mutant(t3_raw, "thiếu vmlinux.lz")
def _(x):
    x.tagged = x.tagged.replace(b"vmlinux.lz", b"xmlinux.lz")

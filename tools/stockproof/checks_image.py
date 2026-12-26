# SPDX-License-Identifier: GPL-2.0-or-later
"""T2: giải ngược file nạp. T3: nạp và boot nó trên mô hình bootloader Zyxel."""
import io
import struct

from elftools.elf.elffile import ELFFile
from unicorn import UcError
from unicorn import mips_const as M

from . import bankparse
from .bootbase import Device
from .cfe_emu import BLK, PowerCut
from .devcfe import Boot
from .framework import Row, check, mutant
from .kmod import Elf
from .stock import PAYLOAD_OFF, Jffs2, bcm_crc, lzma_raw, sha256

TOTAL = 23724032                        # độ dài thân của file gốc


def body(f):
    return f[PAYLOAD_OFF:PAYLOAD_OFF + TOTAL]


def retag(f, b):
    """Thay thân, tính lại CRC."""
    h = bytearray(f[:PAYLOAD_OFF])
    h[216:220] = struct.pack(">I", bcm_crc(b))
    if any(f[220:224]):
        h[220:224] = h[216:220]
    h[236:240] = struct.pack(">I", bcm_crc(bytes(h[:236])))
    return bytes(h) + b + f[PAYLOAD_OFF + TOTAL:]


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


def break_kernel(f):
    """Đổi 1 byte trong vmlinux.lz nhưng giữ mọi CRC của file đúng."""
    p = bytearray(body(f))
    o = p.find(Jffs2(bytes(p)).read("vmlinux.lz")[2000:2064])
    p[o] ^= 0x10
    return retag(f, bytes(p))


def drop_name(f, name):
    return retag(f, body(f).replace(name, b"x" + name[1:]))


# --- T2 --------------------------------------------------------------------
@check("T2", "T2.1", "File nạp đúng khuôn .bin của Zyxel: chỉ thân và CRC khác bản gốc",
       "E8, log máy", ["image"])
def t2_tag(x):
    s, d = x.stock_bytes, x.image
    diff = {i for i in range(PAYLOAD_OFF) if s[i] != d[i]}
    v = Device(x.stock)
    ctl, ok = v.accepts(s), v.accepts(d)
    same_tail = d[PAYLOAD_OFF + TOTAL:] == x.stock.trailer
    return Row("tag gốc; cferam.000 0x8060904c", f"bản gốc được nhận: {ctl}",
               f"được nhận: {ok} {v.why}, {len(diff)} byte đầu khác, đuôi giống: {same_tail}",
               ctl and ok and same_tail and len(d) == len(s) and
               diff <= {*range(216, 224), *range(236, 240)})


@mutant(t2_tag, "đổi 1 byte trong đầu tag")
def _(x):
    x.image = flip(x.image, 50)


@mutant(t2_tag, "đổi 1 byte trong thân")
def _(x):
    x.image = flip(x.image, PAYLOAD_OFF + 5000)


@mutant(t2_tag, "ảnh kiểu WFI (.w) của OpenWrt")
def _(x):
    b = body(x.image)
    x.image = b + struct.pack(">5I", bcm_crc(b), 0x5732, 0x63268, 3, 0)


@check("T2", "T2.2", "JFFS2 có cferam.000 gốc và vmlinux.lz, không node nào lỗi CRC",
       "E10", ["image"])
def t2_files(x):
    # OpenWrt dùng hai JFFS2 nối nhau, đánh số inode riêng: khối đầu giữ cferam
    b = body(x.image)
    fs, whole = Jffs2(b[:b.find(b"2-openwrt") // BLK * BLK] if b"2-openwrt" in b else b), Jffs2(b)
    names = set(whole.names())
    got = sha256(fs.read("cferam.000")) if "cferam.000" in names else "thiếu"
    want = sha256(x.stock.cferam)
    return Row("payload gốc, inode cferam.000", want[:16],
               f"{got[:16]}, {sorted(names)[:6]}, {whole.bad} node lỗi",
               got == want and "vmlinux.lz" in names and whole.bad == 0)


@mutant(t2_files, "thiếu cferam.000")
def _(x):
    x.image = drop_name(x.image, b"cferam.000")


@mutant(t2_files, "cferam.000 bị đổi 1 byte")
def _(x):
    b = body(x.image)
    x.image = retag(x.image, flip(b, b.find(x.stock.cferam[4096:4160])))


@check("T2", "T2.3", "Đầu vmlinux.lz: kiểu nén như bản Zyxel, địa chỉ nạp như ảnh đã boot trên máy",
       "E8, vmlinux.lz gốc", ["image"])
def t2_head(x):
    want = (x.stock.vmlinux_lz[12:17].hex(), "0x82000000", "0x82000000")
    b = body(x.image)
    h = Jffs2(b[b.find(b"2-openwrt") // BLK * BLK:]).read("vmlinux.lz")
    load, entry = struct.unpack_from(">II", h)
    got = (h[12:17].hex(), hex(load), hex(entry))
    return Row("vmlinux.lz gốc, byte 12..16 (LZMA lc/lp/pb, từ điển 4 MiB)", want, got, got == want)


@mutant(t2_head, "từ điển LZMA 8 MiB (mặc định của OpenWrt)")
def _(x):
    h = bytes.fromhex("6d00004000")
    x.image = x.image.replace(h, bytes.fromhex("6d00008000"))


# --- T3 --------------------------------------------------------------------
def installed(x, bad=()):
    """Máy có firmware gốc ở bank 1; đối chứng: bản gốc phải boot."""
    d = Device(x.stock, bad)
    r = d.flash(x.stock_bytes) and d.boot()
    if not r or r[1] != x.stock.vmlinux[1]:
        raise RuntimeError("đối chứng hỏng: bản gốc không boot: " + d.why)
    return d


def check_running(d, f):
    """Bootloader chạy đúng kernel nằm trong file `f`?"""
    r = d.boot()
    if not r:
        return False, "không boot: " + d.why
    c, entry, bank, off = r
    load, ent, k = kernel_of(body(f))
    if (entry, c.r(load, len(k))) != (ent, k):
        return False, f"boot nhầm bản khác ở bank {bank}"
    return True, f"bank {bank}, JFFS2 {off:#x}, entry {entry:#x}, kernel {len(k)} byte đúng"


@check("T3", "T3.1", "Nạp từ bản gốc: boot đúng OpenWrt, bản gốc và block 0 còn nguyên",
       "kernel gốc 0x8021f2f8, log máy", ["image"])
def t3_flash(x):
    d = installed(x)
    old, boot0 = bytes(d.n.data[BLK:0x4000000]), bytes(d.n.data[:BLK])
    tail = bytes(d.n.data[0x7B00000:])
    if not d.flash(x.image):
        return Row("", "", d.why, False)
    ok, why = check_running(d, x.image)
    keep = old == bytes(d.n.data[BLK:0x4000000])
    safe = boot0 == bytes(d.n.data[:BLK]) and tail == bytes(d.n.data[0x7B00000:])
    return Row("log máy: JFFS2 ở 0x4020000", "JFFS2 0x4020000",
               f"{why}; bản gốc nguyên: {keep}; block 0 + data nguyên: {safe}",
               ok and keep and safe and "0x4020000" in why)


@mutant(t3_flash, "vmlinux.lz hỏng, mọi CRC của file đúng")
def _(x):
    x.image = break_kernel(x.image)


@mutant(t3_flash, "thiếu vmlinux.lz")
def _(x):
    x.image = drop_name(x.image, b"vmlinux.lz")


def first_run(d, f):
    """Giả lập lần chạy đầu: OpenWrt ghi vào UBI trong bank đang boot."""
    cur = d.k.boot_tag()
    start = (cur[1] + 1) * BLK
    u = start + body(f).index(b"UBI#")
    d.n.data[u + 4096:u + 8192] = bytes(4096)
    return cur


def with_rootfs_crc(f):
    """Tag như các bản beta1–beta6: CRC rootfs bằng CRC cả ảnh."""
    h = bytearray(f[:PAYLOAD_OFF])
    h[220:224] = h[216:220]
    h[236:240] = struct.pack(">I", bcm_crc(bytes(h[:236])))
    return bytes(h) + f[PAYLOAD_OFF:]


@check("T3", "T3.6", "Sau khi OpenWrt ghi vào UBI, bật lại vẫn boot đúng bank đó",
       "CFE block 0 của máy 0x806084a8", ["image"])
def t3_reboot(x):
    d = installed(x)
    if not d.flash(x.image):
        return Row("", "", d.why, False)
    bank = d.bank_of(first_run(d, x.image)[1])
    ok, why = check_running(d, x.image)
    again, _ = check_running(d, x.image)
    same = d.bank_of(d.k.boot_tag()[1]) == bank
    return Row("tag+220 = CRC rootfs, kiểm trên rootfsLen byte mỗi lần boot",
               "gốc không ghi vào vùng này", f"{why}; bật hai lần cùng bank {bank}: {same}",
               ok and again and same)


@mutant(t3_reboot, "giữ CRC rootfs trong tag như beta1–beta6")
def _(x):
    x.image = with_rootfs_crc(x.image)


@check("T3", "T3.7", "Chính bootloader của máy boot được bank đã bị OpenWrt ghi, không xoá gì",
       "CFE block 0 dump từ máy", ["image", "cferom"])
def t3_device_cfe(x):
    d = installed(x)
    d.n.data[:len(x.cferom)] = x.cferom
    if not d.flash(x.image):
        return Row("", "", d.why, False)
    cur = first_run(d, x.image)
    addr = int(cur[0][94:106].split(b"\0")[0]) + 0xF8400000
    b = Boot(x.cferom, d.n.data)
    ran = b.run(addr & 0xFFFFFFFF)
    _, _, kernel = kernel_of(body(x.image))
    right = ran and lzma_raw(b.kernel[1]) == kernel
    errors = [s for s in b.log if "error" in s.lower()]
    return Row("CFE 0x80608214", "xoá khối tag khi CRC rootfs sai",
               f"vào kernel: {ran}, đúng kernel: {right}, lỗi: {errors}, khối bị xoá: {b.erased}",
               right and not b.erased and not errors)


@mutant(t3_device_cfe, "giữ CRC rootfs trong tag như beta1–beta6")
def _(x):
    x.image = with_rootfs_crc(x.image)


@check("T3", "T3.8", "Kernel chạy từ bank 2 thì khoá bank đó, chạy từ bank 1 thì không",
       "dump máy thật: khối UBI ở bank 2 bị xoá mà không được ghi lại", ["image", "vmlinux"])
def t3_bank2_ro(x):
    bank2 = 0x3FE0000           # tính từ đầu phân vùng wfi (flash 0x20000)
    got = {}
    for seq2 in (19, 21):       # bank 1 luôn là 20
        wfi = bytearray(b"\xff" * 0x7AC0000)
        for off, seq in ((0, 20), (bank2, seq2)):
            tag = bytearray(x.image[:256])
            tag[138:142] = str(seq).encode().ljust(4, b"\0")
            tag[236:240] = struct.pack(">I", bcm_crc(bytes(tag[:236])))
            wfi[off:off + len(x.image)] = x.image
            wfi[off:off + 256] = tag
        parts = {name: (off, mask) for name, off, _, mask in bankparse.run(x.vmlinux, wfi)[1]}
        got[seq2] = [(n, parts[n][0] >= bank2, bool(parts[n][1] & 0x400))
                     for n in ("ubi", "kernel", "firmware") if n in parts]
    want = {19: [(n, False, False) for n in ("ubi", "kernel", "firmware")],
            21: [(n, True, True) for n in ("ubi", "kernel", "firmware")]}
    return Row("trình nạp của máy ghi lần lượt hai bank", "(phân vùng, ở bank 2, chỉ đọc)",
               f"{got}", got == want)


@mutant(t3_bank2_ro, "kernel không đặt cờ chỉ đọc")
def _(x):
    e = ELFFile(io.BytesIO(x.vmlinux))
    sym = e.get_section_by_name(".symtab").get_symbol_by_name("mtdsplit_parse_bcm_wfi_split")[0]
    seg = next(p for p in e.iter_segments() if p["p_type"] == "PT_LOAD"
               and p["p_vaddr"] <= sym["st_value"] < p["p_vaddr"] + p["p_filesz"])
    start = seg["p_offset"] + sym["st_value"] - seg["p_vaddr"]
    data, hit = bytearray(x.vmlinux), 0
    for o in range(start, start + sym["st_size"], 4):
        word, = struct.unpack_from(">I", data, o)
        if word >> 26 == 0x0D and word & 0xFFFF == 0x400:       # ori rt, rs, MTD_WRITEABLE
            struct.pack_into(">I", data, o, word & 0xFFFF0000)
            hit += 1
    assert hit, "không thấy lệnh đặt cờ"
    x.vmlinux = bytes(data)


@check("T3", "T3.2", "Mất điện ở 12 thời điểm: bootloader và bản cũ không bị đụng, nạp lại được",
       "mã GPL Zyxel, kernel gốc", ["image"])
def t3_power(x):
    d = installed(x)
    snap, n0 = bytes(d.n.data), d.n.ops
    d.flash(x.image)
    ops, good = d.n.ops - n0, 0
    for i in range(12):
        d.n.data[:] = snap
        try:
            d.flash(x.image, max(1, ops * (2 * i + 1) // 24))
        except PowerCut:
            pass
        if getattr(x, "wipe", False):
            d.n.data[:BLK] = b"\xff" * BLK
        safe = bytes(d.n.data[:0x4000000]) == snap[:0x4000000]
        good += safe and d.flash(x.image) and check_running(d, x.image)[0]
    return Row("thứ tự ghi tag rồi thân", f"{ops} thao tác NAND",
               f"{good}/12 lần cứu được bằng cách nạp lại", good == 12)


@mutant(t3_power, "trình ghi xóa block 0")
def _(x):
    x.wipe = True


@check("T3", "T3.3", "NAND có khối hỏng ở cả hai bank vẫn nạp và boot",
       "kernel gốc 0x80240864", ["image"])
def t3_bad(x):
    bad = [2, 9, 100, 512, 514, 530, 600] if not getattr(x, "all_bad", False) \
        else [*range(512, 1000)]
    d = installed(x, bad)
    ok, why = check_running(d, x.image) if d.flash(x.image) else (False, d.why)
    return Row("trình ghi bỏ qua khối hỏng", f"khối hỏng {bad[:7]}", why, ok)


@mutant(t3_bad, "toàn bộ bank 2 hỏng")
def _(x):
    x.all_bad = True


@check("T3", "T3.4", "Cứu máy: từ OpenWrt ở cả hai bank, nạp .bin gốc là về firmware Zyxel",
       "E8", ["image"])
def t3_back(x):
    d = installed(x)
    for _ in range(2):
        if not d.flash(x.image) or not check_running(d, x.image)[0]:
            return Row("", "", "nạp OpenWrt hỏng: " + d.why, False)
    d.flash(getattr(x, "rescue", x.stock_bytes))
    r = d.boot()
    load, ent, k = x.stock.vmlinux
    ok = bool(r) and r[1] == ent and r[0].r(load, len(k)) == k
    return Row("vmlinux gốc", f"entry {ent:#x}", f"entry {r[1] if r else 0:#x}, khớp: {ok}", ok)


@mutant(t3_back, "file cứu máy hỏng 1 byte")
def _(x):
    x.rescue = flip(x.stock_bytes, PAYLOAD_OFF + 99)


@check("T3", "T3.5", "Phần tự dời chép kernel + DTB về 0x80010000 nguyên vẹn",
       "E8", ["image", "vmlinux", "dtb"])
def t3_reloc(x):
    d = installed(x)
    d.flash(x.image)
    c, entry, _, _ = d.boot()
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
            # OpenWrt bỏ .notes khi đóng gói (objcopy -R .notes), để lại số 0
            want = bytearray(v[off:off + fs])
            e = Elf(v)
            for nm, h in zip(e.names, e.sh):
                if nm == ".notes":
                    want[h[3] - va:h[3] - va + h[5]] = bytes(h[5])
            ok &= c.r(va, fs) == want
            size = max(size, va + fs - target)
    tail = c.r(target + size, 4096 + len(x.dtb))
    dtb_ok = x.dtb in tail or x.dtb in c.r(target, size + len(x.dtb) + 4096)
    return Row("CFE giải nén tới 0x82000000", "nhảy vào 0x80010000",
               f"pc {pc:#x}, kernel {size} byte, DTB đúng: {dtb_ok}", ok and dtb_ok)


@mutant(t3_reloc, "kernel khác với vmlinux đã build")
def _(x):
    x.vmlinux = flip(x.vmlinux, 0x400000)       # giữa .text


@mutant(t3_reloc, "DTB khác")
def _(x):
    x.dtb = flip(x.dtb, 100)

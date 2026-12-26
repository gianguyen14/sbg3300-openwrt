# SPDX-License-Identifier: GPL-2.0-or-later
"""Chạy hàm chọn bank của kernel đã biên dịch (mtdsplit_parse_bcm_wfi_split).

Mã chọn bank, quét JFFS2, đọc tag và đặt phân vùng là mã trong vmlinux; chỉ
đọc flash, cấp phát bộ nhớ, đổi chuỗi sang số, printk và đọc device tree được
thay thế.
"""
import bisect
import io
import struct
from elftools.elf.elffile import ELFFile
from unicorn import *
from unicorn.mips_const import *

def run(vmlinux, wfi):
    """(số phân vùng, [(tên, offset, dài, mask_flags)], log)."""
    e = ELFFile(io.BytesIO(vmlinux))
    syms = {}
    for s in e.get_section_by_name('.symtab').iter_symbols():
        if s['st_value']: syms.setdefault(s.name, s['st_value'])
    names = sorted((v, k) for k, v in syms.items()); addrs = [v for v, _ in names]
    u = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN)
    u.mem_map(0, 0x8000000)
    for seg in e.iter_segments():
        if seg['p_type'] == 'PT_LOAD': u.mem_write(seg['p_vaddr'] & 0x1fffffff, seg.data())
    pa = lambda a: a & 0x1fffffff
    r32 = lambda a: struct.unpack('>I', u.mem_read(pa(a), 4))[0]
    w32 = lambda a, v: u.mem_write(pa(a), struct.pack('>I', v & 0xffffffff))
    cstr = lambda a, n=200: bytes(u.mem_read(pa(a), n)).split(b'\0')[0]
    brk = [0x83000000]; log = []
    def alloc(n):
        p = brk[0]; brk[0] += (n + 63) & ~63; u.mem_write(pa(p), b'\0' * n); return p
    ARG = lambda i: u.reg_read(UC_MIPS_REG_4 + i) if i < 4 else r32(u.reg_read(UC_MIPS_REG_29) + 4 * i)
    def mtd_read():
        frm = (ARG(2) << 32) | ARG(3)          # loff_t nằm ở a2:a3
        n, ret, buf = ARG(4), ARG(5), ARG(6)
        u.mem_write(pa(buf), bytes(wfi[frm:frm + n])); w32(ret, n); return 0
    def kstr():
        s, base, res = cstr(ARG(0), 32), ARG(1), ARG(2)
        try: w32(res, int(s.strip(), base or 10)); return 0
        except ValueError: return -22
    def kstrndup():
        s = cstr(ARG(0), ARG(1))[:ARG(1)]; p = alloc(len(s) + 1); u.mem_write(pa(p), s); return p
    def strscpy():
        d, s, n = ARG(0), ARG(1), ARG(2); b = cstr(s, n)[:n - 1]; u.mem_write(pa(d), b + b'\0'); return len(b)
    def printk():
        fmt = cstr(ARG(0)).decode('latin1'); log.append(fmt.lstrip('\x01')[1:].strip() if fmt[:1] == '\x01' else fmt.strip()); return 0
    stubs = {'mtd_read': mtd_read, 'kstrtoint': kstr, 'kstrtouint': kstr, 'kstrndup': kstrndup,
             'strscpy': strscpy, 'sized_strscpy': strscpy, '_printk': printk, 'kfree': lambda: 0,
             'of_find_property': lambda: 0, 'of_property_read_string': lambda: -22}
    for k in syms:
        if ('kmalloc' in k or 'kzalloc' in k) and 'trace' not in k:
            stubs[k] = (lambda: alloc(ARG(1))) if 'cache' in k else (lambda: alloc(ARG(0)))
    def hook(u_, addr, size, fn):
        v = fn(); u.reg_write(UC_MIPS_REG_2, v & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_31))
    for k, fn in stubs.items():
        if k in syms: u.hook_add(UC_HOOK_CODE, hook, fn, begin=syms[k], end=syms[k])
    master, pparts, node = alloc(4096), alloc(8), alloc(256)
    for off in range(64, 4096, 4): w32(master + off, node)     # dev.of_node khác 0
    w32(master + 8, 0); w32(master + 12, len(wfi)); w32(master + 16, 0x20000)
    RET = 0x80000100
    for reg, v in ((UC_MIPS_REG_4, master), (UC_MIPS_REG_5, pparts), (UC_MIPS_REG_6, 0),
                   (UC_MIPS_REG_29, 0x87f00000), (UC_MIPS_REG_31, RET), (UC_MIPS_REG_28, 0x87000000)):
        u.reg_write(reg, v)
    try: u.emu_start(syms['mtdsplit_parse_bcm_wfi_split'], RET, count=500_000_000)
    except UcError as x:
        pc = u.reg_read(UC_MIPS_REG_PC); i = bisect.bisect(addrs, pc) - 1
        raise RuntimeError(f'{x} tại {pc:#x} ({names[i][1]}+{pc - addrs[i]:#x}) log={log}')
    n = u.reg_read(UC_MIPS_REG_2); parts = []; base = r32(pparts)
    for i in range(n if n < 16 else 0):
        name, _types, sh, sl, oh, ol, mask = struct.unpack('>7I', u.mem_read(pa(base + 40 * i), 28))
        parts.append((cstr(name).decode(), ol, sl, mask))
    return n, parts, log

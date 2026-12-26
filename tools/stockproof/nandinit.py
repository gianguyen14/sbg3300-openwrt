# SPDX-License-Identifier: GPL-2.0-or-later
"""Bootloader làm gì với khối NAND do Linux ghi.

`boot_scan` chạy hàm khởi tạo NAND của CFE lấy từ máy (gọi mỗi lần bật) trên
bộ điều khiển NAND mô phỏng ở mức thanh ghi. `linux_oob` chạy brcmnand_write
đã biên dịch trong vmlinux. Phần cứng được mô phỏng: lệnh NAND và byte ECC.
"""
import functools
import io
import struct

from elftools.elf.elffile import ELFFile
from unicorn import (UC_ARCH_MIPS, UC_HOOK_CODE, UC_HOOK_MEM_WRITE,
                     UC_MODE_BIG_ENDIAN, UC_MODE_MIPS32, Uc)
from unicorn import mips_const as M

from . import devcfe

BLK, PAGE, SECTOR = 0x20000, 2048, 512
REGS = 0x10000200
F_NAND_INIT = 0x80614124
G_MARKER = 0x806B77AC           # OOB mà CFE ghi cho khối sạch
ECC = b"\x5a\xa5\x3c"           # phần cứng đặt ở byte 6..8 của mỗi 16 byte


def offsets(data):
    """{tên: vị trí trường} trong offsets_nand.o."""
    e, out = ELFFile(io.BytesIO(data)), {}
    for s in e.get_section_by_name(".symtab").iter_symbols():
        if s["st_info"]["type"] == "STT_OBJECT" and s.name.startswith(("host_", "chip_", "mtd_", "ctrl_")) \
                and s["st_size"] == 4:
            sec = e.get_section(s["st_shndx"])
            out[s.name] = 0 if sec["sh_type"] == "SHT_NOBITS" else \
                struct.unpack_from(">I", sec.data(), s["st_value"])[0]
    return out


def with_ecc(oob):
    b = bytearray(oob)
    for s in range(0, 64, 16):
        b[s + 6:s + 9] = ECC
    return bytes(b)


def boot_scan(cferom, spare):
    """`spare`: {khối: OOB trang đầu}. Trả (khối bị xoá, OOB dấu của CFE)."""
    spare = dict(spare)
    b = devcfe.Boot(cferom, b"\xff" * 0x8000000)
    u = b.u
    u.mem_map(REGS & ~0xFFFF, 0x10000)

    def w32(o, v):
        u.mem_write(REGS + o, struct.pack(">I", v))
    # phiên bản 4.0, ECC Hamming với 16 byte OOB, 128 MiB / 128 KiB / 2 KiB, sẵn sàng
    for o, v in ((0, 0x400), (0x40, 0x000F0010), (0x48, 0x15100000), (0x6C, 0xF0000040)):
        w32(o, v)
    erased = []

    def cmd(uc, access, addr, size, value, _):
        if addr != REGS + 4:
            return
        op = (value >> 24) & 0x1F
        at, = struct.unpack(">I", u.mem_read(REGS + 0xC, 4))
        blk, first, s = at // BLK, at % BLK < PAGE, at % PAGE // SECTOR * 16
        page = spare.get(blk, b"\xff" * 64) if first else b"\xff" * 64
        if op == 7:                                     # đọc ID
            w32(0x60, 0x01F1001D)
        elif op == 2:                                   # đọc OOB
            u.mem_write(REGS + 0x20, page[s:s + 16])
        elif op == 8:                                   # xoá khối
            erased.append(blk)
            spare[blk] = b"\xff" * 64
        elif op in (4, 5):                              # ghi
            if first:
                new = bytes(p & d for p, d in zip(page[s:s + 16], u.mem_read(REGS + 0x30, 16)))
                spare[blk] = page[:s] + new + page[s + 16:]
        else:
            raise RuntimeError(f"lệnh NAND lạ {op}")
    u.hook_add(UC_HOOK_MEM_WRITE, cmd, begin=REGS, end=REGS + 0x7F)
    u.reg_write(M.UC_MIPS_REG_4, 0x80700000)
    u.reg_write(M.UC_MIPS_REG_29, devcfe.STACK)
    u.reg_write(M.UC_MIPS_REG_31, devcfe.RET)
    u.emu_start(F_NAND_INIT, devcfe.RET, count=2_000_000_000)
    return erased, b.r(G_MARKER, 64)


@functools.lru_cache(maxsize=2)
def _kernel(vmlinux):
    e = ELFFile(io.BytesIO(vmlinux))
    want = {"brcmnand_write", "brcmnand_wp", "brcmnand_send_cmd", "brcmnand_waitfunc",
            "brcmnand_regs_v33", "_printk"}
    sym = {s.name: s["st_value"] for s in e.get_section_by_name(".symtab").iter_symbols()
           if s.name in want}
    return sym, [(p["p_vaddr"], p.data()) for p in e.iter_segments() if p["p_type"] == "PT_LOAD"]


def linux_oob(vmlinux, off, addr, marker, oob=None):
    """OOB của trang ở `addr` sau khi brcmnand_write của bản build ghi trang đó."""
    sym, segments = _kernel(vmlinux)
    u = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN)
    u.mem_map(0, 0x8000000)
    u.mem_map(REGS & ~0xFFFF, 0x10000)
    for addr_, data in segments:
        u.mem_write(addr_ & 0x1FFFFFFF, data)

    def w(a, v):
        u.mem_write(a & 0x1FFFFFFF, struct.pack(">I", v))
    host, ctrl, buf, oobp, sp, ret = (0x84000000 + i * 0x10000 for i in range(6))
    sp += 0x8000
    chip = host + off["host_chip"]
    mtd = chip + off["chip_mtd"]
    u.mem_write((host + off["host_marker"]) & 0x1FFFFFFF, bytes([marker]))
    for a, v in ((chip + off["chip_priv"], host), (host + off["host_ctrl"], ctrl),
                 (host + off["host_sas"], 16), (mtd + off["mtd_writesize"], PAGE),
                 (mtd + off["mtd_oobsize"], 64), (mtd + off["mtd_erasesize"], BLK),
                 (ctrl + off["ctrl_base"], 0xA0000000 + REGS),
                 (ctrl + off["ctrl_fc"], 0xA0000400 + REGS),
                 (ctrl + off["ctrl_regs"], sym["brcmnand_regs_v33"]),
                 (ctrl + off["ctrl_max_oob"], 16), (ctrl + off["ctrl_version"], 0x400),
                 (sp + 16, buf), (sp + 20, oobp if oob else 0)):
        w(a, v)
    u.mem_write(buf & 0x1FFFFFFF, bytes(range(256)) * 8)
    if oob:
        u.mem_write(oobp & 0x1FFFFFFF, oob)
    sectors = []

    def stub(uc, address, size, name):
        if name == "brcmnand_send_cmd":
            at, = struct.unpack(">I", u.mem_read(REGS + 0xC, 4))
            sectors.append((at, bytes(u.mem_read(REGS + 0x30, 16))))
        u.reg_write(M.UC_MIPS_REG_2, 0)
        u.reg_write(M.UC_MIPS_REG_PC, u.reg_read(M.UC_MIPS_REG_31))
    for n in ("brcmnand_wp", "brcmnand_send_cmd", "brcmnand_waitfunc", "_printk"):
        u.hook_add(UC_HOOK_CODE, stub, n, sym[n], sym[n])
    for r, v in ((M.UC_MIPS_REG_4, mtd), (M.UC_MIPS_REG_5, chip), (M.UC_MIPS_REG_6, 0),
                 (M.UC_MIPS_REG_7, addr), (M.UC_MIPS_REG_29, sp), (M.UC_MIPS_REG_31, ret)):
        u.reg_write(r, v)
    u.emu_start(sym["brcmnand_write"], ret, count=1_000_000)
    assert [a for a, _ in sectors] == [addr + i * SECTOR for i in range(4)], sectors
    return with_ecc(b"".join(d for _, d in sectors))

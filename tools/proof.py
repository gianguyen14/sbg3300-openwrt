#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Chạy bộ test có minh chứng từ firmware gốc.

  tools/proof.py [--level T0 ...] [--image file.bin] [--dtb x.dtb]
                 [--vmlinux vmlinux] [--config kernel.config] [--rootfs dir]
                 [--out reports/EVIDENCE.md]

Thoát 0 chỉ khi mọi test được chọn đều PASS.
"""
import argparse
import datetime
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from stockproof import framework as fw           # noqa: E402
from stockproof.oracle import Oracle             # noqa: E402
from stockproof.stock import Stock, sha256       # noqa: E402

for mod in ("checks_stock", "checks_image", "checks_build", "checks_vm", "checks_hw", "checks_wifi"):
    try:
        __import__("stockproof." + mod)
    except ModuleNotFoundError as e:
        if e.name != "stockproof." + mod:
            raise


DIR_FILES = {"image": "sbg3300-openwrt-recovery.bin",
             "sysupgrade": "sbg3300-openwrt-sysupgrade.bin", "dtb": "board.dtb", "vmlinux": "vmlinux.elf", "bcma": "bcma.ko", "offsets": "offsets.o",
             "b43": "b43.ko", "b43offsets": "offsets_b43.o", "nandoffsets": "offsets_nand.o",
             "config": "kernel.config", "rootfs": "rootfs"}


def rd(p, mode="rb"):
    if not p:
        return None
    with open(p, mode) as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stock")
    ap.add_argument("--level", nargs="*")
    ap.add_argument("--image", help="file nạp qua trang upload của bootloader")
    ap.add_argument("--dtb")
    ap.add_argument("--cferom", default=os.environ.get("SBG3300_CFEROM"),
                    help="dump mtd0 của chính máy (T3.7, T3.8); không đưa vào Git")
    ap.add_argument("--vmlinux")
    ap.add_argument("--bcma", help="bcma.ko chưa strip")
    ap.add_argument("--config")
    ap.add_argument("--rootfs")
    ap.add_argument("--sysupgrade")
    ap.add_argument("--offsets", help="offsets.o của bản build (T5)")
    ap.add_argument("--b43", help="b43.ko chưa strip (T5.6–T5.8)")
    ap.add_argument("--b43offsets", help="offsets_b43.o của bản build (T5.6–T5.8)")
    ap.add_argument("--nandoffsets", help="offsets_nand.o của bản build (T3.8)")
    ap.add_argument("--qemu", help="qemu-system-mips (T4)")
    ap.add_argument("--malta", help="thư mục chứa kernel.bin và rootfs.tar.gz của target malta/be")
    ap.add_argument("--dir", help="thư mục tools/build-firmware.sh tạo ra; điền sẵn mọi đầu vào")
    ap.add_argument("--out")
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args()
    if a.dir:
        for k, v in DIR_FILES.items():
            p = os.path.join(a.dir, v)
            if not getattr(a, k) and os.path.exists(p):
                setattr(a, k, p)
    s = Stock(a.stock)
    ctx = fw.Ctx(stock=s, stock_bytes=s.data, oracle=Oracle(s), debug=a.debug,
                 image=rd(a.image), dtb=rd(a.dtb),
                 vmlinux=rd(a.vmlinux), config=rd(a.config, "r"), rootfs=a.rootfs,
                 bcma=rd(a.bcma), b43=rd(a.b43), cferom=rd(a.cferom), sysupgrade=a.sysupgrade, qemu=a.qemu, vmbox={}, workdir=a.malta,
                 malta_kernel=a.malta and os.path.join(a.malta, "openwrt-malta-be-generic-kernel.bin"),
                 malta_rootfs=a.malta and os.path.join(a.malta, "openwrt-malta-be-rootfs.tar.gz"))
    if ctx.vmlinux:
        from stockproof.kmod import Elf
        ctx.velf = Elf(ctx.vmlinux)
    if a.offsets:
        from stockproof.checks_hw import Types
        ctx.types = Types(rd(a.offsets))
    if a.b43offsets:
        from stockproof.checks_hw import Types
        ctx.b43types = Types(rd(a.b43offsets))
    if a.nandoffsets:
        from stockproof.nandinit import offsets
        ctx.nandtypes = offsets(rd(a.nandoffsets))
    try:
        res = fw.run(ctx, a.level)
    finally:
        if ctx.vmbox.get("vm"):
            ctx.vmbox["vm"].stop()
    for c, st, row, note, muts in res:
        print(f"{st:16} {c.id:6} {c.title}" + (f" [{note}]" if note else ""))
        if row:
            print(f"{'':17}gốc: {fw.short(row.stock, 150)}\n{'':17}build: {fw.short(row.build, 150)}")
        for n, k in muts:
            print(f"{'':17}{'chặn được' if k else 'LỌT'}: {n}")
    n = {k: sum(r[1] == k for r in res) for k in (fw.PASS, fw.FAIL, fw.UNPROVEN)}
    print("Tổng:", ", ".join(f"{v} {k}" for k, v in n.items()))
    if a.out:
        files = [("firmware gốc", s.data), ("file nạp", ctx.image),
                 ("DTB", ctx.dtb), ("vmlinux", ctx.vmlinux),
                 ("CFE block 0 của máy", ctx.cferom)]
        hdr = ["# Bảng minh chứng", "",
               f"Sinh tự động bởi `tools/proof.py` ngày {datetime.date.today():%d/%m/%Y}. Không sửa tay.", "",
               *(f"- {n}: `{sha256(d)}`" for n, d in files if d), "",
               "Kết quả: " + ", ".join(f"{v} {k}" for k, v in n.items()) + "."]
        with open(a.out, "w") as f:
            f.write(fw.report(res, "\n".join(hdr)))
    return 0 if res and n[fw.PASS] == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())

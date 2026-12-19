#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Trích firmware 4Ke của bộ tăng tốc FAP từ bcmfap.ko trong firmware gốc Zyxel.

Dữ liệu microcode 4Ke là mã nhị phân của Broadcom nên không lưu trong Git:
tệp brcm/bcm63268-fap4ke.fw được sinh lúc build từ V1.01(AADY.9)C0.bin của
người dùng, sau khi kiểm tra SHA-256 của bản gốc.
"""
import io
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from elftools.elf.elffile import ELFFile
from tools.stockproof import stock

FW_MAGIC = b"FAP4"
FW_VERSION = 1

# Các hằng số đối chiếu trực tiếp từ fap_init4ke & fapDrv_construct của bcmfap.ko gốc
FAP4KE_BOOT_ADDR = 0x9FC09090
FAP4KE_DERET_OFF = 0x00000480
FAP4KE_DERET_INSN = 0x4200001F
FAP4KE_PRINTBUF_OFF = 0x0001B030
FAP4KE_SDRAM_SHARED_OFF = 0x0001B830
FAP4KE_SDRAM_SHARED_SZ = 0x0000ACB0
FAP4KE_GSO_PTR_OFF = 0x00006468
FAP4KE_TM_PTR_OFF = 0x0000646C


def extract_fap4ke(stock_obj=None):
    """Đọc bcmfap.ko từ firmware gốc và trả về (meta_dict, payload_bytes)."""
    s = stock_obj if stock_obj is not None else stock.Stock()
    raw_ko = s.file("lib/modules/2.6.30/extra/bcmfap.ko")
    elf = ELFFile(io.BytesIO(raw_ko))
    symtab = elf.get_section_by_name(".symtab")

    def read_sym(name):
        for sym in symtab.iter_symbols():
            if sym.name == name and sym["st_shndx"] != "SHN_UNDEF":
                sec = elf.get_section(sym["st_shndx"])
                off = sym["st_value"]
                sz = sym["st_size"]
                if sec["sh_type"] == "SHT_NOBITS":
                    return b"\x00" * sz
                return sec.data()[off:off + sz]
        raise KeyError(f"thiếu ký hiệu {name} trong bcmfap.ko")

    gsec_raw = read_sym("gSections4ke")
    if len(gsec_raw) != 64:
        raise ValueError(f"gSections4ke dài {len(gsec_raw)}, cần 64 byte")
    gsec = struct.unpack(">16I", gsec_raw)
    # 4 mục, mỗi mục 4 từ (name_ptr, src_ptr, size, dst_off)
    pentry_sz, pentry_off = gsec[2], gsec[3]
    text_sz, text_off = gsec[6], gsec[7]
    data_sz, data_off = gsec[10], gsec[11]
    bss_sz, bss_off = gsec[14], gsec[15]

    pentry = read_sym("section_pentry")
    text = read_sym("section_text")
    data = read_sym("section_data")
    bss = read_sym("section_bss")

    assert len(pentry) == pentry_sz, (len(pentry), pentry_sz)
    assert len(text) == text_sz, (len(text), text_sz)
    assert len(data) == data_sz, (len(data), data_sz)
    assert len(bss) == bss_sz, (len(bss), bss_sz)

    # Định dạng header 72 byte big-endian (4s + 17I):
    # magic, version, boot_addr, deret_off, deret_insn,
    # printbuf_off, sdram_shared_off, sdram_shared_sz, gso_ptr_off, tm_ptr_off,
    # pentry_off, pentry_sz, text_off, text_sz, data_off, data_sz, bss_off, bss_sz
    hdr = struct.pack(
        ">4s17I",
        FW_MAGIC,
        FW_VERSION,
        FAP4KE_BOOT_ADDR,
        FAP4KE_DERET_OFF,
        FAP4KE_DERET_INSN,
        FAP4KE_PRINTBUF_OFF,
        FAP4KE_SDRAM_SHARED_OFF,
        FAP4KE_SDRAM_SHARED_SZ,
        FAP4KE_GSO_PTR_OFF,
        FAP4KE_TM_PTR_OFF,
        pentry_off,
        pentry_sz,
        text_off,
        text_sz,
        data_off,
        data_sz,
        bss_off,
        bss_sz,
    )
    meta = {
        "pentry_off": pentry_off, "pentry_sz": pentry_sz,
        "text_off": text_off, "text_sz": text_sz,
        "data_off": data_off, "data_sz": data_sz,
        "bss_off": bss_off, "bss_sz": bss_sz,
        "pentry": pentry, "text": text, "data": data,
    }
    return meta, hdr + pentry + text + data


def main():
    if len(sys.argv) != 2:
        sys.exit(f"cách dùng: {sys.argv[0]} <đầu ra bcm63268-fap4ke.fw>")
    out_path = sys.argv[1]
    meta, blob = extract_fap4ke()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(blob)
    print(
        f"bcm63268-fap4ke.fw: {len(blob)} B "
        f"(pentry={meta['pentry_sz']}@{hex(meta['pentry_off'])}, "
        f"text={meta['text_sz']}@{hex(meta['text_off'])}, "
        f"data={meta['data_sz']}@{hex(meta['data_off'])}, "
        f"bss={meta['bss_sz']}@{hex(meta['bss_off'])})"
    )


if __name__ == "__main__":
    main()

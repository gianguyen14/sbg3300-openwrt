# SPDX-License-Identifier: GPL-2.0-or-later
"""T5.14–T5.16: đối chứng driver BCM63268 FAP HNAT với bcmfap.ko trong firmware gốc."""
import os
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.mips_const import UC_MIPS_REG_GP, UC_MIPS_REG_PC, UC_MIPS_REG_V0, UC_MIPS_REG_V1

from .framework import Row, check, mutant
from .kmod import Elf, Machine


def _fap_stock_meta(x):
    """Đọc gSections4ke và 3 đoạn microcode 4Ke trực tiếp từ bcmfap.ko gốc."""
    import fap_stock_fw
    return fap_stock_fw.extract_fap4ke(x.stock)


def _run_stock_init_regs(x):
    """Chạy fapIrq_init, fapMailBox_hostInit, fap_enable4ke và kiểm tra MMU trong bcmfap.ko gốc."""
    fap_elf = Elf(x.stock.file("lib/modules/2.6.30/extra/bcmfap.ko"))
    m = Machine(fap_elf)
    for stub in ("printk", "bcmLog_logIsEnabled", "enable_brcm_irq", "BcmHalMapInterrupt"):
        m.stub(stub, lambda mm: 0)

    # Ánh xạ thanh ghi FAP0 (phys 0x10c01000 = kseg1 0xb0c01000)
    ctrl = 0xB0C01000
    pctrl = m.pa(ctrl)
    m.u.mem_map(pctrl, 0x2000)
    m.w32(ctrl + 0x8C, 1)  # 4Ke đang giữ trong reset

    writes = []

    def on_wr(u, access, addr, size, val, _):
        pa = addr & 0x1FFFFFFF
        if pctrl <= pa < pctrl + 0x100:
            writes.append((hex(pa - pctrl), hex(val & 0xFFFFFFFF)))

    h = m.u.hook_add(UC_HOOK_MEM_WRITE, on_wr)
    m.call("fapIrq_init", 0, 0)
    m.call("fapMailBox_hostInit", 0)
    m.call("fap_enable4ke", 0)
    m.u.hook_del(h)

    # Chạy fap_init4ke(0) với stub trả bộ đệm căn lề 256 KiB tại 0x84000000 (phys 0x04000000)
    m2 = Machine(fap_elf)
    for stub in ("printk", "bcmLog_logIsEnabled", "sprintf", "fap_softReset", "kmem_cache_create"):
        m2.stub(stub, lambda mm, s=stub: 0x1234 if s == "kmem_cache_create" else 0)
    m2.stub("memcpy", lambda mm: mm.args(3)[0])
    m2.u.mem_map(0x10000000, 0x2000)
    m2.u.mem_map(pctrl, 0x2000)
    # cpu_data là ký hiệu ngoài của kernel; _stub không đọc mã máy tại STUBS nên ghi linesz=16 vào +55 an toàn
    m2.w(m2.ext["cpu_data"][0] + 55, b"\x10")
    gp = m2.alloc(0x100)
    m2.u.reg_write(UC_MIPS_REG_GP, gp)
    m2.stub("kmem_cache_alloc", lambda mm: 0x84000000)

    mmu_writes = []
    smisb = []

    def on_wr2(u, access, addr, size, val, _):
        pa = addr & 0x1FFFFFFF
        if pctrl <= pa < pctrl + 0x100 and (pa - pctrl) in (0x6C, 0x70, 0x74, 0x78, 0x7C, 0x80, 0x14, 0x2C):
            mmu_writes.append((hex(pa - pctrl), hex(val & 0xFFFFFFFF)))

    h2 = m2.u.hook_add(UC_HOOK_MEM_WRITE, on_wr2)
    # Bỏ qua lệnh `cache` trên Unicorn bằng cách thay bằng nop; bắt lệnh ghi BMIPS CBR 0xff400030
    sym_addr = m2.symaddr("fap_init4ke")
    fn_code = bytearray(m2.r(sym_addr, 0x800))
    for off in range(0, len(fn_code), 4):
        insn = struct.unpack_from(">I", fn_code, off)[0]
        if (insn >> 26) == 0x2F:  # MIPS CACHE opcode
            struct.pack_into(">I", fn_code, off, 0)
    m2.w(sym_addr, bytes(fn_code))

    def on_cbr(u, addr, sz, _):
        # Ghi SMISBUS CBR (0xff400030 thuộc KSEG3, không ánh xạ qua TLB trong Unicorn)
        if u.reg_read(UC_MIPS_REG_V0) == 0xFF400030:
            smisb.append((hex(u.reg_read(UC_MIPS_REG_V0)), hex(u.reg_read(UC_MIPS_REG_V1))))
            u.reg_write(UC_MIPS_REG_PC, addr + 4)

    hc = m2.u.hook_add(UC_HOOK_CODE, on_cbr, begin=sym_addr + 0xAC, end=sym_addr + 0xAC)
    m2.call("fap_init4ke", 0)
    m2.u.hook_del(hc)
    m2.u.hook_del(h2)
    deret_val = m2.r32(0xA4000480)
    return mmu_writes, writes, hex(deret_val), smisb


def _run_build_init_regs(x):
    """Chạy 4 hàm khởi tạo thanh ghi FAP của vmlinux bản build trên cùng mô hình."""
    m = Machine(x.velf)
    ctrl = m.alloc(0x2000)
    pctrl = m.pa(ctrl)
    m.w32(ctrl + 0x8C, 1)

    mmu_writes = []
    init_writes = []
    phase = [0]

    def on_wr(u, access, addr, size, val, _):
        pa = addr & 0x1FFFFFFF
        if pctrl <= pa < pctrl + 0x100:
            rec = (hex(pa - pctrl), hex(val & 0xFFFFFFFF))
            if phase[0] == 0:
                mmu_writes.append(rec)
            else:
                init_writes.append(rec)

    h = m.u.hook_add(UC_HOOK_MEM_WRITE, on_wr)
    boot_addr = getattr(x, "fap_boot_addr", 0x9FC09090)
    align_mask = getattr(x, "fap_align_mask", 0x0003FFFF)
    m.call("bcm63268_fap_setup_mmu_regs", ctrl, 0x04000000, align_mask, boot_addr)
    phase[0] = 1
    m.call("bcm63268_fap_irq_init_regs", ctrl)
    m.call("bcm63268_fap_mailbox_init_regs", ctrl)
    m.call("bcm63268_fap_enable4ke_regs", ctrl)
    m.u.hook_del(h)
    return mmu_writes, init_writes


@check("T5", "T5.14", "Rootfs có bcm63268-fap4ke.fw khớp từng byte với 3 đoạn 4Ke trong bcmfap.ko gốc",
       "bcmfap.ko gốc", ["rootfs"])
def t5_fap_firmware(x):
    meta, stock_blob = _fap_stock_meta(x)
    fw_path = os.path.join(x.rootfs, "lib/firmware/brcm/bcm63268-fap4ke.fw")
    if getattr(x, "fap_fw_override", None) is not None:
        got = x.fap_fw_override
    else:
        assert os.path.isfile(fw_path), f"thiếu {fw_path}"
        with open(fw_path, "rb") as f:
            got = f.read()
    if getattr(x, "fap_fw_flip_byte", False):
        b = bytearray(got)
        b[100] ^= 0xFF
        got = bytes(b)

    if len(got) < 72:
        return Row(
            "bcmfap.ko: gSections4ke + section_{pentry,text,data}",
            f"{len(stock_blob)} B",
            f"tệp quá ngắn ({len(got)} B)",
            False,
        )
    fields = struct.unpack_from(">4s17I", got, 0)
    magic, ver, boot, doff, dinsn, pbuf, sdoff, sdsz, gso, tm, po, ps, to, ts, do, ds, bo, bs = fields
    ok = (
        len(got) >= 72
        and magic == b"FAP4" and ver == 1
        and (boot, doff, dinsn) == (0x9FC09090, 0x480, 0x4200001F)
        and (pbuf, sdoff, sdsz, gso, tm) == (0x1B030, 0x1B830, 0xACB0, 0x6468, 0x646C)
        and (po, ps, to, ts, do, ds, bo, bs) == (
            meta["pentry_off"], meta["pentry_sz"],
            meta["text_off"], meta["text_sz"],
            meta["data_off"], meta["data_sz"],
            meta["bss_off"], meta["bss_sz"],
        )
        and got == stock_blob
    )
    return Row(
        "bcmfap.ko: gSections4ke + section_{pentry,text,data}",
        f"{len(stock_blob)} B (pentry={ps}, text={ts}, data={ds}, bss={bs})",
        f"{len(got)} B, trùng={got == stock_blob}",
        ok,
    )


@mutant(t5_fap_firmware, "tệp firmware trống 4 byte 0")
def _(x):
    x.fap_fw_override = b"\x00\x00\x00\x00"


@mutant(t5_fap_firmware, "đổi 1 byte trong section_text 4Ke")
def _(x):
    x.fap_fw_flip_byte = True


@check("T5", "T5.15", "Khởi tạo MMU, IRQ, Mailbox và thả reset FAP0 trùng thanh ghi với bcmfap.ko gốc",
       "bcmfap.ko gốc", ["velf"])
def t5_fap_init_regs(x):
    s_mmu, s_init, s_deret, s_smisb = _run_stock_init_regs(x)
    b_mmu, b_init = _run_build_init_regs(x)
    ok = (
        s_deret == "0x4200001f"
        and s_smisb == [("0xff400030", "0x10c00001")]
        and b_mmu == s_mmu
        and b_init == s_init
    )
    return Row(
        "bcmfap.ko: fap_init4ke + fapIrq_init + fapMailBox_hostInit + fap_enable4ke",
        f"MMU {len(s_mmu)} ghi, init {len(s_init)} ghi, DERET={s_deret}, SMISB={s_smisb[0][1] if s_smisb else None}",
        f"MMU {len(b_mmu)} ghi, init {len(b_init)} ghi, khớp={b_mmu == s_mmu and b_init == s_init}",
        ok,
    )


@mutant(t5_fap_init_regs, "sai địa chỉ khởi động 4Ke (0x9fc00000)")
def _(x):
    x.fap_boot_addr = 0x9FC00000


@mutant(t5_fap_init_regs, "sai mặt nạ căn lề MMU (128 KiB thay vì 256 KiB)")
def _(x):
    x.fap_align_mask = 0x0001FFFF


def _run_stock_flow_and_dqm(x):
    """Chạy fapDrv_Xmit2Fap, iopDma_CmdListAdd* và fapPkt_activate của bcmfap.ko gốc."""
    fap_elf = Elf(x.stock.file("lib/modules/2.6.30/extra/bcmfap.ko"))
    m = Machine(fap_elf)
    for stub in ("printk", "bcmLog_logIsEnabled", "_spin_lock_irqsave", "_spin_unlock_irqrestore"):
        m.stub(stub, lambda mm: 0)

    def py_memcpy(mm):
        dst, src, n = mm.args(3)
        mm.w(dst, mm.r(src, n))
        return dst
    m.stub("memcpy", py_memcpy)

    ctrl = 0xB0C01000
    qsm = 0xB0C04000
    pctrl, pqsm = m.pa(ctrl), m.pa(qsm)
    m.u.mem_map(pctrl, 0x2000)
    m.u.mem_map(pqsm, 0x10000)
    m.w32(ctrl + 0x0BFC, 16)  # Q31 avail space != 0

    sdram_shared = m.alloc(0xACB0)
    # gFap[0].pSdramShared tại gFap + 48 (xác minh từ dis_fapPkt_activate dòng 57)
    m.w32(m.symaddr("gFap") + 48, sdram_shared)

    q31_log = []

    def on_q31(u, access, addr, size, val, _):
        pa = addr & 0x1FFFFFFF
        if pctrl + 0x0DF0 <= pa <= pctrl + 0x0DFC:
            q31_log.append((hex(pa - pctrl), hex(val & 0xFFFFFFFF)))

    h = m.u.hook_add(UC_HOOK_MEM_WRITE, on_q31)

    # 1. Test DQM Q31 cho DRV_CTL (RX_ENABLE) và DRV_ENET_INIT (EXTSW=6)
    msg = m.alloc(32)
    m.w(msg, struct.pack(">4I", 0, 0, 0, 0))  # cmd=RX_ENABLE, drv=0, ch=0, params=0
    m.call("fapDrv_Xmit2Fap", 0, 3, msg)
    m.w(msg, struct.pack(">4I", 6, 6, 0, 0))  # cmd=INIT_EXTSW, extSwConnPort=6
    m.call("fapDrv_Xmit2Fap", 0, 4, msg)

    # 2. Dựng cmdList + csumList cho luồng IPv4 SNAT bằng chính iopDma_CmdListAdd* gốc
    new_l2 = bytes.fromhex("2000000800112233445566778899aabb0800")  # 18 B (4B BRCM + 14B Eth)
    new_sip = bytes([203, 0, 113, 10])
    new_sport = struct.pack(">H", 40001)

    cmd_buf = m.alloc(168)
    csum_buf = m.alloc(20)
    tmp_l2 = m.alloc(24)
    tmp_ip = m.alloc(8)
    tmp_sp = m.alloc(4)
    m.w(tmp_l2, new_l2)
    m.w(tmp_ip, new_sip)
    m.w(tmp_sp, new_sport)

    ix = 0
    ix += m.call("iopDma_CmdListAddChecksum1", cmd_buf + ix, 0)
    ix += m.call("iopDma_CmdListAddInsert", cmd_buf + ix, 0, tmp_l2, len(new_l2))
    ix += m.call("iopDma_CmdListAddDelete", cmd_buf + ix, 0, 18)
    ix += m.call("iopDma_CmdListAddReplace", cmd_buf + ix, 18 + 12, tmp_ip, 4)
    ix += m.call("iopDma_CmdListAddReplace", cmd_buf + ix, 18 + 20, tmp_sp, 2)
    ix += m.call("iopDma_CmdListAddEndOfCommands", cmd_buf + ix)

    cix = 0
    cix += m.call("iopDma_ChecksumCmdListAdd", csum_buf + cix, 1, 18, 20)
    cix += m.call("iopDma_ChecksumCmdListAdd", csum_buf + cix, 7, 18 + 10, 0)
    cix += m.call("iopDma_ChecksumCmdListAdd", csum_buf + cix, 1, 18 + 20, 0)
    cix += m.call("iopDma_ChecksumCmdListAdd", csum_buf + cix, 7, 18 + 20 + 16, 0)
    cix += m.call("iopDma_ChecksumCmdListAdd", csum_buf + cix, 0, 0, 0)

    # 3. Gọi fapPkt_activate(out_flowId, fapIdx=0, flowInfo, cmdList, csumList, extHdr=NULL)
    finfo = bytearray(64)
    finfo[3] = 6  # IPPROTO_TCP
    finfo[8:12] = bytes([192, 168, 1, 50])
    finfo[12:16] = bytes([1, 1, 1, 1])
    struct.pack_into(">HH", finfo, 40, 54321, 443)
    struct.pack_into(">I", finfo, 44, 1 << 31)  # isRouted
    struct.pack_into(">H", finfo, 62, 1500)     # fapMtu

    out_fid = m.alloc(4)
    p_finfo = m.alloc(64)
    m.w(p_finfo, bytes(finfo))
    m.call("fapPkt_activate", out_fid, 0, p_finfo, cmd_buf, csum_buf, 0)
    m.u.hook_del(h)

    sdram_finfo = m.r(sdram_shared + 0x98, 64)
    qsm_cmd = m.r(qsm + 0x2710 + 4, 168)
    return q31_log, sdram_finfo, qsm_cmd, bytes(finfo), new_l2, new_sip, new_sport


def _run_build_flow_and_dqm(x, finfo_bytes, new_l2, new_sip, new_sport):
    """Chạy hàm DQM, dựng cmdList và nạp luồng của vmlinux bản build trên cùng đầu vào."""
    m = Machine(x.velf)
    ctrl = m.alloc(0x2000)
    pctrl = m.pa(ctrl)
    qsm = m.alloc(0x10000)
    sdram_shared = m.alloc(0xACB0)
    m.w32(ctrl + 0x0BFC, 16)

    q31_log = []

    def on_q31(u, access, addr, size, val, _):
        pa = addr & 0x1FFFFFFF
        if pctrl + 0x0DF0 <= pa <= pctrl + 0x0DFC:
            q31_log.append((hex(pa - pctrl), hex(val & 0xFFFFFFFF)))

    h = m.u.hook_add(UC_HOOK_MEM_WRITE, on_q31)

    # 1. DQM Q31 cho DRV_CTL (RX_ENABLE) và DRV_ENET_INIT (EXTSW=6)
    m.call("bcm63268_fap_dqm_xmit_hostif", ctrl, getattr(x, "fap_ctl_msg", 3), 0, 0, 0)
    m.call("bcm63268_fap_dqm_xmit_hostif", ctrl, 4, 6, 6, 0)

    # 2. Dựng cmdList + csumList qua bcm63268_fap_build_ipv4_cmdlist
    # struct bcm_fap_ipv4_nat_spec:
    # u8 fap_idx, src_ch, dst_ch, dst_q, proto, old_l2_len, new_l2_len, new_l2[24], pad[1] -> 32 B
    # __be32 src_ip, dst_ip; __be16 sport, dport; __be32 new_src_ip, new_dst_ip; __be16 new_sport, new_dport;
    # bool mangle_src_ip, mangle_dst_ip, mangle_sport, mangle_dport; u16 mtu;
    sip_to_use = getattr(x, "fap_mut_sip", new_sip)
    sp = bytearray(64)
    sp[0:7] = bytes([0, 0, 0, 0, 6, 18, len(new_l2)])
    sp[7:7 + len(new_l2)] = new_l2
    # align to 4 at offset 32
    sp[32:36] = bytes([192, 168, 1, 50])
    sp[36:40] = bytes([1, 1, 1, 1])
    struct.pack_into(">HH", sp, 40, 54321, 443)
    sp[44:48] = sip_to_use
    sp[48:52] = bytes([1, 1, 1, 1])
    sp[52:54] = new_sport
    struct.pack_into(">H", sp, 54, 443)
    sp[56:60] = bytes([1, 0, 1, 0])  # mangle_src_ip=1, mangle_sport=1
    struct.pack_into(">H", sp, 60, 1500)

    p_sp = m.alloc(64)
    cmd_buf = m.alloc(168)
    csum_buf = m.alloc(20)
    has_csum = m.alloc(4)
    m.w(p_sp, bytes(sp))
    m.call("bcm63268_fap_build_ipv4_cmdlist", p_sp, cmd_buf, csum_buf, has_csum)

    # 3. Gọi bcm63268_fap_program_flow_mem với qsm_phys_base = 0x10c04000 (trùng 24 bit thấp 0xc04000 của gốc)
    p_finfo = m.alloc(64)
    m.w(p_finfo, finfo_bytes)
    m.call("bcm63268_fap_program_flow_mem",
           sdram_shared, qsm, 0x10C04000, ctrl, 0, p_finfo, cmd_buf, csum_buf, m.r(has_csum, 1)[0])
    m.u.hook_del(h)

    sdram_finfo = m.r(sdram_shared + 0x98, 64)
    qsm_cmd = m.r(qsm + 0x2710 + 4, 168)
    return q31_log, sdram_finfo, qsm_cmd


@check("T5", "T5.16", "Giao thức DQM Q31, cmdList/csumList IPv4 SNAT và nạp luồng FAP trùng bcmfap.ko gốc",
       "bcmfap.ko gốc", ["velf"])
def t5_fap_flow_and_dqm(x):
    s_q31, s_finfo, s_cmd, finfo_in, new_l2, new_sip, new_sport = _run_stock_flow_and_dqm(x)
    b_q31, b_finfo, b_cmd = _run_build_flow_and_dqm(x, finfo_in, new_l2, new_sip, new_sport)

    ok = (b_q31 == s_q31 and b_finfo == s_finfo and b_cmd == s_cmd)
    return Row(
        "bcmfap.ko: fapDrv_Xmit2Fap + iopDma_CmdListAdd* + fapPkt_activate",
        f"Q31 {len(s_q31)} từ, flowInfo 64 B, cmdList+csumList 168 B",
        f"Q31 {len(b_q31)} từ, khớp_Q31={b_q31 == s_q31}, khớp_flow={b_finfo == s_finfo}, khớp_cmd={b_cmd == s_cmd}",
        ok,
    )


@mutant(t5_fap_flow_and_dqm, "sai mã msgType DRV_CTL (8 thay vì 3 như header 4.12L khác nhánh)")
def _(x):
    x.fap_ctl_msg = 8


@mutant(t5_fap_flow_and_dqm, "sai địa chỉ IP SNAT trong cmdList")
def _(x):
    x.fap_mut_sip = bytes([10, 0, 0, 1])

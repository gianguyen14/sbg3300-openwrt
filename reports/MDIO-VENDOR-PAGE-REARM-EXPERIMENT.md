# Vendor-register re-arm MDIO candidate: SBG3300 BCM53125

> **ĐÍNH CHÍNH 14/12/2026: kết luận "dùng MDIO" trong báo cáo này là sai.**
> Bảng board của V1.01(AADY.9)C0 ghi kiểu `0x8`. Khi chạy chính hàm
> `get_ext_switch_access_info` của `bcm_enet.ko`, `0x8` ra **HS-SPI, chip select 0**.
> `bcmsw_pmdio_rreg` có trong driver nhưng máy này không đi nhánh đó.
> Máy thật cũng có `/sys/devices/platform/bcmhs_spi.1/spi1.0`.
> Kiểm lại: `python3 -I tools/proof.py --level T0 T1`.

## Evidence
1. Zyxel V1.01(AADY.9)C0 stock MIPS `bcm_enet.ko` disassembly uses `bcmsw_pmdio_rreg`: writes pseudo-PHY30 reg 16 (page & enable) unconditionally before *every* management read, writes reg17 opcode, polls up to 20 times, reads data24..27.
2. Public Broadcom 4.12L.06B family source (not claimed byte-identical to Zyxel) confirms this exact structure:
   https://github.com/nomis/bcm963xx_4.12L.06B_consumer/blob/master/bcmdrivers/opensource/net/enet/shared/bcmswaccess.c
3. Linux 6.18 `b53_mdio_op` instead caches `dev->current_page`, not rewriting reg16 on the same page. The BCM53125 datasheet says REG16 bit0 enables management access and REG17 bits 1:0 should self-clear to 00; REG18 exposes access-error and prohibited-transaction bits:
   https://www.mouser.com/datasheet/2/678/broadcom_limited_avgo_s_a0007199287_1-1747746.pdf
4. An upstream MDIO implementation documents BCM53125 broken turnaround:
   https://android.googlesource.com/kernel/msm/+/02e4d6af11136760a48a0822843c53a48c4a62ac/drivers/net/ethernet/broadcom/genet/bcmmii.c
   But bcm6368-mdiomux is a DIFFERENT controller and does not implement the UniMAC read-fail check; do not blindly enable UniMAC workaround.
5. Comparable board Actiontec T1200H with BCM63168 / BCM53125 is supported in OpenWrt. Different PCB/port/strap, not guaranteed compatible:
   https://openwrt.org/toh/hwdata/actiontec/actiontec_t1200h
6. Linux B53 `b53_switch_register()` maps all switch-detection failures to -EINVAL; separate source modification retains the original error.

## Candidate implemented (UNVERIFIED ON HARDWARE)
- Only for machine compatible `zyxel,sbg3300-n000`, perform page/enable write on **every** pseudo-PHY management transaction to mirror stock (instead of only on page change).
- On timeout, read pseudo-PHY30 REG18 access-status and log it in addition to the final REG17 value. No speculative reset GPIOs, NAND enable, direct hardware probe, or flash operations.
- Preserve bounded polling (20 x 10 us) and vendor controller 60 us in this experimental diagnostic variant.
- Add structural/unit test for source rewriting. This is not a hardware regression test.
- If the first transaction already times out due to reset or MDIO electrical issues, this change may have no effect; it mainly tests a same-page re-arm mismatch.

## Required to claim success
GitHub Actions build must pass; then boot on SBG3300, verify `bcm53xx 0.1:1e: found switch` and DSA tree registration, validate physical LAN1-LAN4 link, ARP/DHCP, packet flow, and WAN continuity.

Research hypothesis ≠ confirmed fix.

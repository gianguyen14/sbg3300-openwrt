# Hardware acceleration (BCM63168/BCM63268 FAP HNAT)

Status: `OFFLINE-PROVEN (T5.14–T5.16 PASS) / NEEDS-DEVICE (T6)`.

## Implementation (`patches/stockproven/0007-bmips-add-BCM63268-FAP-HNAT-driver.patch`)

1. **Build-time 4Ke microcode extraction (`tools/fap_stock_fw.py`)**:
   Extracts `section_pentry` (1,156 B), `section_text` (109,432 B) and `section_data` (16 B) from
   `lib/modules/2.6.30/extra/bcmfap.ko` inside the user's own `V1.01(AADY.9)C0.bin` at build time
   into `/lib/firmware/brcm/bcm63268-fap4ke.fw` (no Broadcom binaries stored in Git).
2. **Phase 1 — Dual-core FAP0/FAP1 bring-up (`bcm63268-fap.c`)**:
   Enables `BCM63268_POWER_DOMAIN_FAP`, `BCM63268_CLK_FAP0/1`, `BCM63268_TCLK_FAP1/2`,
   `BCM63268_RST_FAP0/1`, SMISBUS (`0xFF400030 = 0x10C00001`), uploads 4Ke code into 256 KiB-aligned
   DMA SDRAM, programs MMU windows, allocates GSO/TM buffers, initializes PSM/QSM/DQM/Mailbox,
   releases 4Ke reset, handles Keep-Alive echoes and Q30 `HOST_MSG_BPM` buffer pool requests.
   Telemetry is exposed at `/sys/kernel/debug/bcm63268-fap/status`.
3. **Phase 2 — Ethernet DQM data path (`bcm6368-enetsw.c`)**:
   Guarded behind `fap_enet` module parameter (`0` by default so initial hardware boot never risks
   losing LAN/SSH). When enabled, hands RX/TX IUDMA channel 0 and external switch port 6 to FAP0
   via `FAP_MSG_DRV_ENET_INIT` / `FAP_MSG_DRV_CTL` and moves frames over DQM Q9/Q11/Q13/Q16/Q17.
4. **Phase 3 — Netfilter flowtable hardware offload (`TC_SETUP_FT`)**:
   Hooks `.ndo_setup_tc(TC_SETUP_FT)` on `eth0` (forwarded from DSA `wan`/`lan1`–`lan4` ports).
   Translates IPv4 TCP/UDP NAT `flow_cls_offload` rules into the stock 64-byte `flowInfo` layout
   and 168-byte `iopDMA` `cmdList`/`csumList` in shared SDRAM/QSM and sends `FAP_MSG_FLW_ACTIVATE`
   / `FAP_MSG_FLW_DEACTIVATE` on DQM Q31.

## Offline proofs (`reports/EVIDENCE.md`)

- **T5.14**: `/lib/firmware/brcm/bcm63268-fap4ke.fw` matches stock `bcmfap.ko` 4Ke sections byte-for-byte.
- **T5.15**: MMU window, IRQ, Mailbox, SMISBUS, DERET and reset-release writes match stock `bcmfap.ko`.
- **T5.16**: DQM Q31 wire messages, 64-byte `flowInfo` and 168-byte IPv4 SNAT `cmdList`/`csumList`
  match stock `bcmfap.ko` (`fapDrv_Xmit2Fap`, `iopDma_CmdListAdd*`, `fapPkt_activate`).

## Real-hardware T6 test procedure (owner)

1. Boot the image and check Phase 1 bring-up (safe, standard Ethernet DMA active):
   ```sh
   dmesg | grep -i fap
   cat /sys/kernel/debug/bcm63268-fap/status
   ```
   Confirm `ready: 1` and `FAP0`/`FAP1` `alive=1` with incrementing `keepalive`.
2. Test Phase 2 + Phase 3 (Ethernet DQM + hardware flow offloading; run in background with `network reload` so DSA brings `lan1`–`lan4` and `wan` back up):
   ```sh
   (echo 1 > /sys/module/bcm6368_enetsw/parameters/fap_enet; ip link set eth0 down; ip link set eth0 up; /etc/init.d/network reload) >/dev/null 2>&1 &
   ```
   Wait 5 seconds, reconnect SSH if needed, then enable hardware flow offloading:
   ```sh
   uci set firewall.@defaults[0].flow_offloading='1'
   uci set firewall.@defaults[0].flow_offloading_hw='1'
   uci commit firewall && /etc/init.d/firewall restart
   cat /sys/kernel/debug/bcm63268-fap/status
   ```
   If `fap_enet=1` causes any issue on hardware, a simple power-cycle returns cleanly to default
   `fap_enet=0` (standard `bcm6368-enetsw` DMA).

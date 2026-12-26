# SBG3300 hardware integration audit — 2026-12-13

This report distinguishes **device-tested**, **exact-stock-firmware** and
**upstream Linux** evidence from untested hypotheses. GitHub Actions build
success is NOT proof that LAN, Wi-Fi or CFE recovery works.

## Hardware observations

The owner booted OpenWrt SNAPSHOT r0-38183ed / Linux 6.18.54 from a
separately built RAM experiment on a real SBG3300. WAN DHCP + SSH
worked via eth0 and the BCM63xx internal B53 DSA switch.
The external BCM53125 management node (MDIO external mux, address 0x1e)
failed during b53_mdio_op, and its B53 switch registration returned
-EINVAL. No lan1..lan4 interfaces were created. Increasing controller
settle time 50->60 us and pseudo-PHY polling 5->20 did NOT solve it.
These observations do not apply automatically to a rebuilt ELF.

## Critical boardparms conflict: shipped Zyxel vs family mirror

Exact stock Zyxel V1.01(AADY.9)C0.bin SHA256:
3b994309aec554c858d8129c17ff1966b11ec33cb9f3e77914bcf211f0310b79

- Stock 963168MXH_17A board table: external management is MDIO
  (BP_ENET_CONFIG_MDIO value 8), external port bitmap 0x1e (1..4).
- Internal stock switch bitmap 0x58 (ports 3,4,6).
- Stock bcm_enet.ko has bcmsw_pmdio_rreg/wreg and PHY control routines.
  Pseudo PHY30 uses page reg 16, operation reg 17 and data regs 24..27.
- A separate public Broadcom family-source boardparms entry describes
  HS-SPI SSB0. It is NOT proven equivalent to the shipped Zyxel build.

The stock binary takes priority. This branch uses external MDIO, not
a guessed SPI transfer mode. It does not toggle any unidentified reset
GPIO or assume the user-visible jack numbering is correct.

## Integrated code (build-level evidence only)

The experimental DTS enables Ethernet, known-working internal WAN
switch port3/PHY4 and a candidate DSA uplink through internal port6 /
external CPU port8. Four external ports numbered 1..4 are declared
on the MDIO management device. NAND stays disabled; no partitions
or CFE/factory/sysupgrade writer are supplied.

The new Linux 6.18.54 kernel patch
kernel-patches/990-sbg3300-mdio-diagnostics.patch retains the original
polling time while logging: external PHY0 ID, pseudo-PHY30 page/op/status,
raw external MDIOC/MDIOD values and failed read/timeout status.
It improves error propagation of negative bus returns but is NOT
an experimentally proven repair.

The build archives the exact DTS/network-default source diff, kernel
patch, boot ELF, kernel config, OpenWrt config, DTB, manifest and SHA256.

## Integrated WLAN software vs missing hardware host

Exact shipped stock wl.ko is Linux 2.6.30 and cannot be used on kernel
6.18.54. Stock BCM435F 14e4:435f uses a separate integrated PCI
radio host and a 448-byte revision-8 bcm6362_map.bin SROM fallback.
The PCIe host 14e4:6326 is NOT the radio.

This branch requests upstream kmod-b43, kmod-bcma, mac80211, cfg80211
and iw for a reproducible wireless software-stack build. However a
BCM63168-specific radio host, its clocks/resets, correct binding,
SPROM integration and safe RF calibration are NOT implemented. Adding
B43 does not create a working Wi-Fi interface.

The new November 2026 BCM6362 BCMA host patch is validated on BCM6362;
the author says BCM63168 may require further code. It must not be
applied to BCM63168 blindly:
https://lists.openwall.net/linux-kernel/2026/11/04/3226

## Explicit acceptance gates

- CI: pinned source/patches compile, resolved B53 MDIO and BCMA/B43
  configs are recorded, exported artifacts verify with portable hashes.
- Switch on device: PHY0 is recognized; pseudo-PHY30 command completes;
  real chip ID matches; DSA lan1..lan4 appear with links/DHCP per jack;
  WAN must remain reachable.
- Wi-Fi on device: BCM435F core is enumerated, firmware loads, valid
  unit-specific calibration is used, AP scan/association and traffic work.
- Safety: NAND/ECC/CFE+image writer and stock fallback must be validated
  before generating ANY writable factory/sysupgrade artifact.

None of the final hardware gates above has been satisfied by a CI build.
This image is OFFLINE-ONLY / NOT-FLASHABLE. Device testing requires a
specific, separately authorized safe procedure.

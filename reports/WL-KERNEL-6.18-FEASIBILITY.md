# SBG3300 BCM435F Wi-Fi: stock wl.ko on Linux 6.18

## Input evidence (local only; no module or calibration copied into this repository)
- Supplied Zyxel V1.01(AADY.9)C0 stock image SHA256: `3b994309aec554c858d8129c17ff1966b11ec33cb9f3e77914bcf211f0310b79`.
- Extracted `wl.ko`: 4,290,268 bytes, ELF32 MIPS big-endian relocatable, O32/MIPS32.
- Exact `.modinfo`: `vermagic=2.6.30 SMP preempt mod_unload MIPS32_R1 32BIT`; `license=Proprietary`; `depends=bcm_enet`.
- 104 distinct undefined ELF symbols in this particular stock module, including `__pci_register_driver`, `create_proc_entry`, `BpUpdateWirelessSromMap`, `kerSysGetWlanSromParams`, and `fkb_xlate`.
- Stock legacy PCI radio `14e4:435f`, subsystem `14e4:0513`, previously observed; under OpenWrt only PCIe Root Port `14e4:6326` enumerated.
- Stock SROM fallback `bcm6362_map.bin` is private calibration data; do not commit or distribute.

## Rebuild verdict
A kernel module is compiled machine code, NOT a source distribution. Changing `vermagic` does not port its internal ABI assumptions, legacy 2.6 networking APIs, MIPS data layouts, Broadcom proprietary SDK interfaces, PCI host enumeration, or firmware/SROM configuration. There is no rebuildable matching 6.30.102.7.cpe4.12L06B.1 full driver source in the inspected public Broadcom family source mirror.

The Debian `broadcom-sta` package and recent ARM Northstar compatibility shim are DIFFERENT drivers and binaries, cannot directly rebuild this MIPS big-endian SoC-specific `wl.ko`. A custom shim for this binary is possible only as major independent reverse-engineering; it is not implemented here.

## Active alternative
The integrated RAM research profile includes OpenWrt `kmod-b43`, `kmod-bcma`, `wpad-basic-mbedtls`, and USB packages. This builds components; it does NOT prove `14e4:435f` discovery or a working RF link. BCM6362 BCMA SoC-host patchset v4 (2026-11-04) is a promising source reference but is NOT verified on BCM63168 and must not be blindly enabled with assumed MMIO/clock/reset settings. Hardware-specific WLAN host enumeration and SPROM conversion remain blockers.

## Required proof before calling Wi-Fi supported
1. Source or reconstruct BCM63168 integrated WLAN host mapping (stock Linux virtual PCI/SoC BCMA path).
2. Convert calibration with verified per-device provenance; do not invent SPROM.
3. Verify B43 PHY and firmware compatibility with actual radio/core revisions.
4. Runtime proof: PHY registration, AP creation, association, throughput and stability.

## References
- https://lists.openwall.net/linux-kernel/2026/11/04/3118
- https://wireless.docs.kernel.org/en/latest/en/users/drivers/b43.html
- https://github.com/umair-gititall/northstar-broadcom-revival

Build/test status: research, not flashed, no verified BCM435F link.

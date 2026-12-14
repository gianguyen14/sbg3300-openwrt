# BCM53125 MDIO still failing (2026-12-13)

> **ĐÍNH CHÍNH 14/12/2026: kết luận "dùng MDIO" trong báo cáo này là sai.**
> Bảng board của V1.01(AADY.9)C0 ghi kiểu `0x8`. Khi chạy chính hàm
> `get_ext_switch_access_info` của `bcm_enet.ko`, `0x8` ra **HS-SPI, chip select 0**.
> `bcmsw_pmdio_rreg` có trong driver nhưng máy này không đi nhánh đó.
> Máy thật cũng có `/sys/devices/platform/bcmhs_spi.1/spi1.0`.
> Kiểm lại: `python3 -I tools/proof.py --level T0 T1`.

- Scope: Zyxel SBG3300-N000, Broadcom BCM63168; firmware built on Linux 6.18.54.
- User confirms all uploaded CFE images tested boot, but four external LAN ports remain unavailable.
- Stock `bcm_enet.ko` uses MDIO on external switch and pseudo-PHY address 30; switch PHY bitmap 0x1e. Captured stock disassembly reads/writes PHY30 registers 16/17, polls 20 times, and accesses data registers 24-27.
- OpenWrt warns at `b53_mdio_op`, external switch registration fails `-EINVAL` (-22), and WAN on internal PHY4 still works. This is **before** DSA LAN ports exist; changing names/port mapping does not repair it.
- Previous binary changes 50→60µs and 5→20 polls have **not** been shown to fix the failure. Avoid repeating timing-only changes as a claimed solution.
- A related issue [OpenWrt #10313](https://github.com/openwrt/openwrt/issues/10313) involved BCM63168 with internal and external B53 switches; it reached a later stage and does not prove the same root cause. A 2023 kernel patch discussed MDIO-mux probe-order races, also not proof for this device.
- Differential diagnosis needs read-only logs of actual external PHY0 ID and pseudo-PHY30 register 17; a diagnostic kernel patch logs page/op/status and the BCM6368 MDIOC/MDIOD values. Distinguish `0xffff` / missing response from persistently set busy bits `0x0001,0x0002,0x0003`, and real errno.
- A UART-free rebind was already tried and did not fix it. Do not guess physical RESET GPIO, alter NAND or overwrite the stock image. The next step after a validated diagnostic build is a live read-only log comparison, not a blind firmware claim.
- The integrated research branch build is an **offline CI experiment** and not an approved flashable recovery/factory image. No build can prove LAN hardware functionality.

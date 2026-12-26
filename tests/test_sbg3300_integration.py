"""Static guardrails for the stock-Zyxel MDIO integration candidate.

These tests do not assert that Ethernet or Wi-Fi work on the physical router.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SBG3300IntegrationTests(unittest.TestCase):
    def test_exact_stock_management_bus_is_mdio_not_guessed_spi(self):
        dts = (ROOT / "dts/bcm63168-zyxel-sbg3300-n000.dts").read_text()
        self.assertIn("&mdio_ext {", dts)
        self.assertIn("switch@1e {", dts)
        self.assertIn('compatible = "brcm,bcm53125"', dts)
        self.assertNotIn("&hsspi {", dts)
        self.assertNotIn("spi-cpol;", dts)

    def test_wan_and_four_external_ports_are_declared(self):
        dts = (ROOT / "dts/bcm63168-zyxel-sbg3300-n000.dts").read_text()
        self.assertIn("&ethernet {", dts)
        self.assertIn("&switch0 {", dts)
        self.assertIn("phy-handle = <&phy4>", dts)
        self.assertIn("ethernet = <&switch0port6>", dts)
        for num in range(1, 5):
            self.assertIn(f"port@{num} {{", dts)
            self.assertIn(f'label = "lan{num}"', dts)

    def test_nand_remains_disabled_and_no_write_recipe(self):
        dts = (ROOT / "dts/bcm63168-zyxel-sbg3300-n000.dts").read_text()
        nand_section = dts.split("&nflash {", 1)[1]
        self.assertIn('status = "disabled"', nand_section)
        self.assertNotIn("fixed-partitions", dts)

    def test_failing_hardware_path_is_actually_instrumented(self):
        patch = (ROOT / "kernel-patches/990-sbg3300-mdio-diagnostics.patch").read_text()
        self.assertIn("drivers/net/dsa/b53/b53_mdio.c", patch)
        self.assertIn("drivers/net/mdio/mdio-mux-bcm6368.c", patch)
        for marker in ["SBG3300 pseudo-MDIO timeout",
                       "SBG3300 external switch PHY0 ID",
                       "SBG3300 ext-MDIO READ", "SBG3300 ext-MDIO WRITE"]:
            self.assertIn(marker, patch)
        self.assertNotIn("udelay(60)", patch)

    def test_b43_and_bcma_are_built_as_prerequisites_not_verified_radio(self):
        cfg = (ROOT / "configs/sbg3300_port_defconfig").read_text()
        for package in ["kmod-b43", "kmod-bcma",
                        "kmod-cfg80211", "kmod-mac80211", "iw"]:
            self.assertIn(f"CONFIG_PACKAGE_{package}=y", cfg)
        report = (ROOT / "reports/SBG3300-2026-12-13-HARDWARE-INTEGRATION-AUDIT.md").read_text()
        self.assertIn("NOT implemented", report)

    def test_build_script_injects_traced_kernel_patch(self):
        script = (ROOT / "tools/build-sbg3300-profile.sh").read_text()
        self.assertIn('cp "$KPATCH_SRC" "$KPATCH_DST"', script)
        self.assertIn('cp "$DTS_SRC" "$DTS_DST"', script)
        self.assertIn('CONFIG_${SETTING}=y', script)
        self.assertIn("B53_MDIO_DRIVER", script)
        self.assertIn("MDIO_BUS_MUX_BCM6368", script)


if __name__ == "__main__":
    unittest.main()

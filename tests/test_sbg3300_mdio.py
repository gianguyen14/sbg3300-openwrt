#!/usr/bin/env python3
import importlib.util, pathlib, tempfile
root=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("mdio",root/"tools/apply-sbg3300-mdio.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
b53="""static int b53_mdio_op(struct b53_device *dev, u8 page, u8 reg, u16 op)
{
	int i, ret;
	u16 v;
\tstruct mii_bus *bus = dev->priv;
\tif (dev->current_page != page) {
\t\tret = mdiobus_write_nested(bus, BRCM_PSEUDO_PHY_ADDR, REG_MII_PAGE, (page << 8) | 1);
\t\tdev->current_page = page;
\t}
\tfor (i = 0; i < 5; ++i) {
		v = mdiobus_read_nested(bus, BRCM_PSEUDO_PHY_ADDR,
				 REG_MII_ADDR);
		if (!(v & (REG_MII_ADDR_WRITE | REG_MII_ADDR_READ)))
			break;
		usleep_range(10, 100);
	}
	if (WARN_ON(i == 5))
		return -EIO;
	return 0;
}
static int b53_mdio_read8(void) {}
"""
c="""static int bcm6368_mdiomux_read(struct mii_bus *bus, int phy_id, int loc)
{
    udelay(50);
    ret = __raw_readw(md->base + MDIOD_REG);
}
static int bcm6368_mdiomux_write(struct mii_bus *bus, int phy_id, int loc)
{
    udelay(50);
}
static int bcm6368_mdiomux_switch_fn(void) {}
"""
with tempfile.TemporaryDirectory() as d:
 t=pathlib.Path(d)
 a=t/"drivers/net/dsa/b53/b53_mdio.c"; b=t/"drivers/net/mdio/mdio-mux-bcm6368.c"
 a.parent.mkdir(parents=True);b.parent.mkdir(parents=True)
 a.write_text(b53); b.write_text(c)
 common=t/"drivers/net/dsa/b53/b53_common.c"
 common.write_text("int b53_switch_register(void) {\n"
                   "\tif (!dev->chip_id && b53_switch_detect(dev))\n"
                   "\t\treturn -EINVAL;\n"
                   "}\n")
 m.apply(t,diff=t/"mdio.diff")
 assert "i < 20" in a.read_text()
 assert a.read_text().count("pseudo-PHY timeout")==1
 assert 'of_machine_is_compatible("zyxel,sbg3300-n000")' in a.read_text()
 assert 'reg18 access-status' in a.read_text()
 assert "dev->current_page != page ||" in a.read_text()
 assert b.read_text().count("udelay(60)") == 2
 assert "return ret; /* retain the actual MDIO errno */" in common.read_text()
 assert (t/"mdio.diff").stat().st_size>100
 try:m.apply(t)
 except ValueError:pass
 else:raise AssertionError("double-patching accepted")
print("PASS source-level MDIO diagnostics, timing, double-apply guard")

#!/usr/bin/env python3
"""Instrument Linux 6.18 B53 and BCM6368 MDIO in a build directory.
No binary rewriting; no changes to a router; fail closed on source drift.
"""
from pathlib import Path
import argparse, difflib, re

MARK = "SBG3300_MDIODIAG_20261213"

def replace_b53(s):
    if MARK in s:
        raise ValueError("already modified b53")
    start=s.index("static int b53_mdio_op(")
    end=s.index("\nstatic ",start+1)
    part=s[start:end]
    pat=r"for\s*\(i\s*=\s*0;\s*i\s*<\s*5;\s*\+\+i\)\s*\{.*?\n\s*\}\s*\n\s*if\s*\(WARN_ON\(i\s*==\s*5\)\)\s*\n\s*return\s+-EIO;"
    repl="""/* SBG3300_MDIODIAG_20261213: bounded stock-style 20 polls. */
\tfor (i = 0; i < 20; ++i) {
\t\tret = mdiobus_read_nested(bus, BRCM_PSEUDO_PHY_ADDR, REG_MII_ADDR);
\t\tif (ret < 0) {
\t\t\tdev_err(dev->dev, "SBG3300: MDIO read error %d page=%02x reg=%02x\\n", ret, page, reg);
\t\t\treturn ret;
\t\t}
\t\tv = ret;
\t\tif (!(v & (REG_MII_ADDR_WRITE | REG_MII_ADDR_READ)))
\t\t\tbreak;
\t\tudelay(10);
\t}
\tif (i == 20) {
\t\tdev_err(dev->dev, "SBG3300: pseudo-PHY timeout page=%02x reg=%02x op=%04x status=%04x\\n", page, reg, op, v);
\t\treturn -ETIMEDOUT;
\t}"""
    part,n=re.subn(pat,lambda m:repl,part,flags=re.S)
    if n!=1: raise ValueError("unexpected B53 loop count: "+str(n))
    # Zyxel stock bcmsw_pmdio_rreg() re-arms REG16 on *every* access.
    # Upstream B53 caches the page; try stock behavior only on this board.
    select='if (dev->current_page != page) {'
    if part.count(select)!=1:
        raise ValueError("unexpected B53 cached-page select")
    part=part.replace(select,
        'if (dev->current_page != page ||\n'
        '\t    of_machine_is_compatible("zyxel,sbg3300-n000")) {', 1)
    timeout='dev_err(dev->dev, "SBG3300: pseudo-PHY timeout'
    if part.count(timeout)!=1:
        raise ValueError("timeout log missing")
    part=part.replace('\t\t'+timeout,
        '\t\tret = mdiobus_read_nested(bus, BRCM_PSEUDO_PHY_ADDR, 0x12);\n'
        '\t\tdev_err(dev->dev, "SBG3300: pseudo-PHY reg18 access-status=%04x\\n", ret);\n'
        '\t\t'+timeout,1)
    changed = s[:start] + part + s[end:]
    probe_name = "static int b53_mdio_probe("
    if probe_name in changed:
        start = changed.index(probe_name)
        end = changed.index("\nstatic ", start + 1)
        p = changed[start:end]
        old_decl = "\tu32 phy_id;\n\tint ret;"
        old_read = ("\tphy_id = mdiobus_read(mdiodev->bus, 0, 2) << 16;\n"
                    "\tphy_id |= mdiobus_read(mdiodev->bus, 0, 3);")
        new_read = ("""\tid_hi = mdiobus_read(mdiodev->bus, 0, 2);
\tid_lo = mdiobus_read(mdiodev->bus, 0, 3);
\tif (id_hi < 0 || id_lo < 0)
\t\treturn id_hi < 0 ? id_hi : id_lo;
\tphy_id = ((u32)id_hi << 16) | id_lo;
\tif (of_machine_is_compatible("zyxel,sbg3300-n000"))
\t\tdev_info(&mdiodev->dev,
\t\t\t"SBG3300: PHY0 ID via external MDIO mux = %08x\\n", phy_id);""")
        if p.count(old_decl) != 1 or p.count(old_read) != 1:
            raise ValueError("b53 probe drift; ID logging not applied")
        p = p.replace(old_decl, "\tu32 phy_id;\n\tint ret, id_hi, id_lo;", 1)
        p = p.replace(old_read, new_read, 1)
        changed = changed[:start] + p + changed[end:]
    return changed

def replace_common(s):
    mark = "if (!dev->chip_id && b53_switch_detect(dev))\n\t\treturn -EINVAL;"
    if s.count(mark) != 1:
        raise ValueError("unexpected b53_common switch-register pattern")
    return s.replace(mark,
        "if (!dev->chip_id) {\n"
        "\t\tret = b53_switch_detect(dev);\n"
        "\t\tif (ret)\n"
        "\t\t\treturn ret; /* retain the actual MDIO errno */\n"
        "\t}", 1)

def replace_controller(s):
    if MARK in s: raise ValueError("already modified controller")
    for fname in ("bcm6368_mdiomux_read","bcm6368_mdiomux_write"):
        start=s.index("static int "+fname+"(")
        end=s.index("\nstatic ",start+1)
        part=s[start:end]
        if part.count("udelay(50);") != 1:
            raise ValueError("unexpected controller timing: "+fname)
        part=part.replace("udelay(50);","udelay(60); /* "+MARK+" */")
        if fname.endswith("_read"):
            anchor="ret = __raw_readw(md->base + MDIOD_REG);"
            assert part.count(anchor)==1
            part=part.replace(anchor,anchor+"""
\tif (md->ext_phy && (phy_id == 0 || phy_id == 30) &&
\t    (loc == 2 || loc == 3 || loc == 0x10 || loc == 0x11))
\t\tdev_info_ratelimited(md->dev,
\t\t\t"SBG3300: external MDIO read phy=%d reg=%d val=%04x ctl=%08x\\n",
\t\t\tphy_id,loc,ret & 0xffff,__raw_readl(md->base + MDIOC_REG));""")
        s=s[:start]+part+s[end:]
    return s

def apply(tree,diff=None,dry_run=False):
    ops=[("drivers/net/dsa/b53/b53_mdio.c",replace_b53),
         ("drivers/net/dsa/b53/b53_common.c",replace_common),
         ("drivers/net/mdio/mdio-mux-bcm6368.c",replace_controller)]
    transformed=[];ds=[]
    for rel,fn in ops:
        p=tree/rel
        original=p.read_text()
        newer=fn(original)
        transformed.append((p,newer))
        ds.extend(difflib.unified_diff(original.splitlines(True),newer.splitlines(True),
                    fromfile="a/"+rel,tofile="b/"+rel))
    if diff:
        diff.parent.mkdir(parents=True,exist_ok=True)
        diff.write_text("".join(ds))
    if not dry_run:
        for p,s in transformed: p.write_text(s)
    print("SBG3300 MDIO instrumented: "+str(len(transformed))+" files")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--kernel-source",type=Path,required=True)
    p.add_argument("--diff-out",type=Path)
    p.add_argument("--dry-run",action="store_true")
    a=p.parse_args()
    apply(a.kernel_source,a.diff_out,a.dry_run)

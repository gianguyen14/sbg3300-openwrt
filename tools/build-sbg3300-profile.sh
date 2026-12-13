#!/usr/bin/env bash
set -euo pipefail

if (( $# != 0 )); then
	echo "usage: $0" >&2
	exit 2
fi

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OPENWRT_DIR="${OPENWRT_DIR:-${XDG_CACHE_HOME:-${HOME:?Set HOME or OPENWRT_DIR}}/sbg3300-openwrt/port}"
EXPECTED_BASE="5edcc1c43cb97048b506168fbbe00538956796d6"
EXPECTED_PORT_TREE="e5cec4ff0af6952e3dc43d156148cab62f69f804"
JOBS="${JOBS:-3}"

if [[ ! -d "$OPENWRT_DIR/.git" ]]; then
	echo "OpenWrt checkout missing: $OPENWRT_DIR" >&2
	exit 1
fi

actual="$(git -C "$OPENWRT_DIR" rev-parse HEAD)"
tree="$(git -C "$OPENWRT_DIR" rev-parse 'HEAD^{tree}')"
if [[ "$tree" != "$EXPECTED_PORT_TREE" ]]; then
	echo "Expected tested port tree $EXPECTED_PORT_TREE; got $tree at $actual" >&2
	exit 1
fi
if [[ "$(git -C "$OPENWRT_DIR" merge-base HEAD "$EXPECTED_BASE")" != "$EXPECTED_BASE" ]]; then
	echo "Port commit does not descend from pinned upstream base" >&2
	exit 1
fi
if [[ -n "$(git -C "$OPENWRT_DIR" status --porcelain)" ]]; then
	echo "OpenWrt tracked worktree is dirty; refusing a non-reproducible build" >&2
	exit 1
fi

# Start from the previously pinned/verified port source tree (guard above),
# then install the independent, exact-board hardware integration overlay.
# The overlay is tracked in this repository, not pulled from vendor blobs.
DTS_DST="$OPENWRT_DIR/target/linux/bmips/dts/bcm63168-zyxel-sbg3300-n000.dts"
DTS_SRC="$PROJECT_DIR/dts/bcm63168-zyxel-sbg3300-n000.dts"
test -s "$DTS_DST" && test -s "$DTS_SRC"
grep -Fq 'research-only skeleton' "$DTS_DST" || {
  echo "Unexpected patched source DTS: refusing overlay" >&2
  exit 1
}
cp "$DTS_SRC" "$DTS_DST"
cmp "$DTS_SRC" "$DTS_DST"

KPATCH_SRC="$PROJECT_DIR/kernel-patches/990-sbg3300-mdio-diagnostics.patch"
KPATCH_DST="$OPENWRT_DIR/target/linux/bmips/patches-6.18/990-sbg3300-mdio-diagnostics.patch"
test -s "$KPATCH_SRC"
test ! -e "$KPATCH_DST" || {
  echo "Refusing to overwrite an existing kernel patch" >&2
  exit 1
}
cp "$KPATCH_SRC" "$KPATCH_DST"
cmp "$KPATCH_SRC" "$KPATCH_DST"
grep -Fq 'SBG3300 pseudo-MDIO timeout' "$KPATCH_DST"
grep -Fq 'SBG3300 ext-MDIO READ' "$KPATCH_DST"

# Include SBG3300 in bmips DSA defaults: lan1..4 => br-lan, wan => DHCP.
python3 - "$OPENWRT_DIR/target/linux/bmips/bcm63268/base-files/etc/board.d/02_network" <<'PY'
import pathlib
import sys
path = pathlib.Path(sys.argv[1])
data = path.read_text()
anchor = "sercomm,shg2500)"
assert data.count(anchor) == 1, "Unexpected upstream 02_network source"
replacement = "sercomm,shg2500 |" + chr(92) + chr(10) + "zyxel,sbg3300-n000)"
path.write_text(data.replace(anchor, replacement, 1))
PY

git -C "$OPENWRT_DIR" diff --check
git -C "$OPENWRT_DIR" diff --stat
(cd "$OPENWRT_DIR" && ./scripts/feeds update -a && ./scripts/feeds install -a)

cp "$PROJECT_DIR/configs/sbg3300_port_defconfig" "$OPENWRT_DIR/.config"
make -C "$OPENWRT_DIR" defconfig
# Fail rather than silently drop requested WLAN components.
for PACKAGE in kmod-b43 kmod-bcma kmod-cfg80211 kmod-mac80211 iw; do
  grep -Fxq "CONFIG_PACKAGE_${PACKAGE}=y" "$OPENWRT_DIR/.config" || {
    echo "WLAN package missing from resolved config: $PACKAGE" >&2
    exit 1
  }
done
make -C "$OPENWRT_DIR" -j"$JOBS" V=s

ARTIFACT_DIR="$OPENWRT_DIR/bin/targets/bmips/bcm63268"
IMAGE="$ARTIFACT_DIR/openwrt-bmips-bcm63268-zyxel_sbg3300-n000-initramfs-OFFLINE-ONLY.elf"
MANIFEST="$ARTIFACT_DIR/openwrt-bmips-bcm63268-zyxel_sbg3300-n000.manifest"
DTB="$OPENWRT_DIR/build_dir/target-mips_mips32_musl/linux-bmips_bcm63268/image-bcm63168-zyxel-sbg3300-n000.dtb"
[[ -s "$IMAGE" && -s "$MANIFEST" && -s "$DTB" ]] || {
	echo "Expected SBG3300 offline artifacts are missing" >&2
	exit 1
}

DEST="$PROJECT_DIR/builds/sbg3300-offline-initramfs"
mkdir -p "$DEST/dts"
cp "$IMAGE" "$MANIFEST" "$DEST/"
cp "$DTB" "$DEST/dts/"
cp "$OPENWRT_DIR/.config" "$DEST/openwrt.config"
cp "$OPENWRT_DIR/build_dir/target-mips_mips32_musl/linux-bmips_bcm63268/linux-6.18.54/.config" "$DEST/kernel.config"
printf '%s\n' "$actual" > "$DEST/source-commit.txt"
# Archive the exact overlays that were compiled, not just the base commit.
git -C "$OPENWRT_DIR" diff --binary -- \
  target/linux/bmips/dts/bcm63168-zyxel-sbg3300-n000.dts \
  target/linux/bmips/bcm63268/base-files/etc/board.d/02_network \
  > "$DEST/SBG3300-ACTUAL-INTEGRATION.patch"
test -s "$DEST/SBG3300-ACTUAL-INTEGRATION.patch"
cp "$DTS_SRC" "$DEST/dts/source-bcm63168-zyxel-sbg3300-n000.dts"
cp "$KPATCH_SRC" "$DEST/990-sbg3300-mdio-diagnostics.patch"
(
  cd "$DEST"
  sha256sum dts/source-bcm63168-zyxel-sbg3300-n000.dts > source-dts.sha256
)
for SETTING in B53_MDIO_DRIVER B53_MMAP_DRIVER MDIO_BUS_MUX_BCM6368; do
  grep -Fxq "CONFIG_${SETTING}=y" "$DEST/kernel.config" || {
    echo "Kernel feature missing: CONFIG_${SETTING}=y" >&2
    exit 1
  }
done
cat > "$DEST/DO-NOT-FLASH.txt" <<'TXT'
RESEARCH BUILD ONLY - NOT FLASHABLE.
This is an unverified OpenWrt initramfs ELF, not a tested CFE recovery
firmware. Do not flash it to NAND or upload it via Zyxel CFE.
The exact stock AADY.9 switch access path is MDIO; pseudo-PHY30 fails
on the owner's last hardware test. This build adds kernel tracing, NOT
a proven fix. LAN1-4 are unverified in the newly built image.
B43/BCMA packages are present, but BCM435F's integrated host,
PCI compatibility and safe SPROM calibration remain unresolved.
The bootloader-compatible Zyxel CFE container is NOT generated.
TXT

# Portable checksums must be relative to the artifact directory.
(
  cd "$DEST"
  find . -type f ! -name SHA256SUMS -print0 |
    LC_ALL=C sort -z |
    xargs -0 -r sha256sum > SHA256SUMS
  sha256sum -c SHA256SUMS
)

echo "Built SBG3300 profile at $actual"
echo "Status: OFFLINE-ONLY / NOT-FLASHABLE; no router interaction performed."
echo "Artifacts: $DEST"

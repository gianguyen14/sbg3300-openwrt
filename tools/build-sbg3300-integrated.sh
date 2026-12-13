#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OPENWRT_DIR="${OPENWRT_DIR:-${XDG_CACHE_HOME:-${HOME:?Set HOME}}/sbg3300-openwrt/port}"
BASE="5edcc1c43cb97048b506168fbbe00538956796d6"
PARENT_TREE="e5cec4ff0af6952e3dc43d156148cab62f69f804"
JOBS="${JOBS:-3}"
test -d "$OPENWRT_DIR/.git"
parent="$(git -C "$OPENWRT_DIR" rev-parse HEAD^)"
test "$(git -C "$OPENWRT_DIR" rev-parse "$parent^{tree}")" = "$PARENT_TREE"
test "$(git -C "$OPENWRT_DIR" merge-base HEAD "$BASE")" = "$BASE"
test -z "$(git -C "$OPENWRT_DIR" status --porcelain)"
(
 cd "$OPENWRT_DIR"
 ./scripts/feeds update -a
 ./scripts/feeds install -a
)
cp "$ROOT/configs/sbg3300_integrated_defconfig" "$OPENWRT_DIR/.config"
make -C "$OPENWRT_DIR" defconfig
for pkg in kmod-b43 kmod-bcma kmod-usb2 luci wpad-basic-mbedtls; do
 grep -qx "CONFIG_PACKAGE_${pkg}=y" "$OPENWRT_DIR/.config" || {
   echo "Package not selected: $pkg" >&2; exit 1;
 }
done
make -C "$OPENWRT_DIR" target/linux/prepare -j1 V=s
mapfile -t candidates < <(find "$OPENWRT_DIR/build_dir" -type f -path '*/linux-6.18.54/drivers/net/dsa/b53/b53_mdio.c')
test "${#candidates[@]}" -eq 1 || {
 echo "Cannot find unique Linux 6.18.54 kernel source" >&2; exit 1;
}
kernel="${candidates[0]%/drivers/net/dsa/b53/b53_mdio.c}"
DEST="$ROOT/builds/sbg3300-integrated-research"
mkdir -p "$DEST/dts"
python3 "$ROOT/tools/apply-sbg3300-mdio.py" --kernel-source "$kernel" --diff-out "$DEST/mdio-diagnostic.diff"
make -C "$OPENWRT_DIR" -j"$JOBS" V=s
DIR="$OPENWRT_DIR/bin/targets/bmips/bcm63268"
IMAGE="$DIR/openwrt-bmips-bcm63268-zyxel_sbg3300-n000-initramfs-OFFLINE-ONLY.elf"
MANIFEST="$DIR/openwrt-bmips-bcm63268-zyxel_sbg3300-n000.manifest"
DTB="$OPENWRT_DIR/build_dir/target-mips_mips32_musl/linux-bmips_bcm63268/image-bcm63168-zyxel-sbg3300-n000.dtb"
for f in "$IMAGE" "$MANIFEST" "$DTB" "$kernel/vmlinux"; do test -s "$f" || { echo "Missing $f" >&2; exit 1; }; done
python3 "$ROOT/tools/check-sbg3300-integrated-dtb.py" "$DTB"
grep -aq 'SBG3300: pseudo-PHY timeout' "$kernel/vmlinux" || { echo "MDIO trace absent from vmlinux" >&2; exit 1; }
cp "$IMAGE" "$MANIFEST" "$DEST/"
cp "$DTB" "$DEST/dts/"
cp "$OPENWRT_DIR/.config" "$DEST/openwrt.config"
cp "$kernel/.config" "$DEST/kernel.config"
printf '%s\n' "$(git -C "$OPENWRT_DIR" rev-parse HEAD)" > "$DEST/source-commit.txt"
printf '%s\n' 'EXPERIMENTAL RESEARCH INITRAMFS, NOT FLASHABLE.'  'WAN previously worked on other uploaded images. LAN1-4 and BCM435F Wi-Fi are NOT verified.'  'B43/BCMA packages are included but BCM63168 WLAN host enumeration is NOT implemented.'  'DO NOT flash NAND, upload as stock firmware, or claim hardware readiness.' > "$DEST/DO-NOT-FLASH.txt"
(cd "$DEST"; find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum > SHA256SUMS; sha256sum -c SHA256SUMS)

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Build OpenWrt cho Zyxel SBG3300-N000 từ commit đã ghim rồi đóng gói file nạp.
#   SBG3300_STOCK=/duong/dan/V1.01(AADY.9)C0.bin tools/build-firmware.sh [thư mục build]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TREE="$(realpath -m "${1:-$ROOT/../build/openwrt}")"
BASE=5edcc1c43cb97048b506168fbbe00538956796d6
OUT="$ROOT/builds/stockproven"
JOBS="${JOBS:-$(nproc)}"
export DOWNLOAD_MIRROR="${DOWNLOAD_MIRROR:-https://sources.cdn.openwrt.org}"
export SBG3300_STOCK="${SBG3300_STOCK:-$ROOT/V1.01(AADY.9)C0.bin}"

if [ ! -d "$TREE/.git" ]; then
	git clone https://github.com/openwrt/openwrt.git "$TREE"
fi
cd "$TREE"
test -z "$(git status --porcelain --untracked-files=no)" || { echo "cây OpenWrt có sửa đổi chưa commit" >&2; exit 1; }
git checkout -q -B sbg3300 "$BASE"
git -c user.name=sbg3300 -c user.email=sbg3300@users.noreply.github.com \
	am -q --committer-date-is-author-date "$ROOT"/patches/stockproven/*.patch
if ! cmp -s "$ROOT/configs/sbg3300_feeds.conf" feeds.conf; then
	cp "$ROOT/configs/sbg3300_feeds.conf" feeds.conf
	./scripts/feeds update -a
fi
./scripts/feeds install -a >/dev/null
# bảng radio 2057 rev 12 cho b43 là dữ liệu của Broadcom trong wl.ko gốc:
# sinh từ firmware gốc của người dùng, không lưu trong Git (bản vá 0004 dùng nó).
# firmware b43 cho lõi rev 22 cũng lấy từ wl.ko gốc; thư mục files/ chép đè lên rootfs
# (cả thư mục do script này tạo; làm lại từ đầu để không sót file cũ)
rm -rf files; mkdir -p files
python3 -I "$ROOT/tools/b43_stock_tables.py" package/kernel/mac80211/patches/brcm/879-b43-sbg3300-stock-tables.patch files/lib/firmware/b43
cp -a "$ROOT/overlay/." files/

cp "$ROOT/configs/sbg3300_stockproven.config" .config
[ "$(id -u)" != 0 ] || export FORCE_UNSAFE_CONFIGURE=1
make defconfig
for p in kmod-b43 broadcom-6362-sprom kmod-leds-bcm6328 luci wpad-basic-mbedtls nand-utils zram-swap usbmuxd kmod-usb-net-ipheth; do
	grep -qx "CONFIG_PACKAGE_$p=y" .config || { echo "thiếu gói $p" >&2; exit 1; }
done
make -j"$JOBS" download
make -j"$JOBS" tools/install toolchain/install
# gói bcm63xx-cfe ghi lại cả thư mục staging, nên chép cferam.000 sau khi nó cài xong
make -j"$JOBS" target/compile
make -j"$JOBS" package/compile

# cferam.000 là tệp của Zyxel: lấy từ firmware gốc của người dùng, không lưu trong Git
IMG="$(make --no-print-directory val.STAGING_DIR_IMAGE | tail -1)"
mkdir -p "$IMG/bcm63xx-cfe/zyxel,sbg3300-n000"
python3 -I "$ROOT/tools/pack.py" cferam "$IMG/bcm63xx-cfe/zyxel,sbg3300-n000/cferam.000"
make -j"$JOBS"

BIN=bin/targets/bmips/bcm63268
N=openwrt-bmips-bcm63268-zyxel_sbg3300-n000
K="$(echo build_dir/target-mips*/linux-bmips_bcm63268)"
rm -rf "$OUT"; mkdir -p "$OUT"
cp "$BIN/$N-squashfs-sysupgrade.bin" "$OUT/sbg3300-openwrt-sysupgrade.bin"
cp "$BIN/$N.manifest" "$OUT/packages.manifest"
python3 -I "$ROOT/tools/pack.py" tagged "$BIN/$N-squashfs-cfe.bin" "$OUT/sbg3300-openwrt-recovery.bin"
cp "$K/image-bcm63168-zyxel-sbg3300-n000.dtb" "$OUT/board.dtb"
cp "$K"/linux-6.*/vmlinux "$OUT/vmlinux.elf"
cp "$K"/linux-6.*/.config "$OUT/kernel.config"
cp "$K"/linux-6.*/drivers/bcma/bcma.ko "$OUT/bcma.ko"
# biên dịch offsets.c bằng đúng dòng lệnh kernel đã dùng cho b53_common.c
(
	cd "$K"/linux-6.*/
	export STAGING_DIR="$TREE/staging_dir" PATH="$(echo "$TREE"/staging_dir/toolchain-mips*/bin):$PATH"
	cmd="$(sed -n 's/^savedcmd_[^ ]* := //p' drivers/net/dsa/b53/.b53_common.o.cmd)"
	cmd="${cmd%% -c -o *}"
	eval "$(sed 's/-Wp,-MMD,[^ ]*//' <<<"$cmd")" -Idrivers/net/dsa/b53 -c -o "$OUT/offsets.o" "$ROOT/tools/stockproof/offsets.c"
)
# vị trí trường của driver NAND cho T3.8
(
	cd "$K"/linux-6.*/
	export STAGING_DIR="$TREE/staging_dir" PATH="$(echo "$TREE"/staging_dir/toolchain-mips*/bin):$PATH"
	cmd="$(sed -n 's/^savedcmd_[^ ]* := //p' drivers/mtd/nand/raw/brcmnand/.brcmnand.o.cmd)"
	cmd="${cmd%% -c -o *}"
	eval "$(sed 's/-Wp,-MMD,[^ ]*//' <<<"$cmd")" -Idrivers/mtd/nand/raw/brcmnand -c -o "$OUT/offsets_nand.o" "$ROOT/tools/stockproof/offsets_nand.c"
)
# b43.ko chưa strip và vị trí trường của nó cho T5.6–T5.8
B43="$(echo "$K"/mac80211-regular/backports-*/drivers/net/wireless/broadcom/b43)"
cp "$B43/b43.ko" "$OUT/b43.ko"
(
	cd "$B43/../../../../.."
	export STAGING_DIR="$TREE/staging_dir" PATH="$(echo "$TREE"/staging_dir/toolchain-mips*/bin):$PATH"
	cmd="$(sed -n 's/^savedcmd_[^ ]* := //p' drivers/net/wireless/broadcom/b43/.radio_2057.o.cmd)"
	cmd="${cmd%% -c -o *}"
	eval "$(sed 's/-Wp,-MMD,[^ ]*//' <<<"$cmd")" -Idrivers/net/wireless/broadcom/b43 -c -o "$OUT/offsets_b43.o" "$ROOT/tools/stockproof/offsets_b43.c"
)
cp .config "$OUT/openwrt.config"
cp -a build_dir/target-mips*/root-bmips "$OUT/rootfs"
(cd "$OUT" && sha256sum -- *.* > SHA256SUMS && cat SHA256SUMS)

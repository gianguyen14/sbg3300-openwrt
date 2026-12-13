#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OPENWRT_DIR="${OPENWRT_DIR:-${XDG_CACHE_HOME:-${HOME:?Set HOME}}/sbg3300-openwrt/port}"
BASE_TREE="e5cec4ff0af6952e3dc43d156148cab62f69f804"
PATCH="$ROOT/patches/openwrt/0005-sbg3300-integrated-research.patch"
if [[ ! -d "$OPENWRT_DIR/.git" ]]; then
  bash "$ROOT/tools/prepare-openwrt.sh" port
fi
head_tree="$(git -C "$OPENWRT_DIR" rev-parse 'HEAD^{tree}')"
if [[ "$head_tree" != "$BASE_TREE" ]]; then
  echo "Refusing unknown OpenWrt source tree: $head_tree" >&2
  exit 1
fi
if [[ -n "$(git -C "$OPENWRT_DIR" status --porcelain)" ]]; then
  echo "Refusing dirty upstream tree" >&2; exit 1
fi
git -C "$OPENWRT_DIR" apply --check "$PATCH"
git -C "$OPENWRT_DIR" apply "$PATCH"
git -C "$OPENWRT_DIR" add target/linux/bmips/dts/bcm63168-zyxel-sbg3300-n000.dts target/linux/bmips/image/bcm63268.mk
git -C "$OPENWRT_DIR" -c user.name="SBG3300 Research" \
  -c user.email="sbg3300-research@users.noreply.github.com" \
  commit -m "bmips: integrate observed SBG3300 DSA, USB and B43 build packages"
test -z "$(git -C "$OPENWRT_DIR" status --porcelain)"
echo "Integrated source: $(git -C "$OPENWRT_DIR" rev-parse HEAD)"

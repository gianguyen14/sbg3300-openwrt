#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OPENWRT_DIR="${OPENWRT_DIR:-${XDG_CACHE_HOME:-${HOME:?HOME required}}/sbg3300-openwrt/port}"
EXPECT="e5cec4ff0af6952e3dc43d156148cab62f69f804"
if [[ ! -d "$OPENWRT_DIR/.git" ]]; then
  bash "$ROOT/tools/prepare-openwrt.sh" port
fi
actual="$(git -C "$OPENWRT_DIR" rev-parse HEAD^{tree})"
test "$actual" = "$EXPECT" || { echo "Unexpected source tree $actual" >&2; exit 1; }
test -z "$(git -C "$OPENWRT_DIR" status --porcelain)" || { echo "Dirty OpenWrt source" >&2; exit 1; }
DTS="$OPENWRT_DIR/target/linux/bmips/dts/bcm63168-zyxel-sbg3300-n000.dts"
PROFILE="$OPENWRT_DIR/target/linux/bmips/image/bcm63268.mk"
SOURCE="$ROOT/dts/bcm63168-zyxel-sbg3300-n000-integrated.dts"
test -s "$DTS" && test -s "$PROFILE" && test -s "$SOURCE"
grep -Fq 'research-only skeleton' "$DTS" || { echo "Unexpected DTS baseline" >&2; exit 1; }
grep -Fq 'compatible = "brcm,bcm53125"' "$SOURCE"
grep -Fq 'status = "disabled"' "$SOURCE"
cp "$SOURCE" "$DTS"
python3 - "$PROFILE" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); s=p.read_text()
start=s.index('define Device/zyxel_sbg3300-n000\n')
end=s.index('\nendef', start)
profile=s[start:end]
mark='  IMAGES :=\n'
assert profile.count(mark) == 1, 'Unexpected profile syntax'
assert 'DEVICE_PACKAGES' not in profile, 'already integrated'
packages='  DEVICE_PACKAGES += $(USB2_PACKAGES) kmod-b43 kmod-bcma kmod-leds-gpio luci wpad-basic-mbedtls\n'
profile=profile.replace(mark, mark+packages, 1)
s=s[:start]+profile+s[end:]
p.write_text(s)
PY
git -C "$OPENWRT_DIR" add target/linux/bmips/dts/bcm63168-zyxel-sbg3300-n000.dts target/linux/bmips/image/bcm63268.mk
git -C "$OPENWRT_DIR" diff --cached --check
git -C "$OPENWRT_DIR" -c user.name="SBG3300 Research" -c user.email="sbg3300-research@users.noreply.github.com" commit -m "bmips: integrate evidence-backed SBG3300 RAM bring-up topology"
test -z "$(git -C "$OPENWRT_DIR" status --porcelain)"
echo "Prepared SBG3300 integrated tree: $(git -C "$OPENWRT_DIR" rev-parse HEAD)"

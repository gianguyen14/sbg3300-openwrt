#!/bin/sh
# Read-only SBG3300 MDIO evidence. No writes, no reboot, no GPIO, no NAND.
set -u
echo "== OpenWrt, kernel and device =="
uname -a
cat /etc/openwrt_release 2>/dev/null || :
echo "== Relevant MDIO, B53 and network kernel messages =="
dmesg 2>/dev/null | grep -Ei 'SBG3300:|b53|bcm53|bcm6368|mdio|switch|extsw|lan[1-4]|wan|warning|timeout' | tail -n 250 || :
echo "== Netdevice names and state =="
ip -o link show 2>/dev/null | sed -E 's/([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}/<MAC>/g' || :
echo "== MDIO devices (sysfs metadata only; no register writes) =="
for d in /sys/bus/mdio_bus/devices/*; do
  [ -d "$d" ] || continue
  echo "--- ${d##*/}"
  for p in phy_id phy_interface; do
    [ -r "$d/$p" ] && cat "$d/$p"
  done
  [ -r "$d/uevent" ] && grep -E '^(OF_NAME|OF_COMPATIBLE|DRIVER)=' "$d/uevent" || :
done
echo "== Done; do NOT attach NVRAM, calibration, private SSH keys, or PPP credentials =="

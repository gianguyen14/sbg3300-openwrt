#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Nạp tạm b43.ko có chức năng thu sóng thô rồi đo. Không ghi gì vào bộ nhớ trong:
# khởi động lại là về driver và kênh cũ.
#   sh try.sh        nạp driver, sang kênh 6, đo
#   sh try.sh off    về driver cũ ngay
cd "$(dirname "$0")" || exit 1
OLD=/lib/modules/$(uname -r)/b43.ko

swap() {
	wifi down
	sleep 2
	rmmod b43 || return 1
	insmod "$1" || return 1
	sleep 2
	wifi up
	for i in $(seq 25); do
		sleep 1
		iw dev | grep -q channel && return 0
	done
	return 1
}

if [ "$1" = off ]; then
	uci -q revert wireless
	swap "$OLD" && echo "Da ve driver cu."
	exit
fi

grep -q SBG3300 /tmp/sysinfo/model || { echo "LOI: may nay khong phai SBG3300."; exit 1; }
[ "$(uname -r)" = 6.18.54 ] || { echo "LOI: kernel $(uname -r), can 6.18.54."; exit 1; }
[ -z "$(uci -q changes wireless)" ] || { echo "LOI: Wi-Fi dang co thay doi chua luu trong LuCI."; exit 1; }
if ! ls /sys/bus/bcma/devices/*/samples >/dev/null 2>&1; then
	uci set wireless.radio0.channel="${CHANNEL:-6}"		# không commit
	echo "Dang nap driver thu, Wi-Fi mat khoang 20 giay..."
	if ! swap ./b43.ko; then
		echo "LOI: khong nap duoc, dang tra lai driver cu."
		dmesg | tail -n 15
		uci -q revert wireless
		lsmod | grep -q '^b43 ' && rmmod b43
		insmod "$OLD"; wifi up
		exit 1
	fi
fi
iw dev | grep channel
ucode measure.uc
dmesg | grep -iE 'b43|bcma' | tail -n 5

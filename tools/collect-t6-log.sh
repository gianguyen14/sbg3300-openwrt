#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Thu log chỉ đọc cho T6/T7 trên Zyxel SBG3300-N000 (không ghi NAND/cấu hình).
# Chạy một lệnh từ máy tính qua SSH:
#   ssh root@192.168.1.1 'sh -s' < tools/collect-t6-log.sh
# Hoặc lưu ra tệp để dán vào reports/T6-HARDWARE.md:
#   ssh root@192.168.1.1 'sh -s' < tools/collect-t6-log.sh > t6-log.txt
set -u

redact() {
	sed -E \
		-e 's/([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}/<MAC>/g' \
		-e 's/fe80::[0-9a-fA-F:]+/fe80::<REDACTED>/g'
}

section() {
	printf '\n## %s\n\n' "$1"
}

printf '# SBG3300-N000 T6/T7 log (%s)\n' "$(date -u '+%Y-%m-%d %H:%M:%S UTC' 2>/dev/null || echo 'unknown-time')"

section "Phiên bản và hệ thống"
uname -a 2>/dev/null || :
[ -r /etc/openwrt_version ] && printf 'openwrt_version: %s\n' "$(cat /etc/openwrt_version)"
[ -r /etc/openwrt_release ] && cat /etc/openwrt_release
if command -v ubus >/dev/null 2>&1; then
	printf '\n--- ubus call system board ---\n'
	ubus call system board 2>/dev/null | redact || :
fi

section "Uptime và bộ nhớ"
uptime 2>/dev/null || :
if [ -r /proc/meminfo ]; then
	grep -E '^(MemTotal|MemFree|MemAvailable|Buffers|Cached):' /proc/meminfo 2>/dev/null || :
fi
if [ -r /proc/mtd ]; then
	printf '\n--- /proc/mtd ---\n'
	cat /proc/mtd
fi

section "Trạng thái cổng mạng"
if command -v ip >/dev/null 2>&1; then
	ip -o link show 2>/dev/null | redact || :
fi
printf '\n%-8s %-12s %-7s %-8s %-8s\n' "PORT" "OPERSTATE" "CARRIER" "SPEED" "DUPLEX"
for p in eth0 wan lan1 lan2 lan3 lan4 br-lan; do
	d="/sys/class/net/$p"
	[ -d "$d" ] || continue
	st="$(cat "$d/operstate" 2>/dev/null || echo '-')"
	ca="$(cat "$d/carrier" 2>/dev/null || echo '-')"
	sp="$(cat "$d/speed" 2>/dev/null || echo '-')"
	du="$(cat "$d/duplex" 2>/dev/null || echo '-')"
	printf '%-8s %-12s %-7s %-8s %-8s\n' "$p" "$st" "$ca" "$sp" "$du"
done
if command -v ethtool >/dev/null 2>&1; then
	for p in wan lan1 lan2 lan3 lan4; do
		[ -d "/sys/class/net/$p" ] || continue
		printf '\n--- ethtool %s ---\n' "$p"
		ethtool "$p" 2>/dev/null | grep -iE 'Speed:|Duplex:|Auto-negotiation:|Link detected:|Supported link|Advertised link' || :
	done
fi

section "Bộ đếm gói và lỗi của từng cổng"
for p in eth0 wan lan1 lan2 lan3 lan4; do
	s="/sys/class/net/$p/statistics"
	[ -d "$s" ] || continue
	printf '=== %s (sysfs) ===\n' "$p"
	printf '  rx_packets=%s tx_packets=%s rx_bytes=%s tx_bytes=%s\n' \
		"$(cat "$s/rx_packets" 2>/dev/null || echo '-')" \
		"$(cat "$s/tx_packets" 2>/dev/null || echo '-')" \
		"$(cat "$s/rx_bytes" 2>/dev/null || echo '-')" \
		"$(cat "$s/tx_bytes" 2>/dev/null || echo '-')"
	printf '  rx_errors=%s tx_errors=%s rx_dropped=%s tx_dropped=%s collisions=%s\n' \
		"$(cat "$s/rx_errors" 2>/dev/null || echo '-')" \
		"$(cat "$s/tx_errors" 2>/dev/null || echo '-')" \
		"$(cat "$s/rx_dropped" 2>/dev/null || echo '-')" \
		"$(cat "$s/tx_dropped" 2>/dev/null || echo '-')" \
		"$(cat "$s/collisions" 2>/dev/null || echo '-')"
	printf '  rx_crc_errors=%s rx_frame_errors=%s rx_fifo_errors=%s rx_missed_errors=%s rx_length_errors=%s\n' \
		"$(cat "$s/rx_crc_errors" 2>/dev/null || echo '-')" \
		"$(cat "$s/rx_frame_errors" 2>/dev/null || echo '-')" \
		"$(cat "$s/rx_fifo_errors" 2>/dev/null || echo '-')" \
		"$(cat "$s/rx_missed_errors" 2>/dev/null || echo '-')" \
		"$(cat "$s/rx_length_errors" 2>/dev/null || echo '-')"
	if command -v ethtool >/dev/null 2>&1; then
		es="$(ethtool -S "$p" 2>/dev/null || :)"
		if [ -n "$es" ]; then
			printf '=== %s (ethtool -S: bộ đếm lỗi / khác 0) ===\n' "$p"
			printf '%s\n' "$es" | grep -iE 'crc|fcs|err|drop|jabber|align|undersize|oversize|fragment|collision|pause|: [1-9][0-9]*$' || :
		fi
	fi
done

section "Wi-Fi (iw dev / station / survey)"
if command -v iw >/dev/null 2>&1; then
	printf '%s\n' '--- iw dev ---'
	iw dev 2>/dev/null | redact || :
	ifaces="$(iw dev 2>/dev/null | awk '$1 == "Interface" { print $2 }')"
	for iface in $ifaces; do
		printf '\n--- iw dev %s station dump ---\n' "$iface"
		iw dev "$iface" station dump 2>/dev/null | redact || :
		printf '\n--- iw dev %s survey dump ---\n' "$iface"
		iw dev "$iface" survey dump 2>/dev/null | redact || :
	done
else
	echo "(không tìm thấy lệnh iw)"
fi
if [ -r /proc/interrupts ]; then
	printf '\n--- /proc/interrupts (Wi-Fi) ---\n'
	grep -iE 'b43|bcma|wlan|mac80211' /proc/interrupts 2>/dev/null || :
fi

section "LED và USB"
if [ -d /sys/class/leds ]; then
	printf '%s\n' '--- LED ---'
	for led in /sys/class/leds/*; do
		[ -d "$led" ] || continue
		b="$(cat "$led/brightness" 2>/dev/null || echo '-')"
		t="$(tr ' ' '\n' < "$led/trigger" 2>/dev/null | grep '^\[' | head -n 1 || echo '-')"
		printf '%-32s brightness=%-4s trigger=%s\n' "${led##*/}" "$b" "$t"
	done
fi
if [ -d /sys/bus/usb/devices ]; then
	printf '\n--- USB ---\n'
	for u in /sys/bus/usb/devices/*; do
		[ -r "$u/idVendor" ] || continue
		printf '%-10s %s:%s speed=%s product=%s\n' \
			"${u##*/}" \
			"$(cat "$u/idVendor" 2>/dev/null || echo '-')" \
			"$(cat "$u/idProduct" 2>/dev/null || echo '-')" \
			"$(cat "$u/speed" 2>/dev/null || echo '-')" \
			"$(cat "$u/product" 2>/dev/null || echo '-')"
	done
fi

section "logread Wi-Fi"
if command -v logread >/dev/null 2>&1; then
	logread 2>/dev/null | grep -iE 'hostapd|b43|bcma|wpa|mac80211|cfg80211|wlan|phy0|netifd' | tail -n 150 | redact || :
else
	echo "(không tìm thấy lệnh logread)"
fi

section "dmesg (đã xóa MAC)"
dmesg 2>/dev/null | redact || :

printf '\n<!-- Hết log. Kiểm tra lại trước khi dán vào reports/T6-HARDWARE.md: không kèm mật khẩu, khóa SSH, NVRAM, hay IP công khai. -->\n'

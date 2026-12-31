#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Nạp tạm b43.ko có chức năng thu sóng thô, đo, rồi trả lại driver cũ.
# Chạy ngầm nên mất SSH hay Wi-Fi cũng không đứt; quá giờ thì tự khởi động lại.
#   sh try.sh        bắt đầu đo
#   sh try.sh xem    xem kết quả đang chạy, thoát khi đo xong
DIR=/tmp/radar
LOG=/tmp/radar.txt
STAGE=/root/radar-buoc.txt		# còn sau khi khởi động lại, để biết hỏng ở bước nào
OLD=/lib/modules/$(uname -r)/b43.ko
LIMIT=${LIMIT:-420}
WAIT=${WAIT:-40}

step() {
	echo "[buoc] $*"
	echo "$*" > "$STAGE"
	sync
}

finish() {
	echo "XONG: $*"
	rm -f "$STAGE"
	kill "$(cat "$DIR/canh.pid")" 2>/dev/null
	rm -f "$DIR/dang-chay"
	exit
}

wait_up() {
	for i in $(seq "$WAIT"); do
		iw dev | grep -q channel && return 0
		sleep 1
	done
	return 1
}

swap() {
	wifi down
	sleep 2
	if lsmod | grep -q '^b43 '; then
		rmmod b43 || return 1
	fi
	insmod "$1" || return 1
	sleep 2
	wifi up
	wait_up
}

restore() {
	step "tra driver cu"
	uci -q revert wireless
	swap "$OLD" && return 0
	step "driver cu khong len, khoi dong lai may"
	reboot
	exit 1
}

case "$1" in
xem)
	n=0
	while :; do
		lines=$(wc -l < "$LOG") || exit 1
		[ "$lines" -gt "$n" ] && sed -n "$((n + 1)),${lines}p" "$LOG"
		n=$lines
		grep -q '^XONG' "$LOG" && exit 0
		sleep 1
	done
	;;
canh)
	echo $$ > "$DIR/canh.pid"
	sleep "$LIMIT"
	echo "qua gio o buoc: $(cat "$STAGE")" > "$STAGE"
	sync
	reboot
	sleep 20
	reboot -f
	;;
chay)
	cd "$DIR" || exit 1
	trap '' HUP
	uci set wireless.radio0.channel="${CHANNEL:-6}"		# không commit
	step "nap driver thu, Wi-Fi mat khoang 20 giay"
	if ! swap ./b43.ko; then
		dmesg | tail -n 20
		restore
		finish "LOI, driver thu khong len, da ve driver cu"
	fi
	iw dev | grep channel
	step "do"
	ucode measure.uc
	dmesg | grep -iE 'b43|bcma' | tail -n 8
	echo "Do xong. 15 giay nua tra driver cu, Wi-Fi mat them khoang 20 giay."
	sleep "${GRACE:-15}"
	restore
	finish "da ve driver cu"
	;;
"")
	grep -q SBG3300 /tmp/sysinfo/model || { echo "LOI: may nay khong phai SBG3300."; exit 1; }
	[ "$(uname -r)" = 6.18.54 ] || { echo "LOI: kernel $(uname -r), can 6.18.54."; exit 1; }
	# bản thử trước để lại đúng một thay đổi này nếu bị đứt giữa chừng
	[ "$(uci -q changes wireless)" = "wireless.radio0.channel='6'" ] && uci -q revert wireless
	[ -z "$(uci -q changes wireless)" ] || { echo "LOI: Wi-Fi dang co thay doi chua luu."; exit 1; }
	[ -e "$DIR/dang-chay" ] && { echo "Dang chay roi."; exit 0; }
	touch "$DIR/dang-chay"
	[ -e "$STAGE" ] && echo "Lan truoc dung o buoc: $(cat "$STAGE")" > "$LOG" || : > "$LOG"
	for job in canh chay; do
		setsid sh "$DIR/try.sh" $job >> "$LOG" 2>&1 < /dev/null &
	done
	echo "Da chay ngam."
	;;
esac

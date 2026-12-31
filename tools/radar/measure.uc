// SPDX-License-Identifier: GPL-2.0-or-later
// Đo thử sóng thô hai ăng-ten của SBG3300. In số liệu thống kê, không in nội dung gói tin.
// ucode measure.uc [file samples] [giây mỗi lượt]
'use strict';
import { open, writefile, glob, stdout } from "fs";

const FILE = ARGV[0] ?? glob("/sys/bus/bcma/devices/*/samples")[0];
const SECONDS = +(ARGV[1] ?? 12);
const READY = +(ARGV[2] ?? 45);		// chờ máy tính nối lại Wi-Fi
if (!FILE) {
	print("LOI: driver nay chua co chuc nang thu song.\n");
	exit(1);
}

function now() {
	let t = clock(true);
	return t[0] * 10 + t[1] / 100000000;		// phần mười giây
}

function setup(trigger, pre, post) {
	return writefile(FILE, `${trigger} 1 ${pre} ${post} 100000`) != null;
}

function take(words) {
	let f = open(FILE, "r"), d = f?.read(words * 4);
	f?.close();
	return length(d) == words * 4 ? d : null;
}

function s8(d, i) {
	let v = ord(d, i);
	return v > 127 ? v - 256 : v;
}

// Tổng tích từng cặp trong 4 byte của mỗi mẫu: đủ để tính công suất từng ăng-ten và
// độ lệch pha giữa hai ăng-ten, dù chưa biết byte nào là I, Q của ăng-ten nào.
function products(d, from, n) {
	let s = [ 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 ];
	for (let i = from * 4, end = (from + n) * 4; i < end; i += 4) {
		let a = s8(d, i), b = s8(d, i + 1), c = s8(d, i + 2), e = s8(d, i + 3);
		s[0] += a * a; s[1] += a * b; s[2] += a * c; s[3] += a * e;
		s[4] += b * b; s[5] += b * c; s[6] += b * e;
		s[7] += c * c; s[8] += c * e; s[9] += e * e;
	}
	return join(" ", map(s, (v) => `${int(v * 10 / n)}`));
}

function envelope(d, words) {
	let out = [], step = int(words / 16);
	for (let k = 0; k < 16; k++) {
		let p = 0;
		for (let i = k * step * 4, end = i + 256; i < end; i++) {
			let v = s8(d, i);
			p += v * v;
		}
		push(out, int(p / 64));
	}
	return join(" ", out);
}

// thử từng kiểu kích hoạt: 0 ngay lập tức, 4 vừa nhận xong một gói tốt, 1 vừa thấy sóng
let best = null;
for (let trigger in [ 0, 4, 1 ]) {
	let words = 40 * 101, good = 0;
	setup(trigger, trigger ? 100 : 0, trigger ? 1 : 101);
	for (let i = 0; i < 4; i++) {
		let t = now(), d = take(words);
		printf("T%d %s %dms", trigger, d ? "ok" : "khong", (now() - t) * 100);
		if (d) {
			good++;
			printf(" | %s", envelope(d, words));
			if (i == 0)
				printf(" | %s", hexenc(substr(d, 1600, 64)));
		}
		print("\n");
	}
	if (trigger && good > 1 && best == null)
		best = trigger;
}
best ??= 0;
printf("DUNG %d\n", best);
setup(best, best ? 100 : 0, best ? 1 : 101);

printf("Bat dau sau %d giay, doi o cho dung yen.\n", READY);
stdout.flush();
system(`sleep ${READY}`);

for (let name in [ "1 DUNG YEN", "2 DI TU TRAI SANG PHAI, ROI NGUOC LAI", "3 DUNG YEN", "4 DI TU TRAI SANG PHAI, ROI NGUOC LAI" ]) {
	printf("== %s (%d giay)\n", name, SECONDS);
	stdout.flush();
	system("sleep 3");
	let start = now(), rows = 0, lost = 0;
	while (now() - start < SECONDS * 10 && rows < 45) {
		let t = now() - start, d = take(4040);
		if (d) {
			printf("%d %s\n", t, products(d, 800, 600));
			rows++;
		} else {
			lost++;
		}
		system("sleep 0.15 2>/dev/null || usleep 150000 2>/dev/null || sleep 1");
	}
	printf("-- %d mau, hong %d\n", rows, lost);
	while (now() - start < SECONDS * 10)
		system("sleep 1");
}

# SPDX-License-Identifier: GPL-2.0-or-later
"""T4: phần mềm của bản build chạy thật trong QEMU."""
import glob
import struct
import json
import os
import tempfile

from .framework import Row, check, mutant
from .vm import Vm, make_disk, probe

GET = b"GET /cgi-bin/luci/ HTTP/1.0\r\nHost: 192.168.1.1\r\n\r\n"
NEED = ["rootfs", "malta_kernel", "malta_rootfs", "qemu", "sysupgrade"]


def session(x):
    """Một máy ảo dùng chung cho cả nhóm T4."""
    if x.vmbox.get("vm") is None:
        work = x.vmbox["tmp"] = tempfile.TemporaryDirectory(prefix="t4-", dir=x.workdir)
        x.vmbox["disk"] = make_disk(x.rootfs, x.malta_rootfs, work.name,
                                    {x.sysupgrade: "root/up.bin"})
        x.vmbox["vm"] = Vm(x.qemu, x.malta_kernel, x.vmbox["disk"]).start()
        # LAN có IP trước khi tường lửa nạp lại ~2 giây, nên đợi boot xong hẳn
        if not x.vmbox["vm"].wait(
                "logread | grep -q 'init complete' && ip -4 addr show wan | grep -q 10.0.3.15 && "
                "nft list ruleset | grep -q 'br-lan.*jump input_lan' && "
                "pidof uhttpd && pidof dropbear"):
            raise RuntimeError("boot không xong")
    return x.vmbox["vm"]


@check("T4", "T4.1", "Boot tới shell; mạng mặc định đúng cổng của máy", "E4, bảng board", NEED)
def t4_boot(x):
    v = session(x)
    b = json.loads(v.sh("cat /etc/board.json")[1])
    net = b["network"]
    got = (b["model"]["id"], net["lan"]["ports"], net["wan"]["device"])
    want = ("zyxel,sbg3300-n000", ["lan1", "lan2", "lan3", "lan4"], getattr(x, "want_wan", "wan"))
    return Row("cổng ngoài 1–4 là LAN, cổng trong 3 là WAN", want, got, got == want)


@mutant(t4_boot, "WAN đặt nhầm cổng")
def _(x):
    x.want_wan = "lan1"


@check("T4", "T4.2", "LuCI và SSH mở ở LAN, bị tường lửa chặn ở WAN", "yêu cầu an toàn", NEED)
def t4_net(x):
    v = session(x)
    if getattr(x, "open_wan", False):
        v.sh("nft insert rule inet fw4 input iifname wan accept")
    try:
        ping = v.sh("ping -c1 -W3 10.0.3.2")[0] == 0     # chứng tỏ đường WAN sống
        r = {"lan80": probe(v.lan[80], GET), "lan22": probe(v.lan[22]),
             "wan80": probe(v.wan[80], GET), "wan22": probe(v.wan[22])}
    finally:
        if getattr(x, "open_wan", False):
            v.sh("fw4 reload")
    ok = ping and b"luci_username" in (r["lan80"] or b"") and b"SSH-2.0" in (r["lan22"] or b"") \
        and r["wan80"] is None and r["wan22"] is None
    return Row("không so với bản gốc", "LAN mở, WAN chặn",
               {k: (p[:20] if p else None) for k, p in r.items()} |
               {"trang đăng nhập": b"luci_username" in (r["lan80"] or b""), "WAN sống": ping}, ok)


@mutant(t4_net, "mở WAN cho SSH mật khẩu trống")
def _(x):
    x.open_wan = True


@check("T4", "T4.3", "sysupgrade nhận đúng ảnh, từ chối ảnh lạ và ảnh hỏng", "E9", NEED)
def t4_up(x):
    v = session(x)
    good = v.sh("sysupgrade -T /root/up.bin")[0]
    v.sh("cp /root/up.bin /tmp/b.bin; dd if=/dev/zero of=/tmp/b.bin bs=1k count=1 "
         "seek=900 conv=notrunc 2>/dev/null")
    v.sh("echo other,board > /tmp/sysinfo/board_name")
    other = v.sh("sysupgrade -T /root/up.bin")[0]
    v.sh("echo zyxel,sbg3300-n000 > /tmp/sysinfo/board_name")
    junk = v.sh("head -c 100000 /dev/zero > /tmp/z.bin; sysupgrade -T /tmp/z.bin")[0]
    if getattr(x, "accept_all", False):
        other = junk = 0
    return Row("tên máy trong metadata", "nhận / từ chối / từ chối",
               (good, other, junk), good == 0 and other != 0 and junk != 0)


@mutant(t4_up, "bỏ kiểm tra tên máy")
def _(x):
    x.accept_all = True


@check("T4", "T4.4", "Cấu hình còn nguyên sau khi khởi động lại", "yêu cầu dùng thật", NEED)
def t4_keep(x):
    v = session(x)
    v.sh("uci set system.@system[0].hostname=GiuLai; uci commit system; sync")
    if getattr(x, "forget", False):
        v.sh("uci set system.@system[0].hostname=OpenWrt; uci commit system; sync")
    v.sh("mount -o remount,ro / ; sync")
    v.stop()
    x.vmbox["vm"] = v = Vm(x.qemu, x.malta_kernel, x.vmbox["disk"]).start()
    got = v.sh("uci get system.@system[0].hostname")[1].split("\n")[0]
    return Row("không so với bản gốc", "GiuLai", got, got == "GiuLai")


@mutant(t4_keep, "không lưu cấu hình")
def _(x):
    x.forget = True


# lõi 802.11 rev 22 (dmesg máy thật) → tên file b43 nạp (main.c) ↔ mảng trong wl.ko gốc
FW22 = {"ucode22_mimo.fw": "d11ucode22_mimo", "n0initvals22.fw": "d11n0initvals22",
        "n0bsinitvals22.fw": "d11n0bsinitvals22"}
DRIVERS = {"b43.ko", "bcma.ko", "mac80211.ko", "cfg80211.ko", "bcm6362-sprom.bin", "leds-bcm6328.ko"}


def decode_fw(name, data):
    """Đọc file b43 như main.c: trả về dạng mảng trong wl.ko (big-endian)."""
    kind, ver, size = data[0:1], data[1], struct.unpack_from(">I", data, 4)[0]
    body = data[8:]
    if ver != 1:
        raise ValueError(f"{name}: header ver {ver}")
    if name.startswith("ucode"):
        if kind != b"u" or size != len(body):
            raise ValueError(f"{name}: header sai")
        return body
    if kind != b"i":
        raise ValueError(f"{name}: header sai")
    out, i = b"", 0
    for _ in range(size):
        (os_,) = struct.unpack_from(">H", body, i)
        if os_ & 0x8000:
            out += struct.pack(">HHI", os_ & 0x7FFF, 4, struct.unpack_from(">I", body, i + 2)[0])
            i += 6
        else:
            out += struct.pack(">HHI", os_, 2, struct.unpack_from(">H", body, i + 2)[0])
            i += 4
    if i != len(body):
        raise ValueError(f"{name}: thừa {len(body) - i} byte")
    return out


def stock_fw(stock, sym):
    """Mảng trong wl.ko gốc; initvals cắt ở mục kết thúc addr 0xffff."""
    from .kmod import Elf
    from .wifi import WL
    e = Elf(stock.file(WL))
    _, val, size, _, shn = e.sym(sym)
    d = e.d[e.sh[shn][4] + val:][:size]
    if "initvals" in sym:
        end = next(i for i in range(0, len(d), 8) if d[i:i + 2] == b"\xff\xff")
        d = d[:end]
    return d


@check("T4", "T4.5", "Rootfs có driver Wi-Fi, SROM và firmware b43 lõi rev 22 trùng mảng trong wl.ko gốc",
       "E11, wl.ko gốc", ["rootfs"])
def t4_wifi(x):
    if getattr(x, "fake", None) is not None:
        names, fw = x.fake
    else:
        names = {os.path.basename(p) for p in glob.glob(x.rootfs + "/lib/**", recursive=True)}
        fw = {}
        for f in FW22:
            p = os.path.join(x.rootfs, "lib/firmware/b43", f)
            if os.path.exists(p):
                with open(p, "rb") as h:
                    fw[f] = h.read()
    miss = sorted(DRIVERS - names) + sorted(set(FW22) - set(fw))
    sizes, bad = {}, []
    for f, sym in FW22.items():
        want = stock_fw(x.stock, sym)
        sizes[sym] = len(want)
        if f in fw and decode_fw(f, fw[f]) != want:
            bad.append(f)
    return Row("wl.ko: " + ", ".join(f"{k} {v} B" for k, v in sizes.items()), "đủ, trùng",
               f"thiếu {miss or 'không'}, khác {bad or 'không'}",
               not miss and not bad and all(sizes.values()))


@mutant(t4_wifi, "thiếu bcma.ko")
def _(x):
    x.fake = (DRIVERS - {"bcma.ko"}, _fw_ok(x))


@mutant(t4_wifi, "ucode rev 22 là chỗ trống như gói broadcom-wl 5.100.138")
def _(x):
    fw = _fw_ok(x)
    fw["ucode22_mimo.fw"] = b"u\x01\0\0\0\0\0\x04\0\0\0\0"
    x.fake = (DRIVERS, fw)


@mutant(t4_wifi, "một initval sai")
def _(x):
    fw = _fw_ok(x)
    d = bytearray(fw["n0initvals22.fw"])
    d[11] ^= 1
    fw["n0initvals22.fw"] = bytes(d)
    x.fake = (DRIVERS, fw)


def _fw_ok(x):
    with_files = {}
    for f in FW22:
        with open(os.path.join(x.rootfs, "lib/firmware/b43", f), "rb") as h:
            with_files[f] = h.read()
    return with_files

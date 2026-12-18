# SPDX-License-Identifier: GPL-2.0-or-later
"""T4: phần mềm của bản build chạy thật trong QEMU."""
import glob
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


@check("T4", "T4.5", "Rootfs có đủ driver Wi-Fi, firmware b43 cho lõi rev 22 và SROM", "E11, wl.ko gốc",
       ["rootfs"])
def t4_wifi(x):
    from .kmod import Elf
    from .wifi import WL
    syms = {s[0] for s in Elf(x.stock.file(WL)).syms}
    stock = sorted(v for v in FW22.values() if v in syms)
    names = getattr(x, "fake", None) or \
        {os.path.relpath(p, x.rootfs) for p in glob.glob(x.rootfs + "/lib/**", recursive=True)}
    base = {os.path.basename(n) for n in names}
    fw = {os.path.basename(n) for n in names if "/b43/" in n}
    need = {"b43.ko", "bcma.ko", "mac80211.ko", "cfg80211.ko", "bcm6362-sprom.bin",
            "leds-bcm6328.ko"}
    miss = sorted(need - base) + sorted(set(FW22) - fw)
    return Row("chip 435f, SROM rev 8; wl.ko: " + ", ".join(stock), "đủ",
               f"thiếu {miss or 'không'}, {len(fw)} file b43",
               not miss and len(stock) == len(FW22))


@mutant(t4_wifi, "thiếu bcma.ko")
def _(x):
    x.fake = {"lib/b43.ko", *(f"lib/firmware/b43/{f}" for f in FW22)}


@mutant(t4_wifi, "thiếu ucode cho lõi rev 22")
def _(x):
    x.fake = {f"lib/{n}" for n in ("b43.ko", "bcma.ko", "mac80211.ko", "cfg80211.ko",
                                   "firmware/bcm6362-sprom.bin", "leds-bcm6328.ko")} | \
        {"lib/firmware/b43/ucode16_mimo.fw", "lib/firmware/b43/n0initvals22.fw",
         "lib/firmware/b43/n0bsinitvals22.fw"}

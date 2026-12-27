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


def booted(v):
    # LAN có IP trước khi tường lửa nạp lại ~2 giây, nên đợi boot xong hẳn
    if not v.wait("logread | grep -q 'init complete' && ip -4 addr show wan | grep -q 10.0.3.15 && "
                  "nft list ruleset | grep -q 'br-lan.*jump input_lan' && "
                  "pidof uhttpd && pidof dropbear"):
        raise RuntimeError("boot không xong")


def session(x):
    """Một máy ảo dùng chung cho cả nhóm T4."""
    if x.vmbox.get("vm") is None:
        work = x.vmbox["tmp"] = tempfile.TemporaryDirectory(prefix="t4-", dir=x.workdir)
        x.vmbox["disk"] = make_disk(x.rootfs, x.malta_rootfs, work.name,
                                    {x.sysupgrade: "root/up.bin"})
        x.vmbox["vm"] = Vm(x.qemu, x.malta_kernel, x.vmbox["disk"]).start()
        booted(x.vmbox["vm"])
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


def rpc(port, sid, obj, method, args):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "call", "params": [sid, obj, method, args]}).encode()
    r = probe(port, b"POST /ubus HTTP/1.0\r\nHost: 192.168.1.1\r\nContent-Type: application/json\r\n"
              b"Content-Length: %d\r\n\r\n" % len(body) + body, 40)
    r = json.loads(r.split(b"\r\n\r\n", 1)[1])
    return r["result"] if "result" in r else [r["error"]["code"]]     # -32002: không có quyền


@check("T4", "T4.6", "Mất Internet ở WAN thì sang iPhone, có lại thì về; trang LuCI đọc được", "yêu cầu dùng thật", NEED)
def t4_failover(x):
    """Chỉ giả hai thứ: card mạng của iPhone (một bridge rỗng) và kết quả ping ra Internet."""
    v = session(x)
    booted(v)
    v.sh("mv /bin/ping /bin/ping.real; printf '#!/bin/sh\\ncase \"$*\" in *\"-I wan \"*) [ -e /tmp/wan_ok ];; "
         "*\"-I eth1 \"*|*\"-I br-lan \"*) :;; *) exec /bin/ping.real \"$@\";; esac\\n' > /bin/ping; chmod +x /bin/ping; "
         ": > /tmp/wan_ok; ip link add eth1 type bridge; ip link set eth1 up")
    v.sh("; ".join(f"uci set network.iphone.{k}" for k in (
        "proto=static", "ipaddr=172.20.10.2/28", "gateway=172.20.10.1", "force_link=1")))
    if getattr(x, "no_phone", False):
        v.sh("uci delete network.iphone")
    v.sh("mv /bin/uclient-fetch /bin/uf.real; printf '#!/bin/sh\\n[ -e /tmp/web_ok ] && echo Redirected to / on 1.0.0.1\\n' > /bin/uclient-fetch; "
         "chmod +x /bin/uclient-fetch")
    v.sh("uci commit network; ubus call network reload; /etc/init.d/failover restart")
    v.sh("ip route add default via 10.0.3.2 dev wan metric 10")     # mạng ảo không cấp gateway
    first = "ip route get 9.9.9.9 | grep -q 'dev %s'"
    got = {}
    try:
        got["có mạng: wan"] = v.wait("[ ! -e /tmp/failover/down ] && " + first % "wan", 60)
        v.sh("logread -e failover > /tmp/fo0; : > /tmp/web_ok; rm /tmp/wan_ok; sleep 14")
        got["chặn ping, web còn: không báo"] = v.sh("[ ! -e /tmp/failover/down ]")[0] == 0
        v.sh(": > /tmp/wan_ok; ip route del default dev wan; ip route add default via 192.168.1.2 dev br-lan; "
             "rm /tmp/web_ok; sleep 14")
        got["mạng vào từ LAN: không báo"] = v.sh("[ ! -e /tmp/failover/down ]")[0] == 0
        v.sh("ip route del default dev br-lan; ip route add default via 10.0.3.2 dev wan metric 10; sleep 4; rm /tmp/wan_ok")
        got["mất: iPhone"] = v.wait("[ -e /tmp/failover/iphone ] && " + first % "eth1", 60)
        sid = rpc(v.lan[80], "0" * 32, "session", "login", {"username": "root", "password": ""})[1]["ubus_rpc_session"]
        run = {"command": "/usr/sbin/failover-agent", "params": ["status"]}
        st = json.loads(rpc(v.lan[80], sid, "file", "exec", run)[1]["stdout"])
        got["LuCI"] = st["enabled"] and st["down"] and st["on_iphone"] and st["phone"]
        got["chưa đăng nhập thì chặn"] = rpc(v.lan[80], "0" * 32, "file", "exec", run)[0] != 0
        page = probe(v.lan[80], b"GET /luci-static/resources/view/failover.js HTTP/1.0\r\n\r\n") or b""
        got["trang"] = b"telegram_token" in page
        v.sh(": > /tmp/wan_ok")
        got["có lại: wan"] = v.wait("[ ! -e /tmp/failover/down ] && " + first % "wan", 60)
        got["usbmuxd tắt khi không có iPhone"] = v.sh("pidof usbmuxd")[0] != 0
        got["agent tắt khi chưa có key"] = v.sh("pgrep -f 'failover-agent serve'")[0] != 0
        # LuCI bỏ giá trị mặc định khỏi file, nên provider có thể trống
        v.sh("uci delete failover.main.provider; uci set failover.main.custom_model=x; uci set failover.main.base_url=http://127.0.0.1:9; "
             "uci commit failover; /etc/init.d/failover restart; sleep 2")
        # SSH vào chính nó để đóng vai một router khác
        v.sh("mv /bin/ping.real /bin/ping; failover-agent key; dropbearkey -y -f /etc/dropbear/id_failover | grep ^ssh- >> /etc/dropbear/authorized_keys; "
             "uci add_list failover.main.device='H196A-1=192.168.1.1'; uci add_list failover.main.device='H196A-2=192.168.1.77'; uci commit failover")
        got["router khác"] = "vào được|không vào được: không thấy 192.168.1.77 trong mạng" in v.sh(
            "failover-agent check | jsonfilter -e '@.devices[\"H196A-1\"]' -e '@.devices[\"H196A-2\"]' | tr '\\n' '|'")[1]
        v.sh("printf '#!/bin/sh\\necho \"$@\" >> /tmp/urls\\nexit 4\\n' > /bin/uclient-fetch; failover-agent check")
        got["provider trống: dùng API tự chọn"] = v.sh("pgrep -f 'failover-agent serve'")[0] == 0 \
            and v.sh("grep -q 127.0.0.1:9/chat /tmp/urls && ! grep -q anthropic /tmp/urls")[0] == 0
    finally:
        v.sh("[ ! -e /bin/ping.real ] || mv /bin/ping.real /bin/ping; mv /bin/uf.real /bin/uclient-fetch; rm -f /tmp/web_ok; ip link del eth1; ip route del default dev wan; rm -f /tmp/wan_ok")
    return Row("không so với bản gốc", "đúng cả", got, all(got.values()))


@mutant(t4_failover, "không có mạng iPhone")
def _(x):
    x.no_phone = True

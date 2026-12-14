# SPDX-License-Identifier: GPL-2.0-or-later
"""Chạy rootfs của bản build trong QEMU Malta (MIPS big-endian).

Chỉ phần người dùng là của bản build; kernel và module lấy từ bản Malta chính
thức của OpenWrt. Mạng là slirp, chỉ mở cổng trên 127.0.0.1.
"""
import os
import re
import shutil
import socket
import subprocess
import tarfile
import time

BOARD = "zyxel,sbg3300-n000"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_disk(rootfs, malta_tar, work, extra=None):
    root, disk = os.path.join(work, "root"), os.path.join(work, "disk.img")
    shutil.rmtree(root, ignore_errors=True)
    shutil.copytree(rootfs, root, symlinks=True)
    with tarfile.open(malta_tar) as t:
        for m in t.getmembers():
            n = m.name.lstrip("./")
            if n.startswith("lib/modules/") or n.startswith("etc/modules.d/"):
                p = os.path.join(root, n)
                if m.isdir():
                    os.makedirs(p, exist_ok=True)
                elif m.isfile():
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    if os.path.lexists(p):
                        os.unlink(p)
                    with open(p, "wb") as f:
                        f.write(t.extractfile(m).read())

    def put(path, text, mode=0o755):
        p = os.path.join(root, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
        os.chmod(p, mode)
    put("lib/preinit/01_vm_board", "vm_board() { mkdir -p /tmp/sysinfo; "
        f"echo {BOARD} > /tmp/sysinfo/board_name; echo SBG3300 > /tmp/sysinfo/model; }}\n"
        "boot_hook_add preinit_main vm_board\n")
    put("etc/init.d/vmnic", "#!/bin/sh /etc/rc.common\nSTART=11\nstart() {\n"
        " ip link set eth0 down; ip link set eth0 name lan1\n"
        " ip link set eth1 down; ip link set eth1 name wan\n}\n")
    os.makedirs(os.path.join(root, "etc/rc.d"), exist_ok=True)
    link = os.path.join(root, "etc/rc.d/S11vmnic")
    if not os.path.lexists(link):
        os.symlink("../init.d/vmnic", link)
    for src, dst in (extra or {}).items():
        shutil.copy(src, os.path.join(root, dst))
    with open(disk, "wb") as f:
        f.truncate(256 << 20)
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-O", "^metadata_csum,^orphan_file",
                    "-E", "root_owner=0:0", "-d", root, disk], check=True)
    return disk


class Vm:
    def __init__(self, qemu, kernel, disk):
        self.lan = {22: free_port(), 80: free_port()}
        self.wan = {22: free_port(), 80: free_port()}
        fl = "".join(f",hostfwd=tcp:127.0.0.1:{h}-192.168.1.1:{g}" for g, h in self.lan.items())
        fw = "".join(f",hostfwd=tcp:127.0.0.1:{h}-10.0.3.15:{g}" for g, h in self.wan.items())
        self.p = subprocess.Popen(
            ["nice", "-n", "10", qemu, "-M", "malta", "-cpu", "24Kf", "-m", "128", "-nographic",
             "-no-reboot", "-kernel", kernel, "-append",
             "root=/dev/sda rootwait rw console=ttyS0",
             "-drive", f"file={disk},format=raw,index=0,media=disk",
             "-nodefaults", "-serial", "mon:stdio",
             "-netdev", "user,id=l,restrict=on,net=192.168.1.0/24,host=192.168.1.2" + fl,
             "-device", "pcnet,netdev=l,romfile=",
             "-netdev", "user,id=w,restrict=on,net=10.0.3.0/24,dhcpstart=10.0.3.15" + fw,
             "-device", "pcnet,netdev=w,romfile="],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        os.set_blocking(self.p.stdout.fileno(), False)
        self.log = ""

    def pump(self, until, timeout):
        end, start = time.time() + timeout, len(self.log)
        while time.time() < end:
            d = self.p.stdout.read()
            if d:
                self.log += d.decode("utf-8", "replace")
                m = re.search(until, self.log[start:], re.S)
                if m:
                    return m
            elif self.p.poll() is not None:
                break
            else:
                time.sleep(0.1)
        raise TimeoutError(f"không thấy {until!r}; cuối log: {self.log[-400:]!r}")

    def start(self):
        self.pump(r"Please press Enter", 240)
        self.p.stdin.write(b"\n")
        self.p.stdin.flush()
        self.pump(r"root@[^#]*#", 60)
        self.sh("dmesg -n 1")
        return self

    def sh(self, cmd, timeout=90):
        n = time.monotonic_ns()         # hai dấu bị cắt đôi để không khớp phần dội lại
        self.p.stdin.write(f"echo B''{n}; {cmd}; echo E''{n}:$?\n".encode())
        self.p.stdin.flush()
        m = self.pump(rf"B{n}\r?\n(.*?)E{n}:(\d+)", timeout)
        return int(m.group(2)), m.group(1).replace("\r", "").strip()

    def wait(self, cmd, timeout=150):
        end = time.time() + timeout
        while time.time() < end:
            if self.sh(cmd)[0] == 0:
                return True
            time.sleep(3)
        return False

    def stop(self):
        self.p.kill()
        self.p.wait()


def probe(port, send=b"", timeout=20):
    """Dịch vụ trả lời gì (HTTP: đọc tới hết), hoặc None nếu bị chặn."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout) as s:
            s.settimeout(timeout)
            if not send:
                return s.recv(4096) or None
            s.sendall(send)
            out = b""
            while d := s.recv(4096):
                out += d
            return out or None
    except OSError:
        return None

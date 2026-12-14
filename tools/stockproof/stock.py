# SPDX-License-Identifier: GPL-2.0-or-later
"""Đọc firmware gốc V1.01(AADY.9)C0: tag, JFFS2, kernel, cferam.

Không phân phối lại nội dung nào; mọi thứ được giải nén trong bộ nhớ từ bản
người dùng tự cung cấp.
"""
import hashlib
import lzma
import os
import struct
import sys
import zlib
from functools import cached_property

STOCK_SHA256 = "3b994309aec554c858d8129c17ff1966b11ec33cb9f3e77914bcf211f0310b79"
PAYLOAD_OFF = 0x20000
TAG_LEN = 256
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_STOCK = os.path.join(ROOT, "V1.01(AADY.9)C0.bin")


def bcm_crc(data, seed=0xFFFFFFFF):
    """CRC32 kiểu Broadcom: seed 0xffffffff, không XOR cuối."""
    return zlib.crc32(data, seed ^ 0xFFFFFFFF) ^ 0xFFFFFFFF


def jffs2_crc(data):
    """crc32_le(0, data) như JFFS2 dùng trên flash."""
    return zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def lzma_raw(data, size=None):
    """Giải nén luồng LZMA kiểu CFE: 5 byte thuộc tính rồi tới dữ liệu.

    Stock có thêm 8 byte độ dài (định dạng .lzma chuẩn).
    """
    return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(data)


class Jffs2:
    """Bộ đọc JFFS2 big-endian tối giản, kiểm CRC từng node."""

    def __init__(self, img):
        self.img = img
        self.dirents, self.inodes = {}, {}
        self.nodes = self.bad = 0
        o, n = 0, len(img)
        while o + 12 <= n:
            if img[o] != 0x19 or img[o + 1] != 0x85:
                o += 4
                continue
            ntype, tot, hcrc = struct.unpack_from(">HII", img, o + 2)
            if tot < 12 or o + tot > n or jffs2_crc(img[o:o + 8]) != hcrc:
                o += 4
                continue
            self.nodes += 1
            if ntype == 0xE001:
                pino, ver, ino = struct.unpack_from(">III", img, o + 12)
                ns = img[o + 28]
                ncrc, namecrc = struct.unpack_from(">II", img, o + 32)
                name = img[o + 40:o + 40 + ns]
                if jffs2_crc(img[o:o + 32]) != ncrc or jffs2_crc(name) != namecrc:
                    self.bad += 1
                key = (pino, name.decode("latin1"))
                if ver >= self.dirents.get(key, (-1,))[0]:
                    self.dirents[key] = (ver, ino, o)
            elif ntype == 0xE002:
                ino, ver = struct.unpack_from(">II", img, o + 12)
                isize, = struct.unpack_from(">I", img, o + 28)
                off, csize, dsize = struct.unpack_from(">III", img, o + 44)
                dcrc, ncrc = struct.unpack_from(">II", img, o + 60)
                raw = img[o + 68:o + 68 + csize]
                if jffs2_crc(img[o:o + 60]) != ncrc or jffs2_crc(raw) != dcrc:
                    self.bad += 1
                self.inodes.setdefault(ino, []).append(
                    (ver, isize, off, dsize, img[o + 56], raw))
            o += (tot + 3) & ~3

    def read_ino(self, ino):
        buf = bytearray()
        for _, isize, off, dsize, comp, raw in sorted(
                self.inodes.get(ino, []), key=lambda x: x[0]):
            if comp == 0:
                data = raw[:dsize]
            elif comp == 1:
                data = bytes(dsize)
            elif comp == 6:
                data = zlib.decompress(raw)
            else:
                raise ValueError(f"JFFS2 nén kiểu {comp} chưa hỗ trợ (inode {ino})")
            if len(buf) < off + dsize:
                buf.extend(bytes(off + dsize - len(buf)))
            buf[off:off + dsize] = data
            del buf[isize:]
        return bytes(buf)

    def read(self, path):
        ino = 1
        for part in path.strip("/").split("/"):
            ino = self.dirents[(ino, part)][1]
        return self.read_ino(ino)

    def names(self, pino=1):
        return sorted(n for (p, n), (_, ino, _) in self.dirents.items()
                      if p == pino and ino)


class Stock:
    def __init__(self, path=None):
        self.path = path or os.environ.get("SBG3300_STOCK") or DEFAULT_STOCK
        with open(self.path, "rb") as f:
            self.data = f.read()
        self.sha256 = sha256(self.data)
        if self.sha256 != STOCK_SHA256:
            raise ValueError(f"Không phải firmware gốc V1.01(AADY.9)C0: {self.sha256}")

    @cached_property
    def tag(self):
        d = self.data
        s = lambda o, n: d[o:o + n].split(b"\0", 1)[0].decode("latin1")
        return {
            "version": s(0, 4), "sig1": s(4, 20), "sig2": s(24, 14),
            "chip": s(38, 6), "board": s(44, 16), "total": int(s(62, 10)),
            "rootfs_addr": int(s(94, 12)), "rootfs_len": int(s(106, 10)),
            "image_crc": struct.unpack_from(">I", d, 216)[0],
            "header_crc": struct.unpack_from(">I", d, 236)[0],
        }

    @cached_property
    def payload(self):
        return self.data[PAYLOAD_OFF:PAYLOAD_OFF + self.tag["total"]]

    @property
    def trailer(self):
        return self.data[PAYLOAD_OFF + self.tag["total"]:]

    @cached_property
    def fs(self):
        return Jffs2(self.payload)

    @cached_property
    def cferam(self):
        return self.fs.read("cferam.000")

    @cached_property
    def vmlinux_lz(self):
        return self.fs.read("vmlinux.lz")

    @cached_property
    def vmlinux(self):
        """(địa chỉ nạp, entry, kernel đã giải nén)."""
        load, entry, n = struct.unpack_from(">III", self.vmlinux_lz)
        return load, entry, lzma_raw(self.vmlinux_lz[12:12 + n])

    def file(self, path):
        return self.fs.read(path)


if __name__ == "__main__":
    s = Stock(sys.argv[1] if len(sys.argv) > 1 else None)
    print(s.tag)
    for p in ("cferam.000", "vmlinux.lz", "lib/modules/2.6.30/extra/bcm_enet.ko",
              "lib/modules/2.6.30/extra/wl.ko", "etc/wlan/bcm6362_map.bin"):
        print(sha256(s.file(p)), p)
    print("JFFS2", s.fs.nodes, "node,", s.fs.bad, "lỗi CRC")

# SPDX-License-Identifier: GPL-2.0-or-later
"""Đọc DTB tối giản."""
import struct


class Fdt:
    def __init__(self, data):
        h = struct.unpack_from(">10I", data)
        if h[0] != 0xD00DFEED or h[1] > len(data):
            raise ValueError("không phải DTB")
        names = data[h[3]:h[3] + h[8]]
        self.nodes, self.handle, stack, p = {}, {}, [], h[2]
        while True:
            t, = struct.unpack_from(">I", data, p)
            p += 4
            if t == 1:
                e = data.index(b"\0", p)
                stack.append((stack[-1].rstrip("/") + "/" if stack else "/")
                             + data[p:e].decode())
                self.nodes[stack[-1]] = {}
                p = (e + 4) & ~3
            elif t == 2:
                stack.pop()
            elif t == 3:
                n, o = struct.unpack_from(">II", data, p)
                name = names[o:names.index(b"\0", o)].decode()
                self.nodes[stack[-1]][name] = data[p + 8:p + 8 + n]
                if name == "phandle":
                    self.handle[struct.unpack_from(">I", data, p + 8)[0]] = stack[-1]
                p = (p + 8 + n + 3) & ~3
            elif t == 9:
                return

    def cells(self, path, name):
        d = self.nodes[path][name]
        return struct.unpack(f">{len(d) // 4}I", d)

    def text(self, path, name, default=None):
        d = self.nodes[path].get(name)
        return default if d is None else d.split(b"\0")[0].decode()

    def ref(self, path, name):
        return self.handle[self.cells(path, name)[0]]

    def compat(self, name):
        """Các node đang bật có compatible chứa `name`."""
        return [p for p, n in self.nodes.items()
                if name.encode() in n.get("compatible", b"").split(b"\0") and self.on(p)]

    def on(self, path):
        while path:
            if self.text(path, "status", "okay") != "okay":
                return False
            path = path.rpartition("/")[0]
        return True

    def kids(self, path):
        return [p for p in self.nodes if p.rpartition("/")[0] == path]

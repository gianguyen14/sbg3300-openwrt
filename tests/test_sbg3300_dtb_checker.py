#!/usr/bin/env python3
"""Offline DTB checker smoke test; creates a synthetic FDT, not a router image."""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tools/check-sbg3300-integrated-dtb.py"

def make_dtb(bus_name="ubus"):
    structure = bytearray()
    strings = bytearray()
    offsets = {}

    def token(t):
        structure.extend(struct.pack(">I", t))

    def pad():
        structure.extend(b"\0" * (-len(structure) % 4))

    def begin(name):
        token(1)
        structure.extend(name.encode() + b"\0")
        pad()

    def end():
        token(2)

    def prop(name, data):
        if name not in offsets:
            offsets[name] = len(strings)
            strings.extend(name.encode() + b"\0")
        token(3)
        structure.extend(struct.pack(">II", len(data), offsets[name]))
        structure.extend(data)
        pad()

    def cstr(s):
        return s.encode() + b"\0"

    def cells(*values):
        return struct.pack(">" + "I" * len(values), *values)

    begin("")
    begin(bus_name)
    begin("mdio@107000b0")
    begin("mdio@1")
    begin("switch@1e")
    prop("compatible", cstr("brcm,bcm53125"))
    prop("reg", cells(30))
    prop("dsa,member", cells(1, 0))
    begin("ports")
    for index, label in enumerate(("lan4", "lan3", "lan2", "lan1"), start=1):
        begin("port@" + str(index))
        prop("label", cstr(label))
        end()
    end()
    end()
    end()
    end()
    begin("switch@10700000")
    begin("ports")
    for index, label in ((3, "wan"), (6, "extsw")):
        begin("port@" + str(index))
        prop("label", cstr(label))
        end()
    end()
    end()
    begin("nand@10000200")
    prop("status", cstr("disabled"))
    end()
    for name in ("usb-phy@10002700", "usb@10002500",
                 "usb@10002600", "pcie@106e0000"):
        begin(name)
        prop("status", cstr("okay"))
        end()
    end()
    end()
    token(9)

    header_size = 40
    reserve_map_size = 16
    struct_offset = header_size + reserve_map_size
    strings_offset = struct_offset + len(structure)
    total = strings_offset + len(strings)
    header = struct.pack(">10I", 0xd00dfeed, total, struct_offset,
                         strings_offset, header_size, 17, 16, 0,
                         len(strings), len(structure))
    return header + b"\0" * reserve_map_size + structure + strings

with tempfile.TemporaryDirectory() as folder:
    p = Path(folder) / "test.dtb"
    p.write_bytes(make_dtb())
    ok = subprocess.run([sys.executable, str(CHECKER), str(p)],
                        text=True, capture_output=True)
    if ok.returncode:
        raise AssertionError("Valid /ubus DTB not accepted:\n" + ok.stderr)
    assert "PASS SBG3300" in ok.stdout, ok.stdout
    p.write_bytes(make_dtb("soc"))
    bad = subprocess.run([sys.executable, str(CHECKER), str(p)],
                         text=True, capture_output=True)
    assert bad.returncode != 0, "Wrong /soc root should be rejected"

print("PASS: DTB smoke test uses BCM63268 /ubus hierarchy, not /soc")

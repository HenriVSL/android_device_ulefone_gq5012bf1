#!/usr/bin/env python3
#
# SPDX-License-Identifier: Apache-2.0
#
"""Replace the data of one entry in a newc cpio archive, keeping every other byte.

Usage: cpio-replace.py <in.cpio> <entry path> <new file> <out.cpio>
Metadata (mode, uid, gid, mtime, ...) of the entry is kept; only filesize and data change.
"""
import sys

src, name, newfile, dst = sys.argv[1:5]
data = open(src, "rb").read()
new = open(newfile, "rb").read()
out = bytearray()
pos = 0
replaced = 0


def pad4(n):
    return (4 - n % 4) % 4


while True:
    hdr = data[pos:pos + 110]
    if hdr[:6] != b"070701":
        sys.exit(f"bad magic at {pos}")
    fields = [int(hdr[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
    filesize, namesize = fields[6], fields[11]
    name_start = pos + 110
    ename = data[name_start:name_start + namesize - 1].decode()
    data_start = name_start + namesize + pad4(110 + namesize)
    data_end = data_start + filesize
    next_pos = data_end + pad4(filesize)
    if ename == name:
        fields[6] = len(new)
        out += b"070701" + b"".join(b"%08X" % f for f in fields)
        out += data[name_start:data_start]
        out += new + b"\0" * pad4(len(new))
        replaced += 1
    else:
        out += data[pos:next_pos]
    pos = next_pos
    if ename == "TRAILER!!!":
        out += data[pos:]  # trailing padding
        break

if replaced != 1:
    sys.exit(f"{name}: replaced {replaced} entries, expected 1")
open(dst, "wb").write(out)
print(f"replaced {name}: {len(new)} bytes; archive {len(data)} -> {len(out)}")

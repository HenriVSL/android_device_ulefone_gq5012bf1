#!/usr/bin/env python3
#
# SPDX-License-Identifier: Apache-2.0
#
"""Disable the signing-certificate allowlist in ThermoVue's native libraries.

Several of ThermoVue's arm64 JNI libraries export their own copy of
checkSigValidity(), which compares the SHA-1 of the APK's signing
certificate against a built-in list (the stock Ulefone key and the public
AOSP test key, among others). The build re-signs ThermoVue with the
platform key, so on a release-keys build the check fails: the colour
mapping and the MNN model refuse to initialise and the app gets frames
from the camera but shows no thermal image.

Each copy compiles to the same shape: a chain of strcmp() calls whose last
result is tested with

    cbnz w0, <fail>     ; mismatch: log "verification failed", return 0
    b    <ok>           ; ok is the next instruction after this branch
    <ok>: ...           ; log "verification successful", mov w8, #1

This tool replaces that single cbnz with a nop, so every signer takes the
success path. It refuses to patch anything that does not match the pattern
exactly, so a different ThermoVue version fails the build instead of being
patched in the wrong place.

Usage: patch_sigcheck.py <in.apk> <out.apk>
"""

import struct
import sys
import zipfile

SYMBOL = b"checkSigValidity"
NOP = struct.pack("<I", 0xD503201F)
MOV_W8_1 = 0x52800028
ABI_PREFIX = "lib/arm64-v8a/"


def fail(msg):
    sys.exit(f"patch_sigcheck: {msg}")


def find_function(elf):
    """Return (file offset, size) of the defined checkSigValidity, or None."""
    if elf[:4] != b"\x7fELF" or elf[4] != 2 or elf[5] != 1:
        fail("not a little-endian ELF64 file")
    e_phoff, e_shoff = struct.unpack_from("<QQ", elf, 0x20)
    e_phentsize, e_phnum, e_shentsize, e_shnum = struct.unpack_from("<HHHH", elf, 0x36)

    sections = [struct.unpack_from("<IIQQQQIIQQ", elf, e_shoff + i * e_shentsize)
                for i in range(e_shnum)]
    dynsym = [s for s in sections if s[1] == 11]  # SHT_DYNSYM
    if len(dynsym) != 1:
        return None
    _, _, _, _, sym_off, sym_size, link, _, _, sym_entsize = dynsym[0]
    str_off = sections[link][4]

    value = size = None
    for i in range(sym_size // sym_entsize):
        st_name, st_info, _, st_shndx, st_value, st_size = struct.unpack_from(
            "<IBBHQQ", elf, sym_off + i * sym_entsize)
        end = elf.index(b"\0", str_off + st_name)
        if elf[str_off + st_name:end] == SYMBOL and st_shndx != 0 and st_info & 0xF == 2:
            value, size = st_value, st_size
            break
    if value is None:
        return None

    for i in range(e_phnum):
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack_from(
            "<IIQQQQQQ", elf, e_phoff + i * e_phentsize)
        if p_type == 1 and p_flags & 1 and p_vaddr <= value and value + size <= p_vaddr + p_filesz:
            return value - p_vaddr + p_offset, size
    fail("checkSigValidity is not inside an executable PT_LOAD segment")


def sign_extend(value, bits):
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def patch(name, elf):
    found = find_function(elf)
    if found is None:
        return None
    start, size = found
    words = struct.unpack_from(f"<{size // 4}I", elf, start)

    # cbnz w0, <label>: sf=0, op=1, Rt=0
    sites = [i for i, w in enumerate(words) if w & 0xFF00001F == 0x35000000]
    if len(sites) != 1:
        fail(f"{name}: expected one 'cbnz w0' in checkSigValidity, found {len(sites)}")
    i = sites[0]
    fail_idx = i + sign_extend((words[i] >> 5) & 0x7FFFF, 19)
    if i + 1 >= len(words) or words[i + 1] >> 26 != 0b000101:
        fail(f"{name}: the cbnz is not followed by an unconditional branch")
    ok_idx = i + 1 + sign_extend(words[i + 1] & 0x3FFFFFF, 26)
    if ok_idx != i + 2 or not ok_idx < fail_idx < len(words):
        fail(f"{name}: unexpected branch layout around the cbnz")
    if MOV_W8_1 not in words[ok_idx:fail_idx]:
        fail(f"{name}: the success path does not set the result to 1")

    site = start + i * 4
    out = bytearray(elf)
    out[site:site + 4] = NOP
    print(f"patch_sigcheck: {name}: nop at file offset 0x{site:x}")
    return bytes(out)


def main():
    if len(sys.argv) != 3:
        fail("usage: patch_sigcheck.py <in.apk> <out.apk>")
    src, dst = sys.argv[1:]
    patched = 0
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename.startswith(ABI_PREFIX) and info.filename.endswith(".so"):
                new = patch(info.filename, data)
                if new is not None:
                    data = new
                    patched += 1
            out = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            out.compress_type = info.compress_type
            out.external_attr = info.external_attr
            zout.writestr(out, data)
    if patched == 0:
        fail(f"no {ABI_PREFIX}*.so exports {SYMBOL.decode()}")
    print(f"patch_sigcheck: patched {patched} libraries")


if __name__ == "__main__":
    main()

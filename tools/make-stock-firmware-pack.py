#!/usr/bin/env python3
#
# SPDX-License-Identifier: Apache-2.0
#
"""Build a stock GQ5012BF1_EEA_V20 firmware pack from a phone dump.

The pack holds everything outside `super` that must match the stock V20
vendor partitions shipped in LieppOS super images:
- the boot chain (boot, init_boot, vendor_boot, dtbo, vbmeta*);
- the firmware partitions (lk, tee, modem, connsys_*, scp, ...).
It lets a phone on another stock version (e.g. V15) be brought to V20
without Ulefone's OTA.

Usage, from the top of the Android tree:
  make-stock-firmware-pack.py <dump dir> <out dir>

<dump dir> holds mtkclient `rl` partition dumps named <partition>_a.bin from a
phone whose slot A runs stock V20. Only the partitions listed below are read.
Device-unique partitions (nvram, nvdata, protect*, persist, proinfo, seccfg,
otp, md_sec, ...) are never touched.

Every image is checked to be Ulefone's unmodified original:
- boot, vendor_boot, dtbo, init_boot: SHA-256 against the digests that the
  signed vbmeta (or boot's own signed footer) records.
- vbmeta, vbmeta_system, vbmeta_vendor: RSA signature with the key in the
  image. vbmeta's flags are reset to 0 first: `fastboot --disable-verity
  --disable-verification` sets them at flash time.
- MediaTek images (lk, tee, modem, ...): every signed sub-image's header and
  content against the SHA-256 in its signed content certificate.
- All fingerprints must be V20.

A KernelSU (LKM) patched init_boot is restored to stock first. The result is
then compared with tools/stock-firmware-v20.sha256.
"""
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys

V20 = "1785845709"
AVB_HASHED = ["boot", "vendor_boot", "dtbo", "init_boot"]
VBMETAS = ["vbmeta", "vbmeta_system", "vbmeta_vendor"]
MTK = ["lk", "tee", "gz", "scp", "sspm", "mcupm", "dpm", "spmfw", "gpueb", "vcp",
       "ccu", "apusys", "pi_img", "modem", "connsys_bt", "connsys_gnss",
       "connsys_wifi", "logo"]
OTHER = ["mcf_ota"]  # ext4, read-only modem operator data, generated at build time
ALL = MTK + OTHER + AVB_HASHED + VBMETAS

top = os.getcwd()
sys.path.insert(0, os.path.join(top, "external/avb"))
import avbtool  # noqa: E402


def die(msg):
    sys.exit(f"ERROR: {msg}")


# ---------------------------------------------------------------- AVB helpers
def vbmeta_blob(img):
    """The vbmeta struct of a footer image, or of a plain vbmeta image."""
    if img[-64:-60] == b"AVBf":
        _, off, size = struct.unpack(">3Q", img[-52:-28])
        return img[off:off + size]
    return img


def descriptors(blob):
    h = avbtool.AvbVBMetaHeader(blob[:256])
    aux = blob[256 + h.authentication_data_block_size:]
    d = aux[h.descriptors_offset:h.descriptors_offset + h.descriptors_size]
    out, o = [], 0
    while o < len(d):
        tag, nb = struct.unpack(">QQ", d[o:o + 16])
        body = d[o:o + 16 + nb]
        if tag == 2:  # hash
            isz, = struct.unpack(">Q", body[16:24])
            pnl, sl, dl = struct.unpack(">3I", body[56:68])
            p = 132
            name = body[p:p + pnl].decode()
            out.append(("hash", name, isz, body[p + pnl:p + pnl + sl],
                        body[p + pnl + sl:p + pnl + sl + dl]))
        elif tag == 0:  # property
            kl, vl = struct.unpack(">QQ", body[16:32])
            out.append(("prop", body[32:32 + kl].decode(),
                        body[32 + kl + 1:32 + kl + 1 + vl].decode(errors="replace")))
        elif tag == 4:  # chain partition
            _, pnl, pkl = struct.unpack(">3I", body[16:28])
            p = 92
            out.append(("chain", body[p:p + pnl].decode(), body[p + pnl:p + pnl + pkl]))
        o += 16 + nb
    return out


def signature_ok(blob):
    h = avbtool.AvbVBMetaHeader(blob[:256])
    n = 256 + h.authentication_data_block_size + h.auxiliary_data_block_size
    return avbtool.verify_vbmeta_signature(h, blob[:n])


def public_key(blob):
    h = avbtool.AvbVBMetaHeader(blob[:256])
    aux = blob[256 + h.authentication_data_block_size:]
    return aux[h.public_key_offset:h.public_key_offset + h.public_key_size]


# ------------------------------------------------- KernelSU init_boot restore
def parse_cpio(data):
    ents, o = [], 0
    while True:
        h = data[o:o + 110]
        f = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        ns, fs = f[11], f[6]
        name = data[o + 110:o + 110 + ns - 1].decode()
        o2 = (o + 110 + ns + 3) & ~3
        ents.append([name, f, data[o2:o2 + fs]])
        o = (o2 + fs + 3) & ~3
        if name == "TRAILER!!!":
            return ents


def unpatch_kernelsu(img):
    """Undo a KernelSU LKM patch: init.real back to init, kernelsu.ko removed.
    Rebuilds the cpio like AOSP mkbootfs (inodes from 300000, lowercase hex,
    256-byte padding), compresses with `lz4 -l -12 --favor-decSpeed` and puts
    the image's own vbmeta blob back right after the data."""
    page = 4096
    assert img[:8] == b"ANDROID!" and struct.unpack("<I", img[40:44])[0] == 4
    rsize = struct.unpack("<I", img[12:16])[0]
    cpio = subprocess.run(["lz4", "-dc"], input=img[page:page + rsize],
                          capture_output=True, check=True).stdout
    ents = parse_cpio(cpio)
    by = {e[0]: e for e in ents}
    if "init.real" not in by:
        return None
    by["init"][1], by["init"][2] = by["init.real"][1][:], by["init.real"][2]
    ents = [e for e in ents if e[0] not in ("init.real", "kernelsu.ko")]
    out = bytearray()
    for i, (name, f, data) in enumerate(ents):
        f = f[:]
        f[0], f[6], f[11] = 300000 + i, len(data), len(name) + 1
        out += b"070701" + b"".join(b"%08x" % x for x in f) + name.encode() + b"\0"
        out += b"\0" * (-len(out) % 4) + data
        out += b"\0" * (-len(out) % 4)
    out += b"\0" * (-len(out) % 256)
    rd = subprocess.run(["lz4", "-l", "-12", "--favor-decSpeed", "-c"], input=bytes(out),
                        capture_output=True, check=True).stdout
    hdr = bytearray(img[:page])
    struct.pack_into("<I", hdr, 12, len(rd))
    data = bytes(hdr) + rd + b"\0" * (-len(rd) % page)
    maj, mnr = struct.unpack(">2I", img[-60:-52])
    vb = vbmeta_blob(img)
    off = (len(data) + 4095) // 4096 * 4096
    res = bytearray(len(img))
    res[:len(data)] = data
    res[off:off + len(vb)] = vb
    res[-64:] = b"AVBf" + struct.pack(">2I3Q", maj, mnr, len(data), off, len(vb)) + b"\0" * 28
    return bytes(res)


# ------------------------------------------------ MediaTek certificate check
def oid_bits(cert, last):
    enc = b"\x06\x07\x60\x86\x76\x93\x16\x02" + bytes([last])
    i = cert.find(enc)
    if i < 0:
        return None
    j = i + len(enc)
    if cert[j] != 0x03:
        return None
    ln = cert[j + 1]
    k = j + 2
    if ln & 0x80:
        n = ln & 0x7F
        ln, k = int.from_bytes(cert[k:k + n], "big"), k + n
    return cert[k + 1:k + ln]


def mtk_check(name, d):
    """Return the names of the signed sub-images; die on any hash mismatch."""
    signed, unsigned = [], []
    for m in re.finditer(b"\x88\x16\x88\x58", d):
        o = m.start()
        if struct.unpack("<I", d[o + 48:o + 52])[0] != 0x58891689:
            continue
        sub = d[o + 8:o + 40].split(b"\0")[0].decode(errors="replace")
        if sub.startswith("cert"):
            continue
        dsize = struct.unpack("<I", d[o + 4:o + 8])[0]
        hsz = struct.unpack("<I", d[o + 52:o + 56])[0]
        end = o + hsz + (dsize + 15) // 16 * 16
        win = d[end:end + 16384]
        cert = None
        for cm in re.finditer(b"\x30\x82", win):
            ln = int.from_bytes(win[cm.start() + 2:cm.start() + 4], "big") + 4
            c = win[cm.start():cm.start() + ln]
            if oid_bits(c, 1):
                cert = c
                break
        if cert is None:
            unsigned.append(sub)
            continue
        if (oid_bits(cert, 4)[-32:] != hashlib.sha256(d[o:o + hsz]).digest()
                or oid_bits(cert, 1)[-32:] != hashlib.sha256(d[o + hsz:end]).digest()):
            die(f"{name}: {sub} does not match its signed certificate")
        signed.append(sub)
    if not signed:
        die(f"{name}: no signed MediaTek image found")
    # On stock only the modem has unsigned sections: log filters and debug
    # metadata generated by the modem build. Its code sections are signed.
    if name == "modem":
        allowed = re.compile(r"md1_(filter.*|emfilter|dbginfo.*|mddb.*|mdmlayout|file_map)$")
        if not {"md1rom", "md1drdi", "md1dsp"} <= set(signed):
            die(f"modem: code sections not all signed ({signed})")
    else:
        allowed = re.compile(r"$^")
    bad = [u for u in unsigned if not allowed.match(u)]
    if bad:
        die(f"{name}: unexpected unsigned images {bad}")
    return signed, unsigned


# ----------------------------------------------------------------------- main
def main():
    if len(sys.argv) != 3:
        die(__doc__.split("\n\n")[2])
    dump, out = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    imgs = {}
    for p in ALL:
        path = os.path.join(dump, p + "_a.bin")
        if not os.path.exists(path):
            die(f"missing {path}")
        imgs[p] = open(path, "rb").read()

    # vbmeta: reset flags, check Ulefone's signature, collect expected digests.
    vb = bytearray(imgs["vbmeta"])
    struct.pack_into(">I", vb, 120, 0)
    imgs["vbmeta"] = bytes(vb)
    for p in VBMETAS:
        if not signature_ok(imgs[p]):
            die(f"{p}: signature does not verify")
        print(f"ok  {p:14s} signature valid")
    desc = descriptors(imgs["vbmeta"])
    expect = {d[1]: d for d in desc if d[0] == "hash"}
    chains = {d[1]: d[2] for d in desc if d[0] == "chain"}

    # init_boot: undo KernelSU if present.
    restored = unpatch_kernelsu(imgs["init_boot"])
    if restored:
        imgs["init_boot"] = restored
        print("    init_boot      KernelSU patch removed")

    for p in AVB_HASHED:
        blob = vbmeta_blob(imgs[p])
        own = [d for d in descriptors(blob) if d[0] == "hash" and d[1] == p][0]
        if p == "boot":
            # boot is chained: its own footer is signed with the chained key.
            if not signature_ok(blob) or public_key(blob) != chains["boot"]:
                die("boot: footer signature or key does not match vbmeta")
            _, _, isz, salt, digest = own
        else:
            _, _, isz, salt, digest = expect[p]
        if hashlib.sha256(salt + imgs[p][:isz]).digest() != digest:
            die(f"{p}: content does not match the signed digest")
        fp = [d[2] for d in descriptors(blob) if d[0] == "prop" and d[1].endswith(".fingerprint")]
        if not fp or f"/{V20}:" not in fp[0]:
            die(f"{p}: not V20 ({fp})")
        print(f"ok  {p:14s} matches signed digest, V20")

    for p in MTK:
        signed, unsigned = mtk_check(p, imgs[p])
        extra = f" (+{len(unsigned)} unsigned debug sections)" if unsigned else ""
        print(f"ok  {p:14s} {len(signed)} signed images match their certificates{extra}")

    if imgs["mcf_ota"][1080:1082] != b"\x53\xef":
        die("mcf_ota: not an ext4 image")
    print("ok  mcf_ota        ext4")

    for p in ALL:
        with open(os.path.join(out, p + ".img"), "wb") as f:
            f.write(imgs[p])
    sums = "".join(f"{hashlib.sha256(imgs[p]).hexdigest()}  {p}.img\n" for p in ALL)
    open(os.path.join(out, "SHA256SUMS"), "w").write(sums)
    here = os.path.dirname(os.path.abspath(__file__))
    shutil.copy(os.path.join(here, "flash-stock-firmware-v20.sh"), out)

    ref = os.path.join(here, "stock-firmware-v20.sha256")
    if os.path.exists(ref):
        if open(ref).read() != sums:
            die(f"result differs from {ref}: a different stock build?")
        print(f"pack matches {os.path.relpath(ref, top)}")
    else:
        print(f"no {ref} yet; SHA256SUMS written")
    print(f"pack written to {out}")


if __name__ == "__main__":
    main()

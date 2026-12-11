#!/bin/bash
# Populate vendor/ulefone/gq5012bf1/factory/ (gitignored) from a stock dump:
#   vendor.img vendor_dlkm.img odm_dlkm.img system_dlkm.img   (BOARD_PREBUILT_*)
#   vendor_ramdisk_modules/*.ko   (BOARD_VENDOR_RAMDISK_KERNEL_MODULES)
#
# Usage: extract-factory-images.sh <stock super image> <stock vendor_boot image>
#   super: raw (non-sparse) dump, e.g. mtkclient `rl` super.bin
#   vendor_boot: stock slot dump, e.g. mtkclient vendor_boot_a.bin
# Run from the top of the Android tree after building host tools
# (lpunpack, unpack_bootimg); also needs lz4 and cpio.
#
# The result is checked against tools/factory-images.sha256 (stock
# GQ5012BF1_EEA_V20). A mismatch means a different stock build: re-verify the
# device before using the images, then update the checksums deliberately.
set -euo pipefail
super=$(realpath "$1"); vboot=$(realpath "$2")
top=$PWD; dev=$top/device/ulefone/gq5012bf1; out=$top/vendor/ulefone/gq5012bf1/factory
bin=$top/out/host/linux-x86/bin
for t in lpunpack unpack_bootimg; do [ -x "$bin/$t" ] || { echo "missing $bin/$t (m $t)"; exit 1; }; done
work=$(mktemp -d "${TMPDIR:-/tmp}/factory.XXXXXX"); trap 'rm -rf "$work"' EXIT
mkdir -p "$out/vendor_ramdisk_modules"

# Logical partitions from slot a; images keep their stock AVB footers.
for p in vendor vendor_dlkm odm_dlkm system_dlkm; do
    "$bin/lpunpack" -p "${p}_a" "$super" "$work" >/dev/null
    mv "$work/${p}_a.img" "$out/$p.img"
done

# First-stage modules from the stock vendor ramdisk (fragment 00).
"$bin/unpack_bootimg" --boot_img "$vboot" --out "$work/vb" >/dev/null
mkdir "$work/rd"
(cd "$work/rd" && lz4 -dc "$work/vb/vendor_ramdisk00" | cpio -idm --quiet 'lib/modules/*.ko')
rm -f "$out"/vendor_ramdisk_modules/*.ko
cp "$work"/rd/lib/modules/*.ko "$out/vendor_ramdisk_modules/"

(cd "$out" && sha256sum -c --quiet "$dev/tools/factory-images.sha256") \
    && echo "factory/ matches tools/factory-images.sha256"

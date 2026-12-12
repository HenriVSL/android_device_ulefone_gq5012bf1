#!/bin/bash
#
# SPDX-License-Identifier: Apache-2.0
#
# Build a vendor_boot with OrangeFox recovery for a phone on stock V20 and
# this tree's super:
#   - header, DTB and PLATFORM ramdisk (first-stage modules for normal boot)
#     byte-identical to the stock V20 vendor_boot;
#   - RECOVERY ramdisk from an OrangeFox vendor_boot release
#     (LieppOS/OrangeFox-Ulefone-GQ5012BF1), with its FocalTech touch module
#     replaced by the V20 one from factory/vendor_dlkm.img.
#
# OrangeFox Build36 was packaged on a V15 template: its PLATFORM ramdisk
# carries V15 modules (6.1.115-g945dff7bc1bf), which do not match the V20
# vendor_dlkm. Flashing that image as is would change normal boot; this
# script keeps normal boot stock.
#
# Usage (from the top of the Android tree, host tools built):
#   make-orangefox-vendor-boot.sh <stock vendor_boot_a> <orangefox vendor_boot> <out.img>
# Flash in bootloader fastboot: fastboot flash vendor_boot_a <out.img>
# Enter recovery with `adb reboot recovery` (one-shot), never `fastboot reboot recovery`.
#
# Verified 2026-12-13 with Build36 on LieppOS 24.0 (release keys, A15 init_boot
# with KernelSU): Android boots unchanged; OrangeFox comes up with touch,
# SELinux enforcing, adb, and decrypts Android 17 FBE with the PIN.
set -euo pipefail
stock=$(realpath "$1"); fox=$(realpath "$2"); out=$(realpath -m "$3")
top=$PWD; dev=$top/device/ulefone/gq5012bf1; bin=$top/out/host/linux-x86/bin
dlkm=$top/vendor/ulefone/gq5012bf1/factory/vendor_dlkm.img
touch_ko=lib/modules/focaltech_touch_spi_ft3680.ko
for t in unpack_bootimg mkbootimg avbtool fsck.erofs; do
    [ -x "$bin/$t" ] || { echo "missing $bin/$t (m $t)" >&2; exit 1; }
done
[ -f "$dlkm" ] || { echo "missing $dlkm (BUILDING.md §4.3)" >&2; exit 1; }
for t in lz4 cpio python3; do command -v $t >/dev/null || { echo "missing $t" >&2; exit 1; }; done
work=$(mktemp -d "${TMPDIR:-/tmp}/foxvb.XXXXXX"); trap 'rm -rf "$work"' EXIT

# The stock image must be the V20 one this tree's factory/ was made from.
"$bin/unpack_bootimg" --boot_img "$stock" --out "$work/stock" --format=mkbootimg > "$work/args"
mkdir "$work/rd"
(cd "$work/rd" && lz4 -dc "$work/stock/vendor_ramdisk00" | cpio -idm --quiet 'lib/modules/*.ko')
for ko in "$top"/vendor/ulefone/gq5012bf1/factory/vendor_ramdisk_modules/*.ko; do
    cmp -s "$ko" "$work/rd/lib/modules/$(basename "$ko")" \
        || { echo "stock vendor_boot does not match factory/ ($(basename "$ko"))" >&2; exit 1; }
done
grep -q -- "--vendor_ramdisk_fragment $work/stock/vendor_ramdisk01" "$work/args" \
    && grep -q -- "--ramdisk_name recovery" "$work/args" \
    || { echo "unexpected stock vendor_boot layout" >&2; exit 1; }

# OrangeFox recovery fragment (type 2, "recovery"), V20 touch module swapped in.
"$bin/unpack_bootimg" --boot_img "$fox" --out "$work/fox" > "$work/fox.txt"
grep -A4 "vendor_ramdisk01:" "$work/fox.txt" | grep -q "name: recovery" \
    || { echo "OrangeFox image: fragment 01 is not the recovery ramdisk" >&2; exit 1; }
lz4 -dc "$work/fox/vendor_ramdisk01" > "$work/fox.cpio"
"$bin/fsck.erofs" --extract="$work/dlkm" "$dlkm" >/dev/null
python3 "$dev/tools/cpio-replace.py" "$work/fox.cpio" "$touch_ko" \
    "$work/dlkm/$touch_ko" "$work/fox-v20.cpio"
lz4 -l -12 -q "$work/fox-v20.cpio" "$work/recovery.lz4"

# Repack with the stock arguments and the new recovery fragment, then the
# stock-style AVB hash footer (algorithm NONE, stock salt and fingerprint).
sed "s#$work/stock/vendor_ramdisk01#$work/recovery.lz4#" "$work/args" > "$work/args.fox"
eval "\"$bin/mkbootimg\" $(cat "$work/args.fox") --vendor_boot \"$out\""
info=$("$bin/avbtool" info_image --image "$stock")
salt=$(sed -n 's/^ *Salt: *//p' <<< "$info")
fp=$(sed -n "s/^ *Prop: com.android.build.vendor_boot.fingerprint -> '\(.*\)'$/\1/p" <<< "$info")
size=$(stat -c %s "$stock")
"$bin/avbtool" add_hash_footer --image "$out" --partition_size "$size" \
    --partition_name vendor_boot --algorithm NONE --salt "$salt" \
    --prop "com.android.build.vendor_boot.fingerprint:$fp"

# Check: DTB and PLATFORM ramdisk unchanged, recovery is the swapped one.
"$bin/unpack_bootimg" --boot_img "$out" --out "$work/new" >/dev/null
cmp "$work/new/dtb" "$work/stock/dtb"
cmp "$work/new/vendor_ramdisk00" "$work/stock/vendor_ramdisk00"
cmp "$work/new/vendor_ramdisk01" "$work/recovery.lz4"
echo "$out: stock DTB and PLATFORM ramdisk, OrangeFox recovery (V20 touch module)"
sha256sum "$out"

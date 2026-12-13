#!/bin/bash
#
# SPDX-License-Identifier: Apache-2.0
#
# Flash the stock GQ5012BF1_EEA_V20 firmware pack to slot A and make slot A
# active. Run from the unpacked pack directory, with the phone in BOOTLOADER
# fastboot (adb reboot bootloader; not fastbootd).
#
#   ./flash-stock-firmware-v20.sh [--keep-init-boot] [--yes]
#
# --keep-init-boot  leave init_boot_a alone (e.g. a KernelSU-patched V20 one)
#
# Writes only these slot-A partitions: the firmware partitions (lk, tee, modem,
# connsys_*, ...), boot, init_boot, vendor_boot, dtbo, vbmeta_system,
# vbmeta_vendor, and vbmeta with verification disabled (flags 3). It never
# touches preloader, super, userdata, metadata, nvram/nvdata, protect*,
# persist, proinfo, seccfg or any other device-unique partition.
#
# Only for phones on stock V20 or OLDER (check before: adb shell getprop
# ro.vendor.build.id). Do not use it to go back from a newer stock version:
# newer firmware may raise MediaTek's anti-rollback level.
set -euo pipefail
FASTBOOT=${FASTBOOT:-fastboot}
keep_init=0; yes=0
for a in "$@"; do
    case $a in
        --keep-init-boot) keep_init=1 ;;
        --yes) yes=1 ;;
        *) echo "unknown option $a" >&2; exit 1 ;;
    esac
done
cd "$(dirname "$0")"
FIRMWARE="lk tee gz scp sspm mcupm dpm spmfw gpueb vcp ccu apusys pi_img modem
          connsys_bt connsys_gnss connsys_wifi logo mcf_ota"
BOOTCHAIN="boot vendor_boot dtbo vbmeta_system vbmeta_vendor"
[ $keep_init = 1 ] || BOOTCHAIN="$BOOTCHAIN init_boot"

getvar() { "$FASTBOOT" getvar "$1" 2>&1 | sed -n "s/^$1: *//p" | head -1; }

echo "== Checking the image files"
sha256sum -c --quiet SHA256SUMS
echo "== Checking the phone"
[ -n "$("$FASTBOOT" devices)" ] || { echo "no fastboot device" >&2; exit 1; }
userspace=$(getvar is-userspace); unlocked=$(getvar unlocked)
product=$(getvar product); slot=$(getvar current-slot)
echo "product: $product  current-slot: $slot  unlocked: $unlocked  is-userspace: $userspace"
[ "$userspace" = no ] || { echo "Phone is in fastbootd. Run: fastboot reboot bootloader" >&2; exit 1; }
[ "$unlocked" = yes ] || { echo "Bootloader is not unlocked." >&2; exit 1; }
for p in $FIRMWARE $BOOTCHAIN vbmeta; do
    size=$(getvar "partition-size:${p}_a")
    [ -n "$size" ] || { echo "Phone has no partition ${p}_a: wrong device?" >&2; exit 1; }
    [ $(( size )) -ge $(stat -c %s "$p.img") ] || { echo "${p}.img is larger than ${p}_a" >&2; exit 1; }
done
if [ $yes = 0 ]; then
    echo
    echo "This writes stock V20 firmware and boot chain to slot A of this Ulefone"
    echo "Armor 29 Pro Thermal (GQ5012BF1). Make sure you have a full backup."
    read -r -p "Type yes to continue: " ans
    [ "$ans" = yes ] || exit 1
fi

echo "== Flashing"
for p in $FIRMWARE $BOOTCHAIN; do
    "$FASTBOOT" flash "${p}_a" "$p.img"
done
"$FASTBOOT" --disable-verity --disable-verification flash vbmeta_a vbmeta.img
"$FASTBOOT" --set-active=a
echo
echo "Done: slot A has stock V20 firmware and boot chain and is active."
echo "Next: fastboot flash super <LieppOS super.img> (and the wipe if needed),"
echo "or fastboot reboot to boot whatever is in super now."

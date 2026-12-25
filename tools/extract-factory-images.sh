#!/usr/bin/env bash
# Populate vendor/ulefone/gq5012bf1/factory/ (gitignored) from a stock dump:
#   vendor.img vendor_dlkm.img odm_dlkm.img system_dlkm.img   (BOARD_PREBUILT_*)
#   vendor_ramdisk_modules/*.ko   (BOARD_VENDOR_RAMDISK_KERNEL_MODULES)
#
# Usage: extract-factory-images.sh <stock super image> <stock vendor_boot image>
#   super: raw or sparse dump, e.g. mtkclient `rl` super.bin
#   vendor_boot: stock slot dump, e.g. mtkclient vendor_boot_a.bin
# Run from the top of the Android tree after building host tools
# (m lpunpack unpack_bootimg); also needs lz4 and cpio.
#
# The work is done by device/lieppos/mediatek-common/tools/extract-factory-images.sh
# with this device's settings in tools/factory.conf. The result is checked
# against tools/factory-images.sha256 (stock GQ5012BF1_EEA_V20). A mismatch
# means a different stock build: re-verify the device before using the
# images, then update the checksums deliberately.
set -euo pipefail
[ $# -eq 2 ] || { echo "usage: $0 <stock super image> <stock vendor_boot image>" >&2; exit 2; }
C=device/lieppos/mediatek-common
[ -x "$C/tools/extract-factory-images.sh" ] || {
    echo "run from the Android tree top, with $C synced (mediatek-common.xml)" >&2; exit 1; }
exec "$C/tools/extract-factory-images.sh" device/ulefone/gq5012bf1/tools/factory.conf \
    super="$1" vendor_boot="$2"

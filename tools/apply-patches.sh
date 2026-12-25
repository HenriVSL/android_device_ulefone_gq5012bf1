#!/usr/bin/env bash
#
# Apply the platform patches this device needs to a LineageOS 24.0 checkout.
# Run from the top of the Android tree, after
# vendor/lieppos/tools/lieppos-prepare.sh (lieppos-infx apply.sh runs both):
#
#   device/ulefone/gq5012bf1/tools/apply-patches.sh
#
# 1. The mediatek-common patch sets this device uses (camera).
# 2. This tree's own patches/ (override key gq5012bf1).
# Both go through device/lieppos/mediatek-common/tools/apply-patches.sh:
# idempotent, a patch whose reverse applies counts as already applied, and
# LIEPPOS_PATCH_OVERRIDES/<key>/<project>/<name> replaces a patch for trees
# whose sources differ (e.g. HenriVSL/lieppos-infx).
#
# The general LieppOS patches live in vendor/lieppos (patches/lineage-24) and
# the Infinity X AppProfiler fix in the android_frameworks_base infx fork.
#
set -euo pipefail

TOP=$(pwd)
DEV=device/ulefone/gq5012bf1
C=device/lieppos/mediatek-common
MTK_SETS="camera"

[ -d "$TOP/$DEV/patches" ] || { echo "run from the Android tree top" >&2; exit 1; }
[ -x "$TOP/$C/tools/apply-patches.sh" ] || {
    echo "$C missing: add mediatek-common.xml from HenriVSL/android_manifest to" >&2
    echo ".repo/local_manifests/ and repo sync $C" >&2; exit 1; }

for set in $MTK_SETS; do
    "$TOP/$C/tools/apply-patches.sh" "$TOP/$C/patches/$set" mediatek-common
done
"$TOP/$C/tools/apply-patches.sh" "$TOP/$DEV/patches" gq5012bf1

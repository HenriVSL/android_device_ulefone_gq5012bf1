#!/usr/bin/env bash
#
# Apply this device tree's platform patches (patches/<project>/*.patch) to a
# LineageOS 24.0 checkout. Run from the top of the Android tree, after
# vendor/lieppos/tools/lieppos-prepare.sh:
#
#   device/ulefone/gq5012bf1/tools/apply-patches.sh
#
# The directory name is the project path with '/' written as '_'
# (packages_apps_Settings -> packages/apps/Settings). Idempotent: a patch that
# is already applied is skipped, one that applies cleanly is applied, anything
# else stops the script. patches/frameworks_base/0001-0003 are identical to
# vendor/lieppos patches/lineage-24/platform_frameworks_base 0006, 0007 and
# 0005, so after lieppos-prepare.sh they report as already applied.
# 0004 (fingerprint: use the vendor's declared IFingerprint/virtual HAL) and
# 0005 (AppProfiler: undo Infinity X's CPU-monitor change; already applied on
# plain LineageOS, whose values it restores) are
# device-only.
# If LIEPPOS_PATCH_OVERRIDES is set and holds gq5012bf1/<project>/<same name>,
# that file is used instead (for trees whose sources differ, e.g. the
# Infinity X variant in HenriVSL/lieppos-infx).
#
set -euo pipefail

TOP=$(pwd)
PATCHES="$TOP/device/ulefone/gq5012bf1/patches"
[ -d "$PATCHES" ] || { echo "run from the Android tree top" >&2; exit 1; }

for dir in "$PATCHES"/*/; do
    project=$(basename "$dir" | tr _ /)
    [ -d "$TOP/$project" ] || { echo "patch target $project missing" >&2; exit 1; }
    for p in "$dir"*.patch; do
        [ -f "$p" ] || continue
        ov="${LIEPPOS_PATCH_OVERRIDES:-}/gq5012bf1/$(basename "$dir")/$(basename "$p")"
        if [ -n "${LIEPPOS_PATCH_OVERRIDES:-}" ] && [ -f "$ov" ]; then
            echo "patch    override $project: $(basename "$p")"
            p=$ov
        fi
        if git -C "$TOP/$project" apply --check -R "$p" 2>/dev/null; then
            echo "patch    applied  $project: $(basename "$p")"
        elif git -C "$TOP/$project" apply --check "$p" 2>/dev/null; then
            git -C "$TOP/$project" apply "$p"
            echo "patch    APPLIED  $project: $(basename "$p")"
        else
            echo "patch    CONFLICT $project: $(basename "$p")" >&2
            exit 1
        fi
    done
done

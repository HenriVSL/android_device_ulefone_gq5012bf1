# Ulefone Armor 29 Pro Thermal

LineageOS 24.0 / Android 17 device tree for the **Ulefone Armor 29 Pro Thermal**.

## Device

| | |
|---|---|
| Device | Ulefone Armor 29 Pro Thermal |
| Product | `gq5012bf1` |
| Model | Armor 29 Pro |
| SoC | MediaTek MT6878 |
| Architecture | arm64 |
| Display | 1080x2400, 480 dpi |
| Stock Android | 15 (SDK 35), vendor API 202404 / VNDK 34 |
| Build target | LineageOS 24.0 / Android 17 (SDK 37), release `cp2a` |
| Partition layout | A/B, Virtual A/B, dynamic partitions |
| Recovery | inside `vendor_boot` (no recovery partition) |

## Build

**[BUILDING.md](BUILDING.md)** is the full step-by-step guide: source,
stock dump, extracting everything that is not in Git, patches, build,
flashing, rescue and release notes. Short version, with the blobs and
`factory/` already in place:

```bash
source build/envsetup.sh
export LIEPPOS_FLAVOR=vanilla   # or gapps / personal / semi (vendor/lieppos)
lunch lineage_gq5012bf1 cp2a userdebug
mka bacon
```

Android 17 lunch takes product, release and variant as separate arguments; the
old single `lineage_gq5012bf1-cp2a-userdebug` form is rejected.

`cp2a` is the Android 17 release used by the current LineageOS 24.0 platform
checkout. The old `ap2a` lunch choice was removed because that release config is
marked `disallow_lunch_use` on this platform.

## Proprietary blobs

Extraction uses the standard LineageOS `extract-utils` framework:

```bash
# from a directory holding only super.img (a raw stock super dump, or a link to one)
./extract-files.py <dump dir>
```

The result is checked against `tools/proprietary-payload.sha256` (stock
GQ5012BF1_EEA_V20, 2970 files); see BUILDING.md §4. The dump's `system` must be
stock (not a GSI). `extract-files.py` keeps `factory/` and the vendor README
and writes the `M170infisens-apk` filegroup that `thermovue/` needs.
`setup-makefiles.py` regenerates the vendor makefiles without re-extracting.

### Stock partition images (`factory/`)

The stock `vendor`, `vendor_dlkm`, `odm_dlkm` and `system_dlkm` images ship
unmodified (`BOARD_PREBUILT_*IMAGE`), and `vendor_boot` takes its first-stage
kernel modules from the stock vendor ramdisk. These are stock payload, kept in
the gitignored `vendor/ulefone/gq5012bf1/factory/`. Create it from a stock dump
(raw `super` plus a stock `vendor_boot`, e.g. mtkclient `rl` output):

```bash
m lpunpack unpack_bootimg
device/ulefone/gq5012bf1/tools/extract-factory-images.sh <super.bin> <vendor_boot_a.bin>
# (the work is done by device/lieppos/mediatek-common, settings in tools/factory.conf)
```

The script checks the result against `tools/factory-images.sha256` (stock
GQ5012BF1_EEA_V20).

Why prebuilts: a rebuilt vendor drops the MediaTek vendor SELinux policy and
hundreds of stock files, and a rebuilt `system_dlkm` is empty (no GKI modules:
no rfkill, so no cfg80211/WiFi, Bluetooth, NFC or zram).

The `android_vendor_ulefone_gq5012bf1` checkout owns the generated
`Android.bp`, `Android.mk`, `BoardConfigVendor.mk` and
`gq5012bf1-vendor.mk`. Its `proprietary/` payload is gitignored and is **not**
committed: extract it from the owner's stock dump before building.

Entries marked `EXTRACT_ONLY` are stock paths that are accounted for but
installed by AOSP/ROM modules, or that are evidence only (stock `build.prop`,
`.odex`/`.vdex`, alternate-BOM VINTF manifests). The AOSP modules that own
those paths are requested from `device.mk`.

## Status

- The product configuration has been evaluated on the LineageOS 24.0 / Android
  17 platform (`PRODUCT_EVALUATED`, Kati product configuration including the
  generated vendor makefiles).
- The stock vendor/odm manifests declare vendor HAL instances that are not in
  the AOSP Android 17 framework matrix. `vintf/framework_compatibility_matrix.xml`
  adds exactly those required instances; `checkvintf --check-compat` reports
  `COMPATIBLE` against the stock vendor metadata.
- `PRODUCT_EXTRA_VNDK_VERSIONS := 34` keeps the v34 prebuilt snapshot available
  for the preserved Android 15 vendor ELF closure.
- Full builds work on a fresh LineageOS 24.0 sync (`mka bacon`).
  `build/soong/config/main.star` is only needed for siso/RBE.
- The vendor partition is the stock image (see "Stock partition images"). The
  stock vendor SELinux policy is an Android 14 prebuilt; a vendor rebuilt from
  AOSP plus the device policy drops the MediaTek service policy and file
  contexts, so the build no longer produces one.
- Verified on hardware 2026-12-11 (LieppOS 24.0 vanilla on the original boot
  chain, super flashed): boot, SELinux enforcing, WiFi, Bluetooth, zram,
  cameras, KernelSU (LKM), stock recovery.
- The C51 source vibrator HAL remains disabled. The stock
  `vendor.vibrator-default` service, init rc and VINTF fragment are preserved.

Recovery built from this tree has previously been hardware-validated for
display, FocalTech FT3680 touch, USB/ADB, MTP, fastbootd, battery reporting,
vibration, TrustKernel TEE with KeyMint/Gatekeeper/Keystore2, metadata
encryption, FBE decryption and MediaTek BootControl. That recovery validation
does not validate the full-ROM vendor rebuild.

Slot B firmware partitions:

- The stock vendor `init.mt6878.rc` mounts `mcf_ota_<slot>` (modem MCF OTA
  data, e.g. the `misc_data/plmn/TS25/<MCC digit>` operator-name tables) on
  `/mnt/vendor/mdota`. On units that only ever ran stock from slot A,
  `mcf_ota_b` is blank. The mount then fails and the modem retries
  `/vendor/etc/mdota/misc_data/plmn/...` through `ccci_fsd` every 10-25 s,
  waking the AP (thousands of `ccci_fs` wakeups per day). Before running from
  slot B, copy the stock partition (read-only data, same on both slots):
  `dd if=/dev/block/by-name/mcf_ota_a of=/dev/block/by-name/mcf_ota_b bs=1M conv=fsync`
  and verify both sha256 sums match. Fixed on the test unit on 2026-11-08:
  screen-off wakeups dropped from about one per 17 s to about one per minute.

Known limitations:

- **Never read `/sys/hynitron_debug/hyn_gesture_mode`.** Its show handler in
  the stock `hynitron.ko` (CO5300 secondary-display touch) has the wrong
  prototype for `kobj_attr_show`, so any read trips kernel CFI and panics the
  phone (`CFI failure at kobj_attr_show (target: hyn_gesture_show)`, reboot
  reason `kernel_panic`). Root file managers or tools that walk `/sys` can hit it.
- Screen-off touch gestures (FT3680 + `yft_tpd_gesture`, switch
  `/sys/bus/platform/drivers/mtk_yft_tpd/tpgesture_status`) are off and not
  wired up: stock firmware uses a userspace listener on the tpd misc device.
  Intentionally not enabled.

- The kernel is the stock Ulefone GKI prebuilt in this tree; the published
  C48/C50 source baseline is integrated separately.
- Full-ROM runtime behaviour (camera, audio, telephony, sensors, thermal
  camera) is configured but not exhaustively validated on hardware.
- Rear 340x340 screen works (verified 2026-11-11): TinyDisplay
  (`vendor/lieppos/apps/TinyDisplay`, personal flavor) draws through the stock
  tinylcd HAL; `tinydisplay_touch_daemon` owns the rear touch panel. It needs
  the fixed `spi_tiny_co5300_lcd.ko` in `vendor_dlkm` (backlight GPIO made
  optional; see `LieppOS_kernel/build/co5300-probe-fix/README.md`). The
  vendor_dlkm partition is not built by this tree: reflash it with the
  fixed module after restoring any older vendor_dlkm backup.

## Deployment

Flash **only `super`** (bootloader fastboot: `fastboot flash super super.img`)
and keep the device's own boot chain: `boot`, `init_boot`, `vendor_boot`,
`dtbo` and `vbmeta*` (stock, vbmeta flags 3). The OTA zip
(`lineage-*.zip`) also carries this tree's boot chain, so **do not sideload it**
yet:

- `init_boot` and the recovery ramdisk must be the same Android version. The
  tree's A17 `init_boot` with the stock (A15) recovery panics init
  (`Attempted to kill init!`); the stock A15 `init_boot` with this tree's A17
  Lineage recovery gives a black screen.
- This tree's `vendor_boot` boots Android (first-stage modules from
  `factory/`, `tcpc_mt6375` ordered before `mt6375-charger` to avoid a
  charger/Type-C NULL dereference panic with USB power present), but its
  Lineage recovery does not come up with those modules loaded (black screen,
  nothing on USB). Unresolved.
- First data wipe from fastboot: use the tree-built `fastboot -w` (with
  `out/host/linux-x86/bin` first in `PATH`; distro `make_f2fs` fails), then
  `fastboot erase metadata` (the bootloader reports no size for it).
- OrangeFox recovery works with this super (verified 2026-12-13, Android 17
  FBE decryption included) when its recovery ramdisk is put into the stock
  V20 `vendor_boot`: release Build36-V20 in
  [HenriVSL/OrangeFox-Ulefone-GQ5012BF1](https://github.com/HenriVSL/OrangeFox-Ulefone-GQ5012BF1/releases),
  or `tools/make-orangefox-vendor-boot.sh` (BUILDING.md §7.4).
- Enter recovery for tests only with `adb reboot recovery` (one-shot).
  `fastboot reboot recovery` writes a persistent boot-recovery command into
  `misc`; with a broken recovery the device then only comes back via BROM
  (mtkclient, write `misc` from a backup).
- The bootloader reports `unlocked: yes` even though Android shows a locked,
  green state. The device's key-combo "fastboot" is fastbootd (recovery), which
  cannot flash `init_boot_a`; use `fastboot reboot bootloader` first.

## Related repositories

| Repository | Contents |
|---|---|
| [`OrangeFox-Ulefone-GQ5012BF1`](https://github.com/LieppOS/OrangeFox-Ulefone-GQ5012BF1) | OrangeFox recovery overlay, packaging and releases |
| [`LieppOS-ulefone-gq5012bf1-research`](https://github.com/LieppOS/LieppOS-ulefone-gq5012bf1-research) | reverse-engineering evidence, bring-up history and audit tooling |
| `android_vendor_ulefone_gq5012bf1` | generated vendor configuration; proprietary payload extracted locally |

Building OrangeFox for this device uses this tree plus the overlay from the
OrangeFox repository; see its README.

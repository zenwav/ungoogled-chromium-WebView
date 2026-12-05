#!/system/bin/sh
# uninstall.sh - KernelSU runs this in post-fs-data, before `pm` works, when the module is
# removed. Wait for boot, then remove any /data copies; the system copies leave with the module
# and Android falls back to its default WebView.
MODDIR=${0%/*}
. "$MODDIR/vanadium.sh"

(
  vwv_wait_boot
  sleep 3
  vwv_uninstall_packages
) >/dev/null 2>&1 &

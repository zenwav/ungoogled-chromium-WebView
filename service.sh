#!/system/bin/sh
# service.sh - late_start service stage, every boot.
# Removes Android's /data copy left by a no-reboot update (the module's system copy is the
# same file now), then shows the module's status in the KernelSU manager.
MODDIR=${0%/*}
. "$MODDIR/vanadium.sh"

vwv_wait_boot
rm -f "$MODDIR/$VWV_PENDING_FILE"
vwv_foldback config "$MODDIR"
vwv_foldback webview "$MODDIR"
vwv_set_description "$MODDIR/module.prop" "$(vwv_status_text)"

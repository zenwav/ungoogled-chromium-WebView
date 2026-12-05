#!/system/bin/sh
# hot-apply.sh - KernelSU runs this right after a hot install (MODULE_HOT_RUN_SCRIPT).
# The WebView update makes Android restart apps that use it, possibly the KernelSU manager,
# so the work runs detached and this script returns at once.
MODDIR=${0%/*}

# shellcheck disable=SC2016 # $1 must expand in the child shell, not here
setsid sh -c '. "$1/vanadium.sh"; vwv_apply_pending "$1"' _ "$MODDIR" \
  </dev/null >>"$MODDIR/hot-apply.log" 2>&1 &

exit 0

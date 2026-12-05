# customize.sh - sourced by the KernelSU installer. Never `exit`; use `abort`.
# Installs Vanadium WebView and Vanadium Config as system apps served from this module.
# A first install (or a Config-only update) needs a reboot; a WebView update applies
# right away through KernelSU's hot install and hot-apply.sh.

. "$MODPATH/vanadium.sh"

[ "${API:-0}" -ge 34 ] || abort "! Android 14 or newer is required (this device: API $API)."
[ "$ARCH" = arm64 ] || abort "! Only arm64 devices are supported (this device: $ARCH)."
[ "$KSU" = true ] || abort "! KernelSU is required."
[ -e "$VWV_METAMODULE" ] || [ -L "$VWV_METAMODULE" ] ||
  abort "! No metamodule found. Install one (NoMount, Meta Magic Mount RS or Hybrid Mount), reboot, then flash again."

if [ -z "$CURL" ]; then
  unzip -o -j "$MODPATH/bin/curl64.zip" arm64/curl -d "$TMPDIR" >/dev/null 2>&1 ||
    abort "! Could not unpack the bundled curl."
  chmod 0755 "$TMPDIR/curl"
  CURL="$TMPDIR/curl"
fi

# What does GitLab have now? (Config first, then the WebView.)
vwv_meta=$(vwv_remote_meta config) ||
  abort "! Could not check config on GitLab. Check your connection and try again."
cfg_sha=${vwv_meta%% *}
cfg_size=${vwv_meta##* }
vwv_meta=$(vwv_remote_meta webview) ||
  abort "! Could not check webview on GitLab. Check your connection and try again."
wv_sha=${vwv_meta%% *}
wv_size=${vwv_meta##* }

# Unchanged = the live module already holds exactly this file.
vwv_changed() {
  [ -f "$VWV_LIVE_DIR/$(vwv_apk_rel "$1")" ] || { echo 1; return; }
  [ "$(vwv_state_get "$VWV_LIVE_DIR" "$1")" = "$2" ] && echo 0 || echo 1
}
cfg_changed=$(vwv_changed config "$cfg_sha")
wv_changed=$(vwv_changed webview "$wv_sha")

vwv_setup=0
vwv_is_setup "$VWV_LIVE_DIR" && vwv_setup=1
vwv_mode=$(vwv_choose_mode "$vwv_setup" "$wv_changed" "$cfg_changed")

# Stage both APKs into the new module (Config first).
vwv_stage_one() {
  local key="$1" changed="$2" sha="$3" size="$4" err=""
  [ "$changed" = 1 ] && ui_print "- Downloading $key ($((size / 1048576)) MB)…"
  if ! err=$(vwv_stage "$key" "$changed" "$sha" "$size" "$VWV_LIVE_DIR" "$MODPATH"); then
    abort "$err"
  fi
}
vwv_stage_one config "$cfg_changed" "$cfg_sha" "$cfg_size"
vwv_stage_one webview "$wv_changed" "$wv_sha" "$wv_size"

# Static overlay that adds Vanadium to Android's list of allowed WebViews.
vwv_ovl=$(vwv_overlay_dir) || abort "! No overlay directory found on this device."
mkdir -p "$MODPATH/$vwv_ovl"
cp "$MODPATH/Overlay/WebViewOverlay29.apk" "$MODPATH/$vwv_ovl/WebViewOverlay.apk" ||
  abort "! No overlay directory found on this device."
vwv_label "$MODPATH" "$vwv_ovl/WebViewOverlay.apk"

vwv_state_write "$MODPATH" "$wv_sha" "$cfg_sha"

case "$vwv_mode" in
  HOT)
    : > "$MODPATH/$VWV_PENDING_FILE"
    [ "$cfg_changed" = 1 ] && echo config >> "$MODPATH/$VWV_PENDING_FILE"
    [ "$wv_changed" = 1 ] && echo webview >> "$MODPATH/$VWV_PENDING_FILE"
    export MODULE_HOT_INSTALL_REQUEST=true
    export MODULE_HOT_RUN_SCRIPT=hot-apply.sh
    if [ "$wv_changed" = 1 ]; then
      ui_print "- No reboot needed. Updating the WebView now; apps using it will restart."
    else
      ui_print "- No reboot needed. Vanadium is already up to date."
    fi
    ;;
  REBOOT_CONFIG)
    ui_print "- Vanadium Config updated. Reboot to apply it; apps keep the previous Config until then."
    ;;
  *)
    ui_print "- Reboot to finish."
    ui_print "- After rebooting, select Vanadium: Settings → Developer options → WebView implementation."
    ;;
esac

rm -rf "${MODPATH:?}/bin" "${MODPATH:?}/Overlay" "${MODPATH:?}/common" "${MODPATH:?}/system/.placeholder"

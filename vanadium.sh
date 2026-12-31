# vanadium.sh - shared library for the Vanadium WebView module.
# Sourced by customize.sh, hot-apply.sh, service.sh and uninstall.sh.
# POSIX sh plus `local` (KernelSU runs scripts in busybox ash).

VWV_PROJECT_API="https://gitlab.com/api/v4/projects/grapheneos%2Fplatform_external_vanadium"
VWV_RAW_BASE="https://gitlab.com/grapheneos/platform_external_vanadium/-/raw/17-qpr2"
VWV_REF=17-qpr2
VWV_STATE_FILE=.vanadium-sha256
VWV_PENDING_FILE=.pending-install
VWV_LOG_FILE=hot-apply.log

# Overridable for tests; production defaults.
VWV_LIVE_DIR=${VWV_LIVE_DIR:-/data/adb/modules/Vanadium-WebView}
VWV_METAMODULE=${VWV_METAMODULE:-/data/adb/metamodule}
VWV_ROOT=${VWV_ROOT:-}
VWV_DATA_PREFIX=${VWV_DATA_PREFIX:-/data/}

vwv_pkg() {
  case "$1" in
    webview) echo app.vanadium.webview ;;
    config) echo app.vanadium.config ;;
    *) return 1 ;;
  esac
}

vwv_remote_path() {
  case "$1" in
    webview) echo prebuilt/arm64/VanadiumWebView.apk ;;
    config) echo prebuilt/VanadiumConfig.apk ;;
    *) return 1 ;;
  esac
}

vwv_head_url() {
  local path=""
  path=$(vwv_remote_path "$1") || return 1
  echo "$VWV_PROJECT_API/repository/files/$(echo "$path" | sed 's|/|%2F|g')?ref=$VWV_REF"
}

vwv_raw_url() {
  local path=""
  path=$(vwv_remote_path "$1") || return 1
  echo "$VWV_RAW_BASE/$path"
}

vwv_app_dir() {
  if getprop 2>/dev/null | grep -qi lineage; then
    echo system/product/app
  else
    echo system/app
  fi
}

vwv_apk_rel() {
  local name=""
  case "$1" in
    webview) name=VanadiumWebView ;;
    config) name=VanadiumConfig ;;
    *) return 1 ;;
  esac
  echo "$(vwv_app_dir)/$name/$name.apk"
}

vwv_sha256() {
  [ -f "$1" ] || return 1
  sha256sum "$1" | cut -d' ' -f1
}

# Raw HTTP headers on stdin -> "<sha256> <size>". Last value wins (redirect chains).
vwv_parse_headers() {
  tr -d '\r' | awk '
    {
      line = $0
      low = tolower(line)
      sub(/^[^:]*:[ \t]*/, "", line)
      sub(/[ \t]+$/, "", line)
    }
    low ~ /^x-gitlab-content-sha256:/ { sha = line }
    low ~ /^x-gitlab-size:/ { size = line }
    END {
      if (sha == "" || size == "") exit 1
      print sha " " size
    }'
}

vwv_remote_meta() {
  local url="" headers=""
  url=$(vwv_head_url "$1") || return 1
  headers=$("$CURL" --silent --show-error --fail --location --head --connect-timeout 15 \
    --retry 2 --dns-servers 1.1.1.1,1.0.0.1 "$url" 2>/dev/null) || return 1
  printf '%s\n' "$headers" | vwv_parse_headers
}

vwv_state_get() {
  local dir="$1" key="$2" sha="" apk=""
  if [ -f "$dir/$VWV_STATE_FILE" ]; then
    sha=$(awk -v k="$key" '$1 == k { print $2; exit }' "$dir/$VWV_STATE_FILE")
  fi
  if [ -z "$sha" ]; then
    apk="$dir/$(vwv_apk_rel "$key")"
    [ -f "$apk" ] && sha=$(vwv_sha256 "$apk")
  fi
  echo "$sha"
}

vwv_state_write() {
  printf 'webview %s\nconfig %s\n' "$2" "$3" > "$1/$VWV_STATE_FILE"
}

# Module-relative directory for the static WebView overlay (first existing overlay partition).
vwv_overlay_dir() {
  if getprop 2>/dev/null | grep -qi lineage || [ -d "$VWV_ROOT/system/product/overlay" ]; then
    echo system/product/overlay
  elif [ -d "$VWV_ROOT/system_ext/overlay" ]; then
    echo system/system_ext/overlay
  elif [ -d "$VWV_ROOT/system/overlay" ]; then
    echo system/overlay
  elif [ -d "$VWV_ROOT/system/vendor/overlay" ]; then
    echo system/vendor/overlay
  else
    return 1
  fi
}

# --- Device state: pm list packages and dumpsys webviewupdate only (no package dumps) ---

VWV_STATUS_ACTIVE="✅ Active: Vanadium is the system WebView"
VWV_STATUS_NOT_SELECTED="⚠️ Installed but not selected: Developer options → WebView implementation → Vanadium"
VWV_STATUS_MISSING="❌ Not in Android's WebView list: is the metamodule mounting this module?"
VWV_STATUS_REBOOT_PENDING="⚠️ Update not applied yet: reboot to finish it (see hot-apply.log)"

# The line of `pm list packages -s -f <pkg>` for exactly <pkg> (FILTER is a substring match).
vwv_pkg_line() {
  pm list packages -s -f "$1" 2>/dev/null | tr -d '\r' | awk -v p="=$1" '
    length($0) >= length(p) && substr($0, length($0) - length(p) + 1) == p { print; exit }'
}

vwv_is_system_pkg() {
  [ -n "$(vwv_pkg_line "$1")" ]
}

# Path of the APK Android is currently running for <pkg>.
vwv_active_apk() {
  local line=""
  line=$(vwv_pkg_line "$1")
  [ -n "$line" ] || return 1
  line=${line#package:}
  echo "${line%="$1"}"
}

# A system app currently running from an update in /data.
vwv_is_updated_system() {
  local apk=""
  apk=$(vwv_active_apk "$1") || return 1
  case "$apk" in
    "$VWV_DATA_PREFIX"*) return 0 ;;
  esac
  return 1
}

vwv_in_allowlist() {
  dumpsys webviewupdate 2>/dev/null | grep -q 'app\.vanadium\.webview'
}

vwv_current_webview() {
  dumpsys webviewupdate 2>/dev/null | tr -d '\r' \
    | sed -n 's/.*Current WebView package (name, version): (\([^,]*\),.*/\1/p' | head -n 1
}

# Ready for a no-reboot update: KernelSU supports hot install, the overlay is active,
# both packages are system apps, and the live module holds both APKs.
vwv_is_setup() {
  local live="$1" key=""
  [ "$KSU_HAS_HOT_INSTALL" = true ] || return 1
  vwv_in_allowlist || return 1
  for key in webview config; do
    vwv_is_system_pkg "$(vwv_pkg "$key")" || return 1
    [ -f "$live/$(vwv_apk_rel "$key")" ] || return 1
  done
  return 0
}

vwv_status_text() {
  local dump=""
  dump=$(dumpsys webviewupdate 2>/dev/null | tr -d '\r')
  case "$dump" in
    *"Current WebView package (name, version): (app.vanadium.webview,"*) echo "$VWV_STATUS_ACTIVE" ;;
    *app.vanadium.webview*) echo "$VWV_STATUS_NOT_SELECTED" ;;
    *) echo "$VWV_STATUS_MISSING" ;;
  esac
}

# Replace only the description= line (the text is free-form, so no sed).
# Boot scripts run with umask 0, so set the mode explicitly.
vwv_set_description() {
  local prop="$1" tmp="$1.tmp.$$"
  VWV_DESC="$2" awk '/^description=/ { print "description=" ENVIRON["VWV_DESC"]; next } { print }' \
    "$prop" > "$tmp" && chmod 0644 "$tmp" && mv -f "$tmp" "$prop"
}

# --- Staging, installing, fold-back ---

VWV_LABEL=u:object_r:system_file:s0

vwv_download() {
  "$CURL" --silent --show-error --fail --location --connect-timeout 20 --retry 3 \
    --dns-servers 1.1.1.1,1.0.0.1 -o "$2" "$1" 2>/dev/null
}

# Label the APK, and every directory from it up to (not including) system/, as system_file.
vwv_label() {
  local mod="$1" rel="$2" dir=""
  set_perm "$mod/$rel" 0 0 0644 "$VWV_LABEL"
  dir=$(dirname "$rel")
  while [ "$dir" != system ] && [ "$dir" != . ] && [ "$dir" != / ]; do
    set_perm "$mod/$dir" 0 0 0755 "$VWV_LABEL"
    dir=$(dirname "$dir")
  done
}

# vwv_stage <key> <changed 0|1> <sha256> <size> <live_dir> <modpath>
# Unchanged: copy from the live module (never a hard link). Changed: download and verify.
# Prints only its error line on failure.
vwv_stage() {
  local key="$1" changed="$2" sha="$3" size="$4" live="$5" mod="$6" rel="" out=""
  rel=$(vwv_apk_rel "$key") || return 1
  out="$mod/$rel"
  mkdir -p "$(dirname "$out")"
  rm -f "$out"
  if [ "$changed" != 1 ]; then
    if ! cp "$live/$rel" "$out" 2>/dev/null; then
      rm -f "$out"
      echo "! Could not copy $key from the installed module."
      return 1
    fi
  else
    if ! vwv_download "$(vwv_raw_url "$key")" "$out"; then
      rm -f "$out"
      echo "! Download of $key failed."
      return 1
    fi
    if [ "$(vwv_sha256 "$out")" != "$sha" ] || [ "$(wc -c < "$out" | tr -d ' ')" != "$size" ]; then
      rm -f "$out"
      echo "! $key download is corrupt (checksum mismatch)."
      return 1
    fi
  fi
  vwv_label "$mod" "$rel"
}

vwv_pm_install() {
  local size="" out="" rc=0
  size=$(wc -c < "$1" | tr -d ' ')
  # pm hands its stdout/stderr to system_server, which SELinux won't let write to our log
  # file ("Failed transaction"). Capture through a pipe and write it out ourselves.
  out=$(pm install -r -S "$size" < "$1" 2>&1) || rc=$?
  [ -n "$out" ] && echo "$out"
  return "$rc"
}

# Remove Android's /data copy when it is byte-identical to the module's APK.
vwv_foldback() {
  local key="$1" mod="$2" pkg="" apk="" want=""
  pkg=$(vwv_pkg "$key") || return 1
  vwv_is_updated_system "$pkg" || return 0
  apk=$(vwv_active_apk "$pkg") || return 0
  want=$(vwv_state_get "$mod" "$key")
  [ -n "$want" ] || return 0
  [ "$(vwv_sha256 "$apk")" = "$want" ] || return 0
  pm uninstall-system-updates "$pkg"
}

# After a hot install: install the changed packages from the live module (Config first),
# so running apps switch right away. The next boot folds Android's /data copy back.
# hot-apply.log exists only after a failed install and holds pm's error.
vwv_apply_pending() {
  local mod="$1" key="" out="" failed=0
  rm -f "$mod/$VWV_LOG_FILE"
  if [ -f "$mod/$VWV_PENDING_FILE" ]; then
    for key in config webview; do
      grep -qx "$key" "$mod/$VWV_PENDING_FILE" || continue
      if ! out=$(vwv_pm_install "$mod/$(vwv_apk_rel "$key")" 2>&1); then
        printf 'install of %s failed: %s\n' "$key" "$out" >> "$mod/$VWV_LOG_FILE"
        failed=1
      fi
    done
    rm -f "$mod/$VWV_PENDING_FILE"
  fi
  if [ "$failed" = 1 ]; then
    chmod 0644 "$mod/$VWV_LOG_FILE"
    # The module already holds the new APK; the next boot serves it as the system copy.
    vwv_set_description "$mod/module.prop" "$VWV_STATUS_REBOOT_PENDING"
  else
    vwv_set_description "$mod/module.prop" "$(vwv_status_text)"
  fi
}

vwv_uninstall_packages() {
  pm uninstall "$(vwv_pkg config)"
  pm uninstall "$(vwv_pkg webview)"
}

vwv_wait_boot() {
  until [ "$(getprop sys.boot_completed)" = 1 ]; do
    sleep 2
  done
}

# vwv_choose_mode <setup 0|1> <webview_changed 0|1> <config_changed 0|1>
vwv_choose_mode() {
  if [ "$1" != 1 ]; then
    echo REBOOT_SETUP
  elif [ "$2" = 1 ] || [ "$3" != 1 ]; then
    echo HOT
  else
    echo REBOOT_CONFIG
  fi
}

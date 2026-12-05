# vanadium.sh - shared library for the Vanadium WebView module.
# Sourced by customize.sh, hot-apply.sh, service.sh and uninstall.sh.
# POSIX sh plus `local` (KernelSU runs scripts in busybox ash).

VWV_PROJECT_API="https://gitlab.com/api/v4/projects/grapheneos%2Fplatform_external_vanadium"
VWV_RAW_BASE="https://gitlab.com/grapheneos/platform_external_vanadium/-/raw/17"
VWV_REF=17
VWV_STATE_FILE=.vanadium-sha256
VWV_PENDING_FILE=.pending-install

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

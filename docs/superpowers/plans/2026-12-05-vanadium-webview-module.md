# Vanadium WebView Module (v2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the `vanadium` branch module so it installs Vanadium WebView and Vanadium Config as system apps. WebView updates apply without a reboot; Config-only updates and first installs ask for one. One copy of each APK remains after every reboot, and the module adds no new detectable file traces.

**Architecture:** A sourced POSIX-sh library, `vanadium.sh`, holds every decision and device query behind small `vwv_*` functions. Four thin entry scripts call it: `customize.sh` (install), `hot-apply.sh` (after a KernelSU hot install), `service.sh` (boot) and `uninstall.sh`. Pytest drives the shell functions with stubbed `pm`/`dumpsys`/`getprop`/curl. A stdlib-only `ci/release.py` replaces the inline CI Python and builds the zip; the `main` branch workflow calls it.

**Tech Stack:** POSIX sh (runs under KernelSU's busybox ash; tested with this machine's `sh` = bash 5.3), Python 3.13 + pytest (local), Python 3 stdlib (CI), GitHub Actions.

**Spec:** `D:\github-workspace\vanadium\docs\superpowers\specs\2026-12-05-vanadium-webview-module-design.md` (revision 4). Read it before starting; it holds the reasons behind every rule below.

## Global Constraints

- **Branches (no new branches):**
  - All module work is committed straight to the existing `vanadium` branch, in a worktree at `D:\github-workspace\vanadium\ugc-vanadium` (Task 1 checks out the local `vanadium` branch tracking `origin/vanadium`).
  - The only change outside `vanadium` is Task 9's one-time workflow edit, committed straight to `main` in the existing checkout `D:\github-workspace\vanadium\ungoogled-chromium-WebView`. GitHub runs scheduled workflows only from the default branch.
  - Never push; the owner pushes.
- **Packages:** `app.vanadium.webview` (key `webview`) and `app.vanadium.config` (key `config`). Wherever both are handled, **Config goes first, then the WebView**.
- **GitLab:**
  - Project `grapheneos/platform_external_vanadium`, branch `17`.
  - Paths: `prebuilt/arm64/VanadiumWebView.apk` and `prebuilt/VanadiumConfig.apk`.
  - HEAD URL: `https://gitlab.com/api/v4/projects/grapheneos%2Fplatform_external_vanadium/repository/files/<path with / as %2F>?ref=17`.
  - Download URL: `https://gitlab.com/grapheneos/platform_external_vanadium/-/raw/17/<path>`.
  - Headers to read: `x-gitlab-content-sha256` and `x-gitlab-size`.
- **Module paths:**
  - Module id `Vanadium-WebView`; live dir `/data/adb/modules/Vanadium-WebView`; metamodule marker `/data/adb/metamodule`.
  - APKs: `<appdir>/VanadiumWebView/VanadiumWebView.apk` and `<appdir>/VanadiumConfig/VanadiumConfig.apk`, where `<appdir>` is `system/product/app` on LineageOS (`getprop` output contains "lineage", case-insensitive) and `system/app` otherwise.
  - State file `.vanadium-sha256` holds exactly two lines: `webview <sha256>` then `config <sha256>`. Pending file `.pending-install` lists changed keys, one per line, in Config→WebView order.
- **Install requirements:** `API >= 34`, `ARCH = arm64`, `KSU = true`, and `/data/adb/metamodule` exists (`-e` or `-L`).
- **Files and dirs `customize.sh` creates under `system/`** (downloaded or copied APKs, the overlay APK): `set_perm <file> 0 0 0644 u:object_r:system_file:s0`, and parent dirs `0 0 0755 u:object_r:system_file:s0`.
- **No hard links anywhere** (`ln` without `-s` must not appear). NoMount passes the backing file's link count and SELinux label through to the `/system` path.
- **Package queries:**
  - System-app state and the active APK path come from `pm list packages -s -f <pkg>`. Match only the line ending exactly in `=<pkg>`; FILTER is a substring match.
  - WebView state comes from `dumpsys webviewupdate`, the only shell interface (`cmd webviewupdate` only has `set-webview-implementation`).
  - Never use `dumpsys package`.
- **Never write `version=` or `versionCode=` on the device.** Only `description=` may change.
- **Shell:** POSIX sh plus `local` (busybox ash supports it). LF line endings. Test overrides through env vars with production defaults: `VWV_LIVE_DIR`, `VWV_METAMODULE`, `VWV_ROOT` (prefix for real-partition checks, default empty), `VWV_DATA_PREFIX` (prefix marking a `/data` copy, default `/data/`), and `CURL`.
- **Exact installer copy** (each line passed to `ui_print`):
  - HOT, WebView changed: `- No reboot needed. Updating the WebView now; apps using it will restart.`
  - HOT, nothing changed: `- No reboot needed. Vanadium is already up to date.`
  - REBOOT (first install or move from the current release): `- Reboot to finish.` then `- After rebooting, select Vanadium: Settings → Developer options → WebView implementation.`
  - REBOOT (Config only): `- Vanadium Config updated. Reboot to apply it; apps keep the previous Config until then.`
  - Aborts:
    - `! Android 14 or newer is required (this device: API $API).`
    - `! Only arm64 devices are supported (this device: $ARCH).`
    - `! KernelSU is required.`
    - `! No metamodule found. Install one (NoMount, Meta Magic Mount RS or Hybrid Mount), reboot, then flash again.`
    - `! Could not check <key> on GitLab. Check your connection and try again.`
    - `! Download of <key> failed.`
    - `! <key> download is corrupt (checksum mismatch).`
    - `! No overlay directory found on this device.`
- **Exact status copy** (the `description=` value):
  - `✅ Active: Vanadium is the system WebView`
  - `⚠️ Installed but not selected: Developer options → WebView implementation → Vanadium`
  - `❌ Not in Android's WebView list: is the metamodule mounting this module?`
- **CI:**
  - Module `version = <webview>-config<N>`. `versionCode` = `YYMMDDHH` (UTC) of the newer of the two latest commits. Tag `v<version>`; zip `Vanadium-WebView-<version>.zip`.
  - Fail if GitLab `default_branch != "17"`.
  - Python stdlib only.
- **Commits:** Conventional Commits, each ending with the line `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **`pm list packages` FILTER is a substring match.** `pm list packages -s -f app.vanadium.webview` also prints packages such as `app.vanadium.webview.extra`. Only the line ending in `=app.vanadium.webview` counts. Test: `test_pkg_query_exact_match` (Task 2).
2. **GitLab HEAD responses** can have mixed-case header names, CRLF line endings and several header blocks from redirects. Use the last value of each header and strip `\r`. Test: `test_parse_headers_redirects_crlf_mixed_case` (Task 1).
3. **Old-layout live module** (current release: WebView APK present, no `.vanadium-sha256`, no Config, Config not a system app). Expected: REBOOT with the first-install copy, and the WebView carried over by hashing, not downloaded. Test: `test_migration_from_old_layout` (Task 4).
4. **A carried-over (unchanged) APK** must be a real copy: a different inode from the live file, `set_perm`'d to `system_file`. It must never be a hard link, which would raise the served file's link count to 2. Tests: `test_stage_unchanged_copies_and_labels` (Task 3) and `test_no_hard_links_in_scripts` (Task 7).
5. **`pm install` failing for one package** in the background job (for example a downgrade). Expected: the failure is logged, the other package is still processed, `.pending-install` is removed and the status refreshed (the next boot finishes the job). Test: `test_apply_pending_continues_after_failure` (Task 5).

---

### Task 1: Worktree, line endings, test harness, library basics

**Files:**
- Create (in `ugc-vanadium`): `.gitattributes`, `vanadium.sh`, `tests/conftest.py`, `tests/test_lib_basics.py`
- Copy in: the spec to `docs/superpowers/specs/` and this plan to `docs/superpowers/plans/`

**Interfaces:**
- Produces (`vanadium.sh`; every function prints its result to stdout and signals failure through its exit status):
  - `vwv_pkg <key>` → package name.
  - `vwv_remote_path <key>` → GitLab path.
  - `vwv_head_url <key>` and `vwv_raw_url <key>` → the URLs from Global Constraints.
  - `vwv_app_dir` → `system/app` or `system/product/app`.
  - `vwv_apk_rel <key>` → module-relative APK path.
  - `vwv_sha256 <file>`.
  - `vwv_parse_headers` reads raw HTTP headers on stdin and prints `<sha256> <size>`; returns 1 if either is missing.
  - `vwv_remote_meta <key>` runs `"$CURL" --silent --show-error --fail --location --head --connect-timeout 15 --retry 2 --dns-servers 1.1.1.1,1.0.0.1 <head url>`, pipes the result into `vwv_parse_headers`, and returns 1 on failure.
  - `vwv_state_get <dir> <key>` → the SHA-256 from `<dir>/.vanadium-sha256`, else the hash of `<dir>/$(vwv_apk_rel key)` if that file exists, else empty.
  - `vwv_state_write <dir> <webview_sha> <config_sha>`.
  - `vwv_choose_mode <setup 0|1> <webview_changed 0|1> <config_changed 0|1>` → `HOT`, `REBOOT_SETUP` or `REBOOT_CONFIG`.
- Produces (`tests/conftest.py`):
  - `REPO: Path`
  - `sh_path(p) -> str` (POSIX form for `sh`, via `cygpath -u` when available)
  - `Sandbox(tmp_path)`, which creates:
    - `fix/` (fixtures) and `calls.log`.
    - `stubbin/` with executable `#!/bin/sh` stubs **on PATH**, so scripts run as separate processes see them too:
      - `pm` and `dumpsys`: append `pm $*` / `dumpsys $*` to `$CALLS`, then print `$FIX/pm_<first arg>_<last arg>` / `$FIX/dumpsys_<first arg>` if present. For example, `pm list packages -s -f app.vanadium.webview` prints `$FIX/pm_list_app.vanadium.webview`. `pm` exits with the contents of `$FIX/pm_<first arg>.rc` when present, else 0.
      - `getprop`: `sys.boot_completed` → `1`; no args → print `$FAKE_PROPS`.
      - `setsid`: `exec "$@"`.
      - `sleep`: no-op.
      - `curl`: logs `curl head <key>` or `curl get <key>` to `$CALLS`. `--head` prints `$FIX/head_<key>` (key from "VanadiumWebView"/"VanadiumConfig" in the URL); otherwise it copies `$FIX/apk_<key>` to the `-o` target. Exits 22 when the fixture is missing.
    - `.env`: `PATH` (POSIX form, stubbin first), `CURL=<stubbin>/curl`, `CALLS`, `FIX`, `FAKE_PROPS="[ro.build.version.sdk]: [36]"`.
  - `INSTALLER_FUNCS: str`: KernelSU installer functions defined in-process: `ui_print` (echo), `abort` (echo then `exit 1`), `set_perm` (appends `set_perm $*` to `$CALLS`).
  - `run_sh(sandbox, body: str, extra: str = "", env: dict | None = None) -> CompletedProcess` runs `sh -c` with: export the sandbox env updated by `env`, `. vanadium.sh`, `INSTALLER_FUNCS`, `extra` (per-test function overrides, such as a failing `vwv_pm_install`), then `body`.
  - `wait_for(pred, timeout=10)` for background jobs.

- [ ] **Step 1: Check out the existing `vanadium` branch in a worktree**

```bash
cd /d/github-workspace/vanadium/ungoogled-chromium-WebView
git fetch origin
git worktree add ../ugc-vanadium vanadium
```

Expected: `branch 'vanadium' set up to track 'origin/vanadium'`. This is the existing branch checked out locally, not a new one. `git -C ../ugc-vanadium branch --show-current` prints `vanadium`.

- [ ] **Step 2: Force LF line endings and rewrite the working tree**

Create `.gitattributes` with the same rules as `main` (`* text=auto eol=lf`, `*.sh`/`*.py`/`*.yml`/`*.yaml` `text eol=lf`, `*.apk`/`*.zip` `binary`). Then:

```bash
cd /d/github-workspace/vanadium/ugc-vanadium
rm customize.sh service.sh uninstall.sh common/install.sh && git checkout -- .
file customize.sh common/install.sh
```

Expected: no "CRLF" in the `file` output.

- [ ] **Step 3: Install shellcheck for later lint**

Run: `python -m pip install shellcheck-py`, then `shellcheck --version`. Expected: a version line.

- [ ] **Step 4: Write the harness and failing tests**

Write `tests/conftest.py` per the Interfaces block. Then `tests/test_lib_basics.py`:

```python
def test_pkg_and_paths(tmp_path):
    sb = Sandbox(tmp_path)  # FAKE_PROPS defaults to "[ro.build.version.sdk]: [36]"
    r = run_sh(sb, 'vwv_pkg webview; vwv_pkg config; vwv_apk_rel webview; vwv_apk_rel config; vwv_head_url webview; vwv_raw_url config')
    assert r.stdout.split() == [
        "app.vanadium.webview", "app.vanadium.config",
        "system/app/VanadiumWebView/VanadiumWebView.apk", "system/app/VanadiumConfig/VanadiumConfig.apk",
        "https://gitlab.com/api/v4/projects/grapheneos%2Fplatform_external_vanadium/repository/files/prebuilt%2Farm64%2FVanadiumWebView.apk?ref=17",
        "https://gitlab.com/grapheneos/platform_external_vanadium/-/raw/17/prebuilt/VanadiumConfig.apk"]

def test_app_dir_lineage():  # FAKE_PROPS="[ro.lineage.version]: [22.1]" → "system/product/app"

def test_parse_headers_redirects_crlf_mixed_case():
    hdrs = "HTTP/1.1 302 Found\r\nX-Gitlab-Size: 1\r\n\r\nHTTP/1.1 200 OK\r\nx-gitlab-content-sha256: abc\r\nX-GITLAB-SIZE: 189406104\r\n"
    # → stdout "abc 189406104", rc 0

def test_parse_headers_missing_sha_fails():  # only x-gitlab-size → rc 1

def test_remote_meta_uses_head_and_fails_cleanly():  # fixture head_webview present → "sha size"; absent → rc 1

def test_state_roundtrip_and_hash_fallback(tmp_path):
    # vwv_state_write d aaa bbb → file is exactly "webview aaa\nconfig bbb\n"; vwv_state_get d config → "bbb"
    # without the state file, an APK at d/system/app/VanadiumWebView/VanadiumWebView.apk containing b"x"
    #   → vwv_state_get d webview == sha256(b"x"); config → ""

@pytest.mark.parametrize("setup,wv,cfg,mode", [
    (1, 1, 0, "HOT"), (1, 1, 1, "HOT"), (1, 0, 0, "HOT"), (1, 0, 1, "REBOOT_CONFIG"),
    (0, 0, 0, "REBOOT_SETUP"), (0, 1, 1, "REBOOT_SETUP")])
def test_choose_mode(setup, wv, cfg, mode): ...
```

- [ ] **Step 5: Run and see them fail**

Run: `python -m pytest tests -q`. Expected: failures, because `vanadium.sh` doesn't exist yet.

- [ ] **Step 6: Implement the Interfaces functions in `vanadium.sh`**

Approach: `vwv_parse_headers` uses `tr -d '\r'` and a case-insensitive `awk`, keeping the last value seen. Constants go at the top of the file.

- [ ] **Step 7: Run and see them pass**

Run: `python -m pytest tests -q`. Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add .gitattributes vanadium.sh tests docs
git commit -m "feat(vanadium): add vwv shell library basics and pytest harness" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Device-state queries and status line

**Files:**
- Modify: `vanadium.sh`
- Test: `tests/test_lib_device.py`

**Interfaces:**
- Consumes: `vwv_pkg`, `Sandbox`, `run_sh`.
- Produces:
  - `vwv_pkg_line <pkg>` → the one line of `pm list packages -s -f <pkg>` that ends exactly in `=<pkg>`, or empty.
  - `vwv_is_system_pkg <pkg>` → 0 if `vwv_pkg_line` is non-empty.
  - `vwv_active_apk <pkg>` → the path between `package:` and `=<pkg>` in that line.
  - `vwv_is_updated_system <pkg>` → 0 if it's a system app whose active APK path starts with `/data/`.
  - `vwv_in_allowlist` → 0 if `dumpsys webviewupdate` mentions `app.vanadium.webview`.
  - `vwv_current_webview` → the package name from `Current WebView package (name, version): (<pkg>, <ver>)`.
  - `vwv_is_setup <live_dir>` → 0 if `KSU_HAS_HOT_INSTALL=true`, Vanadium is in the allowlist, both packages are system, and both `<live_dir>/$(vwv_apk_rel key)` exist.
  - `vwv_status_text` → one of the three status strings.
  - `vwv_set_description <prop_file> <text>` → replaces only the `description=` line.

- [ ] **Step 1: Write the failing tests**

Use realistic fixtures. `pm list packages -s -f` output (fixture `pm_list_<pkg>`):

```
package:/system/app/VanadiumWebView/VanadiumWebView.apk=app.vanadium.webview
```

an updated system app:

```
package:/data/app/~~Qx1/app.vanadium.webview-Zy2/base.apk=app.vanadium.webview
```

and a decoy line that must be ignored:

```
package:/system/app/Extra/Extra.apk=app.vanadium.webview.extra
```

`dumpsys webviewupdate` fixtures:
- active: contains `  Current WebView package (name, version): (app.vanadium.webview, 158.0.8127.92.0)` and `    Valid package app.vanadium.webview (versionName: 158.0.8127.92.0, versionCode: 812709204, targetSdkVersion: 36) is  installed/enabled for all users`
- not selected: same, but the current package is `com.google.android.webview`
- missing: only Google entries

Tests:
- `test_pkg_query_exact_match`: only the decoy line present → `vwv_is_system_pkg` rc 1. Decoy plus the `/system` line → rc 0, and `vwv_active_apk` prints `/system/app/VanadiumWebView/VanadiumWebView.apk`.
- `test_updated_system_detection`: the `/data/app` line → `vwv_is_updated_system` rc 0; the `/system` line → rc 1; no fixture (not installed) → rc 1.
- `test_no_dumpsys_package`: after running all Task 2 functions, the `$CALLS` log has no line starting `dumpsys package`.
- `test_allowlist_and_current`: three fixtures → `vwv_in_allowlist` rc 0/0/1; `vwv_current_webview` → `app.vanadium.webview` for "active".
- `test_is_setup_requires_all_four`: each condition removed in turn → rc 1; all present → rc 0.
- `test_status_text_states`: active → `✅ Active: Vanadium is the system WebView`; not selected → the ⚠️ string; missing → the ❌ string.
- `test_set_description_only_touches_description`: a prop with `version=1`, `versionCode=2`, `description=old`, and text `a & b | c / d` → only the description changes, and it equals the text exactly.

- [ ] **Step 2: Run and see them fail**

Run: `python -m pytest tests/test_lib_device.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement the Interfaces functions**

`vwv_set_description` uses `awk` with the text passed via `-v` (or `ENVIRON`) and writes through a temp file plus `mv`; no `sed`, because the text is free-form.

- [ ] **Step 4: Run and see them pass**

Run: `python -m pytest tests -q`. Expected: all pass.

- [ ] **Step 5: Commit** (`feat(vanadium): add device state queries and status line`)

---

### Task 3: Staging, installing, fold-back

**Files:**
- Modify: `vanadium.sh`
- Test: `tests/test_lib_install.py`

**Interfaces:**
- Consumes: Task 1 and Task 2 functions.
- Produces:
  - `vwv_download <url> <out>` runs `"$CURL" --silent --show-error --fail --location --connect-timeout 20 --retry 3 --dns-servers 1.1.1.1,1.0.0.1 -o <out> <url>`.
  - `vwv_stage <key> <changed 0|1> <sha> <size> <live_dir> <modpath>` returns 0 when ok. On failure it prints one of the abort texts from Global Constraints and returns 1.
    - Unchanged: `mkdir -p` the parent, `cp` live → modpath, then `set_perm` the file and dir. Never `ln`.
    - Changed: download, then check `vwv_sha256` == sha and `wc -c` == size (on mismatch delete the file and return 1); then `set_perm` the file and dir.
  - `vwv_pm_install <apk>` runs `pm install -r -S <bytes> < <apk>` and returns pm's status.
  - `vwv_foldback <key> <moddir>` runs `pm uninstall-system-updates <pkg>` only when `vwv_is_updated_system <pkg>` holds and the SHA-256 of `vwv_active_apk <pkg>` == `vwv_state_get <moddir> <key>`.
  - `vwv_uninstall_packages` runs `pm uninstall` for Config, then the WebView.
  - `vwv_wait_boot` loops until `getprop sys.boot_completed` = `1`.

- [ ] **Step 1: Write the failing tests** (each uses `tmp_path` for the live dir and modpath, and asserts on the `$CALLS` log):

  - `test_stage_unchanged_copies_and_labels`: the staged file has equal content but a different inode (`os.stat(...).st_ino`) and a link count of 1. `$CALLS` has `set_perm <file> 0 0 0644 u:object_r:system_file:s0` plus the dir `0755` line, and no `curl` line.
  - `test_stage_changed_downloads_and_verifies`: the fixture APK's real SHA-256 and size → rc 0 and the file is labelled.
  - `test_stage_changed_checksum_mismatch`: a wrong SHA → rc 1, stdout `! webview download is corrupt (checksum mismatch).`, and no file left behind.
  - `test_stage_download_failure`: no `apk_webview` fixture → rc 1 and `! Download of webview failed.`
  - `test_pm_install_streams_size`: the `$CALLS` line is `pm install -r -S <bytes>`.
  - `test_foldback_rules`: three cases with the `pm_list_app.vanadium.webview` fixture pointing at a file under `tmp_path`; only the last calls `pm uninstall-system-updates app.vanadium.webview`:
    - `/system` path (not updated) → no call
    - `/data`-style path, different content → no call
    - `/data`-style path, same content → the call

    Because the fixture path is under `tmp_path`, `vwv_is_updated_system` needs a test override. Use `VWV_DATA_PREFIX` (default `/data/`), the prefix that marks a `/data` copy.
  - `test_uninstall_order`: the `$CALLS` order is `pm uninstall app.vanadium.config`, then `pm uninstall app.vanadium.webview`.

- [ ] **Step 2: Run and see them fail**

Run: `python -m pytest tests/test_lib_install.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement the Interfaces functions**

- [ ] **Step 4: Run and see them pass**

Run: `python -m pytest tests -q`. Expected: all pass.

- [ ] **Step 5: Commit** (`feat(vanadium): add staging, pm install and fold-back helpers`)

---

### Task 4: `customize.sh` (installer)

**Files:**
- Rewrite: `customize.sh`
- Delete: `common/install.sh`
- Test: `tests/test_customize.py`

**Interfaces:**
- Consumes: all library functions above, plus the KernelSU installer environment: `MODPATH`, `TMPDIR`, `API`, `ARCH`, `KSU`, `KSU_HAS_HOT_INSTALL`, `ui_print`, `abort`, `set_perm`. `customize.sh` is *sourced*: never `exit`, only `abort`.
- Produces:
  - `vwv_overlay_dir` in `vanadium.sh`: same order as today, checking under `$VWV_ROOT`. LineageOS or `/system/product/overlay` → `system/product/overlay`; `/system_ext/overlay` → `system/system_ext/overlay`; `/system/overlay` → `system/overlay`; `/system/vendor/overlay` → `system/vendor/overlay`; otherwise return 1.
  - In HOT mode `customize.sh` exports `MODULE_HOT_INSTALL_REQUEST=true` and `MODULE_HOT_RUN_SCRIPT=hot-apply.sh`, and writes `$MODPATH/.pending-install`.
  - It always writes `$MODPATH/.vanadium-sha256` and places `$MODPATH/<overlay dir>/WebViewOverlay.apk`.
  - It removes `$MODPATH/bin`, `$MODPATH/Overlay` and `$MODPATH/system/.placeholder`.

- [ ] **Step 1: Write the failing tests**

Add a helper `run_customize(tmp_path, *, api=36, arch="arm64", ksu="true", hot="true", live=..., fixtures=..., dumpsys=...)`. It builds a `Sandbox`, copies the repo's module files into `tmp_path/modpath`, sets `VWV_LIVE_DIR`, `VWV_METAMODULE`, `VWV_ROOT` (with `system/product/overlay` created) and `TMPDIR` (`CURL` comes from the sandbox), then runs:

```sh
. "$MODPATH/customize.sh"; echo "HOT=$MODULE_HOT_INSTALL_REQUEST RUN=$MODULE_HOT_RUN_SCRIPT"
```

Tests:
- `test_requirements_abort` (parametrized): API 33, arch arm, KSU unset, metamodule missing → rc 1 with the exact abort line.
- `test_gitlab_unreachable_aborts`: no `head_config` fixture → `! Could not check config on GitLab. Check your connection and try again.`
- `test_first_install`: empty live dir, nothing in the allowlist → stdout ends with the two REBOOT lines; `HOT= RUN=`; both APKs downloaded into `modpath`; `.vanadium-sha256` matches the HEAD fixtures; `modpath/system/product/overlay/WebViewOverlay.apk` exists; `bin/` and `Overlay/` are gone.
- `test_migration_from_old_layout`: the live dir holds only `system/app/VanadiumWebView/VanadiumWebView.apk` (same bytes as the WebView fixture), with no state file and Config not installed → REBOOT first-install copy; the `$CALLS` log shows **no** WebView download (only Config's); the staged WebView is a separate copy with the same bytes (a different inode).
- `test_config_only_change`: set up, with the live WebView SHA equal and Config different → the Config REBOOT line; `HOT=`; no `.pending-install`.
- `test_webview_change_is_hot`: set up, WebView different → the HOT WebView line; `HOT=true RUN=hot-apply.sh`; `.pending-install` is `webview\n` (or `config\nwebview\n` when both changed).
- `test_nothing_changed_is_hot_noop`: set up, both equal → the "already up to date" line; `HOT=true`; `.pending-install` exists and is empty; no downloads.

- [ ] **Step 2: Run and see them fail**

Run: `python -m pytest tests/test_customize.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement `vwv_overlay_dir` and rewrite `customize.sh`**

Flow:
1. Requirement checks.
2. If `CURL` is unset, extract `curl` from `$MODPATH/bin/curl64.zip` into `$TMPDIR` (`unzip -o -j`), `chmod 0755` it, and set `CURL=$TMPDIR/curl`.
3. `vwv_remote_meta` for config, then webview.
4. The changed flags from `vwv_state_get "$VWV_LIVE_DIR"`.
5. `vwv_is_setup` → `vwv_choose_mode`.
6. `vwv_stage` for config, then webview, as `if ! err=$(vwv_stage …); then abort "$err"; fi` (it prints only its error line).
7. Overlay copy plus `set_perm`.
8. `vwv_state_write`.
9. Mode-specific output, the pending file and exports.
10. Cleanup.

Print `- Downloading <key> (<size in MB> MB)…` before each download.

- [ ] **Step 4: Run and see them pass**

Run: `python -m pytest tests -q`. Expected: all pass.

- [ ] **Step 5: Commit** (`feat(vanadium): rewrite installer with hot/reboot modes and checksum staging`)

---

### Task 5: `hot-apply.sh` and the background job

**Files:**
- Create: `hot-apply.sh`
- Modify: `vanadium.sh`
- Test: `tests/test_hot_apply.py`

**Interfaces:**
- Consumes: `vwv_pm_install`, `vwv_apk_rel`, `vwv_status_text`, `vwv_set_description`.
- Produces:
  - `vwv_apply_pending <moddir>`: for each key from `<moddir>/.pending-install` in Config→WebView order, run `vwv_pm_install "<moddir>/$(vwv_apk_rel key)"`. On failure, log `vwv: install of <key> failed` and continue with the next key. Then delete `.pending-install` and set the status description. A missing or empty pending file means status only.
  - `hot-apply.sh`: `MODDIR=${0%/*}`, then start `setsid sh -c '. "$1/vanadium.sh"; vwv_apply_pending "$1"' _ "$MODDIR" </dev/null >>"$MODDIR/hot-apply.log" 2>&1 &` and exit 0 immediately.

- [ ] **Step 1: Write the failing tests**

- `test_apply_pending_order`: pending `config\nwebview\n` → the `$CALLS` order is config's `pm install -r -S` before webview's; the module APKs are untouched (same inode before and after); `.pending-install` is gone; `description=` is the ✅ string.
- `test_apply_pending_continues_after_failure`: an `extra` override makes `vwv_pm_install` return 1 for paths containing `VanadiumConfig` (and call the real `pm` otherwise) → the WebView is still installed; stdout contains `vwv: install of config failed`; `.pending-install` is gone.
- `test_apply_pending_empty_is_status_only`: no pm calls, and the description is updated.
- `test_hot_apply_script_detaches`: in a module dir built from the repo files plus fixtures, `sh hot-apply.sh` exits 0 right away. Then `wait_for` the background job's effects: `.pending-install` removed and `hot-apply.log` written. The `setsid` stub comes from PATH.

- [ ] **Step 2: Run and see them fail**

Run: `python -m pytest tests/test_hot_apply.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement `vwv_apply_pending` and `hot-apply.sh`**

- [ ] **Step 4: Run and see them pass**

Run: `python -m pytest tests -q`. Expected: all pass.

- [ ] **Step 5: Commit** (`feat(vanadium): apply WebView updates after hot install`)

---

### Task 6: `service.sh` and `uninstall.sh`

**Files:**
- Rewrite: `service.sh` and `uninstall.sh`
- Test: `tests/test_boot_uninstall.py`

**Interfaces:**
- Consumes: `vwv_wait_boot`, `vwv_foldback`, `vwv_status_text`, `vwv_set_description`, `vwv_uninstall_packages`.
- Produces:
  - `service.sh`: `MODDIR=${0%/*}`; source the library; `vwv_wait_boot`; `rm -f "$MODDIR/.pending-install"`; `vwv_foldback config "$MODDIR"`; `vwv_foldback webview "$MODDIR"`; set the description.
  - `uninstall.sh`: source the library, then `( vwv_wait_boot; sleep 3; vwv_uninstall_packages ) &`.

- [ ] **Step 1: Write the failing tests**

- `test_service_folds_back_and_sets_status`: the WebView's `/data` copy (via `VWV_DATA_PREFIX`) has the same content as the module APK → the `$CALLS` log has `pm uninstall-system-updates app.vanadium.webview`; a stale `.pending-install` is removed; `description=` is updated; `version=`/`versionCode=` are unchanged.
- `test_service_skips_different_content`: the `/data` copy's content differs → no `uninstall-system-updates`.
- `test_uninstall_waits_then_removes_both`: run `sh <moddir>/uninstall.sh` (PATH stubs make `getprop` return 1 and `sleep` instant), then `wait_for` the `$CALLS` log to end with `pm uninstall app.vanadium.config`, then `pm uninstall app.vanadium.webview`.
- The service tests also run `sh <moddir>/service.sh` as a separate process.

- [ ] **Step 2: Run and see them fail**

Run: `python -m pytest tests/test_boot_uninstall.py -q`. Expected: FAIL.

- [ ] **Step 3: Rewrite both scripts**

- [ ] **Step 4: Run and see them pass**

Run: `python -m pytest tests -q`. Expected: all pass.

- [ ] **Step 5: Commit** (`feat(vanadium): fold back duplicate copies at boot and clean up on uninstall`)

---

### Task 7: Module metadata, README, package checks

**Files:**
- Modify: `module.prop` (only `description=`, set to `Vanadium WebView and Vanadium Config from GrapheneOS as system apps. WebView updates apply without a reboot.`)
- Rewrite: `README.md`
- Delete: `bin/curl.zip`
- Test: `tests/test_package.py`

- [ ] **Step 1: Write the failing tests**

- `test_scripts_lf_only`: no `\r` in `customize.sh vanadium.sh hot-apply.sh service.sh uninstall.sh`.
- `test_scripts_parse`: `sh -n <file>` → rc 0 for each.
- `test_shellcheck`: `shellcheck -s sh -e SC1090,SC1091,SC2154,SC3043 <files>` → rc 0 (skip the test if `shellcheck` is missing).
- `test_removed_files`: `common/` and `bin/curl.zip` don't exist; `bin/curl64.zip` does.
- `test_module_prop_identity`: `id=Vanadium-WebView`, and the `updateJson=` URL is unchanged.
- `test_no_hard_links_in_scripts`: no script contains an `ln` command except `ln -s`. Regex `(^|[;&|(\s])ln(\s+-[a-zA-Z]*)*\s` matches, with lines containing `ln -s` excluded.
- `test_no_dumpsys_package_in_scripts`: no script contains `dumpsys package`.

- [ ] **Step 2: Run and see them fail**

Run: `python -m pytest tests/test_package.py -q`. Expected: FAIL (`bin/curl.zip` still exists).

- [ ] **Step 3: Delete `bin/curl.zip`, update `module.prop`, rewrite `README.md`, fix any lint findings**

README sections (spec, "README"):
- What it installs (WebView and Config, both as system apps).
- Requirements: Android 14+, arm64, KernelSU plus a metamodule. NoMount and Meta Magic Mount RS need nothing; for Hybrid Mount, set this module to **Magic** or **VFS** mode.
- First install: reboot, then Settings → Developer options → WebView implementation → Vanadium.
- Updates: a WebView update needs no reboot; a Config-only update needs one.
- Uninstalling.
- Credits (keep the existing ones).

Remove the Trichrome and Browser claims.

- [ ] **Step 4: Run and see them pass**

Run: `python -m pytest tests -q`. Expected: all pass.

- [ ] **Step 5: Commit** (`chore(vanadium): drop 32-bit curl, refresh module.prop and README`)

---

### Task 8: `ci/release.py` (version check, prepare, package)

**Files:**
- Create: `ci/release.py` and `ci/test_release.py`

**Interfaces:**
- Produces (Python 3 stdlib only):
  - `parse_webview_version(title: str) -> str | None` (regex `\b(\d+\.\d+\.\d+\.\d+(?:\.\d+)?)\b`).
  - `parse_config_version(title: str) -> int | None` (regex `Vanadium Config version (\d+)`).
  - `latest(commits: list[dict], parser) -> tuple[value, str, str] | None` → `(value, commit id, committed_date)` for the first, newest, commit whose `title` parses.
  - `version_code(*iso_dates: str) -> int` → `YYMMDDHH` of the latest date, in UTC.
  - `module_version(webview: str, config: int) -> str`.
  - `needs_release(version: str, code: int, cur_version: str, cur_code: int) -> bool` (`code > cur_code or version != cur_version`).
  - `require_default_branch(project: dict, expected: str = "17") -> None` (raises `SystemExit` with a message naming both branches).
  - `update_module_prop(text: str, version: str, code: int, update_json_url: str) -> str`.
  - `render_update_json(version: str, code: int, repo: str) -> str`.
  - `ZIP_CONTENTS = ("META-INF", "Overlay", "bin", "system", "customize.sh", "vanadium.sh", "hot-apply.sh", "service.sh", "uninstall.sh", "module.prop")`.
  - `build_zip(root: Path, out: Path) -> list[str]`: stores entries with `/` separators and skips files named `.placeholder`.
- CLI: `python3 ci/release.py check` (writes `version`, `version_code`, `webview_version`, `config_version`, `webview_commit`, `config_commit`, `is_newer` to `$GITHUB_OUTPUT`), `prepare --version V --version-code C --repo OWNER/NAME`, and `package <zip path>`.

- [ ] **Step 1: Write the failing tests** (`ci/test_release.py`, pytest), with values from the spec:

```python
assert parse_webview_version("version 158.0.8127.92.0") == "158.0.8127.92.0"
assert parse_webview_version("Vanadium version 157.0.8103.38.0") == "157.0.8103.38.0"
assert parse_config_version("Vanadium Config version 228") == 228
assert parse_config_version("update readme") is None
assert version_code("2026-11-24T10:52:00.000+00:00", "2026-12-01T16:03:12.000+00:00") == 26120116
assert module_version("158.0.8127.92.0", 228) == "158.0.8127.92.0-config228"
assert needs_release("158.0.8127.92.0-config228", 26120116, "158.0.8127.92.0", 26112410) is True
assert needs_release("x", 5, "x", 5) is False
# latest(): skips a non-matching newest commit and returns the next one's value, id and date
# require_default_branch({"default_branch": "17-qpr2"}) raises SystemExit; {"default_branch": "17"} → None
# update_module_prop keeps id/name/author/description lines and replaces version/versionCode/updateJson
# render_update_json("158.0.8127.92.0-config228", 26120116, "zenwav/ungoogled-chromium-WebView") parses to
#   {"version": ..., "versionCode": 26120116,
#    "zipUrl": "https://github.com/zenwav/ungoogled-chromium-WebView/releases/download/v158.0.8127.92.0-config228/Vanadium-WebView-158.0.8127.92.0-config228.zip",
#    "changelog": "https://gitlab.com/grapheneos/platform_external_vanadium/-/commits/17?ref_type=heads"}
# build_zip(repo root) includes "hot-apply.sh", "vanadium.sh", "META-INF/com/google/android/update-binary",
#   "Overlay/WebViewOverlay29.apk", "bin/curl64.zip"; excludes anything under docs/, tests/, ci/, and any ".placeholder"
```

- [ ] **Step 2: Run and see them fail**

Run: `python -m pytest ci -q`. Expected: FAIL.

- [ ] **Step 3: Implement `ci/release.py`**

`check` uses `urllib.request` with `User-Agent: vanadium-update-checker`. It fetches:
- the project JSON (to check the default branch)
- `.../repository/commits?ref_name=17&path=<path>&per_page=20` for each path

It reads the current `update.json`.

- [ ] **Step 4: Run and see them pass**

Run: `python -m pytest ci tests -q`. Expected: all pass.

- [ ] **Step 5: Live smoke check (read-only network)**

Run: `GITHUB_OUTPUT=gh_out.txt python ci/release.py check && cat gh_out.txt && rm gh_out.txt`. Expected: `version=158.0.8127.92.0-config228` (or newer), `is_newer=true`.

- [ ] **Step 6: Commit** (`ci(vanadium): add release helper for version check, prepare and packaging`)

---

### Task 9: One-time workflow edit on `main`

GitHub runs scheduled workflows only from the default branch, so this file can't live on `vanadium`. After this edit, the workflow is a thin wrapper around `ci/release.py`, which lives on `vanadium`. Every later CI change happens on `vanadium` only.

**Files:**
- Modify (in the existing checkout `D:\github-workspace\vanadium\ungoogled-chromium-WebView`, on branch `main`; no new branch): `.github/workflows/check-vanadium-update.yml`

- [ ] **Step 1: Confirm the checkout is on a clean, current `main`**

Run: `cd /d/github-workspace/vanadium/ungoogled-chromium-WebView && git status -sb`. Expected: `## main...origin/main` with no changes listed.

- [ ] **Step 2: Edit the workflow**

Keep the triggers, permissions, the `ref: vanadium` checkout, the commit step and the release action. Then:
- Replace the inline-Python step with `python3 ci/release.py check` (id `upstream`).
- Replace the sed/heredoc/zip lines with:
  - `python3 ci/release.py prepare --version "$VERSION" --version-code "$VCODE" --repo "${{ github.repository }}"`
  - `python3 ci/release.py package "$ZIP_NAME"`
  - the existing `sha256sum` line
- Release body:
  - mention `Vanadium Config: ${{ steps.upstream.outputs.config_version }}`, alongside the WebView version and both upstream commit links
  - for installation, say: Android 14+, arm64, KernelSU plus a metamodule; reboot after a first install, then select Vanadium in Developer options; WebView updates apply without a reboot

- [ ] **Step 3: Verify it parses and references only real outputs**

Run: `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/check-vanadium-update.yml'))"`, then `grep -o 'steps.upstream.outputs.[a-z_]*' .github/workflows/check-vanadium-update.yml | sort -u`. Expected: no error, and every listed key is one of `check`'s outputs from Task 8.

- [ ] **Step 4: Commit** (`ci: use ci/release.py for the Vanadium module release`)

**Push order (for the owner, not done here):** push `vanadium` and `main` back to back, before the next 06:00 UTC scheduled run. The old workflow can't package the new layout, and the new workflow needs `ci/release.py` on `vanadium`.

---

### Task 10: On-device acceptance (the owner runs these on the Poco; the implementer prepares the zip and the checklist)

- [ ] **Step 1: Build the test zip**

In `ugc-vanadium`, run `python ci/release.py package ../Vanadium-WebView-test.zip`. Expected: the file exists.

- [ ] **Step 2: Hand over the checklist**

Give the owner this list. `su` means `adb shell su -c '…'` or a root terminal.

1. **Move from the current release.** Flash the zip in the KernelSU manager. Expect the two REBOOT lines. Reboot, then:
   - `pm list packages -s -f app.vanadium.config` and `pm list packages -s -f app.vanadium.webview` each show a `/system/...` path, so both are system apps with no `/data` copy
   - Developer options still shows Vanadium selected
   - `grep description /data/adb/modules/Vanadium-WebView/module.prop` shows the ✅ string
2. **Re-flash the same zip.** Expect "already up to date", no download and no reboot button.
3. **Config-only.** Run `sed -i 's/^config .*/config 0/' /data/adb/modules/Vanadium-WebView/.vanadium-sha256`, then flash. Expect the Config REBOOT line and KernelSU's Reboot button. Reboot, then check one file per package.
4. **WebView hot update.** Run `sed -i 's/^webview .*/webview 0/' /data/adb/modules/Vanadium-WebView/.vanadium-sha256`, then flash from the Update button if one is offered, otherwise from storage. Expect the HOT line; web content apps restart. Then:
   - `pm list packages -s -f app.vanadium.webview` shows a `/data/app/...` path (the update is live; otherwise check `/data/adb/modules/Vanadium-WebView/hot-apply.log`)
   - after a reboot, the same command shows the `/system/...` path again (the `/data` copy was removed), and Vanadium is still selected
   - `stat -c %h /system/app/VanadiumWebView/VanadiumWebView.apk` prints `1` (no hard link)
5. **Status states.** In Developer options select Google's WebView and reboot → ⚠️. Select Vanadium again and reboot → ✅.
6. **Uninstall.** Remove the module and reboot. `pm list packages | grep vanadium` is empty, and web content uses the stock WebView.
7. **CI.** After the merge, run "Update & Release Vanadium WebView Module" with `force_release`. Check the release tag `v<webview>-config<N>`, that the zip contents match `ZIP_CONTENTS`, and that `update.json` has the new versionCode.

- [ ] **Step 3: Record the results** reported back by the owner. Fix any failures on `vanadium` before the owner pushes.

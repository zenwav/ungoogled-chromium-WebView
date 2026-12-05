# Vanadium WebView module: design

Date: 2026-12-05 (revision 4)
Status: approved (revision 3), with revision 4 changes from the owner's follow-up answers

Revision 4 changes:
- All work goes on the existing `vanadium` branch; no new branches.
- No hard links. A hard link would show a link count of 2, plus (for Android's copy) the `apk_data_file` label, on a `/system` path; see "Detection".
- Package state comes from `pm list packages`, not `dumpsys package`.
- The status line no longer shows versions.
Target: the `vanadium` branch of `zenwav/ungoogled-chromium-WebView` (module id `Vanadium-WebView`). Its release workflow `check-vanadium-update.yml` lives on `main`.

## Intent

This is a personal KernelSU module that makes GrapheneOS's **Vanadium WebView** the WebView on the owner's phone, so apps use it instead of Google's. It also installs **Vanadium Config**, which carries GrapheneOS's runtime flag settings for the WebView. The design ports the good ideas from `LeanxModulostk/VanadiumWebviewManager` into the owner's existing module. It does not fork that module.

The phone is a Poco X8 Pro Max (arm64, 64-bit only) on HyperOS 3 (Android 16), rooted with KernelSU and the NoMount metamodule. If the phone or ROM changes, the owner will ask for the module to be adapted.

## Goals

- Install Vanadium WebView (`app.vanadium.webview`) and Vanadium Config (`app.vanadium.config`) as **system apps**, served from the module's `system/app` folder.
- Keep **one copy** of each APK on disk after every reboot. Between a no-reboot update and the next reboot, extra copies exist: the previous version, which the metamodule still serves, and Android's `/data` copy of the new version.
- Add **no new detectable traces**: no hard links, and every file the module serves under `/system` is a normal `system_file` with a link count of 1.
- First install: tell the user to reboot.
- **WebView updates:** no reboot, and running apps switch to the new version **immediately**. Apps being killed or restarted is acceptable.
- **Config-only updates:** a normal install. Running apps keep the old Config, and the user is told to reboot. KernelSU's manager shows its Reboot button, and the installer prints why.
- The owner always does a full reboot, so the design doesn't consider soft reboots.
- Never change which WebView is selected. The user picks Vanadium in Developer options, so they can switch away if it breaks.
- Work with the owner's three metamodules: **NoMount**, **Meta Magic Mount RS** and **Hybrid Mount**. No metamodule-specific code.
- CI keeps publishing releases with `update.json` whenever **either** the WebView or Config changes upstream.

## Non-goals

- Vanadium Browser, a WebUI, an action button, disabling the stock WebViews, a boot counter, and auto-selecting the WebView.
- Magisk, APatch, 32-bit or multilib APKs, and other ROMs.
- Other metamodules, such as meta-overlayfs. They may work but aren't designed for or tested.
- Renaming the overlay's "Cromite WebView" label. It belongs to `com.android.webview`, which HyperOS doesn't ship.
- Pinning the APK version inside the zip. The installer takes what GitLab branch `17` has at flash time and verifies it by checksum.

## Anti-goals (failure even if it "works")

- Two copies of the same WebView version left on disk after a reboot.
- A flash that reports success while nothing was installed.
- The module install being cut short because Android killed the KernelSU manager mid-flash.
- Losing a working WebView when moving from the current release to this one.
- Breaking KernelSU's update detection by rewriting `version`/`versionCode` on the device.

## Verified facts this design rests on

Each of these was checked in source or on the live servers on 2026-12-05.

- **APKs:**
  - WebView: `prebuilt/arm64/VanadiumWebView.apk` (181 MiB, 64-bit libraries only).
  - Config: `prebuilt/VanadiumConfig.apk` (11 MiB, data only).
  - Both are on GitLab `grapheneos/platform_external_vanadium`, branch `17` (the default branch; `17-qpr2` also exists).
  - Both have `minSdkVersion=34` and are signed with SHA-256 cert `c6adb8b8…dbb3`. The existing overlay already lists `app.vanadium.webview` with this cert.
- **Change check:** `HEAD https://gitlab.com/api/v4/projects/grapheneos%2Fplatform_external_vanadium/repository/files/<url-encoded path>?ref=17` returns `x-gitlab-content-sha256` and `x-gitlab-size`.
- **Commit titles:** WebView commits are titled `version 158.0.8127.92.0`. Config commits are titled `Vanadium Config version 228`. They update on separate commits.
- **The allowed-WebView list is read once at boot.** Android stores it at boot (AOSP `SystemImpl`), and the overlay is a static RRO. So a first install always needs a reboot.
- **Config must be a system app.** It is built with `forceQueryable`, which Android honours only for system apps (AOSP `AppsFilterImpl`).
- **Mismatched versions are safe.** Each Config entry carries a WebView version range (`VanadiumConfParser`, Vanadium patch 0185).
- **Config only applies at process start.** Chromium feature flags are fixed when a process starts, so a running app picks up a new Config only when it restarts. Updating the WebView package makes Android kill every app that has it loaded.
- **JIT stays on.** On HyperOS the V8 and Wasm JIT stay on with or without Config.
- **KernelSU hot install** (`ksud/src/hot_install.rs`, `installer.sh`):
  - `customize.sh` sets `MODULE_HOT_INSTALL_REQUEST=true` and optionally `MODULE_HOT_RUN_SCRIPT=<file>`. The installer sets `KSU_HAS_HOT_INSTALL=true` when it is supported.
  - After the install script succeeds, ksud moves the live module folder into a trash folder (deleted at the next boot) and the staged folder into its place.
  - It then runs the run script in init's mount namespace, with stdin `/dev/null` and SIGPIPE ignored, and waits up to 30 s.
  - `system/` and `service.sh` changes take effect at the next boot.
- **The KernelSU manager loads the WebView in its main process:**
  - `GithubMarkdown.kt` renders the changelog in the Update dialog.
  - `WebUIActivity` has no separate process.
  - So updating the WebView *during* the flash would make Android kill the manager, which is what streams the installer's output. KernelSU's `su` moves itself out of the app's cgroup (`switch_cgroups`), so it survives the kill, but the installer can still fail partway through.
- **`uninstall.sh` timing:** KernelSU runs it during post-fs-data, before `pm` works.
- **The three metamodules:**
  - **NoMount:** VFS redirection to the module folder. Each backing file is pinned, so after a hot install it keeps serving the old file until reboot. One copy.
  - **Meta Magic Mount RS:** bind-mounts files straight from the module folder (`mount_bind`), using tmpfs only for directory skeletons. Same pinning; one copy.
  - **Hybrid Mount:** the default `overlay` mode `fs::copy`s module files into tmpfs (RAM) or a fresh ext4 image *on every boot*. Its `magic` and `vfs` modes work from the module folder. This can be set per module in its WebUI or `[rules]`.
  - All three let KernelSU do the hot install, and none rewrites module files at install time.
  - `/data/adb/metamodule` exists when a metamodule is installed.
- **System-app updates:** `pm install -r` on a system app adds a copy in `/data/app`. `pm uninstall-system-updates <pkg>` returns it to the system copy.
- **SELinux labels:** files `customize.sh` creates after extraction need `set_perm … u:object_r:system_file:s0`.

## Approaches considered

1. **Fork VanadiumWebviewManager and strip out the Browser.** Rejected: more removal than reuse, its `pm`-during-post-fs-data bugs, and no CI.
2. **Port its ideas into the owner's module.** Chosen. Within that:
   - a. **Regular apps** (Config with `--force-queryable`). Rejected: the owner wants system apps.
   - b. **System apps, reboot for every update.** Rejected: the owner wants immediate, no-reboot updates.
   - c. **System apps, hot updates through `pm install -r` after the module swap, with the extra `/data` copy removed at the next boot.** Chosen.
     - It gives immediate updates, and one copy of each APK after a reboot.
     - An earlier revision hard-linked the module's file to Android's copy to save space before the reboot. That was dropped because NoMount passes the backing file's link count and SELinux label through to the `/system` path.

## Design

### Module layout

| Path in module | Source |
|---|---|
| `system/app/VanadiumWebView/VanadiumWebView.apk` | Downloaded or carried over at flash time; not in the zip |
| `system/app/VanadiumConfig/VanadiumConfig.apk` | Same |
| `system/<overlay dir>/WebViewOverlay.apk` | `Overlay/WebViewOverlay29.apk`, using the existing overlay-folder detection (HyperOS gives `system/product/overlay`) |
| `.vanadium-sha256` | Written at flash time: the SHA-256 of each APK (`webview <sha>` and `config <sha>`) |
| `.pending-install` | Written only in HOT mode: which packages changed (`config` and/or `webview`) |
| `hot-apply.sh` | Shipped in the zip; KernelSU runs it after a hot install |

Keep the existing LineageOS `system/product/app` branch. APKs that `customize.sh` writes get mode `0644` and directories `0755`, owned by root and labelled `u:object_r:system_file:s0`.

### Install (`customize.sh`)

1. **Requirements.** Abort with a clear message unless all of these hold: `API >= 34`, `ARCH = arm64`, KernelSU (`$KSU`), and a metamodule present (`/data/adb/metamodule`).
2. **Check what changed.** For each package, send a HEAD request to GitLab for the expected SHA-256 and size. **Abort** if the request fails or a header is missing. Compare it with the live module's SHA-256 (from `.vanadium-sha256`, or by hashing the live APK if that file is missing) to mark the package **changed** or **unchanged**.
3. **Choose the mode.**
   - **Set up** means all of these hold:
     - `KSU_HAS_HOT_INSTALL = true`
     - `dumpsys webviewupdate` mentions `app.vanadium.webview`
     - both packages are system apps: `pm list packages -s -f <pkg>` prints a line ending exactly in `=<pkg>`
     - the live module `/data/adb/modules/Vanadium-WebView` contains both APKs
   - **HOT:** set up, and either the WebView changed (Config may have changed too) or nothing changed (a re-flash).
   - **REBOOT:** everything else. That covers a first install, the move from the current release, a broken mount, and a **Config-only** change.
4. **Stage both APKs** into `$MODPATH` (Config, then WebView):
   - **Unchanged:** copy the live APK into `$MODPATH` (no hard link). Don't download.
   - **Changed:** download with the bundled curl (Cloudflare DNS, retries) and verify the SHA-256 and size. Abort on any failure.
   - Set permissions and labels, then write `.vanadium-sha256`.
5. **HOT mode:**
   - Write `.pending-install` listing the changed packages (it may be empty).
   - `export MODULE_HOT_INSTALL_REQUEST=true` and `MODULE_HOT_RUN_SCRIPT=hot-apply.sh`.
   - Print "No reboot needed", adding "updating the WebView now" if it changed.
   - Do **not** run `pm` from `customize.sh`; see the KernelSU manager fact above.
6. **REBOOT mode:** run no `pm install` and don't request a hot install, so KernelSU shows its Reboot button. Print one of:
   - **First install or the move from the current release:** "Reboot to finish", then where to select Vanadium: Settings → Developer options → WebView implementation.
   - **Config-only change:** "Vanadium Config updated. Reboot to apply it; apps keep the previous Config until then."
   - After the reboot, Android finds the newer system copy and drops any older `/data` copy by itself, leaving one file.

### Hot apply (`hot-apply.sh`, run by KernelSU right after the hot swap)

Start a detached background job (`setsid`, output to a log in the module folder), then return immediately so KernelSU can finish and report success. The job:

1. For each package in `.pending-install`, Config first and the WebView last:
   - `pm install -r -S <size>`, streaming the module's APK on stdin (as VanadiumWebviewManager's `vmgr.sh` does). Installing the WebView makes Android restart every app using it. That's intended, and it may close the KernelSU manager if its changelog view had loaded the WebView. The module install has already finished by then.
   - The module's APK stays a separate file. The next boot removes Android's `/data` copy (see "Boot").
2. Remove `.pending-install` and refresh the status line (below).

Config is installed before the WebView, so the apps Android restarts after the WebView update also load the new Config. In HOT mode the WebView is always in the list whenever anything is: Config-only changes take REBOOT mode, and a re-flash with no changes leaves the list empty.

The previous version's file stays in KernelSU's trash folder until the next reboot, because the metamodule still serves it as the system copy. That is unavoidable without a reboot.

### Boot (`service.sh`)

1. Wait for `sys.boot_completed = 1`.
2. **Fold back the `/data` copy.** For each package that is a system app running from a `/data/` path (`pm list packages -s -f`), run `pm uninstall-system-updates <pkg>` only when that file has the **same content** as the module's APK (SHA-256 from `.vanadium-sha256`). Leave any `/data` copy with different content alone. Config first, the WebView last.
3. **Status:** rewrite only the `description=` line of the live `module.prop` with one of:
   - Vanadium is the active WebView
   - installed but not selected: "pick it in Developer options"
   - not in Android's allowed list: "metamodule not mounting?"

   **Never touch `version=` or `versionCode=`.**

### Uninstall (`uninstall.sh`)

Keep the current pattern: run in the background, wait for `sys.boot_completed`, then `pm uninstall` both packages. This removes any `/data` copies; the system copies disappear with the module, and Android falls back to the default WebView.

### Moving from the current release

The current release has a system copy plus a `/data` copy of the WebView, and no Config. That fails the HOT conditions, so it takes REBOOT mode. After the reboot:
- Config is a new system app.
- If the `/data` WebView has the same content as the module's, the fold-back removes it.
- If the module's APK is newer, Android drops the older `/data` copy itself.

The module id and `updateJson` URL don't change.

### Detection (checked against DuckDetector, `eltavine/Duck-Detector-Refactoring` at e239af0)

- **What DuckDetector looks at:**
  - Package names, through `getInstalledPackages`. It doesn't flag Vanadium or GrapheneOS packages; "grapheneos" appears only in its attestation data.
  - `/proc/self/maps` for zygisk/riru/magisk patterns.
  - Map-entry identity (device and inode from maps vs `stat(path)`).
  - Mount anomalies, and `framework-res.apk` mapped from 3 or more devices.
- **What it doesn't look at:** link counts or SELinux labels of `/system` files.
- **Why no hard links:** NoMount answers `stat()` on its virtual files with a virtual inode and device but the **backing file's link count**, and answers `getxattr` (SELinux label) from the backing file. A hard link would therefore show a link count of 2, and for Android's copy the `apk_data_file` label, on a `/system/app` path. DuckDetector doesn't check this today, but it's a new anomaly that any detector could check.
- **What remains:** separate copies, each with a link count of 1 and the `system_file` label.

### Metamodule notes (no code; README and testing only)

- **NoMount, Meta Magic Mount RS:** one copy at rest; nothing to configure.
- **Hybrid Mount:** set this module to **Magic** or **VFS** mode in Hybrid Mount's WebUI. In the default Overlay mode, Hybrid Mount copies the 190 MiB of APKs into RAM (tmpfs) or a fresh image on every boot.

### CI (`check-vanadium-update.yml` on `main`, working on branch `vanadium`)

- Read the latest commit for **each** path, `prebuilt/arm64/VanadiumWebView.apk` and `prebuilt/VanadiumConfig.apk`:
  - WebView version: regex on `version X.Y.Z.W(.V)`
  - Config version: regex on `Vanadium Config version (\d+)`
  - each commit's date
- Module `version = <webview>-config<N>` (for example `158.0.8127.92.0-config228`).
- `versionCode` = `YYMMDDHH` of the newer of the two commit dates. Release when it is above `update.json`'s value or the version string differs.
- Tag `v<version>`. Keep the existing steps that update `module.prop` and `update.json`, commit, zip and release. Update the zip contents (add `hot-apply.sh`, leave out `docs/`).
- **Fail loudly** if GitLab's `default_branch` is no longer `17`.

### README (vanadium branch)

Rewrite it to cover:
- what the module installs (WebView and Config, both as system apps)
- requirements: Android 14+, arm64, KernelSU plus a metamodule, with the Hybrid Mount mode note
- first install (reboot, then select Vanadium) versus updates (no reboot)
- uninstalling

Remove the outdated Trichrome and Browser claims.

## Testing (on the Poco, NoMount)

1. **Fresh install with no Vanadium present.** Flash and check that REBOOT mode is chosen. Reboot, then check that both packages are `SYSTEM`, Vanadium is selectable, and web content works.
2. **Move from the current release:**
   - Install the current release, then flash the new zip. Check that it takes REBOOT mode.
   - After the reboot: Config is a system app, the WebView has one copy, and the selection is unchanged.
3. **Hot update with nothing changed.** Flash the same zip again.
   - Check: HOT mode, no download, no `pm install`, and no reboot prompt.
4. **Config-only change.** Simulate one by writing a dummy value for `config` in the live `.vanadium-sha256`.
   - Check: REBOOT mode, the Config message, and KernelSU's Reboot button.
   - After the reboot: Config is the new copy, there's one file per package, and the selection is unchanged.
5. **Hot update with a changed WebView.** Simulate one by writing a dummy value for `webview` in the live `.vanadium-sha256`. The installer then treats the WebView as changed: it downloads it and reinstalls the same version, which Android allows. Or wait for a real release.
   - Check: the flash finishes, then apps showing web content restart on the new version.
   - Check that `pm list packages -s -f app.vanadium.webview` shows a `/data/app` path before the reboot and the `/system` path after it.
   - After the next reboot: one file per package, and the selection is unchanged.
6. **Flash from the Update button** (the changelog dialog loads the WebView). Check that the install completes even if the manager closes afterwards.
7. **Status line.** Check each state: Vanadium selected, not selected, and module disabled.
8. **Uninstall.** Both packages are gone, and Android uses the stock WebView.
9. **CI.** Run the workflow by hand with `force_release`; check the version, versionCode, tag and zip contents.

## Left to the builder

- Exact `dumpsys` parsing, curl flags and message wording.
- Whether to keep `common/install.sh` or move everything into `customize.sh`.
- Dropping the 32-bit `bin/curl.zip`.
- Shared helpers between `service.sh` and `hot-apply.sh`.

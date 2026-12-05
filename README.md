# Vanadium WebView

A KernelSU module that installs GrapheneOS's **Vanadium WebView** and **Vanadium Config** as system apps, so apps use Vanadium instead of Google's WebView.

- **Vanadium WebView** (`app.vanadium.webview`): the hardened, Chromium-based WebView from GrapheneOS.
- **Vanadium Config** (`app.vanadium.config`): GrapheneOS's runtime settings for the WebView. It has to be a system app for other apps to see it.

Both APKs are downloaded from GrapheneOS's GitLab when you flash the module, and checked against GitLab's SHA-256 before they're installed.

## Requirements

- Android 14 or newer (API 34+), arm64.
- KernelSU with a metamodule. NoMount and Meta Magic Mount RS need no setup. With Hybrid Mount, set this module to **Magic** or **VFS** mode in Hybrid Mount's WebUI; the default Overlay mode copies the APKs into RAM on every boot.
- An internet connection while flashing.

## First install

1. Flash the zip in the KernelSU manager.
2. Reboot.
3. Open **Settings → Developer options → WebView implementation** and select **Vanadium**.

The module never changes which WebView is selected, so you can always switch back to another one.

## Updates

New releases appear in the KernelSU manager.

- **WebView update:** no reboot needed. Apps showing web content restart once and use the new version immediately.
- **Config-only update:** reboot to apply it. Apps keep the previous Config until then.

After a no-reboot update, Android briefly keeps a second copy of the WebView; the next boot removes it, leaving one copy of each APK.

## Status

The module's description in the KernelSU manager shows whether Vanadium is the active WebView, is installed but not selected, or isn't in Android's WebView list (usually a metamodule problem). If a no-reboot update couldn't be installed, it says so; reboot to finish the update.

## Uninstalling

Remove the module in the KernelSU manager and reboot. Android falls back to its default WebView.

## Credits

- Original module: WebView Changer by Lordify (https://gitlab.com/Lordify/webview-changer)
- GrapheneOS, for Vanadium
- topjohnwu, for Magisk
- Tiann, for KernelSU
- Zackptg5, for MMT-Extended
- F3FFO, for the Open WebView module

## License

GNU General Public License v2.0 or later. See [LICENSE](LICENSE).

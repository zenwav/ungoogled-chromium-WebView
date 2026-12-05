import os
import shutil

from conftest import REPO, Sandbox, q, run_script, run_sh, wait_for

WV_REL = "system/app/VanadiumWebView/VanadiumWebView.apk"
CFG_REL = "system/app/VanadiumConfig/VanadiumConfig.apk"
STATUS_ACTIVE = "✅ Active: Vanadium is the system WebView"
STATUS_REBOOT_PENDING = "⚠️ Update not applied yet: reboot to finish it (see hot-apply.log)"
WVU_ACTIVE = ("  Current WebView package (name, version): (app.vanadium.webview, 1)\n  WebView packages:\n"
              "    Valid package app.vanadium.webview (versionName: 1, versionCode: 1, targetSdkVersion: 36) "
              "is  installed/enabled for all users\n")


def module(tmp_path, pending):
    mod = tmp_path / "mod"
    for rel, data in ((WV_REL, b"webview"), (CFG_REL, b"cfg12")):  # 7 and 5 bytes
        (mod / rel).parent.mkdir(parents=True, exist_ok=True)
        (mod / rel).write_bytes(data)
    (mod / "module.prop").write_bytes(b"id=Vanadium-WebView\nversion=1\nversionCode=2\ndescription=old\n")
    if pending is not None:
        (mod / ".pending-install").write_text(pending)
    return mod


def description(mod):
    for line in (mod / "module.prop").read_text(encoding="utf-8").splitlines():
        if line.startswith("description="):
            return line[len("description="):]


def installs(sb):
    return [c for c in sb.call_lines() if c.startswith("pm install")]


def test_apply_pending_order(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)
    mod = module(tmp_path, "config\nwebview\n")
    inodes = [os.stat(mod / rel).st_ino for rel in (CFG_REL, WV_REL)]
    run_sh(sb, f"vwv_apply_pending {q(mod)}")
    assert installs(sb) == ["pm install -r -S 5", "pm install -r -S 7"]
    assert [os.stat(mod / rel).st_ino for rel in (CFG_REL, WV_REL)] == inodes
    assert not (mod / ".pending-install").exists()
    assert description(mod) == STATUS_ACTIVE


def test_apply_pending_continues_after_failure(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)
    sb.record_chmod()
    mod = module(tmp_path, "config\nwebview\n")
    failing_config = """
vwv_pm_install() {
  case "$1" in *VanadiumConfig*) echo "Failure [INSTALL_FAILED_TEST]"; return 1 ;; esac
  pm install -r -S "$(wc -c < "$1" | tr -d ' ')" < "$1"
}
"""
    run_sh(sb, f"umask 0; vwv_apply_pending {q(mod)}", extra=failing_config)
    assert installs(sb) == ["pm install -r -S 7"]
    log = mod / "hot-apply.log"
    assert log.read_text().splitlines() == ["install of config failed: Failure [INSTALL_FAILED_TEST]"]
    assert sb.modes_set(log) == ["0644"]
    assert not (mod / ".pending-install").exists()
    # A failed no-reboot install must not look like success; a reboot applies the module's copy.
    assert description(mod) == STATUS_REBOOT_PENDING


def test_apply_pending_success_leaves_no_log(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)
    mod = module(tmp_path, "webview\n")
    (mod / "hot-apply.log").write_text("install of webview failed: an older failure\n")
    run_sh(sb, f"vwv_apply_pending {q(mod)}")
    assert installs(sb) == ["pm install -r -S 7"]
    assert not (mod / "hot-apply.log").exists()
    assert description(mod) == STATUS_ACTIVE


def test_apply_pending_empty_is_status_only(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)
    for pending in ("", None):
        mod = module(tmp_path, pending)
        run_sh(sb, f"vwv_apply_pending {q(mod)}")
        assert installs(sb) == []
        assert description(mod) == STATUS_ACTIVE
        shutil.rmtree(mod)


def test_hot_apply_script_detaches(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)
    mod = module(tmp_path, "webview\n")
    for name in ("vanadium.sh", "hot-apply.sh"):
        shutil.copy2(REPO / name, mod / name)
    r = run_script(sb, mod / "hot-apply.sh", cwd=mod)
    assert r.returncode == 0
    assert wait_for(lambda: not (mod / ".pending-install").exists())
    assert wait_for(lambda: installs(sb) == ["pm install -r -S 7"])
    assert wait_for(lambda: description(mod) == STATUS_ACTIVE)
    assert not (mod / "hot-apply.log").exists()

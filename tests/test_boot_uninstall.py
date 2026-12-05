import shutil

from conftest import REPO, Sandbox, run_script, sh_path, sha256, wait_for

WV_REL = "system/app/VanadiumWebView/VanadiumWebView.apk"
CFG_REL = "system/app/VanadiumConfig/VanadiumConfig.apk"
STATUS_ACTIVE = "✅ Active: Vanadium is the system WebView"
WVU_ACTIVE = ("  Current WebView package (name, version): (app.vanadium.webview, 1)\n  WebView packages:\n"
              "    Valid package app.vanadium.webview (versionName: 1, versionCode: 1, targetSdkVersion: 36) "
              "is  installed/enabled for all users\n")


def boot_module(tmp_path, data_copy: bytes):
    sb = Sandbox(tmp_path)
    sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)
    mod = tmp_path / "mod"
    for rel, data in ((WV_REL, b"webview-apk"), (CFG_REL, b"config-apk")):
        (mod / rel).parent.mkdir(parents=True, exist_ok=True)
        (mod / rel).write_bytes(data)
    (mod / ".vanadium-sha256").write_text(f"webview {sha256(b'webview-apk')}\nconfig {sha256(b'config-apk')}\n")
    (mod / ".pending-install").write_text("webview\n")  # left over from an interrupted hot apply
    (mod / "module.prop").write_bytes(b"id=Vanadium-WebView\nversion=1\nversionCode=2\ndescription=old\n")
    for name in ("vanadium.sh", "service.sh", "uninstall.sh"):
        shutil.copy2(REPO / name, mod / name)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "base.apk").write_bytes(data_copy)
    sb.fixture("pm_list_app.vanadium.webview", f"package:{sh_path(data_dir / 'base.apk')}=app.vanadium.webview\n")
    sb.fixture("pm_list_app.vanadium.config",
               "package:/system/app/VanadiumConfig/VanadiumConfig.apk=app.vanadium.config\n")
    env = {"VWV_DATA_PREFIX": sh_path(data_dir) + "/"}
    return sb, mod, env


def test_service_folds_back_and_sets_status(tmp_path):
    sb, mod, env = boot_module(tmp_path, b"webview-apk")
    r = run_script(sb, mod / "service.sh", env=env)
    assert r.returncode == 0, r.stderr
    folds = [c for c in sb.call_lines() if c.startswith("pm uninstall-system-updates")]
    assert folds == ["pm uninstall-system-updates app.vanadium.webview"]
    assert not (mod / ".pending-install").exists()
    assert (mod / "module.prop").read_text(encoding="utf-8").splitlines() == [
        "id=Vanadium-WebView", "version=1", "versionCode=2", f"description={STATUS_ACTIVE}"]


def test_service_skips_different_content(tmp_path):
    sb, mod, env = boot_module(tmp_path, b"something-else")
    r = run_script(sb, mod / "service.sh", env=env)
    assert r.returncode == 0, r.stderr
    assert not [c for c in sb.call_lines() if c.startswith("pm uninstall-system-updates")]


def test_uninstall_waits_then_removes_both(tmp_path):
    sb, mod, env = boot_module(tmp_path, b"x")
    r = run_script(sb, mod / "uninstall.sh", env=env)
    assert r.returncode == 0, r.stderr
    expected = ["pm uninstall app.vanadium.config", "pm uninstall app.vanadium.webview"]
    assert wait_for(lambda: sb.call_lines()[-2:] == expected)

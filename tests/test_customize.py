import os
import shutil
import zipfile

import pytest

from conftest import INSTALLER_FUNCS, REPO, Sandbox, _STUBS, _run, q, sh_path, sha256

WV_REL = "system/app/VanadiumWebView/VanadiumWebView.apk"
CFG_REL = "system/app/VanadiumConfig/VanadiumConfig.apk"
WV_DATA = b"WEBVIEW-NEW" * 50
CFG_DATA = b"CONFIG-NEW" * 20
SYS_WV = "package:/system/app/VanadiumWebView/VanadiumWebView.apk=app.vanadium.webview\n"
SYS_CFG = "package:/system/app/VanadiumConfig/VanadiumConfig.apk=app.vanadium.config\n"
WVU_ACTIVE = ("  Current WebView package (name, version): (app.vanadium.webview, 1)\n  WebView packages:\n"
              "    Valid package app.vanadium.webview (versionName: 1, versionCode: 1, targetSdkVersion: 36) "
              "is  installed/enabled for all users\n")
WVU_MISSING = ("  Current WebView package (name, version): (com.google.android.webview, 1)\n  WebView packages:\n"
               "    Valid package com.google.android.webview (versionName: 1, versionCode: 1, targetSdkVersion: 36) "
               "is  installed/enabled for all users\n")

REBOOT_LINES = ["- Reboot to finish.",
                "- After rebooting, select Vanadium: Settings → Developer options → WebView implementation."]
CONFIG_LINE = "- Vanadium Config updated. Reboot to apply it; apps keep the previous Config until then."
HOT_WV_LINE = "- No reboot needed. Updating the WebView now; apps using it will restart."
HOT_NOOP_LINE = "- No reboot needed. Vanadium is already up to date."

MODULE_FILES = ["customize.sh", "vanadium.sh", "hot-apply.sh", "module.prop", "Overlay", "bin", "system"]


def head(data: bytes) -> str:
    return f"HTTP/1.1 200 OK\r\nx-gitlab-content-sha256: {sha256(data)}\r\nx-gitlab-size: {len(data)}\r\n"


class Install:
    """A KernelSU-like install: module files extracted into MODPATH, then customize.sh sourced."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.sb = Sandbox(tmp_path)
        self.mod = tmp_path / "modpath"
        self.live = tmp_path / "live"
        self.live.mkdir()
        self.root = tmp_path / "root"
        (self.root / "system/product/overlay").mkdir(parents=True)
        self.meta = tmp_path / "metamodule"
        self.meta.mkdir()
        self.tmpdir = tmp_path / "tmpdir"
        self.tmpdir.mkdir()
        for name in MODULE_FILES:
            src = REPO / name
            if src.is_dir():
                shutil.copytree(src, self.mod / name)
            elif src.exists():
                self.mod.mkdir(exist_ok=True)
                shutil.copy2(src, self.mod / name)
        self.sb.fixture("head_webview", head(WV_DATA))
        self.sb.fixture("head_config", head(CFG_DATA))
        self.sb.fixture("apk_webview", WV_DATA)
        self.sb.fixture("apk_config", CFG_DATA)
        self.sb.fixture("dumpsys_webviewupdate", WVU_MISSING)

    def live_apk(self, rel, data: bytes):
        (self.live / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.live / rel).write_bytes(data)

    def set_up(self, wv: bytes, cfg: bytes):
        """An install of this module that already took effect (both system apps, overlay active)."""
        self.live_apk(WV_REL, wv)
        self.live_apk(CFG_REL, cfg)
        (self.live / ".vanadium-sha256").write_text(f"webview {sha256(wv)}\nconfig {sha256(cfg)}\n")
        self.sb.fixture("pm_list_app.vanadium.webview", SYS_WV)
        self.sb.fixture("pm_list_app.vanadium.config", SYS_CFG)
        self.sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)

    def run(self, **env):
        base = {
            "MODPATH": sh_path(self.mod), "TMPDIR": sh_path(self.tmpdir), "API": "36", "ARCH": "arm64",
            "KSU": "true", "KSU_HAS_HOT_INSTALL": "true", "VWV_LIVE_DIR": sh_path(self.live),
            "VWV_METAMODULE": sh_path(self.meta), "VWV_ROOT": sh_path(self.root),
            "MODULE_HOT_INSTALL_REQUEST": None, "MODULE_HOT_RUN_SCRIPT": None,
        }
        base.update(env)
        script = "\n".join([self.sb.prelude(base), INSTALLER_FUNCS, '. "$MODPATH/customize.sh"',
                            'echo "HOT=$MODULE_HOT_INSTALL_REQUEST RUN=$MODULE_HOT_RUN_SCRIPT"'])
        r = _run(script)
        self.lines = r.stdout.strip().splitlines()
        return r

    def gets(self):
        return [c for c in self.sb.call_lines() if c.startswith("curl get")]


@pytest.mark.parametrize("env,line", [
    ({"API": "33"}, "! Android 14 or newer is required (this device: API 33)."),
    ({"ARCH": "arm"}, "! Only arm64 devices are supported (this device: arm)."),
    ({"KSU": None}, "! KernelSU is required."),
    ({"VWV_METAMODULE": "/nonexistent/metamodule"},
     "! No metamodule found. Install one (NoMount, Meta Magic Mount RS or Hybrid Mount), reboot, then flash again."),
])
def test_requirements_abort(tmp_path, env, line):
    inst = Install(tmp_path)
    r = inst.run(**env)
    assert r.returncode == 1
    assert inst.lines[-1] == line


def test_gitlab_unreachable_aborts(tmp_path):
    inst = Install(tmp_path)
    inst.sb.remove_fixture("head_config")
    r = inst.run()
    assert r.returncode == 1
    assert inst.lines[-1] == "! Could not check config on GitLab. Check your connection and try again."


def test_no_overlay_dir_aborts(tmp_path):
    inst = Install(tmp_path)
    shutil.rmtree(inst.root / "system")
    r = inst.run()
    assert r.returncode == 1
    assert inst.lines[-1] == "! No overlay directory found on this device."


def test_first_install(tmp_path):
    inst = Install(tmp_path)
    r = inst.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert inst.lines[-3:] == REBOOT_LINES + ["HOT= RUN="]
    assert (inst.mod / WV_REL).read_bytes() == WV_DATA
    assert (inst.mod / CFG_REL).read_bytes() == CFG_DATA
    assert (inst.mod / ".vanadium-sha256").read_text() == f"webview {sha256(WV_DATA)}\nconfig {sha256(CFG_DATA)}\n"
    assert (inst.mod / "system/product/overlay/WebViewOverlay.apk").is_file()
    assert not (inst.mod / "bin").exists()
    assert not (inst.mod / "Overlay").exists()
    assert not (inst.mod / "system/.placeholder").exists()
    assert not (inst.mod / ".pending-install").exists()
    assert inst.gets() == ["curl get config", "curl get webview"]
    overlay = sh_path(inst.mod / "system/product/overlay/WebViewOverlay.apk")
    assert f"set_perm {overlay} 0 0 0644 u:object_r:system_file:s0" in inst.sb.call_lines()


def test_migration_from_old_layout(tmp_path):
    inst = Install(tmp_path)
    inst.live_apk(WV_REL, WV_DATA)  # current release: WebView system copy, no state file, no Config
    inst.sb.fixture("pm_list_app.vanadium.webview", SYS_WV)
    inst.sb.fixture("dumpsys_webviewupdate", WVU_ACTIVE)
    r = inst.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert inst.lines[-3:] == REBOOT_LINES + ["HOT= RUN="]
    assert inst.gets() == ["curl get config"]
    staged = inst.mod / WV_REL
    assert staged.read_bytes() == WV_DATA
    assert os.stat(staged).st_ino != os.stat(inst.live / WV_REL).st_ino


def test_config_only_change(tmp_path):
    inst = Install(tmp_path)
    inst.set_up(WV_DATA, b"OLD-CONFIG")
    r = inst.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert inst.lines[-2:] == [CONFIG_LINE, "HOT= RUN="]
    assert not (inst.mod / ".pending-install").exists()
    assert inst.gets() == ["curl get config"]


@pytest.mark.parametrize("old_cfg,pending", [(CFG_DATA, "webview\n"), (b"OLD-CONFIG", "config\nwebview\n")])
def test_webview_change_is_hot(tmp_path, old_cfg, pending):
    inst = Install(tmp_path)
    inst.set_up(b"OLD-WEBVIEW", old_cfg)
    r = inst.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert inst.lines[-2:] == [HOT_WV_LINE, "HOT=true RUN=hot-apply.sh"]
    assert (inst.mod / ".pending-install").read_text() == pending


def test_nothing_changed_is_hot_noop(tmp_path):
    inst = Install(tmp_path)
    inst.set_up(WV_DATA, CFG_DATA)
    r = inst.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert inst.lines[-2:] == [HOT_NOOP_LINE, "HOT=true RUN=hot-apply.sh"]
    assert (inst.mod / ".pending-install").read_text() == ""
    assert inst.gets() == []


def test_unchanged_but_live_apk_missing_downloads(tmp_path):
    inst = Install(tmp_path)
    inst.set_up(WV_DATA, CFG_DATA)
    (inst.live / WV_REL).unlink()  # state says current, but the file is gone: fetch it again
    r = inst.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "curl get webview" in inst.gets()
    assert (inst.mod / WV_REL).read_bytes() == WV_DATA


def test_extracts_bundled_curl_when_curl_unset(tmp_path):
    inst = Install(tmp_path)
    with zipfile.ZipFile(inst.mod / "bin/curl64.zip", "w") as z:
        z.writestr("arm64/", "")
        z.writestr("arm64/curl", _STUBS["curl"])
    r = inst.run(CURL=None)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (inst.tmpdir / "curl").is_file()
    assert inst.gets() == ["curl get config", "curl get webview"]


def test_missing_bundled_curl_aborts(tmp_path):
    inst = Install(tmp_path)
    (inst.mod / "bin/curl64.zip").unlink()
    r = inst.run(CURL=None)
    assert r.returncode == 1
    assert inst.lines[-1] == "! Could not unpack the bundled curl."

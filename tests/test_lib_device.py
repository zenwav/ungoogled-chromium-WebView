import subprocess

from conftest import Sandbox, q, run_sh, sh_path

WV = "app.vanadium.webview"
CFG = "app.vanadium.config"
SYS_LINE = "package:/system/app/VanadiumWebView/VanadiumWebView.apk=app.vanadium.webview\n"
DATA_LINE = "package:/data/app/~~Qx1/app.vanadium.webview-Zy2/base.apk=app.vanadium.webview\n"
DECOY_LINE = "package:/system/app/Extra/Extra.apk=app.vanadium.webview.extra\n"
CFG_LINE = "package:/system/app/VanadiumConfig/VanadiumConfig.apk=app.vanadium.config\n"

GOOGLE = ("    Valid package com.google.android.webview (versionName: 141.0.7390.111, versionCode: 739011133, "
          "targetSdkVersion: 36) is  installed/enabled for all users\n")
VANADIUM = ("    Valid package app.vanadium.webview (versionName: 158.0.8127.92.0, versionCode: 812709204, "
            "targetSdkVersion: 36) is  installed/enabled for all users\n")


def webviewupdate(current: str, with_vanadium: bool) -> str:
    return ("Current WebView Update Service state\n"
            f"  Current WebView package (name, version): ({current}, 1.0)\n"
            "  Any WebView package installed: true\n"
            "  WebView packages:\n" + GOOGLE + (VANADIUM if with_vanadium else ""))


ACTIVE = webviewupdate(WV, True)
NOT_SELECTED = webviewupdate("com.google.android.webview", True)
MISSING = webviewupdate("com.google.android.webview", False)

STATUS_ACTIVE = "✅ Active: Vanadium is the system WebView"
STATUS_NOT_SELECTED = "⚠️ Installed but not selected: Developer options → WebView implementation → Vanadium"
STATUS_MISSING = "❌ Not in Android's WebView list: is the metamodule mounting this module?"


def rc(sb, cmd, **kw) -> str:
    return run_sh(sb, f'{cmd}; echo "rc=$?"', **kw).stdout.strip().splitlines()[-1]


def test_pkg_query_exact_match(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture(f"pm_list_{WV}", DECOY_LINE)
    assert rc(sb, f"vwv_is_system_pkg {WV}") == "rc=1"

    sb.fixture(f"pm_list_{WV}", DECOY_LINE + SYS_LINE)
    assert rc(sb, f"vwv_is_system_pkg {WV}") == "rc=0"
    r = run_sh(sb, f"vwv_active_apk {WV}")
    assert r.stdout.strip() == "/system/app/VanadiumWebView/VanadiumWebView.apk"


def test_updated_system_detection(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture(f"pm_list_{WV}", DATA_LINE)
    assert rc(sb, f"vwv_is_updated_system {WV}") == "rc=0"
    sb.fixture(f"pm_list_{WV}", SYS_LINE)
    assert rc(sb, f"vwv_is_updated_system {WV}") == "rc=1"
    sb.remove_fixture(f"pm_list_{WV}")
    assert rc(sb, f"vwv_is_updated_system {WV}") == "rc=1"


def test_no_dumpsys_package(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture(f"pm_list_{WV}", DATA_LINE)
    sb.fixture(f"pm_list_{CFG}", CFG_LINE)
    sb.fixture("dumpsys_webviewupdate", ACTIVE)
    live = tmp_path / "live"
    live.mkdir()
    run_sh(sb, f"vwv_pkg_line {WV}; vwv_is_system_pkg {WV}; vwv_active_apk {WV}; vwv_is_updated_system {WV}; "
               f"vwv_in_allowlist; vwv_current_webview; vwv_is_setup {q(live)}; vwv_status_text",
           env={"KSU_HAS_HOT_INSTALL": "true"})
    calls = sb.call_lines()
    assert any(c.startswith("pm list packages -s -f") for c in calls)
    assert not [c for c in calls if c.startswith("dumpsys package")]


def test_allowlist_and_current(tmp_path):
    sb = Sandbox(tmp_path)
    results = []
    for fixture in (ACTIVE, NOT_SELECTED, MISSING):
        sb.fixture("dumpsys_webviewupdate", fixture)
        results.append(rc(sb, "vwv_in_allowlist"))
    assert results == ["rc=0", "rc=0", "rc=1"]
    sb.fixture("dumpsys_webviewupdate", ACTIVE)
    assert run_sh(sb, "vwv_current_webview").stdout.strip() == WV
    sb.fixture("dumpsys_webviewupdate", NOT_SELECTED)
    assert run_sh(sb, "vwv_current_webview").stdout.strip() == "com.google.android.webview"


def _setup_all(tmp_path, sb):
    sb.fixture(f"pm_list_{WV}", SYS_LINE)
    sb.fixture(f"pm_list_{CFG}", CFG_LINE)
    sb.fixture("dumpsys_webviewupdate", ACTIVE)
    live = tmp_path / "live"
    for rel in ("system/app/VanadiumWebView/VanadiumWebView.apk", "system/app/VanadiumConfig/VanadiumConfig.apk"):
        (live / rel).parent.mkdir(parents=True, exist_ok=True)
        (live / rel).write_bytes(b"apk")
    return live


def test_is_setup_requires_all_four(tmp_path):
    sb = Sandbox(tmp_path)
    live = _setup_all(tmp_path, sb)
    hot = {"KSU_HAS_HOT_INSTALL": "true"}
    assert rc(sb, f"vwv_is_setup {q(live)}", env=hot) == "rc=0"

    # 1. no hot-install support
    assert rc(sb, f"vwv_is_setup {q(live)}", env={"KSU_HAS_HOT_INSTALL": None}) == "rc=1"
    # 2. not in the allowlist
    sb.fixture("dumpsys_webviewupdate", MISSING)
    assert rc(sb, f"vwv_is_setup {q(live)}", env=hot) == "rc=1"
    sb.fixture("dumpsys_webviewupdate", ACTIVE)
    # 3. Config not a system app
    sb.remove_fixture(f"pm_list_{CFG}")
    assert rc(sb, f"vwv_is_setup {q(live)}", env=hot) == "rc=1"
    sb.fixture(f"pm_list_{CFG}", CFG_LINE)
    # 4. live module lacks the Config APK
    (live / "system/app/VanadiumConfig/VanadiumConfig.apk").unlink()
    assert rc(sb, f"vwv_is_setup {q(live)}", env=hot) == "rc=1"


def test_status_text_states(tmp_path):
    sb = Sandbox(tmp_path)
    got = []
    for fixture in (ACTIVE, NOT_SELECTED, MISSING):
        sb.fixture("dumpsys_webviewupdate", fixture)
        got.append(run_sh(sb, "vwv_status_text").stdout.strip())
    assert got == [STATUS_ACTIVE, STATUS_NOT_SELECTED, STATUS_MISSING]


def test_set_description_only_touches_description(tmp_path):
    sb = Sandbox(tmp_path)
    prop = tmp_path / "module.prop"
    prop.write_bytes(b"id=Vanadium-WebView\nversion=1\nversionCode=2\ndescription=old\nupdateJson=https://x/u.json\n")
    text = r"a & b | c / d \n ✅"
    r = run_sh(sb, f"vwv_set_description {q(prop)} {q_text(text)}")
    assert r.returncode == 0
    assert prop.read_text(encoding="utf-8").splitlines() == [
        "id=Vanadium-WebView", "version=1", "versionCode=2", f"description={text}", "updateJson=https://x/u.json"]


def test_set_description_leaves_module_prop_0644(tmp_path):
    # Boot scripts run with umask 0, so a rewritten module.prop would otherwise be 0666.
    # This checkout's filesystem ignores modes, so record the chmod calls instead.
    sb = Sandbox(tmp_path)
    real = subprocess.run(["sh", "-c", "command -v chmod"], capture_output=True, text=True).stdout.strip()
    (sb.stubbin / "chmod").write_bytes(f'#!/bin/sh\necho "chmod $*" >> "$CALLS"\nexec {real} "$@"\n'.encode())
    subprocess.run(["sh", "-c", f"{real} +x {q(sb.stubbin / 'chmod')}"], check=True)
    prop = tmp_path / "module.prop"
    prop.write_bytes(b"id=Vanadium-WebView\ndescription=old\n")
    r = run_sh(sb, f"umask 0; vwv_set_description {q(prop)} new")
    assert r.returncode == 0
    assert prop.read_text().splitlines() == ["id=Vanadium-WebView", "description=new"]
    modes = [c.split()[1] for c in sb.call_lines() if c.startswith("chmod ") and sh_path(prop) in c]
    assert modes == ["0644"]


def q_text(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"

import os

from conftest import Sandbox, q, run_sh, sh_path, sha256

WV_REL = "system/app/VanadiumWebView/VanadiumWebView.apk"
LABEL = "u:object_r:system_file:s0"


def stage(sb, key, changed, sha, size, live, mod):
    return run_sh(sb, f'vwv_stage {key} {changed} {sha} {size} {q(live)} {q(mod)}; echo "rc=$?"')


def test_stage_unchanged_copies_and_labels(tmp_path):
    sb = Sandbox(tmp_path)
    live, mod = tmp_path / "live", tmp_path / "mod"
    (live / WV_REL).parent.mkdir(parents=True)
    (live / WV_REL).write_bytes(b"webview-apk")
    r = stage(sb, "webview", 0, sha256(b"webview-apk"), 11, live, mod)
    assert r.stdout.strip().splitlines()[-1] == "rc=0"
    staged = mod / WV_REL
    assert staged.read_bytes() == b"webview-apk"
    assert os.stat(staged).st_ino != os.stat(live / WV_REL).st_ino
    assert os.stat(staged).st_nlink == 1
    calls = sb.call_lines()
    assert f"set_perm {sh_path(staged)} 0 0 0644 {LABEL}" in calls
    assert f"set_perm {sh_path(staged.parent)} 0 0 0755 {LABEL}" in calls
    assert not [c for c in calls if c.startswith("curl")]


def test_stage_changed_downloads_and_verifies(tmp_path):
    sb = Sandbox(tmp_path)
    data = b"VANADIUM" * 1000
    sb.fixture("apk_webview", data)
    mod = tmp_path / "mod"
    r = stage(sb, "webview", 1, sha256(data), len(data), tmp_path / "live", mod)
    assert r.stdout.strip().splitlines()[-1] == "rc=0"
    assert (mod / WV_REL).read_bytes() == data
    calls = sb.call_lines()
    assert "curl get webview" in calls
    assert f"set_perm {sh_path(mod / WV_REL)} 0 0 0644 {LABEL}" in calls


def test_stage_changed_checksum_mismatch(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("apk_webview", b"tampered")
    mod = tmp_path / "mod"
    r = stage(sb, "webview", 1, sha256(b"expected"), 8, tmp_path / "live", mod)
    assert r.stdout.strip().splitlines() == ["! webview download is corrupt (checksum mismatch).", "rc=1"]
    assert not (mod / WV_REL).exists()


def test_stage_size_mismatch_is_corrupt(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("apk_webview", b"abc")
    mod = tmp_path / "mod"
    r = stage(sb, "webview", 1, sha256(b"abc"), 4, tmp_path / "live", mod)
    assert r.stdout.strip().splitlines() == ["! webview download is corrupt (checksum mismatch).", "rc=1"]
    assert not (mod / WV_REL).exists()


def test_stage_download_failure(tmp_path):
    sb = Sandbox(tmp_path)  # no apk_webview fixture: the curl stub exits 22
    mod = tmp_path / "mod"
    r = stage(sb, "webview", 1, sha256(b"x"), 1, tmp_path / "live", mod)
    assert r.stdout.strip().splitlines() == ["! Download of webview failed.", "rc=1"]
    assert not (mod / WV_REL).exists()


def test_pm_install_streams_size(tmp_path):
    sb = Sandbox(tmp_path)
    apk = tmp_path / "x.apk"
    apk.write_bytes(b"0123456789")
    r = run_sh(sb, f'vwv_pm_install {q(apk)}; echo "rc=$?"')
    assert r.stdout.strip() == "rc=0"
    assert sb.call_lines() == ["pm install -r -S 10"]


def test_pm_install_works_when_output_goes_to_a_log_file(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("pm_install_10", "Success\n")
    apk = tmp_path / "x.apk"
    apk.write_bytes(b"0123456789")
    log = tmp_path / "hot-apply.log"
    r = run_sh(sb, f'exec >>{q(log)} 2>&1; vwv_pm_install {q(apk)}; echo "rc=$?"')
    assert r.returncode == 0
    assert log.read_text().splitlines() == ["Success", "rc=0"]


def test_pm_install_reports_failure(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("pm_install.rc", "1")
    apk = tmp_path / "x.apk"
    apk.write_bytes(b"0")
    r = run_sh(sb, f'vwv_pm_install {q(apk)}; echo "rc=$?"')
    assert r.stdout.strip().splitlines()[-1] == "rc=1"


def test_foldback_rules(tmp_path):
    sb = Sandbox(tmp_path)
    mod = tmp_path / "mod"
    mod.mkdir()
    (mod / ".vanadium-sha256").write_text(f"webview {sha256(b'apk')}\nconfig x\n")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    base = data_dir / "base.apk"
    env = {"VWV_DATA_PREFIX": sh_path(data_dir) + "/"}

    def foldback_calls(pm_path):
        sb.calls.write_text("")
        sb.fixture("pm_list_app.vanadium.webview", f"package:{pm_path}=app.vanadium.webview\n")
        run_sh(sb, f"vwv_foldback webview {q(mod)}", env=env)
        return [c for c in sb.call_lines() if c.startswith("pm uninstall-system-updates")]

    assert foldback_calls("/system/app/VanadiumWebView/VanadiumWebView.apk") == []
    base.write_bytes(b"other")
    assert foldback_calls(sh_path(base)) == []
    base.write_bytes(b"apk")
    assert foldback_calls(sh_path(base)) == ["pm uninstall-system-updates app.vanadium.webview"]


def test_uninstall_order(tmp_path):
    sb = Sandbox(tmp_path)
    run_sh(sb, "vwv_uninstall_packages")
    assert sb.call_lines() == ["pm uninstall app.vanadium.config", "pm uninstall app.vanadium.webview"]


def test_wait_boot_returns_when_completed(tmp_path):
    sb = Sandbox(tmp_path)  # getprop stub answers sys.boot_completed=1
    r = run_sh(sb, 'vwv_wait_boot; echo "rc=$?"')
    assert r.stdout.strip() == "rc=0"


def test_stage_unchanged_copy_failure(tmp_path):
    sb = Sandbox(tmp_path)  # the live module has no APK to copy
    mod = tmp_path / "mod"
    r = stage(sb, "webview", 0, sha256(b"x"), 1, tmp_path / "live", mod)
    assert r.stdout.strip().splitlines() == ["! Could not copy webview from the installed module.", "rc=1"]
    assert not (mod / WV_REL).exists()

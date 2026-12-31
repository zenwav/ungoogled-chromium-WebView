import pytest

from conftest import Sandbox, q, run_sh, sha256


def test_pkg_and_paths(tmp_path):
    sb = Sandbox(tmp_path)  # FAKE_PROPS defaults to "[ro.build.version.sdk]: [36]"
    r = run_sh(sb, "vwv_pkg webview; vwv_pkg config; vwv_apk_rel webview; vwv_apk_rel config; "
                   "vwv_head_url webview; vwv_raw_url config")
    assert r.stdout.split() == [
        "app.vanadium.webview", "app.vanadium.config",
        "system/app/VanadiumWebView/VanadiumWebView.apk", "system/app/VanadiumConfig/VanadiumConfig.apk",
        "https://gitlab.com/api/v4/projects/grapheneos%2Fplatform_external_vanadium/repository/files/prebuilt%2Farm64%2FVanadiumWebView.apk?ref=17-qpr2",
        "https://gitlab.com/grapheneos/platform_external_vanadium/-/raw/17-qpr2/prebuilt/VanadiumConfig.apk"]


def test_app_dir_lineage(tmp_path):
    sb = Sandbox(tmp_path)
    r = run_sh(sb, "vwv_app_dir; vwv_apk_rel config", env={"FAKE_PROPS": "[ro.lineage.version]: [22.1]"})
    assert r.stdout.split() == ["system/product/app", "system/product/app/VanadiumConfig/VanadiumConfig.apk"]


def test_parse_headers_redirects_crlf_mixed_case(tmp_path):
    sb = Sandbox(tmp_path)
    hdrs = ("HTTP/1.1 302 Found\r\nX-Gitlab-Size: 1\r\n\r\n"
            "HTTP/1.1 200 OK\r\nx-gitlab-content-sha256: abc\r\nX-GITLAB-SIZE: 189406104\r\n")
    f = sb.fixture("hdrs", hdrs)
    r = run_sh(sb, f"vwv_parse_headers < {q(f)}")
    assert r.returncode == 0
    assert r.stdout.strip() == "abc 189406104"


def test_parse_headers_missing_sha_fails(tmp_path):
    sb = Sandbox(tmp_path)
    f = sb.fixture("hdrs", "HTTP/1.1 200 OK\r\nx-gitlab-size: 5\r\n")
    r = run_sh(sb, f'out=$(vwv_parse_headers < {q(f)}); echo "rc=$? out=$out"')
    assert r.stdout.strip() == "rc=1 out="


def test_remote_meta_uses_head_and_fails_cleanly(tmp_path):
    sb = Sandbox(tmp_path)
    sb.fixture("head_webview", "HTTP/1.1 200 OK\r\nx-gitlab-content-sha256: deadbeef\r\nx-gitlab-size: 42\r\n")
    r = run_sh(sb, "vwv_remote_meta webview")
    assert r.returncode == 0
    assert r.stdout.strip() == "deadbeef 42"
    assert "curl head webview" in sb.call_lines()

    r = run_sh(sb, "vwv_remote_meta config")  # no head_config fixture: curl exits 22
    assert r.returncode == 1
    assert r.stdout.strip() == ""


def test_state_roundtrip_and_hash_fallback(tmp_path):
    sb = Sandbox(tmp_path)
    d = tmp_path / "d"
    d.mkdir()
    r = run_sh(sb, f"vwv_state_write {q(d)} aaa bbb; vwv_state_get {q(d)} config")
    assert (d / ".vanadium-sha256").read_bytes() == b"webview aaa\nconfig bbb\n"
    assert r.stdout.strip() == "bbb"

    e = tmp_path / "e"
    apk = e / "system/app/VanadiumWebView/VanadiumWebView.apk"
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"x")
    r = run_sh(sb, f'echo "w=$(vwv_state_get {q(e)} webview)"; echo "c=$(vwv_state_get {q(e)} config)"')
    assert r.stdout.splitlines() == [f"w={sha256(b'x')}", "c="]


@pytest.mark.parametrize("setup,wv,cfg,mode", [
    (1, 1, 0, "HOT"), (1, 1, 1, "HOT"), (1, 0, 0, "HOT"), (1, 0, 1, "REBOOT_CONFIG"),
    (0, 0, 0, "REBOOT_SETUP"), (0, 1, 1, "REBOOT_SETUP")])
def test_choose_mode(tmp_path, setup, wv, cfg, mode):
    sb = Sandbox(tmp_path)
    r = run_sh(sb, f"vwv_choose_mode {setup} {wv} {cfg}")
    assert r.stdout.strip() == mode

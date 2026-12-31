import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
WV_DATE = "2026-11-24T10:52:00.000+00:00"
CFG_DATE = "2026-12-01T16:03:12.000+00:00"


def test_parse_versions():
    assert release.parse_webview_version("version 158.0.8127.92.0") == "158.0.8127.92.0"
    assert release.parse_webview_version("Vanadium version 157.0.8103.38.0") == "157.0.8103.38.0"
    assert release.parse_webview_version("Vanadium Config version 228") is None
    assert release.parse_config_version("Vanadium Config version 228") == 228
    assert release.parse_config_version("update readme") is None


def test_version_code_uses_latest_date_in_utc():
    assert release.version_code(WV_DATE, CFG_DATE) == 26120116
    assert release.version_code("2026-12-01T23:30:00.000-02:00") == 26120201


def test_module_version_and_needs_release():
    assert release.module_version("158.0.8127.92.0", 228) == "158.0.8127.92.0-config228"
    assert release.needs_release("158.0.8127.92.0-config228", 26120116, "158.0.8127.92.0", 26112410) is True
    assert release.needs_release("x", 5, "x", 5) is False
    assert release.needs_release("x", 5, "y", 5) is True


def test_latest_skips_unparseable_newest_commit():
    commits = [{"title": "update README", "id": "a1", "committed_date": "2026-12-02T00:00:00.000+00:00"},
               {"title": "version 158.0.8127.92.0", "id": "b2", "committed_date": WV_DATE}]
    assert release.latest(commits, release.parse_webview_version) == ("158.0.8127.92.0", "b2", WV_DATE)
    assert release.latest(commits[:1], release.parse_webview_version) is None


def test_require_default_branch():
    release.require_default_branch({"default_branch": "17-qpr2"})
    with pytest.raises(SystemExit) as exc:
        release.require_default_branch({"default_branch": "18"})
    assert "'18'" in str(exc.value) and "'17-qpr2'" in str(exc.value)


def test_compute_check():
    wv = [{"title": "version 158.0.8127.92.0", "id": "wvsha", "committed_date": WV_DATE}]
    cfg = [{"title": "Vanadium Config version 228", "id": "cfgsha", "committed_date": CFG_DATE}]
    out = release.compute_check({"default_branch": "17-qpr2"}, wv, cfg,
                                {"version": "158.0.8127.92.0", "versionCode": 26112410})
    assert out == {"version": "158.0.8127.92.0-config228", "version_code": "26120116",
                   "webview_version": "158.0.8127.92.0", "config_version": "228",
                   "webview_commit": "wvsha", "config_commit": "cfgsha", "is_newer": "true"}
    same = release.compute_check({"default_branch": "17-qpr2"}, wv, cfg,
                                 {"version": "158.0.8127.92.0-config228", "versionCode": 26120116})
    assert same["is_newer"] == "false"


def test_update_module_prop():
    text = ("id=Vanadium-WebView\nname=Vanadium WebView\nversion=1\nversionCode=2\nauthor=None Baiano, zenwav\n"
            "description=Keep me.\nupdateJson=https://old/u.json\n")
    out = release.update_module_prop(text, "158.0.8127.92.0-config228", 26120116, "https://new/u.json")
    assert out.splitlines() == [
        "id=Vanadium-WebView", "name=Vanadium WebView", "version=158.0.8127.92.0-config228",
        "versionCode=26120116", "author=None Baiano, zenwav", "description=Keep me.",
        "updateJson=https://new/u.json"]


def test_render_update_json():
    data = json.loads(release.render_update_json("158.0.8127.92.0-config228", 26120116,
                                                 "zenwav/ungoogled-chromium-WebView"))
    assert data == {
        "version": "158.0.8127.92.0-config228",
        "versionCode": 26120116,
        "zipUrl": "https://github.com/zenwav/ungoogled-chromium-WebView/releases/download/"
                  "v158.0.8127.92.0-config228/Vanadium-WebView-158.0.8127.92.0-config228.zip",
        "changelog": "https://gitlab.com/grapheneos/platform_external_vanadium/-/commits/17-qpr2?ref_type=heads"}


def test_prepare_rewrites_module_prop_and_update_json(tmp_path):
    (tmp_path / "module.prop").write_text("id=Vanadium-WebView\nversion=1\nversionCode=2\nupdateJson=x\n")
    release.prepare(tmp_path, "158.0.8127.92.0-config228", 26120116, "zenwav/ungoogled-chromium-WebView")
    prop = (tmp_path / "module.prop").read_text().splitlines()
    assert "version=158.0.8127.92.0-config228" in prop
    assert ("updateJson=https://raw.githubusercontent.com/zenwav/ungoogled-chromium-WebView/vanadium/update.json"
            in prop)
    assert json.loads((tmp_path / "update.json").read_text())["versionCode"] == 26120116


def test_build_zip(tmp_path):
    out = tmp_path / "module.zip"
    names = release.build_zip(REPO_ROOT, out)
    with zipfile.ZipFile(out) as z:
        assert sorted(z.namelist()) == sorted(names)
    for required in ("hot-apply.sh", "vanadium.sh", "customize.sh", "service.sh", "uninstall.sh", "module.prop",
                     "META-INF/com/google/android/update-binary", "Overlay/WebViewOverlay29.apk", "bin/curl64.zip"):
        assert required in names, required
    assert not [n for n in names if n.startswith(("docs/", "tests/", "ci/")) or n.endswith(".placeholder")]
    assert not [n for n in names if "\\" in n]


def test_compute_check_bumps_code_on_tie():
    # A newer commit in the same UTC hour as the last release would reuse its versionCode,
    # and KernelSU only offers updates with a higher versionCode.
    wv = [{"title": "version 158.0.8127.92.0", "id": "wvsha", "committed_date": WV_DATE}]
    cfg = [{"title": "Vanadium Config version 229", "id": "cfgsha", "committed_date": CFG_DATE}]
    out = release.compute_check({"default_branch": "17-qpr2"}, wv, cfg,
                                {"version": "158.0.8127.92.0-config228", "versionCode": 26120116})
    assert out["version"] == "158.0.8127.92.0-config229"
    assert out["version_code"] == "26120117"
    assert out["is_newer"] == "true"

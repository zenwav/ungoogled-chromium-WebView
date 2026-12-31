import re
import shutil
import subprocess

import pytest

from conftest import REPO

SCRIPTS = ["customize.sh", "vanadium.sh", "hot-apply.sh", "service.sh", "uninstall.sh"]
WORKFLOW = REPO / ".github" / "workflows" / "check-vanadium-update.yml"
HARD_LINK = re.compile(r"(^|[;&|(\s])ln(\s+-[a-zA-Z]*)*\s")


def test_scripts_lf_only():
    for name in SCRIPTS:
        assert b"\r" not in (REPO / name).read_bytes(), name


def test_scripts_parse():
    for name in SCRIPTS:
        r = subprocess.run(["sh", "-n", name], cwd=REPO, capture_output=True, text=True)
        assert r.returncode == 0, f"{name}: {r.stderr}"


def test_shellcheck():
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck not installed")
    r = subprocess.run(["shellcheck", "-s", "sh", "-e", "SC1090,SC1091,SC2154,SC3043", *SCRIPTS],
                       cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_removed_files():
    assert not (REPO / "common").exists()
    assert not (REPO / "bin/curl.zip").exists()
    assert (REPO / "bin/curl64.zip").is_file()


def test_module_prop_identity():
    lines = (REPO / "module.prop").read_text().splitlines()
    assert "id=Vanadium-WebView" in lines
    assert "updateJson=https://raw.githubusercontent.com/zenwav/ungoogled-chromium-WebView/vanadium/update.json" in lines
    assert ("description=Vanadium WebView and Vanadium Config from GrapheneOS as system apps. "
            "WebView updates apply without a reboot.") in lines


def test_no_hard_links_in_scripts():
    for name in SCRIPTS:
        for line in (REPO / name).read_text(encoding="utf-8").splitlines():
            if "ln -s" in line:
                continue
            assert not HARD_LINK.search(line), f"{name}: {line}"


def test_no_dumpsys_package_in_scripts():
    for name in SCRIPTS:
        assert "dumpsys package" not in (REPO / name).read_text(encoding="utf-8"), name


def test_release_workflow_lives_here():
    # GitHub runs scheduled workflows only from the default branch, which is `vanadium`.
    assert [p.name for p in WORKFLOW.parent.iterdir()] == [WORKFLOW.name]
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "ref: vanadium" in text and "git push origin vanadium" in text
    assert "python3 ci/release.py check" in text


def test_same_upstream_branch_everywhere():
    lib = (REPO / "vanadium.sh").read_text(encoding="utf-8")
    ci = (REPO / "ci/release.py").read_text(encoding="utf-8")
    branches = {
        "API ref": re.search(r"^VWV_REF=(\S+)$", lib, re.M).group(1),
        "download URL": re.search(r'^VWV_RAW_BASE=".*/-/raw/([^"]+)"$', lib, re.M).group(1),
        "CI": re.search(r'^BRANCH = "([^"]+)"$', ci, re.M).group(1),
        "release notes": re.search(r"\(`([^`/]+)/prebuilt`\)", WORKFLOW.read_text(encoding="utf-8")).group(1),
    }
    assert set(branches.values()) == {"17-qpr2"}, branches

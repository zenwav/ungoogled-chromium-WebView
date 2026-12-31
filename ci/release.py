#!/usr/bin/env python3
"""Release helper for the Vanadium WebView module (runs in GitHub Actions; stdlib only).

  python3 ci/release.py check                     write release outputs to $GITHUB_OUTPUT
  python3 ci/release.py prepare --version V --version-code C --repo OWNER/NAME
  python3 ci/release.py package <zip path>

Not part of the module zip.
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_API = "https://gitlab.com/api/v4/projects/grapheneos%2Fplatform_external_vanadium"
BRANCH = "17-qpr2"
WEBVIEW_PATH = "prebuilt/arm64/VanadiumWebView.apk"
CONFIG_PATH = "prebuilt/VanadiumConfig.apk"
CHANGELOG_URL = f"https://gitlab.com/grapheneos/platform_external_vanadium/-/commits/{BRANCH}?ref_type=heads"
USER_AGENT = "vanadium-update-checker"

ZIP_CONTENTS = ("META-INF", "Overlay", "bin", "system", "customize.sh", "vanadium.sh", "hot-apply.sh",
                "service.sh", "uninstall.sh", "module.prop")

_WEBVIEW_RE = re.compile(r"\b(\d+\.\d+\.\d+\.\d+(?:\.\d+)?)\b")
_CONFIG_RE = re.compile(r"Vanadium Config version (\d+)")


def parse_webview_version(title: str) -> str | None:
    m = _WEBVIEW_RE.search(title)
    return m.group(1) if m else None


def parse_config_version(title: str) -> int | None:
    m = _CONFIG_RE.search(title)
    return int(m.group(1)) if m else None


def latest(commits: list[dict], parser):
    """(value, commit id, committed_date) of the newest commit whose title parses, else None."""
    for commit in commits:
        value = parser(commit.get("title", ""))
        if value is not None:
            return value, commit["id"], commit["committed_date"]
    return None


def version_code(*iso_dates: str) -> int:
    newest = max(datetime.fromisoformat(d).astimezone(timezone.utc) for d in iso_dates)
    return int(newest.strftime("%y%m%d%H"))


def module_version(webview: str, config: int) -> str:
    return f"{webview}-config{config}"


def needs_release(version: str, code: int, cur_version: str, cur_code: int) -> bool:
    return code > cur_code or version != cur_version


def require_default_branch(project: dict, expected: str = BRANCH) -> None:
    actual = project.get("default_branch")
    if actual != expected:
        raise SystemExit(f"GitLab default branch is now '{actual}', this workflow tracks '{expected}'. "
                         "Update BRANCH in ci/release.py and the module's download URLs.")


def compute_check(project: dict, webview_commits: list[dict], config_commits: list[dict],
                  current: dict) -> dict:
    require_default_branch(project)
    wv = latest(webview_commits, parse_webview_version)
    cfg = latest(config_commits, parse_config_version)
    if wv is None or cfg is None:
        raise SystemExit("Could not find a WebView or Config version in recent GitLab commits.")
    version = module_version(wv[0], cfg[0])
    code = version_code(wv[2], cfg[2])
    cur_version, cur_code = str(current.get("version", "")), int(current.get("versionCode", 0))
    if version != cur_version and code <= cur_code:
        code = cur_code + 1  # KernelSU only offers a strictly higher versionCode
    newer = needs_release(version, code, cur_version, cur_code)
    return {"version": version, "version_code": str(code), "webview_version": wv[0],
            "config_version": str(cfg[0]), "webview_commit": wv[1], "config_commit": cfg[1],
            "is_newer": "true" if newer else "false"}


def update_module_prop(text: str, version: str, code: int, update_json_url: str) -> str:
    out = []
    for line in text.splitlines():
        if line.startswith("version="):
            line = f"version={version}"
        elif line.startswith("versionCode="):
            line = f"versionCode={code}"
        elif line.startswith("updateJson="):
            line = f"updateJson={update_json_url}"
        out.append(line)
    return "\n".join(out) + "\n"


def render_update_json(version: str, code: int, repo: str) -> str:
    data = {
        "version": version,
        "versionCode": code,
        "zipUrl": f"https://github.com/{repo}/releases/download/v{version}/Vanadium-WebView-{version}.zip",
        "changelog": CHANGELOG_URL,
    }
    return json.dumps(data, indent=2) + "\n"


def prepare(root: Path, version: str, code: int, repo: str) -> None:
    update_json_url = f"https://raw.githubusercontent.com/{repo}/vanadium/update.json"
    prop = root / "module.prop"
    prop.write_text(update_module_prop(prop.read_text(), version, code, update_json_url), newline="\n")
    (root / "update.json").write_text(render_update_json(version, code, repo), newline="\n")


def build_zip(root: Path, out: Path) -> list[str]:
    names = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for entry in ZIP_CONTENTS:
            path = root / entry
            files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
            for f in files:
                if f.name == ".placeholder":
                    continue
                name = f.relative_to(root).as_posix()
                z.write(f, name)
                names.append(name)
    return names


def _get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def _commits(path: str) -> list[dict]:
    query = urllib.parse.urlencode({"ref_name": BRANCH, "path": path, "per_page": 20})
    return _get_json(f"{PROJECT_API}/repository/commits?{query}")


def check(root: Path) -> dict:
    current_file = root / "update.json"
    current = json.loads(current_file.read_text()) if current_file.exists() else {}
    outputs = compute_check(_get_json(PROJECT_API), _commits(WEBVIEW_PATH), _commits(CONFIG_PATH), current)
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            for key, value in outputs.items():
                fh.write(f"{key}={value}\n")
    for key, value in outputs.items():
        print(f"{key}={value}")
    return outputs


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    p = sub.add_parser("prepare")
    p.add_argument("--version", required=True)
    p.add_argument("--version-code", required=True, type=int)
    p.add_argument("--repo", required=True)
    k = sub.add_parser("package")
    k.add_argument("zip")
    args = parser.parse_args(argv)

    if args.cmd == "check":
        check(ROOT)
    elif args.cmd == "prepare":
        prepare(ROOT, args.version, args.version_code, args.repo)
    else:
        names = build_zip(ROOT, Path(args.zip))
        print(f"{args.zip}: {len(names)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

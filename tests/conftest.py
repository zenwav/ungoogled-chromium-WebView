"""Test harness: runs the module's POSIX shell code on the PC with stubbed Android tools.

Nothing in tests/ ships in the module zip. Stubs for `pm`, `dumpsys`, `getprop`, `setsid`,
`sleep` and `curl` are small executable shell scripts put first on PATH, so scripts started
as separate processes (`sh hot-apply.sh`, `sh uninstall.sh`) see them too. Every stub call
is appended to calls.log so tests can assert on what the module did.
"""

import hashlib
import shlex
import shutil
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

INSTALLER_FUNCS = """
ui_print() { echo "$1"; }
abort() { echo "$1"; exit 1; }
set_perm() { echo "set_perm $*" >> "$CALLS"; }
"""

_STUBS = {
    "pm": r"""#!/bin/sh
echo "pm $*" >> "$CALLS"
first=$1
for last; do :; done
# Android: system_server may not write to a system_file log handed over as pm's stdout/stderr.
if [ "$first" = install ] && { [ -f /dev/stdout ] || [ -f /dev/stderr ]; }; then
  echo "cmd: Failure calling service package: Failed transaction (2147483646)" >&2
  exit 255
fi
[ "$first" = install ] && cat >/dev/null
[ -f "$FIX/pm_${first}_${last}" ] && cat "$FIX/pm_${first}_${last}"
if [ -f "$FIX/pm_${first}.rc" ]; then exit "$(cat "$FIX/pm_${first}.rc")"; fi
exit 0
""",
    "dumpsys": r"""#!/bin/sh
echo "dumpsys $*" >> "$CALLS"
[ -f "$FIX/dumpsys_$1" ] && cat "$FIX/dumpsys_$1"
exit 0
""",
    "getprop": r"""#!/bin/sh
case "$1" in
  sys.boot_completed) echo 1 ;;
  "") printf '%s\n' "$FAKE_PROPS" ;;
  *) echo "" ;;
esac
""",
    "setsid": r"""#!/bin/sh
exec "$@"
""",
    "sleep": r"""#!/bin/sh
exit 0
""",
    "curl": r"""#!/bin/sh
head=0; out=""; prev=""; url=""
for a; do
  [ "$a" = "--head" ] && head=1
  [ "$prev" = "-o" ] && out=$a
  prev=$a
  url=$a
done
case "$url" in
  *VanadiumWebView*) key=webview ;;
  *VanadiumConfig*) key=config ;;
  *) key=unknown ;;
esac
if [ "$head" = 1 ]; then
  echo "curl head $key" >> "$CALLS"
  [ -f "$FIX/head_$key" ] || exit 22
  cat "$FIX/head_$key"
  exit 0
fi
echo "curl get $key" >> "$CALLS"
[ -f "$FIX/apk_$key" ] || exit 22
cp "$FIX/apk_$key" "$out"
""",
}


def sh_path(p) -> str:
    """Path in the form this machine's `sh` understands."""
    p = Path(p)
    cyg = shutil.which("cygpath")
    if cyg:
        out = subprocess.run([cyg, "-u", str(p)], capture_output=True, text=True)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    return p.as_posix()


def q(p) -> str:
    """Shell-quoted POSIX path."""
    return shlex.quote(sh_path(p))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Sandbox:
    def __init__(self, tmp_path):
        self.root = Path(tmp_path)
        self.fix = self.root / "fix"
        self.fix.mkdir(parents=True, exist_ok=True)
        self.calls = self.root / "calls.log"
        self.calls.write_text("")
        self.stubbin = self.root / "stubbin"
        self.stubbin.mkdir(exist_ok=True)
        for name, body in _STUBS.items():
            (self.stubbin / name).write_bytes(body.encode())
        subprocess.run(["sh", "-c", f"chmod +x {q(self.stubbin)}/*"], check=True)
        self.env = {
            "CURL": sh_path(self.stubbin / "curl"),
            "CALLS": sh_path(self.calls),
            "FIX": sh_path(self.fix),
            "FAKE_PROPS": "[ro.build.version.sdk]: [36]",
        }

    def fixture(self, name: str, content) -> Path:
        path = self.fix / name
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        return path

    def record_chmod(self) -> None:
        """Log chmod calls to CALLS and run the real chmod.

        This checkout's filesystem ignores modes, so tests check the chmod calls instead.
        """
        real = subprocess.run(["sh", "-c", "command -v chmod"], capture_output=True, text=True).stdout.strip()
        stub = self.stubbin / "chmod"
        stub.write_bytes(f'#!/bin/sh\necho "chmod $*" >> "$CALLS"\nexec {real} "$@"\n'.encode())
        subprocess.run(["sh", "-c", f"{real} +x {q(stub)}"], check=True)

    def modes_set(self, path) -> list[str]:
        """Modes passed to chmod for `path` (or a temp file next to it), in call order."""
        return [c.split()[1] for c in self.call_lines() if c.startswith("chmod ") and sh_path(path) in c]

    def remove_fixture(self, name: str) -> None:
        (self.fix / name).unlink(missing_ok=True)

    def call_lines(self) -> list[str]:
        return [ln for ln in self.calls.read_text().splitlines() if ln]

    def prelude(self, env: dict | None = None) -> str:
        merged = {**self.env, **(env or {})}
        lines = [f"export PATH={shlex.quote(sh_path(self.stubbin))}:\"$PATH\""]
        for key, value in merged.items():
            if value is None:
                lines.append(f"unset {key}")
            else:
                lines.append(f"export {key}={shlex.quote(str(value))}")
        return "\n".join(lines)


def _run(script: str, cwd=None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", "-c", script], capture_output=True, encoding="utf-8", errors="replace",
        cwd=cwd, timeout=120,
    )


def run_sh(sandbox: Sandbox, body: str, extra: str = "", env: dict | None = None,
           lib=None, cwd=None) -> subprocess.CompletedProcess:
    """Source vanadium.sh plus the KernelSU installer functions, then run `body`."""
    lib = lib or REPO / "vanadium.sh"
    script = "\n".join([sandbox.prelude(env), f". {q(lib)}", INSTALLER_FUNCS, extra, body])
    return _run(script, cwd=cwd)


def run_script(sandbox: Sandbox, script_path, env: dict | None = None, cwd=None,
               args: str = "") -> subprocess.CompletedProcess:
    """Run a module script as its own `sh` process, with the stubs on PATH."""
    body = "\n".join([sandbox.prelude(env), f"sh {q(script_path)} {args}"])
    return _run(body, cwd=cwd)


def wait_for(pred, timeout: float = 10) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.1)
    return pred()

"""Silent zero-console stopper for MnemoCore uvicorn server."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PID_FILE = PROJECT_ROOT / "data" / "server.pid"


def _run_silent(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
        check=False,
    )


def _find_uvicorn_pids() -> list[int]:
    if sys.platform != "win32":
        return []
    ps_cmd = (
        "Get-CimInstance Win32_Process | "
        "Where-Object { $_.CommandLine -like '*uvicorn*backend.main:app*' } | "
        "Select-Object -ExpandProperty ProcessId"
    )
    res = _run_silent(["powershell", "-NoProfile", "-Command", ps_cmd])
    pids: list[int] = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if line.isdigit():
            pids.append(int(line))
    return pids


def main() -> int:
    """Terminate the running MnemoCore uvicorn process cleanly without showing a console."""
    targets: list[int] = []
    if PID_FILE.is_file():
        raw = PID_FILE.read_text(encoding="utf-8").strip()
        if raw.isdigit():
            targets.append(int(raw))
        PID_FILE.unlink(missing_ok=True)

    for pid in _find_uvicorn_pids():
        if pid not in targets:
            targets.append(pid)

    for pid in targets:
        if sys.platform == "win32":
            _run_silent(["taskkill", "/PID", str(pid), "/T", "/F"])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

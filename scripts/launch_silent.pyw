"""Silent zero-console launcher for MnemoCore uvicorn server + Web UI."""

from __future__ import annotations

import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HEALTH_URL = "http://127.0.0.1:8765/health"
DASHBOARD_URL = "http://127.0.0.1:8765/"
PID_FILE = PROJECT_ROOT / "data" / "server.pid"
LOG_FILE = PROJECT_ROOT / "data" / "logs" / "server.log"


def is_server_healthy() -> bool:
    """Return True if MnemoCore /health responds with HTTP 200."""
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=0.8) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def main(argv: list[str] | None = None) -> int:
    """Start uvicorn silently in background if not running, then open dashboard."""
    args = argv if argv is not None else sys.argv[1:]
    open_browser = "--no-browser" not in args

    if is_server_healthy():
        if open_browser:
            webbrowser.open(DASHBOARD_URL)
        return 0

    pythonw_exe = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw_exe.is_file():
        pythonw_exe = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"

    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)

    creationflags = 0
    if sys.platform == "win32":
        creationflags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        )

    with LOG_FILE.open("a", encoding="utf-8") as log_handle:
        proc = subprocess.Popen(
            [
                str(pythonw_exe),
                "-m",
                "uvicorn",
                "backend.main:app",
                "--host",
                "0.0.0.0",
                "--port",
                "8765",
            ],
            cwd=str(PROJECT_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=log_handle,
            creationflags=creationflags,
            close_fds=True,
        )

    PID_FILE.write_text(str(proc.pid), encoding="utf-8")

    deadline = time.monotonic() + 12.0
    while time.monotonic() < deadline:
        if is_server_healthy():
            if open_browser:
                webbrowser.open(DASHBOARD_URL)
            return 0
        time.sleep(0.3)

    return 1


if __name__ == "__main__":
    raise SystemExit(main())

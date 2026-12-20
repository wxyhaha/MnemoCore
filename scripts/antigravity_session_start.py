"""Antigravity SessionStart hook: inject active MnemoCore dev rules.

Copy this script into `~/.gemini/config/hooks/` or point `~/.gemini/config/hooks.json`
directly to this file. By default it resolves `../data/mnemocore.db` relative to the
MnemoCore repository root; set `MNEMOCORE_DB_PATH` to override.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "mnemocore.db"


def _configure_utf8() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def _extract_project_names(payload: dict) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()

    candidates: list[str] = []
    ws_paths = payload.get("workspacePaths")
    if isinstance(ws_paths, list):
        candidates.extend(p for p in ws_paths if isinstance(p, str) and p.strip())
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        candidates.append(cwd)

    for raw in candidates:
        name = Path(raw).name.strip().lower()
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def _read_stdin_payload() -> dict:
    try:
        raw = sys.stdin.read().strip()
        if not raw:
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        print(f"[mnemocore-hook] failed to parse stdin JSON: {exc}", file=sys.stderr)
        return {}


def _fetch_rules(db_path: Path, project_names: list[str]) -> tuple[list[tuple], list[tuple]]:
    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=2.0)
    try:
        if project_names:
            placeholders = ",".join("?" for _ in project_names)
            project_clause = (
                f"(project IS NULL OR trim(project) = '' OR lower(trim(project)) IN ({placeholders}))"
            )
            params: tuple = tuple(project_names)
        else:
            project_clause = "(project IS NULL OR trim(project) = '')"
            params = ()

        sql = f"""
            SELECT content, project, category, pinned, importance
            FROM memories
            WHERE space = 'dev'
              AND status = 'active'
              AND (category IN ('profile', 'procedural') OR pinned = 1)
              AND {project_clause}
            ORDER BY pinned DESC, importance DESC, updated_at DESC
        """
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    global_rules: list[tuple] = []
    project_rules: list[tuple] = []
    for row in rows:
        proj = row[1]
        if isinstance(proj, str) and proj.strip():
            project_rules.append(row)
        else:
            global_rules.append(row)
    return global_rules, project_rules


def _format_message(global_rules: list[tuple], project_rules: list[tuple]) -> str:
    total = len(global_rules) + len(project_rules)
    lines: list[str] = [f"[MnemoCore 自动注入 · dev 空间有效规则，共 {total} 条]"]

    if global_rules:
        lines.append("")
        lines.append("全局规则：")
        for content, _proj, _cat, pinned, _imp in global_rules:
            prefix = "- [置顶] " if pinned else "- "
            lines.append(f"{prefix}{str(content).strip()}")

    if project_rules:
        lines.append("")
        lines.append("当前项目规则：")
        for content, proj, _cat, pinned, _imp in project_rules:
            tag = f"[{str(proj).strip()}] "
            prefix = "- [置顶] " if pinned else "- "
            lines.append(f"{prefix}{tag}{str(content).strip()}")

    return "\n".join(lines)


def main() -> int:
    _configure_utf8()
    payload = _read_stdin_payload()
    env_db = os.environ.get("MNEMOCORE_DB_PATH")
    db_path = Path(env_db) if env_db else DEFAULT_DB_PATH

    if not db_path.exists():
        print(f"[mnemocore-hook] DB not found: {db_path}", file=sys.stderr)
        print("{}")
        return 0

    project_names = _extract_project_names(payload)
    try:
        global_rules, project_rules = _fetch_rules(db_path, project_names)
    except Exception as exc:
        print(f"[mnemocore-hook] failed to query MnemoCore DB: {exc}", file=sys.stderr)
        print("{}")
        return 0

    if not global_rules and not project_rules:
        print("{}")
        return 0

    output = {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": _format_message(global_rules, project_rules)
                }
            }
        ]
    }
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

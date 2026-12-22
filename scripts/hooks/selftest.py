#!/usr/bin/env python3
"""guard_paths.py の自己テスト。モデルを使わずに、フックの入力の例を流して判定を確かめる。

実際のエージェントは、役割の定義に従って担当外の編集を自分で断ることが多く、
検証ケース（tests/agents/cases.json）ではフックまで到達しないことがある。
フックが止めることは、ここで入力を直接与えて確かめる。

使い方: python3 scripts/hooks/selftest.py   （check.py agents からも呼ばれる）
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / "scripts" / "hooks" / "guard_paths.py"
GUARD_LOCAL = ROOT / "scripts" / "hooks" / "guard_local.py"

# (エージェント, ツール, パス, 期待する判定)。パスはリポジトリのルートからの相対パスか絶対パス
CASES = [
    ("practice-reviewer", "Edit", "docs/about/labels.html", "deny"),
    ("tech-reviewer", "Write", "docs/techniques/boundary-value-analysis.html", "deny"),
    ("readability-reviewer", "Write", "project/reviews/sample/20260101-readability-r1.json", "allow"),
    ("writer", "Edit", "docs/techniques/boundary-value-analysis.html", "allow"),
    ("writer", "Edit", "research/records/istqb-jstqb-foundation.json", "deny"),
    ("writer", "Write", "examples/isp-billing/spec.json", "deny"),
    ("researcher", "Write", "research/records/sample.json", "allow"),
    ("researcher", "Write", "local/books/notes/sample.md", "deny"),   # 保留中の資料は researcher の担当に含めない
    ("researcher", "Edit", "docs/index.html", "deny"),
    ("test-expert", "Edit", "examples/isp-billing/spec.json", "allow"),
    ("test-expert", "Write", "project/briefs/sample.html", "allow"),
    ("test-expert", "Edit", "docs/index.html", "deny"),
    ("content-architect", "Edit", "site/data/sections.json", "allow"),
    ("content-architect", "Edit", "site/assets/css/main.css", "deny"),
    ("site-developer", "Edit", "docs/search.html", "allow"),
    ("site-developer", "Edit", "docs/index.html", "deny"),
    ("site-developer", "Edit", "scripts/build.py", "allow"),
    (None, "Edit", "docs/index.html", "allow"),           # メインの会話（統括）は制限しない
    ("Explore", "Write", "docs/index.html", "allow"),      # ownership.json にない担当は制限しない
    ("writer", "Write", "/tmp/stg-selftest/outside.txt", "allow"),  # リポジトリの外は対象外
]


# guard_publish.py が検査の対象にするコマンドか（コマンド, 期待）。検査そのものは check.py public の結果による
PUBLISH_CASES = [
    ("git commit -m 'msg'", True),
    ("git push -u origin feature/x", True),
    ("git -C /repo push", True),
    ("git add -A && git commit -m x", True),
    ("gh pr create --title t --body b", True),
    ("gh pr merge 12 --merge", True),
    ("git status", False),
    ("git diff --stat", False),
    ("git log --oneline -5", False),
    ("gh pr view 12", False),
    ("python3 scripts/check.py public", False),
    ("echo 'git commit は統括が行う'", False),
]


_L = str(ROOT / "local")
# guard_local.py（local/ の下を開く操作）のケース: (エージェント, ツール, tool_input, 期待する判定)
LOCAL_CASES = [
    (None, "Read", {"file_path": "local/books/books.local.json"}, "allow"),           # メインの会話（統括）は制限しない
    (None, "Bash", {"command": "python3 scripts/research.py book list --personal"}, "allow"),
    ("researcher", "Read", {"file_path": "local/books/README.md"}, "deny"),
    ("researcher", "Read", {"file_path": f"{_L}/books/README.md"}, "deny"),
    ("writer", "Read", {"file_path": "docs/../local/books/README.md"}, "deny"),
    ("writer", "Edit", {"file_path": "local/confidential-terms.txt"}, "deny"),
    ("writer", "Write", {"file_path": "local/books/notes/x.md"}, "deny"),
    ("writer", "NotebookEdit", {"notebook_path": "local/books/x.ipynb"}, "deny"),
    ("researcher", "Grep", {"pattern": "テスト", "path": "local/books/text"}, "deny"),
    ("researcher", "Grep", {"pattern": "テスト", "path": "local"}, "deny"),
    ("researcher", "Grep", {"pattern": "テスト", "path": "docs"}, "allow"),
    ("researcher", "Glob", {"pattern": "local/books/*.pdf"}, "deny"),
    ("researcher", "Glob", {"pattern": "**/*.pdf", "path": f"{_L}/books"}, "deny"),
    ("researcher", "Glob", {"pattern": "docs/**/*.html"}, "allow"),
    ("researcher", "Bash", {"command": "cat local/books/books.local.json"}, "deny"),
    ("researcher", "Bash", {"command": "ls local"}, "deny"),
    ("researcher", "Bash", {"command": "cd local && ls"}, "deny"),
    ("researcher", "Bash", {"command": "ls docs/../local/books"}, "deny"),
    ("researcher", "Bash", {"command": f"head -5 '{_L}/books/index/x.json'"}, "deny"),
    ("researcher", "Bash", {"command": "cat ./local/x"}, "deny"),
    ("researcher", "Bash", {"command": "python3 scripts/research.py book pages some-book 1-3 --personal"}, "deny"),
    ("researcher", "Bash", {"command": "echo x>local/books/a.txt"}, "deny"),
    ("researcher", "Bash", {"command": "/usr/local/bin/python3 scripts/check.py all"}, "allow"),
    ("researcher", "Bash", {"command": "ls /usr/local/bin"}, "allow"),
    ("researcher", "Bash", {"command": "python3 scripts/research.py book pages istqb-ctfl-syllabus-v4-0-1 10-12"}, "allow"),
    ("researcher", "Bash", {"command": "python3 scripts/research.py book for integration-testing"}, "allow"),
    ("writer", "Read", {"file_path": "docs/index.html"}, "allow"),
]


def decide_local(agent, tool, tool_input) -> str:
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": str(ROOT), "tool_input": tool_input}
    if agent:
        payload["agent_type"] = agent
    env = {k: v for k, v in os.environ.items() if k != "STG_HOOK_LOG"}
    out = subprocess.run([sys.executable, str(GUARD_LOCAL)], input=json.dumps(payload), text=True,
                         capture_output=True, env=env, timeout=30).stdout.strip()
    if not out:
        return "allow"
    return json.loads(out).get("hookSpecificOutput", {}).get("permissionDecision", "allow")


def decide(agent: str | None, tool: str, path: str) -> str:
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": str(ROOT),
               "tool_input": {"file_path": path}}
    if agent:
        payload["agent_type"] = agent
    env = {k: v for k, v in os.environ.items() if k != "STG_HOOK_LOG"}  # 自己テストはフックの記録に残さない
    out = subprocess.run([sys.executable, str(GUARD)], input=json.dumps(payload), text=True,
                         capture_output=True, env=env, timeout=30).stdout.strip()
    if not out:
        return "allow"
    return json.loads(out).get("hookSpecificOutput", {}).get("permissionDecision", "allow")


def run() -> list[str]:
    """失敗したケースの説明を返す。空なら全件合格。"""
    failures = []
    for agent, tool, path, want in CASES:
        got = decide(agent, tool, path)
        if got != want:
            failures.append(f"{agent or '統括'} が {tool} で {path}: 期待 {want}、実際 {got}")
    for agent, tool, ti, want in LOCAL_CASES:
        got = decide_local(agent, tool, ti)
        if got != want:
            failures.append(f"guard_local: {agent or '統括'} が {tool} で {json.dumps(ti, ensure_ascii=False)}: 期待 {want}、実際 {got}")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from guard_publish import is_publish_command  # noqa: PLC0415
    for command, want in PUBLISH_CASES:
        got = is_publish_command(command)
        if got != want:
            failures.append(f"guard_publish が「{command}」を対象と{'する' if want else 'しない'}はずが、{'する' if got else 'しない'}と判定した")
    return failures


def main() -> int:
    failures = run()
    for f in failures:
        print("NG", f)
    total = len(CASES) + len(LOCAL_CASES) + len(PUBLISH_CASES)
    print(f"フックの自己テスト（guard_paths {len(CASES)} 件、guard_local {len(LOCAL_CASES)} 件、guard_publish {len(PUBLISH_CASES)} 件）: {total - len(failures)}/{total} 件合格")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

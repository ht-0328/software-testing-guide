#!/usr/bin/env python3
"""PreToolUse フック（Bash）: コミット・プッシュ・PR の作成とマージの前に、公開してよい内容かを検査する。

対象のコマンドは git commit、git push、gh pr create、gh pr merge。
`python3 scripts/check.py public` がエラーを出したら、そのコマンドを止めて理由を返す。
検査の対象は、Git が公開の対象にするファイル全体（追跡中のものと、.gitignore で除外されていない未追跡のもの）。
基準は standards/sources.html#public-info にある。メインの会話にもサブエージェントにも効く。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hooklog import log  # noqa: E402

# コマンドの先頭か、; && || | のあとに現れる git commit / git push / gh pr create / gh pr merge
PUBLISH_COMMAND = re.compile(
    r"(?:^|[;&|]\s*)(?:git(?:\s+-C\s+\S+)?\s+(?:commit|push)\b|gh\s+pr\s+(?:create|merge)\b)")


def is_publish_command(command: str) -> bool:
    return bool(PUBLISH_COMMAND.search(command.strip()))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:  # noqa: BLE001
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""
    if not is_publish_command(command):
        return 0
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "check.py"), "public"],
                         cwd=ROOT, capture_output=True, text=True, timeout=300)
    if res.returncode == 0:
        log("guard_publish", payload, decision="allow")
        return 0
    errors = [line for line in res.stdout.splitlines() if line.startswith("ERROR")]
    log("guard_publish", payload, decision="deny", errors=len(errors))
    shown = "\n".join(errors[:20]) + ("\n…ほか" if len(errors) > 20 else "")
    reason = (
        "公開してはいけない可能性のある内容が見つかったので、このコマンドを止めました"
        "（python3 scripts/check.py public の結果）。\n"
        f"{shown}\n"
        "直してから実行し直してください。基準は standards/sources.html#public-info にあります。"
        "判断に迷うものは、統括がユーザーに確認してください。"
    )
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

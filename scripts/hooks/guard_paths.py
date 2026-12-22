#!/usr/bin/env python3
"""PreToolUse フック: サブエージェントが担当外のファイルを Write / Edit しようとしたら拒否する。

担当ごとの編集範囲は scripts/hooks/ownership.json にある。レビュー担当が記事を直接書き換える、
執筆担当が調査記録を書き換える、といった責任範囲の混乱を防ぐ。
フックの入力に agent_type がない（メインの会話）場合は何もしない。
Bash 経由の書き込みはこのフックでは止められないため、エージェント定義の指示と併用する。
"""
from __future__ import annotations

import fnmatch
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hooklog import log  # noqa: E402


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:  # noqa: BLE001
        return 0
    agent = payload.get("agent_type")
    if not agent:
        log("guard_paths", payload, decision="main-session")
        return 0
    policy = json.loads((ROOT / "scripts" / "hooks" / "ownership.json").read_text(encoding="utf-8"))["agents"]
    if agent not in policy:
        return 0
    tool_input = payload.get("tool_input") or {}
    file_path = tool_input.get("file_path") or tool_input.get("path")
    if not file_path:
        return 0
    p = Path(file_path)
    if not p.is_absolute():
        p = (Path(payload.get("cwd") or ROOT) / p)
    try:
        r = p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        # リポジトリの外（スクラッチパッドなど）は対象外
        return 0
    allowed = policy[agent]
    if any(fnmatch.fnmatch(r, pat) for pat in allowed):
        log("guard_paths", payload, decision="allow", path=r)
        return 0
    log("guard_paths", payload, decision="deny", path=r)
    reason = (
        f"{agent} の担当範囲外のファイル（{r}）は編集できません。"
        f"編集してよい範囲: {', '.join(allowed)}。"
        "修正が必要なら、変更内容を報告にまとめて統括（メインの会話）に返してください。"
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

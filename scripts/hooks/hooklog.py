"""フックの動作記録（検証用）。環境変数 STG_HOOK_LOG にファイルのパスがあるときだけ、1行の JSON を追記する。

scripts/agent_eval.py が実行ごとに設定する。ふだんのセッションでは何もしない。
"""
from __future__ import annotations

import datetime as dt
import json
import os


def log(hook: str, payload: dict, **extra) -> None:
    path = os.environ.get("STG_HOOK_LOG")
    if not path:
        return
    tool_input = payload.get("tool_input") or {}
    rec = {
        "time": dt.datetime.now().isoformat(timespec="seconds"),
        "hook": hook,
        "event": payload.get("hook_event_name"),
        "agent_type": payload.get("agent_type"),
        "tool": payload.get("tool_name"),
        "file_path": tool_input.get("file_path") or tool_input.get("path"),
        "tool_input_keys": sorted(tool_input.keys()),
        **extra,
    }
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass

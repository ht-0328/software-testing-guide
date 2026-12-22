#!/usr/bin/env python3
"""PostToolUse フック: Write / Edit で変更されたファイルを、その種類に応じて機械的に検査する。

- エラーがあれば終了コード 2 で stderr に出す（Claude に表示され、直すきっかけになる。ツールの実行自体は取り消されない）
- 警告だけなら additionalContext として渡す
- 対象外のファイルや、入力が読めない場合は何もしない（作業を止めない）
"""
from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hooklog import log  # noqa: E402

TARGET_PREFIXES = ("docs/", "research/", "examples/", ".claude/agents/", ".claude/skills/", "project/reviews/", "site/data/")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:  # noqa: BLE001
        return 0
    tool_input = payload.get("tool_input") or {}
    file_path = tool_input.get("file_path") or tool_input.get("path")
    if not file_path:
        return 0
    from lib.common import ROOT, rel  # noqa: E402
    import check  # noqa: E402

    p = Path(file_path)
    if not p.is_absolute():
        p = (Path(payload.get("cwd") or ROOT) / p).resolve()
    r = rel(p)
    if not r.startswith(TARGET_PREFIXES):
        return 0
    rep = check.Report()
    buf = io.StringIO()
    with redirect_stdout(buf):
        check.cmd_file([str(p)], rep)
    # 変更したファイルに関係する指摘だけに絞る（台帳全体の警告で埋もれないように）
    errors = [e for e in rep.errors if r in e or not r.startswith(("docs/",))]
    warnings = [w for w in rep.warnings if r in w]
    log("post_edit", payload, path=r, errors=len(errors), warnings=len(warnings))
    if errors:
        print(f"[post_edit] {r} の機械検査でエラーが見つかりました。直してください:", file=sys.stderr)
        for e in errors[:30]:
            print(f"- {e}", file=sys.stderr)
        if len(errors) > 30:
            print(f"- ほか {len(errors) - 30} 件（python3 scripts/check.py file {r}）", file=sys.stderr)
        return 2
    if warnings:
        msg = f"[post_edit] {r} の機械検査の警告 {len(warnings)} 件:\n" + "\n".join(f"- {w}" for w in warnings[:20])
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

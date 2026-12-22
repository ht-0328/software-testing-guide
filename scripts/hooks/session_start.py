#!/usr/bin/env python3
"""SessionStart フック: プロジェクトの現状を2〜3行で会話の文脈に入れる。

記事の状態、鮮度確認が必要な調査記録、未完了の課題（project/backlog.json）の件数だけを出す。
詳細は各ファイルを必要なときに読む。失敗しても作業を止めない。
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    try:
        from lib.common import RESEARCH, ROOT, iter_pages, load_json, parse_page

        counts = {"published": 0, "review": 0, "draft": 0}
        for p in iter_pages():
            meta, _, _ = parse_page(p)
            if meta and meta.get("type") != "home" and meta.get("status") in counts:
                counts[meta["status"]] += 1
        today = dt.date.today().isoformat()
        records = [load_json(p) for p in (RESEARCH / "records").glob("*.json")]
        stale = [r["id"] for r in records if r.get("status") == "needs-review" or r.get("next_review", "9999") <= today]
        backlog_path = ROOT / "project" / "backlog.json"
        open_items, high = 0, 0
        if backlog_path.exists():
            items = load_json(backlog_path).get("items", [])
            open_items = sum(1 for i in items if i.get("status") != "done")
            high = sum(1 for i in items if i.get("status") != "done" and i.get("priority") == "high")
        lines = [
            f"[プロジェクト状況 {today}] 記事: 公開 {counts['published']} / レビュー中 {counts['review']} / 下書き {counts['draft']}。"
            f"調査記録 {len(records)} 件（鮮度確認が必要: {len(stale)} 件{'：' + ', '.join(stale[:5]) if stale else ''}）。"
            f"未完了の課題 {open_items} 件（優先度高 {high} 件、project/backlog.json）。",
            "作業の入口は CLAUDE.md の「依頼の振り分け」を参照。",
        ]
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join(lines)}}, ensure_ascii=False))
    except Exception:  # noqa: BLE001
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

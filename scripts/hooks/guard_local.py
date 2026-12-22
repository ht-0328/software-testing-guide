#!/usr/bin/env python3
"""PreToolUse フック: サブエージェントが local/ の下（購入した書籍・保留中の資料）を直接開こうとしたら拒否する。

hold（公開利用を保留）の資料は記事の工程に入れない（standards/sources.html#books、判断 D-030）。
research.py は --personal なしの表示を拒否するが、local/books/ のファイルを Read や cat で開くことは
そのままでは止まらない。このフックが、サブエージェントによる次の操作を止める。
  - Read / Edit / Write / NotebookEdit の file_path、Grep / Glob の path が local/ の下を指す
  - Grep / Glob の pattern・glob が local/ を指す
  - Bash のコマンドが local/ の下のパス（books.local.json を含む）を引数に含む、または --personal を含む
フックの入力に agent_type がない（メインの会話）ときは何もしない。統括は add-book と、ユーザー個人の調査で使う。
cleared の資料は python3 scripts/research.py book for / pages で読める（コマンドに local/ も --personal も出ない）。
止められない形: シェルの変数・ワイルドカード・コマンド置換・エンコードで組み立てたパス、スクリプトの中から開く操作。
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / "local"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hooklog import log  # noqa: E402

PATH_KEYS = ("file_path", "notebook_path", "path")
PATTERN_KEYS = ("pattern", "glob")
SPLIT = re.compile(r"[\s\"';|&<>(){}`=,]+")
SUBSTRINGS = ("local/books", "books.local.json", "local\\books")


def under_local(raw: str, cwd: Path) -> bool:
    """パスを解決して、リポジトリの local/（その下とそのもの）を指すか。"""
    if not raw:
        return False
    raw = os.path.expanduser(raw)
    cands = [Path(raw)] if os.path.isabs(raw) else [cwd / raw, ROOT / raw]
    for c in cands:
        try:
            r = Path(os.path.realpath(c))
        except (OSError, ValueError):
            continue
        if r == LOCAL or LOCAL in r.parents:
            return True
    return False


def pattern_hits(pat: str, cwd: Path) -> bool:
    p = pat.strip()
    while p.startswith("./"):
        p = p[2:]
    if p == "local" or p.startswith("local/") or any(x in p for x in SUBSTRINGS):
        return True
    return under_local(p.split("*")[0].split("?")[0].split("[")[0], cwd) if os.path.isabs(p) else False


def reason_for(tool: str, ti: dict, cwd: Path) -> str | None:
    if tool == "Bash":
        cmd = ti.get("command") or ""
        if "--personal" in cmd:
            return "--personal の付いたコマンド"
        if any(x in cmd for x in SUBSTRINGS):
            return "local/books を含むコマンド"
        for w in SPLIT.split(cmd):
            if w and under_local(w, cwd):
                return f"local/ の下を指す語（{w}）"
        return None
    for k in PATH_KEYS:
        if ti.get(k) and under_local(str(ti[k]), cwd):
            return f"local/ の下のパス（{ti[k]}）"
    if tool in ("Grep", "Glob"):
        for k in PATTERN_KEYS:
            if ti.get(k) and pattern_hits(str(ti[k]), cwd):
                return f"local/ を指すパターン（{ti[k]}）"
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:  # noqa: BLE001
        return 0
    if not payload.get("agent_type"):
        log("guard_local", payload, decision="main-session")
        return 0
    ti = payload.get("tool_input") or {}
    cwd = Path(payload.get("cwd") or ROOT)
    why = reason_for(payload.get("tool_name") or "", ti, cwd)
    if not why:
        log("guard_local", payload, decision="allow")
        return 0
    log("guard_local", payload, decision="deny", why=why)
    reason = (
        f"local/ の下（購入した書籍や公開利用を保留している資料）は、サブエージェントは開けません（{why}）。"
        "保留中（hold）の資料は、記事・調査記録・構成案・レビューの作業では使いません。"
        "公開利用できる資料（cleared）は python3 scripts/research.py book for <記事id> や "
        "python3 scripts/research.py book pages <資料id> <範囲> で読めます。"
        "どうしても必要なときは、理由を報告にまとめて統括（メインの会話）に返してください。"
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

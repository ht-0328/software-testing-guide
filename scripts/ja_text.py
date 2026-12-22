#!/usr/bin/env python3
"""HTML 記事から日本語の文章だけを取り出し、natural-japanese の lint にかける。

HTML タグ・CSS・JavaScript・コード（pre/code）・Mermaid・SVG・URL・引用原文（blockquote、
.quote-original）・.no-proofread は取り出さない。lint の行番号は元の HTML の行番号に直して表示する。

使い方:
    python3 scripts/ja_text.py extract docs/techniques/boundary-value-analysis.html   # 取り出した文章を表示
    python3 scripts/ja_text.py lint docs/techniques/boundary-value-analysis.html      # lint（技術文書の基準）
    python3 scripts/ja_text.py lint <file> --reading-load      # 読みにくそうな箇所の検査
    python3 scripts/ja_text.py lint <file> --json > a.json     # 機械可読な出力（--baseline 用）
    python3 scripts/ja_text.py lint <file> --baseline a.json   # 前回との差分（解消・新規・継続）
    python3 scripts/ja_text.py newfacts <修正前.html> <修正後.html>  # 修正後にだけある数値・固有名詞

natural-japanese は Claude Code のプラグインとして導入されている必要がある
（project/natural-japanese.html）。lint.py の場所は環境変数 NJ_SCRIPTS で上書きできる。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import META_RE, blocks_to_markdown, extract_blocks, line_of  # noqa: E402


def find_scripts_dir() -> Path:
    env = os.environ.get("NJ_SCRIPTS")
    if env:
        return Path(env)
    home = Path.home() / ".claude" / "plugins"
    installed = home / "installed_plugins.json"
    if installed.exists():
        data = json.loads(installed.read_text(encoding="utf-8"))
        for entry in data.get("plugins", {}).get("natural-japanese@natural-japanese", []):
            cand = Path(entry["installPath"]) / "skills" / "natural-japanese" / "scripts"
            if (cand / "lint.py").exists():
                return cand
    cands = sorted((home / "cache" / "natural-japanese" / "natural-japanese").glob("*/skills/natural-japanese/scripts"))
    if cands:
        return cands[-1]
    sys.exit(
        "natural-japanese が見つかりません。Claude Code で /plugin install natural-japanese@natural-japanese を実行するか、"
        "環境変数 NJ_SCRIPTS に scripts ディレクトリを指定してください。"
    )


def extract(path: Path):
    """(Markdown 風テキスト, {md の行番号: html の行番号}) を返す。"""
    text = path.read_text(encoding="utf-8")
    m = META_RE.search(text)
    blocks = []
    body = text
    if m:
        meta_line = line_of(text, m.start())
        try:
            meta = json.loads(m.group(1))
        except json.JSONDecodeError:
            meta = {}
        if meta.get("title"):
            blocks.append(("heading1", meta["title"], meta_line))
        if meta.get("description"):
            blocks.append(("p", meta["description"], meta_line))
        # メタデータ部分は改行だけ残して空白にし、行番号を元のファイルとそろえる
        blanked = re.sub(r"[^\n]", " ", text[m.start():m.end()])
        body = text[: m.start()] + blanked + text[m.end():]
    blocks += extract_blocks(body)
    return blocks_to_markdown(blocks)


def run_lint(md_path: Path, extra: list[str]):
    scripts = find_scripts_dir()
    cmd = ["uv", "run", "--quiet", str(scripts / "lint.py"), str(md_path), "--json", "--genre", "tech", *extra]
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=str(scripts))
    if res.returncode != 0:
        sys.exit(f"lint の実行に失敗しました:\n{res.stderr}")
    return json.loads(res.stdout)


def cmd_extract(args):
    md, mapping = extract(Path(args.file))
    print(md, end="")


def cmd_lint(args):
    src = Path(args.file).resolve()
    md, mapping = extract(src)
    with tempfile.TemporaryDirectory(prefix="ja-lint-") as tmp:
        md_path = Path(tmp) / (src.stem + ".md")
        md_path.write_text(md, encoding="utf-8")
        extra = []
        if args.reading_load:
            extra.append("--reading-load")
        if args.baseline:
            extra += ["--baseline", str(Path(args.baseline).resolve())]
        result = run_lint(md_path, extra)
    for f in result.get("findings", []):
        f["html_line"] = mapping.get(f.get("line"), None)
    for p in result.get("paragraphs", []):
        p["html_line"] = mapping.get(p.get("line"), None)
    rl = result.get("reading_load")
    for f in (rl.get("findings", []) if isinstance(rl, dict) else []):
        f["html_line"] = mapping.get(f.get("line"), None)
    result["file"] = str(args.file)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    stats = result.get("stats", {})
    print(f"# natural-japanese lint（技術文書の基準）: {args.file}")
    print(f"指摘 {stats.get('total_findings', 0)} 件 / 文 {stats.get('total_sentences', '?')} 文 / 分類: {stats.get('by_category', {})}")
    base = result.get("baseline")
    if base:
        # --baseline の比較は {"summary": {...}, "resolved": [...]} の形で返り、各指摘には status が付く
        sm = base.get("summary", {})
        print(f"前回との比較: 解消 {sm.get('resolved', 0)} 件 / 新規 {sm.get('new', 0)} 件 / 継続 {sm.get('persisting', 0)} 件")
        for f in base.get("resolved", []) or []:
            print(f"  解消: {f.get('category')}: {f.get('excerpt')}")
    print("\n## 指摘（行番号は HTML の行）")
    for f in result.get("findings", []):
        mark = f"（{f['status']}）" if f.get("status") else ""
        print(f"- L{f['html_line']} [{f['severity']}] {f['category']}{mark}: {f['excerpt']}")
        print(f"    {f['detail']}")
        if f.get("hint"):
            print(f"    直し方: {f['hint']}")
    rl = result.get("reading_load")
    if rl:
        # --reading-load の結果は {"findings": [...], "stats": {...}} の形で返る
        rl_findings = rl.get("findings", []) if isinstance(rl, dict) else rl
        print(f"\n## 読みやすさの指摘（--reading-load）: {len(rl_findings)} 件")
        for f in rl_findings:
            print(f"- L{mapping.get(f.get('line'))} [{f.get('severity')}] {f.get('category')}: {f.get('excerpt')}")
            if f.get("detail"):
                print(f"    {f['detail']}")
            if f.get("hint"):
                print(f"    直し方: {f['hint']}")
    print("\n## 段落ごとの確認（natural-japanese SKILL.md §3。既存の文書を直すときは全段落を確認する）")
    for p in result.get("paragraphs", []):
        print(f"[{p['no']}] L{p['html_line']} {p['kind']}: {p['text'][:120]}")


def cmd_newfacts(args):
    scripts = find_scripts_dir()
    with tempfile.TemporaryDirectory(prefix="ja-newfacts-") as tmp:
        a = Path(tmp) / "before.md"
        b = Path(tmp) / "after.md"
        a.write_text(extract(Path(args.before))[0], encoding="utf-8")
        b.write_text(extract(Path(args.after))[0], encoding="utf-8")
        res = subprocess.run(["uv", "run", "--quiet", str(scripts / "newfacts.py"), str(a), str(b)],
                             capture_output=True, text=True, cwd=str(scripts))
        print(res.stdout or res.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract"); p.add_argument("file")
    p = sub.add_parser("lint"); p.add_argument("file"); p.add_argument("--json", action="store_true")
    p.add_argument("--reading-load", action="store_true"); p.add_argument("--baseline")
    p = sub.add_parser("newfacts"); p.add_argument("before"); p.add_argument("after")
    args = ap.parse_args()
    {"extract": cmd_extract, "lint": cmd_lint, "newfacts": cmd_newfacts}[args.cmd](args)


if __name__ == "__main__":
    main()

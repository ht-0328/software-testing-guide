#!/usr/bin/env python3
"""調査記録（research/）を検索・参照・保守するためのツール。

使い方:
    python3 scripts/research.py search 境界値 2値      # 記録と情報源をキーワードで検索（すべての語を含むもの）
    python3 scripts/research.py show <記録id>           # 記録の要点を表示（全文を読まずに済ませる）
    python3 scripts/research.py show <記録id> --full    # 根拠の引用まで表示
    python3 scripts/research.py impact <情報源id|記録id> # その情報源・記録に依存する記録と記事を表示
    python3 scripts/research.py stale [--today YYYY-MM-DD]  # 鮮度の確認が必要な記録と情報源
    python3 scripts/research.py index                    # research/index.json を作り直す（ビューア用）
    python3 scripts/research.py import <調査出力.json> [--author 名前]
        # {"record": {...}, "sources": [...]} 形式の調査出力を records/ と sources.json に取り込む

参考資料（書籍・PDF）。索引は、公開利用してよい資料（cleared）が research/books/、保留の資料（hold、既定）が local/books/index/。
原本と本文は Git 管理外の local/books/。hold の資料は --personal を付けたときだけ出る（個人利用の調査用。公開する記事・記録に使わない）:
    python3 scripts/research.py book list                       # 資料の一覧と、この環境の原本・キャッシュの有無（hold の資料は件数だけ。--personal で一覧）
    python3 scripts/research.py book show <book-id> [--chapter 3]  # 書誌・特徴・章の一覧 / 章の節とキーワード
    python3 scripts/research.py book for <記事id>               # その記事に関係する章
    python3 scripts/research.py book theme [<テーマid>]          # テーマを扱う章（引数なしでテーマの一覧）
    python3 scripts/research.py book pages <book-id> 45-50       # 原本の該当ページ（書籍のページ番号。--pdf で PDF のページ番号）
    python3 scripts/research.py book grep <book-id|all> <語>      # 本文のキャッシュを全文検索
    python3 scripts/research.py book toc <book-id>               # PDF のしおり
    python3 scripts/research.py book add <PDF> --id <book-id> [--origin 入手元]  # 原本の配置・キャッシュ作成・索引の雛形（いつも hold で登録。同じ id で原本を差し替えると区分は引き継がれない）
    python3 scripts/research.py book clear <book-id> --license <名前> --url <URL> [--pages p.2] --checked YYYY-MM-DD --basis <根拠>  # 利用条件を確かめた資料を cleared にする（統括だけが使う。サブエージェントは使わない）

記録の形式は research/schema.json、評価基準は standards/sources.html を参照。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import signal
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import RESEARCH, iter_pages, load_json, parse_page, rel  # noqa: E402
from lib import books  # noqa: E402

RECORDS = RESEARCH / "records"
SOURCES = RESEARCH / "sources.json"
INDEX = RESEARCH / "index.json"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def load_records():
    return [load_json(p) for p in sorted(RECORDS.glob("*.json"))]


def load_sources():
    if not SOURCES.exists():
        return []
    return load_json(SOURCES)["sources"]


def save_sources(sources):
    sources = sorted(sources, key=lambda s: s["id"])
    SOURCES.write_text(
        json.dumps({"sources": sources}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def cmd_search(args):
    terms = [norm(t) for t in args.terms]
    hits = 0
    for r in load_records():
        fields = [r["title"], r["summary"], " ".join(r.get("tags", [])), r["purpose"]]
        texts = norm(" ".join(fields))
        matched_findings = [
            f for f in r["findings"]
            if all(t in norm(f["statement"] + " " + f.get("note", "")) for t in terms)
        ]
        if all(t in texts for t in terms) or matched_findings:
            hits += 1
            print(f"[記録] {r['id']}  {r['title']}  (status={r['status']}, updated={r['updated']}, next_review={r['next_review']})")
            for f in matched_findings[: args.limit]:
                print(f"    {f['id']} [{f['kind']}/{f['confidence']}] {f['statement'][:140]}")
    for s in load_sources():
        text = norm(" ".join([s["id"], s["title"], s.get("publisher", ""), s.get("notes", "")]))
        if all(t in text for t in terms):
            hits += 1
            print(f"[情報源] {s['id']}  {s['title']}（{s.get('publisher', '')} {s.get('version', '')}） reliability={s['reliability']} access={s['access']} accessed={s.get('accessed', '?')}")
    hits += books.search_books(terms, args.limit, args.personal)
    if not hits:
        print("該当なし。新しく調査する前に、語を変えてもう一度検索してください（例: 英語名、同義語）。")


def cmd_show(args):
    path = RECORDS / f"{args.id}.json"
    if not path.exists():
        print(f"記録 {args.id} がありません", file=sys.stderr)
        return 1
    r = load_json(path)
    if args.facts:
        # 指定した事実だけを、根拠・引用・注記つきで表示する
        want = [x.strip() for x in args.facts.split(",") if x.strip()]
        by_id = {f["id"]: f for f in r["findings"]}
        for fid in want:
            f = by_id.get(fid)
            if not f:
                print(f"- {fid}: この記録にありません")
                continue
            print(f"- {f['id']} [{f['kind']}/{f['confidence']}] {f['statement']}")
            for e in f["evidence"]:
                print(f"    根拠: {e['source']}({e['locator']}, {e.get('access')})" + (f" 引用: \"{e['quote']}\"" if e.get("quote") else ""))
            if f.get("note"):
                print(f"    注記: {f['note']}")
        return 0
    print(f"# {r['title']} ({r['id']})")
    print(f"status={r['status']} researched_on={r['researched_on']} updated={r['updated']} next_review={r['next_review']} author={r['author']}")
    print(f"目的: {r['purpose']}")
    print(f"要約: {r['summary']}")
    print("\n## 確認できた事実")
    for f in r["findings"]:
        srcs = ", ".join(f"{e['source']}({e['locator']})" for e in f["evidence"]) or "根拠なし"
        print(f"- {f['id']} [{f['kind']}/{f['confidence']}] {f['statement']}")
        print(f"    根拠: {srcs}")
        if args.full:
            for e in f["evidence"]:
                if e.get("quote"):
                    print(f"    引用: \"{e['quote']}\" — {e['source']} {e['locator']} ({e['access']})")
            if f.get("note"):
                print(f"    注記: {f['note']}")
    if r.get("decisions"):
        print("\n## 判断")
        for d in r["decisions"]:
            print(f"- {d['date']} {d['decided_by']}: {d['decision']}（理由: {d['rationale']}）")
    print("\n## 未確認事項")
    for q in r["open_questions"]:
        print(f"- {q}")
    print("\n## 再調査が必要になる条件")
    for c in r["revalidate_when"]:
        print(f"- {c}")
    print(f"\n関連する記事: {', '.join(r['related_pages']) or 'なし'}")
    return 0


def pages_meta():
    out = []
    for p in iter_pages():
        meta, _, err = parse_page(p)
        if meta:
            out.append((p, meta))
    return out


def cmd_impact(args):
    target = args.id
    found = False
    for r in load_records():
        used = {e["source"] for f in r["findings"] for e in f["evidence"]}
        if target in used:
            found = True
            n = sum(1 for f in r["findings"] if any(e["source"] == target for e in f["evidence"]))
            print(f"[記録] {r['id']}  {r['title']}  （この情報源を根拠にする事実 {n} 件）")
    for path, meta in pages_meta():
        if target in (meta.get("sources") or []) or target in (meta.get("research") or []):
            found = True
            print(f"[記事] {meta['id']}  {meta['title']}  ({rel(path)}, status={meta['status']})")
    if not found:
        print(f"{target} に依存する記録・記事は見つかりませんでした")


def cmd_stale(args):
    today = args.today or dt.date.today().isoformat()
    print(f"基準日: {today}")
    for r in load_records():
        if r["status"] == "needs-review" or r["next_review"] <= today:
            print(f"[記録] {r['id']}  status={r['status']} next_review={r['next_review']}  {r['title']}")
    limit = (dt.date.fromisoformat(today) - dt.timedelta(days=365)).isoformat()
    for s in load_sources():
        if s.get("accessed", "0000") < limit:
            print(f"[情報源] {s['id']}  最終確認 {s.get('accessed')}（1年以上前）")


def cmd_index(args):
    items = []
    for r in load_records():
        items.append({
            "id": r["id"],
            "title": r["title"],
            "status": r["status"],
            "updated": r["updated"],
            "next_review": r["next_review"],
            "tags": r.get("tags", []),
            "summary": r["summary"],
            "findings": len(r["findings"]),
            "open_questions": len(r["open_questions"]),
            "related_pages": r["related_pages"],
        })
    INDEX.write_text(
        json.dumps({"generated": dt.date.today().isoformat(), "records": items}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"{rel(INDEX)} を更新しました（記録 {len(items)} 件）")


def cmd_import(args):
    data = load_json(Path(args.file))
    record = data["record"]
    today = dt.date.today().isoformat()
    record.setdefault("status", "active")
    record.setdefault("updated", record.get("researched_on", today))
    record.setdefault("author", args.author)
    record.setdefault("related_pages", [])
    record.setdefault("decisions", [])
    if "next_review" not in record:
        d = dt.date.fromisoformat(record["updated"])
        record["next_review"] = d.replace(year=d.year + 1).isoformat()
    dest = RECORDS / f"{record['id']}.json"
    if dest.exists() and not args.force:
        print(f"{rel(dest)} は既にあります。更新するなら --force を付けてください", file=sys.stderr)
        return 1
    ordered_keys = [
        "id", "title", "purpose", "status", "researched_on", "updated", "author", "tags", "summary",
        "findings", "decisions", "open_questions", "related_pages", "revalidate_when", "next_review",
    ]
    ordered = {k: record[k] for k in ordered_keys if k in record}
    ordered.update({k: v for k, v in record.items() if k not in ordered})
    RECORDS.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sources = {s["id"]: s for s in load_sources()}
    by_url = {s["url"]: s["id"] for s in sources.values() if s.get("url")}
    added, kept = 0, 0
    for s in data.get("sources", []):
        s.setdefault("accessed", record["researched_on"])
        if s["id"] in sources:
            kept += 1
            continue
        if s.get("url") in by_url:
            print(f"注意: {s['id']} は既存の {by_url[s['url']]} と同じ URL です。記録側の参照をそろえてください")
        sources[s["id"]] = s
        added += 1
    save_sources(list(sources.values()))
    print(f"{rel(dest)} を書き込みました。情報源: 追加 {added} 件、既存 {kept} 件")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search"); p.add_argument("terms", nargs="+"); p.add_argument("--limit", type=int, default=5)
    p.add_argument("--personal", action="store_true", help="個人利用の調査用。公開利用を保留する書籍の索引も探す")
    p = sub.add_parser("show"); p.add_argument("id"); p.add_argument("--full", action="store_true")
    p.add_argument("--facts", help="表示する事実の id をカンマ区切りで（例: F25,F26）")
    p = sub.add_parser("impact"); p.add_argument("id")
    p = sub.add_parser("stale"); p.add_argument("--today")
    sub.add_parser("index")
    p = sub.add_parser("import"); p.add_argument("file"); p.add_argument("--author", default="agent:researcher"); p.add_argument("--force", action="store_true")
    books.add_parser(sub)
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # head などに渡しても落ちない
    args = ap.parse_args()
    if args.cmd == "book":
        return books.cmd_book(args)
    return {
        "search": cmd_search, "show": cmd_show, "impact": cmd_impact,
        "stale": cmd_stale, "index": cmd_index, "import": cmd_import,
    }[args.cmd](args) or 0


if __name__ == "__main__":
    sys.exit(main())

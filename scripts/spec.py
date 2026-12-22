#!/usr/bin/env python3
"""共通の具体例の仕様（examples/<名前>/spec.json）から必要な部分だけを表示する。

仕様全体を読み込まずに済ませるためのツール。

使い方:
    python3 scripts/spec.py summary                  # 仕様の目次（ID と名前の一覧）
    python3 scripts/spec.py show RULE-20 BT-08       # ID の定義と、その ID を参照している要素
    python3 scripts/spec.py param notice overdue     # parameters をキーの一部で検索（複数のキーをまとめて指定できる）
    python3 scripts/spec.py search 利用停止          # 名前・説明の全文検索
    python3 scripts/spec.py days 2027-05-20 14 15    # 基準日から n 日後の日付と曜日（RULE-14 の数え方: 当日を0日）
    python3 scripts/spec.py days 2027-05-20 --to 2027-06-03 2027-06-04  # 基準日から各日付までの日数
    python3 scripts/spec.py --example isp-billing ... # 仕様の名前（既定 isp-billing）
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import EXAMPLES, load_json  # noqa: E402


def collections(spec):
    for conv in spec.get("id_conventions", []):
        yield conv["collection"]


def all_items(spec):
    seen = set()
    for coll in collections(spec):
        if coll in seen:
            continue
        seen.add(coll)
        for item in spec.get(coll, []):
            yield coll, item


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--example", default="isp-billing")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary")
    p = sub.add_parser("show"); p.add_argument("ids", nargs="+")
    p = sub.add_parser("param"); p.add_argument("keys", nargs="+")
    p = sub.add_parser("search"); p.add_argument("word")
    p = sub.add_parser("days", help="日付の計算（休業日の判定はしない。営業日カレンダー RULE-12 は別に確かめる）")
    p.add_argument("base", help="基準日（YYYY-MM-DD）")
    p.add_argument("offsets", nargs="*", type=int, help="基準日から何日後か（当日を0日とする）")
    p.add_argument("--to", nargs="+", default=[], help="基準日から何日目かを知りたい日付（YYYY-MM-DD）")
    args = ap.parse_args()
    spec = load_json(EXAMPLES / args.example / "spec.json")
    if args.cmd == "summary":
        m = spec["meta"]
        print(f"{m['name']} v{m['version']}（{m['updated']}）: {m['notice']}")
        print(f"読者の立場: {m.get('reader_perspective', '')}")
        for coll, item in all_items(spec):
            print(f"  {item['id']:8} {item.get('name', '')}")
        print("parameters:", ", ".join(spec.get("parameters", {})))
        if spec.get("receivable_states"):
            print("receivable_states:", ", ".join(s["code"] for s in spec["receivable_states"]["states"]))
        for o in spec.get("open_points", []):
            print(f"  未定義: {o}")
    elif args.cmd == "show":
        for target in args.ids:
            found = False
            for coll, item in all_items(spec):
                if item["id"] == target:
                    found = True
                    print(json.dumps(item, ensure_ascii=False, indent=2))
            refs = [item["id"] for coll, item in all_items(spec) if item["id"] != target and target in json.dumps(item, ensure_ascii=False)]
            params = [k for k, v in spec.get("parameters", {}).items() if v.get("rule") == target]
            if not found:
                print(f"{target} は定義されていません")
            if refs:
                print(f"  {target} を参照している要素: {', '.join(refs)}")
            if params:
                print(f"  {target} に関係する parameters: {', '.join(params)}")
    elif args.cmd == "param":
        for key in args.keys:
            hits = [(k, v) for k, v in spec.get("parameters", {}).items() if key in k]
            if not hits:
                print(f"{key} に一致する parameters はありません")
            for k, v in hits:
                print(f"{k} = {v['value']!r}  # {v.get('description', '')} {v.get('rule', '')}")
    elif args.cmd == "days":
        week = "月火水木金土日"
        base = dt.date.fromisoformat(args.base)
        print(f"基準日 {base}（{week[base.weekday()]}）を0日として数える")
        for n in args.offsets:
            d = base + dt.timedelta(days=n)
            print(f"{n:>4} 日 → {d}（{week[d.weekday()]}）")
        for t in args.to:
            d = dt.date.fromisoformat(t)
            print(f"{d}（{week[d.weekday()]}） → {(d - base).days} 日")
    elif args.cmd == "search":
        for coll, item in all_items(spec):
            if args.word in json.dumps(item, ensure_ascii=False):
                print(f"{item['id']:8} {item.get('name', '')}: {item.get('description', item.get('statement', ''))}")
        for k, v in spec.get("parameters", {}).items():
            if args.word in v.get("description", ""):
                print(f"param {k} = {v['value']!r}  # {v['description']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

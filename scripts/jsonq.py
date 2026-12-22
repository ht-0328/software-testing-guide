#!/usr/bin/env python3
"""JSON ファイルの必要な部分だけを表示する（読み取り専用）。

大きな JSON（content-plan.json、調査記録、レビュー報告など）を丸ごと読まずに、
構造の確認・一部の取り出し・語の検索をするための道具。python3 -c の代わりに使う。

使い方:
  python3 scripts/jsonq.py <file>                       # 最上位の構造（キー、型、件数）
  python3 scripts/jsonq.py <file> <path>                # path の中身を JSON で表示
  python3 scripts/jsonq.py <file> <path> --keys         # path の下のキーと型だけ
  python3 scripts/jsonq.py <file> --find <語>           # 語を含む文字列の場所（path）と前後
  python3 scripts/jsonq.py <file> <path> --fields id,title  # 配列の各要素から指定の項目だけ

path はドットでつなぐ。数字は配列の番号、「項目=値」は配列のうち項目が値と一致する要素。
  例: articles.0 / articles.id=boundary-value-analysis / findings.id=F12.statement
"""
import argparse
import json
import sys
from pathlib import Path


def describe(v):
    if isinstance(v, dict):
        return f"object（キー {len(v)}）"
    if isinstance(v, list):
        return f"array（{len(v)} 件）"
    if isinstance(v, str):
        s = v.replace("\n", " ")
        return "string: " + (s[:60] + "…" if len(s) > 60 else s)
    return f"{type(v).__name__}: {v}"


def resolve(data, path):
    cur = data
    if not path:
        return cur
    segs = path.split(".")
    i = 0
    while i < len(segs):
        seg = segs[i]
        i += 1
        if isinstance(cur, dict) and seg not in cur:
            # キーそのものにドットを含む場合（例: parameters.notice.days_after_due）は、長い順に試す
            for j in range(len(segs), i, -1):
                key = ".".join(segs[i - 1:j])
                if key in cur:
                    seg, i = key, j
                    break
        if isinstance(cur, list):
            if "=" in seg:
                key, _, val = seg.partition("=")
                hits = [x for x in cur if isinstance(x, dict) and str(x.get(key)) == val]
                if not hits:
                    raise KeyError(f"{seg}: 一致する要素がない")
                cur = hits[0] if len(hits) == 1 else hits
            else:
                try:
                    cur = cur[int(seg)]
                except (ValueError, IndexError):
                    raise KeyError(f"{seg}: 配列の番号として使えない（0〜{len(cur) - 1}）")
        elif isinstance(cur, dict):
            if seg not in cur:
                raise KeyError(f"{seg}: キーがない（ある: {', '.join(list(cur)[:20])}）")
            cur = cur[seg]
        else:
            raise KeyError(f"{seg}: これより下はない")
    return cur


def walk(v, path):
    if isinstance(v, dict):
        for k, x in v.items():
            yield from walk(x, f"{path}.{k}" if path else k)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from walk(x, f"{path}.{i}" if path else str(i))
    else:
        yield path, v


def main():
    ap = argparse.ArgumentParser(description="JSON の一部を表示する（読み取り専用）")
    ap.add_argument("file")
    ap.add_argument("path", nargs="?", default="")
    ap.add_argument("--keys", action="store_true", help="キーと型だけを表示する")
    ap.add_argument("--find", metavar="語", help="語を含む文字列の場所を表示する")
    ap.add_argument("--fields", metavar="項目,項目", help="配列の各要素から指定の項目だけを表示する")
    ap.add_argument("--max", type=int, default=20000, help="表示する最大の文字数（既定 20000）")
    a = ap.parse_args()

    try:
        data = json.loads(Path(a.file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"読めない: {a.file}: {e}")
    try:
        node = resolve(data, a.path)
    except KeyError as e:
        sys.exit(f"path が見つからない: {e.args[0]}")

    if a.find:
        n = 0
        for p, v in walk(node, a.path):
            if isinstance(v, str) and a.find in v:
                i = v.index(a.find)
                s = v[max(0, i - 40): i + len(a.find) + 40].replace("\n", " ")
                print(f"{p}: …{s}…")
                n += 1
        print(f"-- {n} 件")
        return
    if a.fields:
        names = [f.strip() for f in a.fields.split(",") if f.strip()]
        items = node if isinstance(node, list) else [node]
        for x in items:
            if isinstance(x, dict):
                print(json.dumps({k: x.get(k) for k in names}, ensure_ascii=False))
        return
    if a.keys or not a.path:
        if isinstance(node, dict):
            for k, v in node.items():
                print(f"{k}: {describe(v)}")
        elif isinstance(node, list):
            print(describe(node))
            if node and isinstance(node[0], dict):
                print("要素のキー: " + ", ".join(node[0].keys()))
        else:
            print(describe(node))
        return
    out = json.dumps(node, ensure_ascii=False, indent=2)
    if len(out) > a.max:
        out = out[: a.max] + f"\n…（{len(out) - a.max} 文字を省略。--max で増やせる）"
    print(out)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)

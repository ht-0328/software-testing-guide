"""購入した書籍（PDF）を参考文献として使うための処理（標準ライブラリのみ）。

research/books/<book-id>.json … 公開利用してよい資料（public_use=cleared）の索引（Git に入る）
local/books/index/<book-id>.json … 公開利用を保留する資料（public_use=hold。既定）の索引（Git に入らない）
local/books/                  … 原本・本文のキャッシュ・入手元（Git に入れない）
詳しい設計は standards/sources.html#books、使い方は python3 scripts/research.py book -h。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

from lib.common import RESEARCH, ROOT, load_json, rel

BOOKS_INDEX = RESEARCH / "books"
THEMES = BOOKS_INDEX / "themes.json"
LOCAL = ROOT / "local" / "books"
LOCAL_INDEX = LOCAL / "index"
TEXT_DIR = LOCAL / "text"
LOCAL_JSON = LOCAL / "books.local.json"
NOTICE = "書籍の本文。公開しない。記事・調査記録・管理資料に転載しない（standards/sources.html#books）"
MARK = re.compile(r"^===== p\.(\d+)(?: / \d+)? =====\s*$")
# 資料 id。新しい書籍は book-<著者>-<書名>-<年> の形を勧めるが、既に sources.json にある情報源の id も使える
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)+$")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


HOLD_NOTICE = "個人利用の調査用。この内容を、公開する記事・調査記録・構成案・管理資料に書かない"
HOLD_REFUSE = ("{id}: 公開利用を保留している資料（public_use=hold）です。公開する記事・調査記録・構成案・"
               "レビュー報告・管理資料を作る作業では使えません。")


# ---------------------------------------------------------------- 読み込み

def book_files():
    """索引のファイル（公開してよい場所と、ローカルの場所の両方）。"""
    out = []
    if BOOKS_INDEX.exists():
        out += sorted(p for p in BOOKS_INDEX.glob("*.json") if p.name != "themes.json")
    if LOCAL_INDEX.exists():
        out += sorted(LOCAL_INDEX.glob("*.json"))
    return out


PLACEHOLDERS = ("要入力", "未入力")
TERMS_REQUIRED = ("license", "checked", "basis", "source_sha256")


def _placeholder(v):
    return any(x in str(v) for x in PLACEHOLDERS)


def terms_problems(book):
    """索引の terms（利用条件を確かめた記録）に足りない点。空なら必要な項目がそろっている。"""
    t = book.get("terms") if isinstance(book, dict) else None
    if not isinstance(t, dict):
        return ["terms（利用条件を確かめた記録）がありません。python3 scripts/research.py book clear で書きます"]
    out = []
    for k in TERMS_REQUIRED:
        v = t.get(k)
        if not isinstance(v, str) or not v.strip():
            out.append(f"terms.{k} がありません")
        elif _placeholder(v):
            out.append(f"terms.{k} が仮の文字列（要入力・未入力）のままです")
    urls = [u for u in (t.get("urls") or []) if isinstance(u, str) and u.strip()]
    pages = [u for u in (t.get("pages") or []) if isinstance(u, str) and u.strip()]
    if not urls and not pages:
        out.append("terms.urls か terms.pages（確かめた URL かページ）がありません")
    elif any(_placeholder(x) for x in urls + pages):
        out.append("terms.urls / terms.pages が仮の文字列のままです")
    c = t.get("checked")
    if isinstance(c, str) and c.strip() and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", c):
        out.append("terms.checked は YYYY-MM-DD の形にしてください")
    return out


def local_sha(book_id):
    """この環境に記録されている原本の sha256。記録がなければ None。"""
    return (load_local()["books"].get(book_id) or {}).get("sha256") or None


def replaced_original(book):
    """手元の原本の記録が、利用条件を確かめた原本（terms.source_sha256）と違うか。手元に記録がなければ False。"""
    if not isinstance(book, dict) or not book.get("id"):
        return False
    cur = local_sha(book["id"])
    t = book.get("terms")
    return bool(cur) and isinstance(t, dict) and t.get("source_sha256") != cur


def hold_reason(book):
    """cleared として扱えない理由（cleared として扱えるなら None）。"""
    if not isinstance(book, dict) or book.get("public_use") != "cleared":
        return "公開利用は保留（hold）です"
    if book.get("status") != "active":
        return "索引の status が active ではありません（作りかけ）"
    probs = terms_problems(book)
    if probs:
        return "利用条件の記録が不完全です: " + "、".join(probs)
    if replaced_original(book):
        return "原本が差し替えられています（利用条件を確かめた原本と sha256 が違う）。利用条件を確かめ直して book clear をやり直すまで hold として扱います"
    return None


def public_use(book):
    """実際に cleared として扱うか。public_use=cleared に加え、status=active・terms がそろっている・
    原本が差し替えられていない、をすべて満たすときだけ cleared。それ以外は hold。"""
    return "hold" if hold_reason(book) else "cleared"


def state_label(book):
    """一覧・表示用の公開利用の状態。"""
    if public_use(book) == "cleared":
        return "cleared（記事に使える）"
    if isinstance(book, dict) and book.get("public_use") == "cleared":
        if replaced_original(book):
            return "要再確認（原本が差し替えられた。book clear をやり直すまで hold として扱う）"
        return "要再確認（cleared の記録が不完全。hold として扱う）"
    return "hold（個人利用のみ）"


def load_books(personal=False):
    """索引を読む。壊れている索引は警告して飛ばす。personal でなければ cleared だけ返す。"""
    out, seen = [], {}
    for p in book_files():
        try:
            b = load_json(p)
        except Exception as ex:  # noqa: BLE001
            print(f"警告: {rel(p)} を読めません: {ex}", file=sys.stderr)
            continue
        if not (isinstance(b, dict) and b.get("id")):
            continue
        if b["id"] in seen:
            print(f"エラー: 索引の id '{b['id']}' が {seen[b['id']]} と {rel(p)} の両方にあります", file=sys.stderr)
            continue
        seen[b["id"]] = rel(p)
        if public_use(b) == "cleared" or personal:
            out.append(b)
    return out


def book_location(book_id):
    for d in (BOOKS_INDEX, LOCAL_INDEX):
        if (d / f"{book_id}.json").exists():
            return d / f"{book_id}.json"
    return None


def load_book(book_id):
    p = book_location(book_id)
    if p is None:
        return None
    try:
        return load_json(p)
    except Exception as ex:  # noqa: BLE001
        print(f"{rel(p)} を読めません: {ex}", file=sys.stderr)
        return None


def guard(book_id, personal):
    """本文・索引を出してよいか。出さないなら終了コード 2、出すなら None。hold を出すときは注意を表示する。"""
    b = load_book(book_id)
    if public_use(b) == "cleared":
        return None
    if not personal:
        print(HOLD_REFUSE.format(id=book_id), file=sys.stderr)
        if isinstance(b, dict) and b.get("public_use") == "cleared":
            print(f"理由: {hold_reason(b)}", file=sys.stderr)
        print("ユーザー個人の調査で必要なときだけ --personal を付けます。", file=sys.stderr)
        return 2
    print(HOLD_NOTICE)
    return None


def theme_labels():
    if not THEMES.exists():
        return {}
    try:
        return {t["id"]: t["label"] for t in load_json(THEMES).get("themes", [])}
    except Exception:  # noqa: BLE001
        return {}


def load_local():
    if not LOCAL_JSON.exists():
        return {"books": {}}
    try:
        d = load_json(LOCAL_JSON)
    except Exception:  # noqa: BLE001
        return {"books": {}}
    d.setdefault("books", {})
    return d


def pdf_path(book_id):
    ent = load_local()["books"].get(book_id, {})
    return LOCAL / ent.get("file", f"{book_id}.pdf")


def cache_path(book_id):
    return TEXT_DIR / f"{book_id}.txt"


def outline_path(book_id):
    return TEXT_DIR / f"{book_id}.outline.txt"


def offset_of(book):
    """ページ変換の表 [(from, offset), ...]（from は書籍のページ。昇順）。page_offsets があればそれ、なければ page_offset。なければ空。"""
    if not book:
        return []
    po = book.get("page_offsets")
    if po:
        try:
            return sorted((int(x["from"]), int(x["offset"])) for x in po)
        except (KeyError, TypeError, ValueError):
            return []
    po = book.get("page_offset")
    return [(1, int(po))] if isinstance(po, int) and not isinstance(po, bool) else []


def to_pdf(table, page):
    """書籍のページ → PDF のページ。"""
    if not table:
        return page
    off = table[0][1]
    for frm, o in table:
        if page >= frm:
            off = o
    return page + off


def to_book(table, pdf_page):
    """PDF のページ → 書籍のページ（前付けなら None）。"""
    best = None
    for frm, o in table:
        if frm + o <= pdf_page:
            best = o
    return None if best is None else pdf_page - best


def read_cache(book_id):
    """{PDFのページ番号: 本文}。キャッシュがなければ None。"""
    p = cache_path(book_id)
    if not p.exists():
        return None
    pages, cur, buf = {}, None, []
    for line in p.read_text(encoding="utf-8").splitlines():
        m = MARK.match(line)
        if m:
            if cur is not None:
                pages[cur] = "\n".join(buf)
            cur, buf = int(m.group(1)), []
        else:
            buf.append(line)
    if cur is not None:
        pages[cur] = "\n".join(buf)
    return pages


def missing_message(book_id, what):
    return (f"{book_id}: この環境に{what}がありません。原本を手元に用意して、"
            f"python3 scripts/research.py book add <PDFのパス> --id {book_id} を実行してください"
            "（local/books/ に配置し、本文のキャッシュを作ります）。")


def parse_range(s):
    a, _, b = s.partition("-")
    a = int(a)
    return a, int(b or a)


def fmt_book_page(pdf_page, table):
    if not table:
        return "書籍のページ未設定"
    b = to_book(table, pdf_page)
    return f"書籍 p.{b}" if b is not None else "前付け"


# ---------------------------------------------------------------- 検索（research.py search から）

def search_books(terms, limit=5, personal=False):
    """索引の章・節・テーマ・キーワード・有効な場面を探して表示する。ヒット数を返す。"""
    labels = theme_labels()
    hits = 0
    for b in load_books(personal):
        head = norm(" ".join([b.get("title", ""), b.get("subtitle", "")]))
        shown = 0
        for ch in b.get("chapters", []):
            secs = ch.get("sections", [])
            theme_text = " ".join(f"{t} {labels.get(t, '')}" for t in ch.get("themes", []))
            text = norm(" ".join([
                head, ch.get("title", ""), " ".join(s.get("title", "") for s in secs), theme_text,
                " ".join(ch.get("keywords", [])), ch.get("useful_when", ""), " ".join(ch.get("related_pages", [])),
            ]))
            if not all(t in text for t in terms):
                continue
            hits += 1
            shown += 1
            if shown > limit:
                continue
            hold = "【個人利用のみ】" if public_use(b) != "cleared" else ""
            print(f"[参考資料]{hold} {b['id']} 第{ch.get('no', '?')}章 {ch.get('title', '')}  "
                  f"(書籍 p.{ch.get('pages', '?')}, read={ch.get('read', '?')}) テーマ: {', '.join(ch.get('themes', [])) or '-'}")
            for s in secs:
                if all(t in norm(s.get("title", "")) for t in terms) or any(t in norm(s.get("title", "")) for t in terms):
                    print(f"    {s.get('no', '')} {s.get('title', '')} (p.{s.get('page', '?')})")
        if shown > limit:
            print(f"    … {b['id']} にほかに {shown - limit} 章（python3 scripts/research.py book theme / book show で絞り込み）")
    if hits:
        print("    原本の確認: python3 scripts/research.py book pages <book-id> <範囲>（read=toc の章は目次だけの確認。内容を確認済みとして書かない）")
    return hits


# ---------------------------------------------------------------- サブコマンド

def cmd_list(args):
    personal = getattr(args, "personal", False)
    local = load_local()["books"]
    books = {b["id"]: b for b in load_books(True)}
    ids = sorted(set(books) | set(local))
    if not ids:
        print("書籍の索引がありません（research/books/、local/books/index/）。追加するには book add を使います。")
        return 0
    hidden = 0
    for i in ids:
        b = books.get(i)
        in_public = bool(b) and book_location(i) is not None and book_location(i).parent == BOOKS_INDEX
        if not personal and public_use(b) != "cleared" and not in_public:
            # hold の資料は、id も題も出さない（記事の工程の文脈に入れないため）。research/books/ の索引（id は公開済み）は、要再確認の状態を見せる
            hidden += 1
            continue
        ok_pdf = pdf_path(i).exists()
        ok_txt = cache_path(i).exists()
        env = f"原本={'あり' if ok_pdf else 'なし'} 本文キャッシュ={'あり' if ok_txt else 'なし'}"
        if not b:
            print(f"{i}  （索引なし）  {env}")
            continue
        chs = b.get("chapters", [])
        cnt = {k: sum(1 for c in chs if c.get("read") == k) for k in ("toc", "skimmed", "read")}
        draft = " [作りかけ]" if b.get("status") == "draft" or not chs else ""
        authors = "、".join(b.get("authors", []))
        loc = rel(book_location(i))
        print(f"{i}{draft}  公開利用={state_label(b)}  索引={loc}\n    {b.get('title', '')}（{authors}、{b.get('publisher', '')}、{b.get('published', '?')}）"
              f"\n    章 {len(chs)}（read: toc {cnt['toc']} / skimmed {cnt['skimmed']} / read {cnt['read']}）  {env}")
    if hidden:
        print(f"ほかに、公開利用を保留している資料（hold）が {hidden} 件あります。記事・調査記録・レビューの作業では使いません。"
              "一覧に出すのは、ユーザー個人の調査のときだけです（--personal）。")
    return 0


def cmd_show(args):
    rc = guard(args.id, args.personal)
    if rc:
        return rc
    b = load_book(args.id)
    if not b:
        print(f"索引 research/books/{args.id}.json（または local/books/index/）がありません", file=sys.stderr)
        return 1
    labels = theme_labels()
    if args.chapter:
        ch = next((c for c in b.get("chapters", []) if str(c.get("no")) == str(args.chapter)), None)
        if not ch:
            print(f"第{args.chapter}章が索引にありません", file=sys.stderr)
            return 1
        print(f"# 第{ch['no']}章 {ch.get('title', '')}  (書籍 p.{ch.get('pages', '?')} / PDF p.{ch.get('pdf_pages', '?')}, read={ch.get('read', '?')})")
        print(f"テーマ: {', '.join(labels.get(t, t) for t in ch.get('themes', [])) or '-'}")
        print(f"キーワード: {', '.join(ch.get('keywords', [])) or '-'}")
        print(f"関連する記事: {', '.join(ch.get('related_pages', [])) or '-'}")
        print(f"開く場面: {ch.get('useful_when', '-')}")
        for s in ch.get("sections", []):
            print(f"  {s.get('no', '')} {s.get('title', '')} (p.{s.get('page', '?')})")
        return 0
    print(f"# {b.get('title', '')} ({b['id']})")
    print(f"公開利用: {state_label(b)}")
    if b.get("subtitle"):
        print(f"副題: {b['subtitle']}")
    print(f"著者: {'、'.join(b.get('authors', []))} / 出版社: {b.get('publisher', '')} / 出版: {b.get('published', '?')} / 版: {b.get('edition', '?')} / ISBN: {b.get('isbn', '?')}")
    print(f"PDF {b.get('pdf_pages', '?')} ページ。{b.get('page_note', '')}（{'page_offsets=' + json.dumps(b['page_offsets']) if b.get('page_offsets') else 'page_offset=' + str(b.get('page_offset', '?'))}）")
    if b.get("terms_of_use"):
        print(f"利用条件: {b['terms_of_use']}")
    t = b.get("terms")
    if isinstance(t, dict):
        print(f"確かめた記録: license={t.get('license', '-')} / urls={', '.join(t.get('urls') or []) or '-'} / pages={', '.join(t.get('pages') or []) or '-'} / 確認日={t.get('checked', '-')}")
    pr = b.get("profile") or {}
    for k, label in (("features", "特徴"), ("stance", "立場と前提")):
        if pr.get(k):
            print(f"{label}: {pr[k]}")
    for k, label in (("use_for", "活用する場面"), ("cautions", "注意")):
        for x in pr.get(k, []):
            print(f"{label}: {x}")
    print("\n## 章")
    for c in b.get("chapters", []):
        print(f"第{c.get('no')}章 {c.get('title', '')}  (書籍 p.{c.get('pages', '?')}, read={c.get('read', '?')})  {', '.join(c.get('themes', []))}")
    if not b.get("chapters"):
        print("（章がまだありません。索引の作成待ち）")
    return 0


def cmd_for(args):
    n = 0
    for b in load_books(args.personal):
        for c in b.get("chapters", []):
            if args.page in c.get("related_pages", []):
                n += 1
                hold = "【個人利用のみ】" if public_use(b) != "cleared" else ""
                print(f"{hold}{b['id']} 第{c.get('no')}章 {c.get('title', '')} (書籍 p.{c.get('pages', '?')}, read={c.get('read', '?')})")
                print(f"    開く場面: {c.get('useful_when', '-')}")
    if not n:
        print(f"記事 {args.page} に関係づけた章はありません。book theme や research.py search で探してください。")
    return 0


def cmd_theme(args):
    labels = theme_labels()
    if not args.theme:
        if not labels:
            print("テーマの一覧（research/books/themes.json）がありません")
            return 0
        used = {}
        for b in load_books(args.personal):
            for c in b.get("chapters", []):
                for t in c.get("themes", []):
                    used[t] = used.get(t, 0) + 1
        for k, v in labels.items():
            print(f"{k}\t{v}\t章 {used.get(k, 0)}")
        return 0
    n = 0
    for b in load_books(args.personal):
        for c in b.get("chapters", []):
            if args.theme in c.get("themes", []):
                n += 1
                hold = "【個人利用のみ】" if public_use(b) != "cleared" else ""
                print(f"{hold}{b['id']} 第{c.get('no')}章 {c.get('title', '')} (書籍 p.{c.get('pages', '?')}, read={c.get('read', '?')})")
    if not n:
        print(f"テーマ {args.theme} を扱う章はありません（テーマ一覧: book theme）")
    return 0


def _need_cache(book_id):
    pages = read_cache(book_id)
    if pages is None:
        print(missing_message(book_id, "本文のキャッシュ"), file=sys.stderr)
    return pages


def cmd_pages(args):
    rc = guard(args.id, args.personal)
    if rc:
        return rc
    book = load_book(args.id)
    pages = _need_cache(args.id)
    if pages is None:
        return 1
    table = [] if args.pdf else offset_of(book)
    if not args.pdf and book is None:
        print("注意: 索引がないので page_offset を使えません。PDF のページ番号として扱います。", file=sys.stderr)
    try:
        a, b = parse_range(args.range)
    except ValueError:
        print("範囲は 45-50 または 45 の形で指定してください", file=sys.stderr)
        return 1
    if b < a:
        a, b = b, a
    if b - a + 1 > args.max:
        print(f"{b - a + 1} ページは多すぎます。1回に {args.max} ページまで（--max で変更）。{a}-{a + args.max - 1} だけ表示します", file=sys.stderr)
        b = a + args.max - 1
    print(NOTICE)
    shown = 0
    for p in range(a, b + 1):
        pdf = p if args.pdf else to_pdf(table, p)
        if pdf not in pages:
            print(f"===== PDF p.{pdf} はキャッシュにありません（総ページ {len(pages)}）=====")
            continue
        shown += 1
        print(f"===== PDF p.{pdf} / {fmt_book_page(pdf, offset_of(book))} =====")
        print(pages[pdf])
    return 0 if shown else 1


def cmd_grep(args):
    if args.id == "all":
        ids = [p.stem for p in sorted(TEXT_DIR.glob("*.txt")) if not p.name.endswith(".outline.txt")] if TEXT_DIR.exists() else []
        if not args.personal:
            n_all = len(ids)
            ids = [i for i in ids if public_use(load_book(i)) == "cleared"]
            if n_all and not ids:
                print("公開利用してよい資料（cleared）の本文キャッシュがありません。保留の資料（hold）は、個人利用の調査のときだけ --personal を付けます。", file=sys.stderr)
                return 1
        elif ids:
            print(HOLD_NOTICE)
        if not ids:
            print("本文のキャッシュがありません。" + missing_message("<book-id>", "本文のキャッシュ"), file=sys.stderr)
            return 1
    else:
        rc = guard(args.id, args.personal)
        if rc:
            return rc
        ids = [args.id]
    term = norm(args.term)
    print(NOTICE)
    total = 0
    for i in ids:
        pages = _need_cache(i)
        if pages is None:
            if args.id != "all":
                return 1
            continue
        off = offset_of(load_book(i))  # 変換の表
        for pno in sorted(pages):
            lines = pages[pno].splitlines()
            for j, line in enumerate(lines):
                if term in norm(line):
                    total += 1
                    if total <= args.max:
                        ctx = " / ".join(x.strip() for x in lines[max(0, j - 1): j + 2])
                        print(f"{i} PDF p.{pno} ({fmt_book_page(pno, off)}): {ctx[:200]}")
    if total > args.max:
        print(f"… 全 {total} 件のうち {args.max} 件を表示（語を絞るか --max を増やす）")
    elif not total:
        print("該当なし")
    return 0


def cmd_toc(args):
    rc = guard(args.id, args.personal)
    if rc:
        return rc
    p = outline_path(args.id)
    if not cache_path(args.id).exists() and not p.exists():
        print(missing_message(args.id, "本文・しおりのキャッシュ"), file=sys.stderr)
        return 1
    if not p.exists():
        print(f"{args.id}: しおりのキャッシュがありません。作るには: uv run scripts/pdf_text.py {rel(pdf_path(args.id))} --outline-out {rel(p)}", file=sys.stderr)
        return 1
    if not p.read_text(encoding="utf-8").strip():
        print(f"{args.id}: PDF にしおり（目次）がありません。目次のページは book pages で読みます。")
        return 0
    off = offset_of(load_book(args.id))  # 変換の表
    for line in p.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        lv, title, pg = parts
        pg_txt = f"PDF p.{pg}" + (f" / {fmt_book_page(int(pg), off)}" if pg.isdigit() else "")
        print(f"{'  ' * (int(lv) - 1)}{title}  ({pg_txt})")
    return 0


def cmd_add(args):
    src = Path(args.path).expanduser()
    if not ID_RE.match(args.id):
        print("資料 id は、小文字の英数字をハイフンでつないだ形にしてください。書籍は book-<著者>-<書名の短い英語>-<初版の年>、既に情報源として登録済みの資料は、その情報源の id を使います", file=sys.stderr)
        return 1
    if not src.is_file():
        print(f"PDF が見つかりません: {src}", file=sys.stderr)
        return 1
    uv = shutil.which("uv")
    if not uv:
        print("uv が見つかりません。uv を入れてください（本文の取り出しに使います）", file=sys.stderr)
        return 1
    dest = LOCAL / f"{args.id}.pdf"
    if dest.exists() and dest.resolve() != src.resolve() and not args.force:
        print(f"{rel(dest)} は既にあります。置き換えるなら --force を付けてください", file=sys.stderr)
        return 1
    LOCAL.mkdir(parents=True, exist_ok=True)
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    if not dest.exists() or dest.resolve() != src.resolve():
        shutil.copyfile(src, dest)
    h = hashlib.sha256()
    with open(dest, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    local = load_local()
    prev = local["books"].get(args.id, {})
    local["books"][args.id] = {
        "file": dest.name,
        "sha256": h.hexdigest(),
        "origin": args.origin if args.origin is not None else prev.get("origin", ""),
        "added": prev.get("added") or dt.date.today().isoformat(),
    }
    LOCAL_JSON.write_text(json.dumps(local, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"原本を {rel(dest)} に置きました（sha256 を books.local.json に記録）")
    if prev.get("sha256") and prev["sha256"] != h.hexdigest():
        print("注意: 以前に記録した sha256 と違います。版や刷が変わった可能性があります。索引の edition と page_offset を確かめてください")
        print("公開利用の区分は引き継がれません。利用条件を確かめ直して book clear をやり直すまで、この資料は hold として扱います（search・for・pages などは使えません）")
    print("本文としおりを取り出します（pdfminer.six。ページ数によっては数分かかります）…")
    cmd = [uv, "run", str(ROOT / "scripts" / "pdf_text.py"), str(dest), "--engine", "pdfminer",
           "--out", str(cache_path(args.id)), "--outline-out", str(outline_path(args.id))]
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("本文の取り出しに失敗しました", file=sys.stderr)
        return 1
    pages = read_cache(args.id) or {}
    nonempty = sum(1 for t in pages.values() if t.strip())
    print(f"本文のキャッシュ: {len(pages)} ページ（文字のあるページ {nonempty}）")
    if len(pages) and nonempty < len(pages) * 0.5:
        print("警告: 文字のないページが半数以上です。スキャン画像の PDF の可能性があります（この仕組みは OCR をしません）")
    if args.public_use == "cleared":
        print("注意: book add は、新しい資料をいつも hold として登録します（--public-use cleared は互換のために残してあり、無視します）。")
        print("      利用条件を奥付・規約・ライセンスで確かめてから、統括が book clear で cleared にします（サブエージェントは使いません）。")
    idx = LOCAL_INDEX / f"{args.id}.json"
    if book_location(args.id) is not None:
        idx = book_location(args.id)
    if idx.exists():
        print(f"索引 {rel(idx)} は既にあるので触りません")
    else:
        idx.parent.mkdir(parents=True, exist_ok=True)
        today = dt.date.today().isoformat()
        skeleton = {
            "id": args.id, "public_use": "hold", "status": "draft", "title": "（未入力）", "authors": ["（未入力）"], "publisher": "（未入力）",
            "language": "ja", "pdf_pages": len(pages), "chapters": [], "indexed": today, "updated": today,
        }
        idx.write_text(json.dumps(skeleton, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"索引の雛形 {rel(idx)} を作りました（public_use=hold、status=draft。章は空）")
        print("公開利用は保留（hold）です。この資料は個人利用の調査にだけ使い、--personal なしの検索には出ません。")
    print("\n次にすること（add-book スキルの手順）:")
    print(f"  1. 奥付・目次を読む: python3 scripts/research.py book pages {args.id} 1-12 --pdf と book toc {args.id}")
    print("  2. 書誌情報・page_offset・利用条件・章と節・テーマを索引に書き、status を active にする")
    print("  3. 利用条件を確かめ、公開するコンテンツに使ってよいと判断できたときだけ、統括が book clear で cleared にする。cleared にした資料だけ research/sources.json に情報源（type=book、reliability=B）を足す（hold の資料の id は git に入る場所に書かない）")
    print("  4. python3 scripts/check.py research と check.py public を通す")
    return 0


def cmd_clear(args):
    """利用条件を確かめた記録（terms）を書き、索引を research/books/ に移して cleared にする（統括だけが使う）。"""
    i = args.id
    p = book_location(i)
    if p is None:
        print(f"{i}: 索引がありません。先に book add で登録してください", file=sys.stderr)
        return 1
    b = load_book(i)
    if not isinstance(b, dict):
        return 1
    errs = []
    if b.get("status") != "active":
        errs.append("索引の status が active ではありません。書誌情報・page_offset・章を書いて status を active にしてから clear します")
    if any(_placeholder(b.get(k, "")) for k in ("title", "publisher")) or _placeholder(" ".join(b.get("authors", []))):
        errs.append("索引の title・authors・publisher に仮の文字列（未入力）が残っています")
    sha = local_sha(i)
    if not sha:
        errs.append("この環境に原本の記録（books.local.json の sha256）がありません。原本を book add で置いてから clear します")
    terms = {
        "license": (args.license or "").strip(), "urls": [u.strip() for u in (args.url or []) if u.strip()],
        "pages": [x.strip() for x in (args.pages or []) if x.strip()], "checked": (args.checked or "").strip(),
        "basis": (args.basis or "").strip(), "source_sha256": sha or "",
    }
    probs = terms_problems({"terms": terms})
    errs += [x for x in probs]
    if errs:
        print(f"{i}: cleared にできません。", file=sys.stderr)
        for x in errs:
            print(f"  - {x}", file=sys.stderr)
        return 1
    b["public_use"] = "cleared"
    b["terms"] = terms
    if not str(b.get("terms_of_use", "")).strip():
        b["terms_of_use"] = terms["basis"]
    b["updated"] = dt.date.today().isoformat()
    dest = BOOKS_INDEX / f"{i}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(b, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if p.resolve() != dest.resolve():
        p.unlink()
    print(f"{i} を cleared にしました。索引: {rel(dest)}（terms.source_sha256={sha[:12]}…）")
    print("次にすること: research/sources.json に情報源を足し、python3 scripts/check.py research と check.py public を通す。")
    return 0


def add_parser(sub):
    p = sub.add_parser("book", help="購入した書籍の索引と原本の参照")
    bs = p.add_subparsers(dest="bcmd", required=True)
    pers = "個人利用の調査用。公開利用を保留する資料（hold）も対象にする"
    q = bs.add_parser("list"); q.add_argument("--personal", action="store_true", help=pers)
    q = bs.add_parser("show"); q.add_argument("id"); q.add_argument("--chapter"); q.add_argument("--personal", action="store_true", help=pers)
    q = bs.add_parser("for"); q.add_argument("page"); q.add_argument("--personal", action="store_true", help=pers)
    q = bs.add_parser("theme"); q.add_argument("theme", nargs="?"); q.add_argument("--personal", action="store_true", help=pers)
    q = bs.add_parser("pages"); q.add_argument("--personal", action="store_true", help=pers); q.add_argument("id"); q.add_argument("range")
    q.add_argument("--pdf", action="store_true", help="範囲を PDF のページ番号として扱う"); q.add_argument("--max", type=int, default=15)
    q = bs.add_parser("grep"); q.add_argument("--personal", action="store_true", help=pers); q.add_argument("id", help="book-id か all"); q.add_argument("term"); q.add_argument("--max", type=int, default=60)
    q = bs.add_parser("toc"); q.add_argument("id"); q.add_argument("--personal", action="store_true", help=pers)
    q = bs.add_parser("add"); q.add_argument("path"); q.add_argument("--id", required=True)
    q.add_argument("--public-use", choices=["cleared", "hold"], default="hold", help="互換のために残してある。常に hold で登録する。cleared にするのは book clear（統括だけが使う）")
    q.add_argument("--origin", help="入手元（books.local.json にだけ書く。Git に入れない）"); q.add_argument("--force", action="store_true")
    _add_clear_parser(bs)


def _add_clear_parser(bs):
    q = bs.add_parser("clear", help="利用条件を確かめた資料を cleared にする（統括だけが使う。サブエージェントは使わない）")
    q.add_argument("id")
    q.add_argument("--license", required=True, help="ライセンスや条件の名前")
    q.add_argument("--url", action="append", help="確かめた URL（複数回指定できる）")
    q.add_argument("--pages", action="append", help="URL のない資料で確かめた原本のページ（例: p.2。複数回指定できる）")
    q.add_argument("--checked", required=True, help="確認日（YYYY-MM-DD）")
    q.add_argument("--basis", required=True, help="公開するコンテンツに使ってよいと判断した根拠の文")


def cmd_book(args):
    return {
        "list": cmd_list, "show": cmd_show, "for": cmd_for, "theme": cmd_theme, "pages": cmd_pages,
        "grep": cmd_grep, "toc": cmd_toc, "add": cmd_add, "clear": cmd_clear,
    }[args.bcmd](args)

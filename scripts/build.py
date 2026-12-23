#!/usr/bin/env python3
"""公開サイトをビルドする。

docs/（記事の HTML 断片）と site/（レイアウト・アセット・データ）から _site/ を生成する。
Python 標準ライブラリだけで動く。

使い方:
    python3 scripts/build.py            # _site/ に出力
    python3 scripts/build.py --out DIR  # 出力先を変える

記事の書き方は templates/article.html と standards/writing.html を参照。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import (  # noqa: E402
    DOCS, NON_ARTICLE_TYPES, RESEARCH, ROOT, SITE, REQUIRED_META, iter_pages, load_json, parse_page, rel, strip_tags,
)

PAGE_LINK_RE = re.compile(r'href="page:([a-z0-9][a-z0-9-]*)(#[A-Za-z0-9_-]+)?"')
HEADING_RE = re.compile(r'<h([23])\s+id="([^"]+)"[^>]*>(.*?)</h\1>', re.S)
STATUS_LABEL = {"draft": "下書き", "review": "レビュー中", "published": "公開"}
ACCESS_NOTE = {
    "abstract-only": "概要・目次のみ確認",
    "partial": "一部のみ確認",
    "not-accessed": "本文未確認",
}


class BuildError(Exception):
    pass


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def relurl(target: str, from_page: str) -> str:
    """出力先での相対 URL（GitHub Pages のサブパスでも動くように相対リンクにする）。"""
    start = os.path.dirname(from_page) or "."
    return os.path.relpath(target, start).replace(os.sep, "/")


def root_prefix(page_rel: str) -> str:
    depth = page_rel.count("/")
    return "../" * depth


def load_pages():
    pages, errors = [], []
    for path in iter_pages():
        meta, body, err = parse_page(path)
        if err:
            errors.append(f"{rel(path)}: {err}")
            continue
        missing = [k for k in REQUIRED_META if not meta.get(k)]
        if missing:
            errors.append(f"{rel(path)}: page-meta に必須項目がありません: {', '.join(missing)}")
            continue
        out_rel = path.relative_to(DOCS).as_posix()
        pages.append({"path": path, "meta": meta, "body": body, "url": out_rel})
    ids = {}
    for p in pages:
        pid = p["meta"]["id"]
        if pid in ids:
            errors.append(f"{rel(p['path'])}: id '{pid}' が {rel(ids[pid])} と重複しています")
        ids[pid] = p["path"]
    return pages, errors


def build_sidebar(pages, sections, current):
    by_section = {}
    for p in pages:
        if p["meta"].get("nav", True) is False:
            continue
        by_section.setdefault(p["meta"]["section"], []).append(p)
    parts = ['<ul class="nav-sections">']
    for sec in sorted(sections, key=lambda s: s.get("order", 0)):
        items = sorted(
            by_section.get(sec["id"], []),
            key=lambda p: (p["meta"].get("order", 999), p["meta"]["title"]),
        )
        if not items:
            continue
        is_current_sec = current["meta"]["section"] == sec["id"]
        parts.append(
            f'<li class="nav-section{" is-current" if is_current_sec else ""}">'
            f'<p class="nav-section-title">{esc(sec["title"])}</p><ul>'
        )
        for p in items:
            href = relurl(p["url"], current["url"])
            aria = ' aria-current="page"' if p is current else ""
            draft = ' <span class="nav-badge">作成中</span>' if p["meta"]["status"] != "published" else ""
            parts.append(f'<li><a href="{esc(href)}"{aria}>{esc(p["meta"]["title"])}</a>{draft}</li>')
        parts.append("</ul></li>")
    parts.append("</ul>")
    return "".join(parts)


def build_toc(body):
    items = []
    for level, hid, inner in HEADING_RE.findall(body):
        text = strip_tags(inner)
        items.append((int(level), hid, text))
    if len([i for i in items if i[0] == 2]) < 2:
        return ""
    out = ['<nav class="toc" aria-label="目次"><details open><summary>目次</summary><ol>']
    open_sub = False
    for level, hid, text in items:
        if level == 2:
            if open_sub:
                out.append("</ol></li>")
                open_sub = False
            out.append(f'<li><a href="#{esc(hid)}">{esc(text)}</a>')
            out.append("</li>")
        else:
            if out[-1] == "</li>":
                out.pop()
                out.append('<ol>')
                open_sub = True
            if not open_sub:
                # h2 より前の h3 は無視する
                continue
            out.append(f'<li><a href="#{esc(hid)}">{esc(text)}</a></li>')
    if open_sub:
        out.append("</ol></li>")
    out.append("</ol></details></nav>")
    return "".join(out)


def build_references(meta, sources):
    ids = meta.get("sources") or []
    if not ids:
        return ""
    out = ['<section class="references" aria-labelledby="references"><h2 id="references">参考資料</h2><ol>']
    for sid in ids:
        s = sources[sid]
        bits = [f'<span class="ref-title">{esc(s["title"])}</span>']
        # 書籍は著者を先に示す（sources.json の authors）
        info = [x for x in ("、".join(s.get("authors") or []), s.get("publisher"), s.get("version")) if x]
        if info:
            bits.append(f'<span class="ref-meta">{esc("、".join(info))}</span>')
        if s.get("url"):
            bits.append(f'<a class="ref-url" href="{esc(s["url"])}">{esc(s["url"])}</a>')
        note = ACCESS_NOTE.get(s.get("access", ""))
        if note:
            bits.append(f'<span class="ref-access">（{esc(note)}）</span>')
        out.append(f'<li id="ref-{esc(sid)}">{" ".join(bits)}</li>')
    out.append("</ol></section>")
    return "".join(out)


def build_related(meta, by_id, current_url):
    ids = meta.get("related") or []
    if not ids:
        return ""
    out = ['<section class="related" aria-labelledby="related"><h2 id="related">関連ページ</h2><ul class="card-list">']
    for rid in ids:
        p = by_id[rid]
        href = relurl(p["url"], current_url)
        out.append(
            f'<li class="card"><a href="{esc(href)}">{esc(p["meta"]["title"])}</a>'
            f'<p>{esc(p["meta"]["description"])}</p></li>'
        )
    out.append("</ul></section>")
    return "".join(out)


def build_pager(page, pages, sections):
    order = []
    for sec in sorted(sections, key=lambda s: s.get("order", 0)):
        order += sorted(
            [p for p in pages if p["meta"]["section"] == sec["id"] and p["meta"].get("nav", True) is not False],
            key=lambda p: (p["meta"].get("order", 999), p["meta"]["title"]),
        )
    if page not in order:
        return ""
    i = order.index(page)
    links = []
    if i > 0:
        prev = order[i - 1]
        links.append(
            f'<a class="pager-prev" href="{esc(relurl(prev["url"], page["url"]))}">'
            f'<span>前のページ</span>{esc(prev["meta"]["title"])}</a>'
        )
    if i + 1 < len(order):
        nxt = order[i + 1]
        links.append(
            f'<a class="pager-next" href="{esc(relurl(nxt["url"], page["url"]))}">'
            f'<span>次のページ</span>{esc(nxt["meta"]["title"])}</a>'
        )
    return f'<nav class="pager" aria-label="前後のページ">{"".join(links)}</nav>' if links else ""


def status_banner(meta):
    st = meta["status"]
    if st == "published":
        return ""
    msg = {
        "draft": "この記事は下書きです。レビューが終わっていないため、誤りを含む可能性があります。",
        "review": "この記事はレビュー中です。内容が変わる可能性があります。",
    }[st]
    return f'<p class="status-banner" data-status="{esc(st)}">{esc(msg)}</p>'


def resolve_links(body, page, by_id, errors):
    def repl(m):
        pid, anchor = m.group(1), m.group(2) or ""
        if pid not in by_id:
            errors.append(f"{rel(page['path'])}: リンク先のページ id '{pid}' がありません")
            return m.group(0)
        return f'href="{esc(relurl(by_id[pid]["url"], page["url"]))}{anchor}"'

    return PAGE_LINK_RE.sub(repl, body)


def wrap_tables(body):
    """表を横スクロール可能な枠で囲む（記事側では囲まない。check.py が確認する）。"""
    body = re.sub(r"<table\b", '<div class="table-wrap" tabindex="0"><table', body)
    return body.replace("</table>", "</table></div>")


def build(out_dir: Path) -> int:
    config = load_json(SITE / "config.json")
    sections = load_json(SITE / "data" / "sections.json")["sections"]
    sources = {s["id"]: s for s in load_json(RESEARCH / "sources.json")["sources"]}
    layout = (SITE / "layouts" / "page.html").read_text(encoding="utf-8")
    pages, errors = load_pages()
    by_id = {p["meta"]["id"]: p for p in pages}
    section_ids = {s["id"]: s for s in sections}

    for p in pages:
        m = p["meta"]
        if m["section"] not in section_ids:
            errors.append(f"{rel(p['path'])}: section '{m['section']}' が site/data/sections.json にありません")
        for sid in m.get("sources") or []:
            if sid not in sources:
                errors.append(f"{rel(p['path'])}: 出典 '{sid}' が research/sources.json にありません")
        for rid in m.get("related") or []:
            if rid not in by_id:
                errors.append(f"{rel(p['path'])}: 関連ページ '{rid}' がありません")
    if errors:
        raise BuildError("\n".join(errors))

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    search_index = []
    for p in pages:
        m = p["meta"]
        link_errors: list[str] = []
        body = resolve_links(p["body"], p, by_id, link_errors)
        if link_errors:
            errors += link_errors
            continue
        body = wrap_tables(body)
        root = root_prefix(p["url"])
        head_extra = ""
        if 'class="mermaid"' in body:
            ver = config["mermaid_version"]
            head_extra = (
                '<script type="module">'
                f'import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@{ver}/dist/mermaid.esm.min.mjs";'
                'mermaid.initialize({ startOnLoad: false, theme: "neutral", securityLevel: "strict" });'
                # 描画後、元の幅が画面より広い図だけに最小幅（元の幅。上限 45rem）を付ける。狭い画面では枠の中で横にスクロールする。
                # 元の幅が狭い（縦長の）図は、そのままの大きさにする
                'await mermaid.run();'
                'document.querySelectorAll("pre.mermaid svg").forEach((svg) => {'
                "const w = svg.viewBox && svg.viewBox.baseVal ? svg.viewBox.baseVal.width : 0;"
                'if (w > 0) svg.style.setProperty("--mermaid-natural", Math.round(w) + "px");'
                "});"
                "</script>"
            )
        sec = section_ids[m["section"]]
        crumbs = (
            f'<ol><li><a href="{esc(root)}index.html">トップ</a></li>'
            f'<li>{esc(sec["title"])}</li></ol>'
        ) if m["type"] != "home" else ""
        values = {
            "site_title": config["site_title"],
            "title": m["title"],
            "description": m["description"],
            "page_id": m["id"],
            "page_type": m["type"],
            "section_title": sec["title"],
            "updated": m["updated"],
        }
        html_out = layout
        for k, v in values.items():
            html_out = html_out.replace("{{" + k + "}}", esc(v))
        raw = {
            "root": root,
            "head_extra": head_extra,
            "sidebar": build_sidebar(pages, sections, p),
            "breadcrumbs": crumbs,
            "status_banner": status_banner(m),
            "toc": build_toc(body) if m.get("toc", True) else "",
            "content": body,
            "related": build_related(m, by_id, p["url"]),
            "references": build_references(m, sources),
            "pager": build_pager(p, pages, sections) if m["type"] not in NON_ARTICLE_TYPES else "",
        }
        for k, v in raw.items():
            html_out = html_out.replace("{{" + k + "}}", v)
        dest = out_dir / p["url"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html_out, encoding="utf-8")
        if m.get("search", True):
            search_index.append({
                "id": m["id"],
                "title": m["title"],
                "url": p["url"],
                "section": sec["title"],
                "description": m["description"],
                "status": m["status"],
                "headings": [strip_tags(h[2]) for h in HEADING_RE.findall(body)],
                "text": strip_tags(body)[:20000],
            })
    if errors:
        raise BuildError("\n".join(errors))

    # アセットと docs/ 内の HTML 以外のファイル（画像など）を複製する
    shutil.copytree(SITE / "assets", out_dir / "assets")
    for f in DOCS.rglob("*"):
        if f.is_file() and f.suffix != ".html":
            dest = out_dir / f.relative_to(DOCS)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)
    (out_dir / "assets" / "search-index.json").write_text(
        json.dumps(search_index, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    print(f"built {len(pages)} pages -> {rel(out_dir)}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "_site"))
    args = ap.parse_args()
    try:
        return build(Path(args.out))
    except BuildError as e:
        print("ビルドに失敗しました:\n" + str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

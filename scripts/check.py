#!/usr/bin/env python3
"""リポジトリを機械的に検査する（Python 標準ライブラリのみ）。

使い方:
    python3 scripts/check.py all                 # すべて
    python3 scripts/check.py content [file...]   # 記事（docs/*.html）の構造・メタデータ・リンク・具体例の整合、読む負担の警告
    python3 scripts/check.py terms [file...]     # 記事の用語の表記（standards/terms.json）
    python3 scripts/check.py research            # 調査記録と情報源の台帳（research/schema.json）
    python3 scripts/check.py examples            # 共通の具体例の仕様（examples/*/spec.json）
    python3 scripts/check.py agents              # サブエージェントとスキルの定義（.claude/）
    python3 scripts/check.py reviews             # レビュー報告（project/reviews/**/*.json）
    python3 scripts/check.py public [file...]    # 公開してよい内容か（Git が公開の対象にする全ファイル）
    python3 scripts/check.py file <path>...      # ファイルの種類に応じた検査だけ（フック用）

終了コード: エラーがあれば 1。警告だけなら 0。
"""
from __future__ import annotations

import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import (  # noqa: E402
    DOCS, EXAMPLES, NON_ARTICLE_TYPES, PAGE_STATUSES, PAGE_TYPES, REQUIRED_META, RESEARCH, ROOT, SITE, STANDARDS,
    VOID_TAGS, extract_blocks, iter_pages, line_of, load_json, parse_page, rel,
)
from lib.schema import validate  # noqa: E402

AGENTS_DIR = ROOT / ".claude" / "agents"
SKILLS_DIR = ROOT / ".claude" / "skills"
REVIEWS_DIR = ROOT / "project" / "reviews"

ALLOWED_TAGS = {
    "p", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "dl", "dt", "dd", "table", "caption",
    "thead", "tbody", "tfoot", "tr", "th", "td", "colgroup", "col", "a", "strong", "em", "code",
    "pre", "kbd", "samp", "var", "sub", "sup", "br", "hr", "img", "figure", "figcaption", "details",
    "summary", "section", "aside", "div", "span", "blockquote", "q", "cite", "dfn", "abbr", "mark",
    "small", "time", "del", "ins", "svg", "script",
}
SVG_CHILDREN = {
    "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan",
    "title", "desc", "defs", "marker", "use", "lineargradient", "stop", "foreignobject",
}
AGENT_FIELDS = {
    "name", "description", "tools", "disallowedTools", "model", "permissionMode", "maxTurns",
    "autoCompactWindow", "skills", "mcpServers", "hooks", "memory", "background", "omitClaudeMd",
    "effort", "isolation", "color", "initialPrompt", "experimental",
}
SKILL_FIELDS = {
    "name", "description", "when_to_use", "argument-hint", "disable-model-invocation",
    "user-invocable", "allowed-tools", "model", "effort", "context", "agent", "hooks", "paths",
    "shell", "arguments", "license", "metadata",
}
MODEL_ALIASES = {"sonnet", "opus", "haiku", "fable", "inherit"}

# 架空の仕様の業務ルールの根拠の区分（standards/sources.html#public-info）
RULE_BASIS = {"law", "practice", "fictional"}

# 公開してよい内容かの検査（standards/sources.html#public-info）
PUBLIC_DENYLIST = ROOT / "local" / "confidential-terms.txt"  # Git の管理外。公開しない語を1行に1つ
PUBLIC_SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".zip"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
EMAIL_ALLOWED = re.compile(
    r"^(?:noreply@anthropic\.com|[^@]+@example\.(?:com|org|net|jp)|[^@]+@users\.noreply\.github\.com)$", re.I)
PUBLIC_RULES = [
    ("err", "ローカル環境のパス",
     re.compile(r"/home/[A-Za-z0-9._-]+/|/Users/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\|/tmp/claude-[0-9]+/")),
    ("err", "認証情報の可能性",
     re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}|\bgh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|\bAKIA[0-9A-Z]{16}\b"
                r"|\bxox[abprs]-[A-Za-z0-9-]{10,}|\bAIza[0-9A-Za-z_-]{35}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("warn", "社内ネットワークのアドレスの可能性",
     re.compile(r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")),
    ("warn", "社内のホスト名の可能性", re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:corp|internal|intra|lan)\b")),
]
KNOWN_TOOLS = {
    "Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "Bash", "WebFetch", "WebSearch", "Agent",
    "Skill", "TodoWrite", "NotebookEdit", "AskUserQuestion", "Monitor",
}


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def err(self, where, msg):
        self.errors.append(f"{where}: {msg}")

    def warn(self, where, msg):
        self.warnings.append(f"{where}: {msg}")

    def print(self):
        for e in self.errors:
            print(f"ERROR {e}")
        for w in self.warnings:
            print(f"WARN  {w}")
        print(f"-- エラー {len(self.errors)} 件、警告 {len(self.warnings)} 件")


# ---------------------------------------------------------------- 共通データ

def _load(path, default=None):
    return load_json(path) if path.exists() else default


def context():
    ctx = {}
    ctx["sections"] = {s["id"] for s in _load(SITE / "data" / "sections.json", {"sections": []})["sections"]}
    tax = _load(SITE / "data" / "taxonomy.json", {})
    for k in ("problems", "activities", "artifacts", "examples"):
        ctx[k] = {x["id"] for x in tax.get(k, [])}
    comp = _load(SITE / "data" / "components.json", {"classes": {}, "data_kind": {}, "widgets": {}})
    ctx["classes"] = set(comp["classes"])
    ctx["kinds"] = set(comp["data_kind"])
    ctx["widgets"] = set(comp.get("widgets", {}))
    ctx["sources"] = {s["id"] for s in _load(RESEARCH / "sources.json", {"sources": []})["sources"]}
    ctx["records"] = {p.stem for p in (RESEARCH / "records").glob("*.json")}
    ctx["page_ids"] = {}
    for p in iter_pages():
        meta, _, _ = parse_page(p)
        if meta and meta.get("id"):
            ctx["page_ids"][meta["id"]] = p
    ctx["specs"] = {}
    for spec_path in EXAMPLES.glob("*/spec.json"):
        try:
            ctx["specs"][spec_path.parent.name] = load_json(spec_path)
        except Exception:  # noqa: BLE001  examples 検査で報告する
            pass
    return ctx


def spec_ids(spec):
    ids = {}
    for conv in spec.get("id_conventions", []):
        for item in spec.get(conv["collection"], []):
            if isinstance(item, dict) and str(item.get("id", "")).startswith(conv["prefix"] + "-"):
                ids[item["id"]] = conv["collection"]
    return ids


# ---------------------------------------------------------------- 記事

class StructureParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, int]] = []
        self.problems: list[tuple[int, str]] = []
        self.elements: list[tuple[str, dict, int]] = []
        self.in_svg = 0

    def handle_starttag(self, tag, attrs):
        line = self.getpos()[0]
        a = dict(attrs)
        self.elements.append((tag, a, line))
        if self.in_svg:
            if tag not in VOID_TAGS and tag not in ("path", "rect", "circle", "line", "polyline", "polygon", "ellipse", "stop", "use"):
                self.stack.append((tag, line))
            return
        if tag == "svg":
            self.in_svg += 1
        if tag not in VOID_TAGS:
            self.stack.append((tag, line))

    def handle_startendtag(self, tag, attrs):
        line = self.getpos()[0]
        self.elements.append((tag, dict(attrs), line))

    def handle_endtag(self, tag):
        line = self.getpos()[0]
        if tag in VOID_TAGS:
            return
        if not self.stack:
            self.problems.append((line, f"対応する開始タグのない </{tag}>"))
            return
        if self.stack[-1][0] == tag:
            self.stack.pop()
            if tag == "svg":
                self.in_svg -= 1
            return
        open_tags = [t for t, _ in self.stack]
        if tag in open_tags:
            while self.stack and self.stack[-1][0] != tag:
                t, l = self.stack.pop()
                self.problems.append((l, f"<{t}> が閉じられていません（</{tag}> の前）"))
            self.stack.pop()
        else:
            self.problems.append((line, f"対応する開始タグのない </{tag}>"))

    def close(self):
        super().close()
        for t, l in self.stack:
            self.problems.append((l, f"<{t}> が閉じられていません"))


def check_page(path: Path, ctx, rep: Report):
    where = rel(path)
    text = path.read_text(encoding="utf-8")
    meta, body, err = parse_page(path)
    if err:
        rep.err(where, err)
        return
    offset = text.find(body[:80]) if body else 0
    base_line = line_of(text, max(offset, 0)) - 1

    # メタデータ
    for k in REQUIRED_META:
        if not meta.get(k):
            rep.err(where, f"page-meta に必須項目 '{k}' がありません")
    pid = meta.get("id", "")
    if path.stem != "index" and pid != path.stem:
        rep.err(where, f"page-meta の id '{pid}' はファイル名 '{path.stem}' と同じにしてください")
    if meta.get("type") and meta["type"] not in PAGE_TYPES:
        rep.err(where, f"type '{meta['type']}' は不正です（{', '.join(PAGE_TYPES)}）")
    if meta.get("status") and meta["status"] not in PAGE_STATUSES:
        rep.err(where, f"status '{meta['status']}' は不正です（{', '.join(PAGE_STATUSES)}）")
    if meta.get("updated") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta["updated"]):
        rep.err(where, "updated は YYYY-MM-DD 形式にしてください")
    if meta.get("section") and meta["section"] not in ctx["sections"]:
        rep.err(where, f"section '{meta['section']}' は site/data/sections.json にありません")
    desc = meta.get("description", "")
    if len(desc) > 160:
        rep.warn(where, f"description が長すぎます（{len(desc)}字。120字程度まで）")
    checks = [
        ("sources", ctx["sources"], "research/sources.json"),
        ("research", ctx["records"], "research/records/"),
        ("related", set(ctx["page_ids"]), "docs/ の記事"),
        ("problems", ctx["problems"], "site/data/taxonomy.json の problems"),
        ("activities", ctx["activities"], "site/data/taxonomy.json の activities"),
        ("artifacts", ctx["artifacts"], "site/data/taxonomy.json の artifacts"),
        ("examples", ctx["examples"], "site/data/taxonomy.json の examples"),
    ]
    for key, valid, label in checks:
        for v in meta.get(key) or []:
            if v not in valid:
                rep.err(where, f"{key} の '{v}' が {label} にありません")
    if meta.get("status") == "published" and meta.get("type") not in NON_ARTICLE_TYPES:
        reviewed = meta.get("reviewed") or {}
        for lens in ("technical", "readability", "practice"):
            if lens not in reviewed:
                rep.warn(where, f"公開状態ですが reviewed.{lens}（レビュー完了日）がありません")

    # HTML 構造
    sp = StructureParser()
    sp.feed(body)
    sp.close()
    for line, msg in sp.problems:
        rep.err(f"{where}:{base_line + line}", msg)
    ids_seen: dict[str, int] = {}
    last_level = 1
    scripts = 0
    for tag, attrs, line in sp.elements:
        loc = f"{where}:{base_line + line}"
        if tag not in ALLOWED_TAGS and tag not in SVG_CHILDREN:
            rep.err(loc, f"<{tag}> は記事では使えません")
        if tag == "h1":
            rep.err(loc, "h1 はレイアウトが出力するので、記事は h2 から始めてください")
        if tag == "script":
            scripts += 1
            rep.err(loc, "記事に script を書かないでください（動きが必要な部品は site/assets/js に作る）")
        if tag == "style":
            rep.err(loc, "記事に style を書かないでください")
        for name, value in attrs.items():
            if name == "style":
                rep.err(loc, "style 属性は使えません。共通部品（site/data/components.json）を使ってください")
            if name.startswith("on"):
                rep.err(loc, f"イベント属性 {name} は使えません")
            if name in ("href", "src") and value and value.strip().lower().startswith("javascript:"):
                rep.err(loc, "javascript: の URL は使えません")
        if "id" in attrs:
            hid = attrs["id"]
            if hid in ids_seen:
                rep.err(loc, f"id '{hid}' が重複しています（{base_line + ids_seen[hid]} 行目）")
            ids_seen[hid] = line
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", hid or ""):
                rep.err(loc, f"id '{hid}' は半角英小文字・数字・ハイフンにしてください")
        if tag in ("h2", "h3", "h4", "h5", "h6"):
            level = int(tag[1])
            if level > last_level + 1:
                rep.err(loc, f"見出しの階層が飛んでいます（h{last_level} の次に {tag}）")
            last_level = level
            if level in (2, 3) and "id" not in attrs:
                rep.err(loc, f"{tag} には id を付けてください（目次とリンクに使う）")
        cls = (attrs.get("class") or "").split()
        for c in cls:
            if c not in ctx["classes"]:
                rep.err(loc, f"クラス '{c}' は site/data/components.json にありません")
        if "table-wrap" in cls:
            rep.err(loc, "table-wrap はビルドが付けるので記事には書かないでください")
        if ("callout" in cls or "badge" in cls):
            kind = attrs.get("data-kind")
            if kind not in ctx["kinds"]:
                rep.err(loc, f"callout/badge の data-kind '{kind}' が不正です（{', '.join(sorted(ctx['kinds']))}）")
        if "data-widget" in attrs and attrs["data-widget"] not in ctx["widgets"]:
            rep.err(loc, f"data-widget '{attrs['data-widget']}' は登録されていません")
        if tag == "img" and not attrs.get("alt") and attrs.get("alt") != "":
            rep.err(loc, "img に alt がありません")
        if tag == "a":
            href = attrs.get("href") or ""
            if href.startswith("page:"):
                target = href[5:].split("#")[0]
                if target not in ctx["page_ids"]:
                    rep.err(loc, f"リンク先のページ id '{target}' がありません")
            elif href.startswith("#"):
                pass  # 後でまとめて確認
            elif href.startswith("http://"):
                rep.warn(loc, f"http のリンクです。https にできないか確認してください: {href}")
            elif href and not href.startswith(("https://", "mailto:")):
                rep.err(loc, f"記事内のリンクは page:<id> 形式で書いてください: {href}")
    if scripts == 0 and False:
        pass

    # ページ内リンクと出典リンク
    for m in re.finditer(r'href="#([^"]+)"', body):
        anchor = m.group(1)
        loc = f"{where}:{base_line + line_of(body, m.start())}"
        if anchor.startswith("ref-"):
            if anchor[4:] not in (meta.get("sources") or []):
                rep.err(loc, f"#{anchor} の出典 '{anchor[4:]}' が page-meta の sources にありません")
        elif anchor not in ids_seen and anchor not in ("references", "related"):
            rep.err(loc, f"ページ内リンク #{anchor} の行き先がありません")

    # figure.diagram には figcaption
    for m in re.finditer(r'<figure\s+class="diagram"[^>]*>(.*?)</figure>', body, re.S):
        if "<figcaption" not in m.group(1):
            rep.err(f"{where}:{base_line + line_of(body, m.start())}", "figure.diagram に figcaption がありません")

    # 記事では文中のラベルと、実務・決定・提案の囲みを原則として使わない
    if meta.get("type") not in (*NON_ARTICLE_TYPES, None):
        for tag, attrs, line in sp.elements:
            cls = (attrs.get("class") or "").split()
            loc = f"{where}:{base_line + line}"
            if tag == "span" and "badge" in cls:
                rep.warn(loc, "記事では文中のラベル（span.badge）を使わない（standards/writing.html#nature）")
            if tag == "aside" and "callout" in cls and attrs.get("data-kind") in ("practice", "decide", "proposal"):
                rep.warn(loc, f"practice・decide・proposal の囲み（data-kind=\"{attrs.get('data-kind')}\"）は原則として使わず、本文で書き分ける（standards/writing.html#nature）")

    # 共通の具体例: ID と仕様値
    if not any(ctx["specs"].get(ex) for ex in meta.get("examples") or []):
        for tag, attrs, line in sp.elements:
            if "data-spec-id" in attrs:
                rep.err(f"{where}:{base_line + line}", "data-spec-id を使うには、page-meta の examples に具体例（isp-billing）を指定してください")
    for ex in meta.get("examples") or []:
        spec = ctx["specs"].get(ex)
        if not spec:
            continue
        ids = spec_ids(spec)
        prefixes = "|".join(re.escape(c["prefix"]) for c in spec.get("id_conventions", []))
        if prefixes:
            # 日本語の文字が隣り合う識別子（「確かめるのはRULE-20です」）も拾うため、\b ではなく前後の文字で区切る。
            # 表示される識別子も、data-spec-id などの属性の値の識別子も対象にする
            for m in re.finditer(rf"(?<![A-Za-z0-9-])(?:{prefixes})-[0-9]{{2,3}}(?![0-9])", body):
                if m.group(0) not in ids:
                    rep.err(f"{where}:{base_line + line_of(body, m.start())}",
                            f"具体例の ID '{m.group(0)}' が examples/{ex}/spec.json にありません")
        # data-spec-id（仕様との対応を保つ属性。空白区切りで複数書ける）の値は、すべて仕様にある識別子であること
        for tag, attrs, line in sp.elements:
            if "data-spec-id" in attrs:
                vals = (attrs["data-spec-id"] or "").split()
                if not vals:
                    rep.err(f"{where}:{base_line + line}", "data-spec-id が空です")
                for v in vals:
                    if v not in ids:
                        rep.err(f"{where}:{base_line + line}", f"data-spec-id の '{v}' が examples/{ex}/spec.json にありません")
        params = spec.get("parameters", {})
        # 表の数値は span、SVG の中の数値は tspan に data-spec を付ける（どちらも同じ照合）
        for m in re.finditer(r'<(t?span)\s+data-spec="([^"]+)"[^>]*>(.*?)</\1>', body, re.S):
            key, shown = m.group(2), re.sub(r"<[^>]+>", "", m.group(3)).strip()
            loc = f"{where}:{base_line + line_of(body, m.start())}"
            if key not in params:
                rep.err(loc, f"data-spec '{key}' が examples/{ex}/spec.json の parameters にありません")
                continue
            val = params[key]["value"] if isinstance(params[key], dict) else params[key]
            candidates = {str(val)}
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                candidates.add(f"{val:,}")
            if shown not in candidates:
                rep.err(loc, f"data-spec '{key}' の表示 '{shown}' が仕様の値 '{val}' と違います")

    check_load(where, body, base_line, ctx, meta, rep)


# ---------------------------------------------------------------- 読む負担（警告のみ）
# 基準は standards/writing.html#load。直すか、残す理由を報告に書くための警告で、エラーにはしない。

LOAD_REF = "standards/writing.html#load"
LOAD_PARA_SENTENCES = 5        # 1段落の文の数（この数以上で警告）
LOAD_PARA_CHARS = 300          # 1段落の字数（これを超えたら警告。出典の括弧は数えない）
LOAD_ARTICLE_CHARS = 6000      # 図が1つもない記事の本文の字数（これを超えたら警告）
LOAD_SECTION_CHARS = 1500      # 図・表・箇条書きのない h2 の節の字数（これを超えたら警告）
LOAD_CITES_PER_SENTENCE = 2    # 1文の出典の括弧の数（この数以上で警告。連続する括弧は1つと数える）
CITE_MARK = "\ue000"
OPEN_BRACKETS = "「（『(【"
CLOSE_BRACKETS = "」）』)】"
LOAD_EXCLUDE_TAGS = {"table", "pre", "figure", "svg", "script", "style"}
LOAD_VISUAL_TAGS = {"figure", "svg", "table", "ul", "ol", "img"}


class LoadParser(HTMLParser):
    """p と li ごとに、本文・識別子の判定用の文章・出典の位置を集め、h2 の節ごとの分量を数える。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool, str]] = []   # (tag, 対象外か, 種別)
        self.recs: list[dict] = []                      # 完了した p / li
        self.open_recs: list[dict] = []
        self.sections: list[dict] = [{"id": "(冒頭)", "line": 1, "chars": 0, "visual": False}]
        self.visuals = 0

    def _excluded(self):
        return any(x[1] for x in self.stack)

    def _kind(self, tag, a):
        cls = (a.get("class") or "").split()
        if tag == "div" and "sample" in cls:
            return "sample"
        if tag == "section" and "references" in cls:
            return "references"
        if tag == "blockquote" and "quote-original" in cls:
            return "quote"
        if tag == "code":
            return "code"
        if tag in ("span", "tspan") and "data-spec" in a:
            return "spec"
        if tag == "small":
            return "small"   # 名前のあとに添える識別子（読者がその番号を使う場所）は警告しない
        if tag == "a" and (a.get("href") or "").startswith("#ref-"):
            return "cite"
        return ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        line = self.getpos()[0]
        cls = (a.get("class") or "").split()
        if tag in ("figure", "svg", "table", "ul", "ol", "img") or "mermaid" in cls or "data-widget" in a or "sample" in cls:
            self.sections[-1]["visual"] = True
            if tag in ("figure", "svg", "img") or "mermaid" in cls or "data-widget" in a:
                self.visuals += 1
        if tag in VOID_TAGS:
            return
        kind = self._kind(tag, a)
        if tag == "h2" and not self._excluded():
            self.sections.append({"id": a.get("id", ""), "line": line, "chars": 0, "visual": False})
        excluded = tag in LOAD_EXCLUDE_TAGS or kind in ("sample", "references", "quote")
        was_excluded = self._excluded()
        self.stack.append((tag, excluded, kind))
        if tag in ("p", "li") and not was_excluded and not excluded:
            self.open_recs.append({"tag": tag, "line": line, "text": [], "ident": [], "cites": 0})

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                if tag in ("p", "li") and self.open_recs and self.open_recs[-1]["tag"] == tag and not self._excluded():
                    rec = self.open_recs.pop()
                    self.recs.append(rec)
                    self.sections[-1]["chars"] += len(re.sub(r"\s+", "", "".join(rec["text"]).replace(CITE_MARK, "")))
                break

    def handle_data(self, data):
        if not self.open_recs or self._excluded():
            return
        rec = self.open_recs[-1]
        kinds = [x[2] for x in self.stack]
        if "cite" in kinds:
            if not (rec["text"] and rec["text"][-1] == CITE_MARK):   # 連続する出典は1組と数える
                rec["text"].append(CITE_MARK)
                rec["cites"] += 1
            return
        rec["text"].append(data)
        if "code" not in kinds and "spec" not in kinds and "small" not in kinds:
            rec["ident"].append(data)


def _split_sentences(text):
    """括弧・引用の外の「。」で文に分ける。出典の目印は残す。"""
    sentences, buf, depth = [], [], 0
    for ch in text:
        buf.append(ch)
        if ch in OPEN_BRACKETS:
            depth += 1
        elif ch in CLOSE_BRACKETS:
            depth = max(0, depth - 1)
        elif ch == "。" and depth == 0:
            sentences.append("".join(buf))
            buf = []
    if "".join(buf).strip():
        sentences.append("".join(buf))
    return sentences


def check_load(where, body, base_line, ctx, meta, rep):
    lp = LoadParser()
    try:
        lp.feed(body)
        lp.close()
    except Exception:  # noqa: BLE001  構造の誤りは別の検査で報告する
        return
    prefixes = set()
    for spec in ctx["specs"].values():
        prefixes.update(c["prefix"] for c in spec.get("id_conventions", []))
    id_re = re.compile(rf"(?<![A-Za-z0-9-])(?:{'|'.join(sorted(map(re.escape, prefixes), key=len, reverse=True))})-\d+(?![0-9])") if prefixes else None
    total = 0
    for rec in lp.recs:
        loc = f"{where}:{base_line + rec['line']}"
        raw = "".join(rec["text"])
        plain = raw.replace(CITE_MARK, "")
        chars = len(re.sub(r"\s+", "", plain))
        total += chars
        head = re.sub(r"\s+", "", plain)[:20]
        sents = _split_sentences(raw)
        # (a) 長い段落（p だけ。li は対象外）
        if rec["tag"] == "p":
            n = sum(1 for x in sents if "。" in x)
            if n >= LOAD_PARA_SENTENCES or chars > LOAD_PARA_CHARS:
                rep.warn(loc, f"長い段落です（{n}文、{chars}字。「{head}…」）。分けるか、表・図・箇条書きにできないか見直す（{LOAD_REF}）")
        # (b) 地の文の管理用の識別子
        if id_re:
            found = id_re.findall("".join(rec["ident"]))
            if found:
                uniq = list(dict.fromkeys(found))
                rep.warn(loc, f"地の文に管理用の識別子が見えています（{', '.join(uniq[:6])}{' ほか' if len(uniq) > 6 else ''}。{len(found)}か所。「{head}…」）。読者に見せる意味が要るか、言葉に置き換える（{LOAD_REF}）")
        # (d) 1文に出典の括弧が複数
        for sent in sents:
            if sent.count(CITE_MARK) >= LOAD_CITES_PER_SENTENCE:
                s_head = re.sub(r"\s+", "", sent.replace(CITE_MARK, ""))[:20]
                rep.warn(loc, f"1文に出典の括弧が{sent.count(CITE_MARK)}つあります（「{s_head}…」）。出典を文末にまとめるか、文を分ける（{LOAD_REF}）")
    # (c) 図のない長い記事、図表のない長い節
    if total > LOAD_ARTICLE_CHARS and lp.visuals == 0:
        rep.warn(where, f"本文が約{total}字あるのに図がありません（{LOAD_ARTICLE_CHARS}字超で警告）。流れ・構造・関係を図にできないか見直す（{LOAD_REF}）")
    for sec in lp.sections:
        if sec["id"] and sec["chars"] > LOAD_SECTION_CHARS and not sec["visual"]:
            rep.warn(f"{where}:{base_line + sec['line']}",
                     f"節「{sec['id']}」が約{sec['chars']}字あり、図・表・箇条書きがありません（{LOAD_SECTION_CHARS}字超で警告）。見直す（{LOAD_REF}）")


def cmd_content(files, rep):
    ctx = context()
    targets = [Path(f).resolve() for f in files] if files else iter_pages()
    for p in targets:
        if p.suffix == ".html" and DOCS in p.parents:
            check_page(p, ctx, rep)
    if not files:
        check_components_catalog(rep)
        import selftest_load  # noqa: PLC0415
        for failure in selftest_load.run():
            rep.err("scripts/selftest_load.py", failure)


def check_components_catalog(rep):
    catalog = ROOT / "templates" / "components.html"
    if not catalog.exists():
        rep.warn(rel(catalog), "部品カタログがありません")
        return
    text = catalog.read_text(encoding="utf-8")
    comp = load_json(SITE / "data" / "components.json")
    for c in comp["classes"]:
        if c == "search-results":  # 検索ページ（docs/search.html）専用
            continue
        if not re.search(rf'class="[^"]*\b{re.escape(c)}\b', text):
            rep.warn(rel(catalog), f"クラス '{c}' の使用例がカタログにありません")


# ---------------------------------------------------------------- 用語

def cmd_terms(files, rep):
    terms_path = STANDARDS / "terms.json"
    if not terms_path.exists():
        rep.warn(rel(terms_path), "用語表がありません")
        return
    terms = load_json(terms_path)["terms"]
    targets = [Path(f).resolve() for f in files] if files else iter_pages()
    for p in targets:
        if p.suffix != ".html" or DOCS not in p.parents:
            continue
        meta, body, err = parse_page(p)
        if err:
            continue
        text = p.read_text(encoding="utf-8")
        offset = text.find(body[:80]) if body else 0
        base_line = line_of(text, max(offset, 0)) - 1
        for kind, block, line in extract_blocks(body):
            plain = re.sub(r"「[^」]*」", "", block)  # かぎ括弧内（引用・現場での呼び名）は対象外
            plain = re.sub(r"`[^`]*`", "", plain)
            for t in terms:
                for v in t.get("variants", []):
                    if v and v in plain:
                        rep.warn(f"{rel(p)}:{base_line + line}", f"表記「{v}」→「{t['preferred']}」（{t.get('note', '')}）")
                for pat in t.get("patterns", []):
                    m = re.search(pat, plain)
                    if m:
                        rep.warn(f"{rel(p)}:{base_line + line}", f"表記「{m.group(0)}」→「{t['preferred']}」（{t.get('note', '')}）")


# ---------------------------------------------------------------- 調査記録

def cmd_research(rep):
    schema = load_json(RESEARCH / "schema.json")
    srcs_path = RESEARCH / "sources.json"
    sources = load_json(srcs_path)["sources"] if srcs_path.exists() else []
    ids = set()
    for i, s in enumerate(sources):
        e, w = validate(s, schema["$defs"]["source"], schema, f"sources[{i}]")
        for x in e:
            rep.err(rel(srcs_path), x)
        for x in w:
            rep.warn(rel(srcs_path), x)
        if s.get("id") in ids:
            rep.err(rel(srcs_path), f"情報源 id '{s['id']}' が重複しています")
        ids.add(s.get("id"))
        if s.get("type") in ("blog", "article") and s.get("reliability") == "A":
            rep.warn(rel(srcs_path), f"{s['id']}: type={s['type']} で reliability=A になっています")
    urls = {}
    for s in sources:
        u = s.get("url")
        if u and u in urls:
            rep.warn(rel(srcs_path), f"{s['id']} と {urls[u]} が同じ URL です（統合を検討）")
        urls[u] = s.get("id")
    page_ids = set(context()["page_ids"])
    used_sources = set()
    for path in sorted((RESEARCH / "records").glob("*.json")):
        try:
            r = load_json(path)
        except Exception as ex:  # noqa: BLE001
            rep.err(rel(path), f"JSON として読めません: {ex}")
            continue
        e, w = validate(r, schema["$defs"]["record"], schema, "$")
        for x in e:
            rep.err(rel(path), x)
        for x in w:
            rep.warn(rel(path), x)
        if r.get("id") != path.stem:
            rep.err(rel(path), f"id '{r.get('id')}' はファイル名と同じにしてください")
        fids = set()
        for f in r.get("findings", []):
            if f.get("id") in fids:
                rep.err(rel(path), f"finding id '{f['id']}' が重複しています")
            fids.add(f.get("id"))
            if f.get("confidence") == "confirmed" and not f.get("evidence"):
                rep.err(rel(path), f"{f.get('id')}: confirmed なのに根拠（evidence）がありません")
            if f.get("kind") == "standard" and f.get("confidence") == "confirmed" and f.get("evidence") \
                    and all(e.get("access") == "secondary" for e in f["evidence"]):
                rep.warn(rel(path), f"{f.get('id')}: 標準の定義を二次資料だけで confirmed にしています")
            for ev in f.get("evidence", []):
                used_sources.add(ev.get("source"))
                if ev.get("source") not in ids:
                    rep.err(rel(path), f"{f.get('id')}: 情報源 '{ev.get('source')}' が sources.json にありません")
                q = ev.get("quote", "")
                if len(q) > 400:
                    rep.warn(rel(path), f"{f.get('id')}: 引用が長すぎます（{len(q)}字）。要約にしてください")
        for pid in r.get("related_pages", []):
            if pid not in page_ids:
                rep.warn(rel(path), f"related_pages の '{pid}' はまだ docs/ にありません")
    for s in sources:
        if s.get("id") not in used_sources:
            rep.warn(rel(srcs_path), f"{s['id']} はどの記録からも参照されていません")
    check_books(rep, schema, sources)
    index = RESEARCH / "index.json"
    if index.exists():
        listed = {x["id"] for x in load_json(index)["records"]}
        actual = {p.stem for p in (RESEARCH / "records").glob("*.json")}
        if listed != actual:
            rep.warn(rel(index), "index.json が古くなっています（python3 scripts/research.py index）")

BOOK_LIMITS = {"features": 400, "stance": 400}
BOOK_USEFUL_MAX = 200
BOOK_SECTIONS_PER_CHAPTER_WARN = 40
LOCAL_BOOK_INDEX = ROOT / "local" / "books" / "index"
GIT_DIRS_FOR_HOLD_IDS = ("research/", "docs/", "project/", "standards/", "templates/", "tests/", ".claude/", "examples/", "site/")
PUBLIC_URL_RE = re.compile(r"(?:drive|docs)\.google\.com/\S", re.I)


from lib.books import terms_problems as book_terms_problems, replaced_original as book_replaced_original  # noqa: E402


def check_books(rep, schema, sources):
    """参考資料の索引を検査する。research/books/ は public_use=cleared だけ、local/books/index/（あるときだけ）は hold だけ。作りかけ（status=draft）は local/books/index/ の hold だけ許し、research/books/ ではエラー。"""
    bdir = RESEARCH / "books"
    by_id = {s.get("id"): s for s in sources}
    cleared_ids = set()
    if not bdir.exists() and not LOCAL_BOOK_INDEX.exists():
        for sid, src in by_id.items():
            if src.get("type") == "book" and str(sid).startswith("book-"):
                rep.err("research/sources.json", f"type=book の情報源 '{sid}' に対応する cleared の索引が research/books/ にありません")
        return
    labels = set()
    themes_path = bdir / "themes.json"
    if themes_path.exists():
        try:
            labels = {t["id"] for t in load_json(themes_path).get("themes", [])}
        except Exception as ex:  # noqa: BLE001
            rep.err(rel(themes_path), f"JSON として読めません: {ex}")
    articles = set(context()["page_ids"])
    plan = _load(ROOT / "project" / "content-plan.json", {})
    articles |= {a.get("id") for a in plan.get("articles", []) if isinstance(a, dict)}
    paths = [(p, False) for p in sorted(bdir.glob("*.json")) if p.name != "themes.json"] if bdir.exists() else []
    if LOCAL_BOOK_INDEX.exists():
        paths += [(p, True) for p in sorted(LOCAL_BOOK_INDEX.glob("*.json"))]
    seen_ids = {}
    for path, is_local in paths:
        where = rel(path)
        try:
            b = load_json(path)
        except Exception as ex:  # noqa: BLE001
            rep.err(where, f"JSON として読めません: {ex}")
            continue
        if isinstance(b, dict) and b.get("id"):
            if b["id"] in seen_ids:
                rep.err(where, f"索引の id '{b['id']}' が {seen_ids[b['id']]} と重複しています")
            seen_ids[b["id"]] = where
        if isinstance(b, dict):
            pu = b.get("public_use", "hold")
            if not is_local and pu != "cleared":
                rep.err(where, "research/books/ は Git に入ります。public_use が cleared でない索引は local/books/index/ に置いてください")
            if is_local and pu == "cleared":
                rep.err(where, "public_use=cleared の索引は research/books/ に置いてください")
            if not is_local and pu == "cleared":
                if b.get("status") != "active":
                    rep.err(where, "research/books/ の索引は status=active にしてください（cleared にできるのは索引ができた資料だけ。作りかけは local/books/index/ に置く）")
                for x in book_terms_problems(b):
                    rep.err(where, f"cleared の索引の利用条件の記録が不完全です: {x}")
                if book_replaced_original(b):
                    rep.err(where, "原本が差し替えられています（books.local.json の sha256 が terms.source_sha256 と違う）。利用条件を確かめ直して book clear をやり直してください")
                cleared_ids.add(b.get("id"))
        draft = b.get("status") == "draft" if isinstance(b, dict) else False
        e, w = validate(b, schema["$defs"]["book"], schema, "$")
        for x in e:
            rep.err(where, x)
        for x in w:
            rep.warn(where, x)
        if not isinstance(b, dict):
            continue
        soft = rep.warn if draft else rep.err
        if b.get("id") != path.stem:
            rep.err(where, f"id '{b.get('id')}' はファイル名と同じにしてください")
        src = by_id.get(b.get("id"))
        if is_local:
            if src is not None:
                rep.err(where, f"hold の資料 '{b.get('id')}' が sources.json にあります（git に入る場所には書かない）")
        elif src is None:
            soft(where, f"research/sources.json に id '{b.get('id')}' の情報源がありません" + ("（作りかけ）" if draft else ""))
        if not draft:
            for k in ("published", "edition", "page_offset", "terms_of_use", "profile"):
                if k not in b:
                    rep.warn(where, f"{k} がありません（索引を作り終えるときに書く）")
            if not b.get("chapters"):
                rep.warn(where, "章がありません")
        po = b.get("page_offsets")
        if isinstance(po, list) and po:
            froms = [x.get("from") for x in po if isinstance(x, dict)]
            if any(isinstance(v, bool) or not isinstance(v, int) for v in froms + [x.get("offset") for x in po if isinstance(x, dict)]):
                rep.err(where, "page_offsets の from と offset は整数にしてください")
            elif froms != sorted(set(froms)):
                rep.err(where, "page_offsets の from は昇順（重複なし）にしてください")
        pr = b.get("profile") or {}
        for k, mx in BOOK_LIMITS.items():
            if len(pr.get(k, "")) > mx:
                rep.err(where, f"profile.{k} が長すぎます（{len(pr[k])}字、上限 {mx}字）。詳しい要約は公開しない")
        for c in b.get("chapters", []):
            cw = f"{where} 第{c.get('no')}章"
            for t in c.get("themes", []):
                if labels and t not in labels:
                    rep.err(cw, f"テーマ '{t}' が research/books/themes.json にありません")
            for pid in c.get("related_pages", []):
                if pid not in articles:
                    rep.warn(cw, f"related_pages の '{pid}' が content-plan.json にも docs/ にもありません")
            if len(c.get("useful_when", "")) > BOOK_USEFUL_MAX:
                rep.err(cw, f"useful_when が長すぎます（{len(c['useful_when'])}字、上限 {BOOK_USEFUL_MAX}字）")
            if len(c.get("sections", [])) > BOOK_SECTIONS_PER_CHAPTER_WARN:
                rep.warn(cw, f"節が {len(c['sections'])} 件あります。細かい見出しを転載していませんか（章・節の階層まで）")
    for sid, src in by_id.items():
        if src.get("type") == "book" and str(sid).startswith("book-") and sid not in cleared_ids:
            rep.err("research/sources.json", f"type=book の情報源 '{sid}' に対応する cleared の索引が research/books/ にありません")


# ---------------------------------------------------------------- 具体例

def cmd_examples(rep):
    for spec_path in sorted(EXAMPLES.glob("*/spec.json")):
        where = rel(spec_path)
        try:
            spec = load_json(spec_path)
        except Exception as ex:  # noqa: BLE001
            rep.err(where, f"JSON として読めません: {ex}")
            continue
        seen = {}
        for conv in spec.get("id_conventions", []):
            coll = spec.get(conv["collection"])
            if coll is None:
                rep.err(where, f"id_conventions の collection '{conv['collection']}' がありません")
                continue
            for item in coll:
                iid = item.get("id", "")
                if not iid.startswith(conv["prefix"] + "-") and any(
                    iid.startswith(c["prefix"] + "-") for c in spec["id_conventions"] if c["collection"] == conv["collection"]
                ):
                    continue
                if not re.fullmatch(rf"{re.escape(conv['prefix'])}-[0-9]{{2,3}}", iid):
                    if iid.split("-")[0] == conv["prefix"]:
                        rep.err(where, f"ID '{iid}' の形式が不正です（{conv['prefix']}-数字2〜3桁）")
                    continue
                if iid in seen:
                    rep.err(where, f"ID '{iid}' が重複しています")
                seen[iid] = conv["collection"]
        all_ids = set(seen)
        text = spec_path.read_text(encoding="utf-8")
        prefixes = "|".join(re.escape(c["prefix"]) for c in spec.get("id_conventions", []))
        for m in re.finditer(rf'"((?:{prefixes})-[0-9]{{2,3}})"', text):
            if m.group(1) not in all_ids:
                rep.err(f"{where}:{line_of(text, m.start())}", f"参照されている ID '{m.group(1)}' が定義されていません")
        for key, p in spec.get("parameters", {}).items():
            if not isinstance(p, dict) or "value" not in p:
                rep.err(where, f"parameters.{key} は {{\"value\": ..., \"description\": ...}} の形にしてください")
        check_rule_basis(spec, where, rep)


def check_rule_basis(spec, where, rep):
    """業務ルールごとに、根拠の区分（法令・業務慣行・架空）と、法令・慣行なら調査記録の事実があるかを確かめる。"""
    records: dict = {}

    def finding(record, fid):
        if record not in records:
            path = RESEARCH / "records" / f"{record}.json"
            try:
                records[record] = load_json(path) if path.exists() else None
            except Exception:  # noqa: BLE001  research 検査で報告する
                records[record] = None
        data = records[record]
        if data is None:
            return None
        return next((f for f in data.get("findings", []) if f.get("id") == fid), False)

    for rule in spec.get("rules", []):
        rid = rule.get("id", "?")
        basis = rule.get("basis")
        if basis not in RULE_BASIS:
            rep.err(where, f"{rid}: basis を law（法令）・practice（業務慣行）・fictional（架空）のどれかにしてください"
                           "（standards/sources.html#public-info）")
            continue
        sources = rule.get("sources") or []
        if basis in ("law", "practice") and not sources:
            rep.err(where, f"{rid}: basis が {basis} のルールには sources（\"記録id#F番号\" の形の調査記録の事実）が必要です")
        for s in sources:
            m = re.fullmatch(r"([a-z0-9-]+)#(F[0-9]+)", str(s))
            if not m:
                rep.err(where, f"{rid}: sources の '{s}' は \"記録id#F番号\" の形にしてください")
                continue
            f = finding(m.group(1), m.group(2))
            if f is None:
                rep.err(where, f"{rid}: 調査記録 research/records/{m.group(1)}.json がありません")
            elif f is False:
                rep.err(where, f"{rid}: 調査記録 {m.group(1)} に事実 {m.group(2)} がありません")
            elif basis == "law" and f.get("confidence") != "confirmed":
                rep.warn(where, f"{rid}: 法令に基づくとしたルールの根拠 {s} の確かさが {f.get('confidence')} です（confirmed で支えるか、fictional にする）")


# ---------------------------------------------------------------- 公開してよい内容か

def public_targets():
    """Git が公開の対象にするファイル（追跡中のものと、.gitignore で除外されていない未追跡のもの）。"""
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             cwd=ROOT, capture_output=True, check=True, timeout=60).stdout
    except Exception:  # noqa: BLE001
        return None
    return [ROOT / p for p in out.decode("utf-8").split("\0") if p]


def load_denylist(rep):
    """local/confidential-terms.txt を読む。空行と # の行は無視。re: で始まる行は正規表現、それ以外は文字列（大文字小文字を区別しない）。"""
    if not PUBLIC_DENYLIST.exists():
        return []
    terms = []
    for n, line in enumerate(PUBLIC_DENYLIST.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        try:
            rx = re.compile(s[3:].strip()) if s.startswith("re:") else re.compile(re.escape(s), re.I)
        except re.error as ex:
            rep.warn(f"local/confidential-terms.txt:{n}", f"正規表現として読めません: {ex}")
            continue
        terms.append((s, rx))
    return terms


def _mask(s):
    return s[:6] + "…" if len(s) > 6 else s


def check_public_books(targets, rep):
    """Git が管理するファイルに、PDF と local/ の下のファイルがないか。"""
    for p in targets:
        try:
            r = rel(p)
        except ValueError:
            continue
        if r.startswith("local/"):
            rep.err(r, "local/ の下のファイルが Git の管理対象です（公開されます）。git rm --cached で外してください")
        elif p.suffix.lower() == ".pdf":
            rep.err(r, "PDF が Git の管理対象です（購入した書籍などの著作物を公開しないため）。git rm --cached で外し、local/books/ に置いてください")


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--cached"], cwd=ROOT, capture_output=True, check=True, timeout=60).stdout
    except Exception:  # noqa: BLE001
        return None
    return [ROOT / x for x in out.decode("utf-8").split("\0") if x]


def check_hold_ids(targets, rep):
    """local/books/index/ にある hold の資料の id が、git に入る場所のファイルに書かれていないか。local がなければ何もしない。"""
    if not LOCAL_BOOK_INDEX.exists():
        return
    ids = []
    for p in sorted(LOCAL_BOOK_INDEX.glob("*.json")):
        try:
            b = load_json(p)
            ids.append(b["id"] if isinstance(b, dict) and b.get("id") else p.stem)
        except Exception:  # noqa: BLE001
            ids.append(p.stem)
    if not ids:
        return
    for p in targets:
        try:
            r = rel(p)
        except ValueError:
            continue
        if not r.startswith(GIT_DIRS_FOR_HOLD_IDS) or p.suffix.lower() in PUBLIC_SKIP_SUFFIXES or not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for bid in ids:
            for m in re.finditer(re.escape(bid), text):
                rep.err(f"{r}:{line_of(text, m.start())}", f"公開利用を保留している資料（hold）の書籍 id '{bid}' が書かれています。git に入る場所には書かないでください")


def cmd_public(files, rep):
    targets = [Path(f).resolve() for f in files] if files else public_targets()
    if targets is None:
        rep.err("check public", "git ls-files を実行できません。Git の作業ツリーの中で実行してください")
        return
    deny = load_denylist(rep)
    if not files:
        all_targets = sorted(set(targets) | set(tracked_files() or []))
        check_public_books(all_targets, rep)
        check_hold_ids(all_targets, rep)
    else:
        check_hold_ids(targets, rep)
    for p in targets:
        if not p.is_file() or p.suffix.lower() in PUBLIC_SKIP_SUFFIXES:
            continue
        try:
            r = rel(p)
        except ValueError:
            continue
        if r.startswith("local/"):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for m in EMAIL_RE.finditer(text):
            if not EMAIL_ALLOWED.match(m.group(0)):
                rep.err(f"{r}:{line_of(text, m.start())}", f"メールアドレスがあります（{_mask(m.group(0))}）")
        for sev, label, rx in PUBLIC_RULES:
            for m in rx.finditer(text):
                shown = _mask(m.group(0)) if label.startswith("認証") else m.group(0)[:40]
                (rep.err if sev == "err" else rep.warn)(f"{r}:{line_of(text, m.start())}", f"{label}: {shown}")
        for m in PUBLIC_URL_RE.finditer(text):
            rep.err(f"{r}:{line_of(text, m.start())}", "Google Drive・Docs の URL があります（書籍などの入手元は Git に入れない）")
        for term, rx in deny:
            for m in rx.finditer(text):
                rep.err(f"{r}:{line_of(text, m.start())}", f"公開しない語（local/confidential-terms.txt の '{term}'）があります")


# ---------------------------------------------------------------- エージェント・スキル

def parse_frontmatter(text: str):
    """エージェント・スキル定義の YAML フロントマターを読む（このリポジトリで使う単純な形だけに対応）。"""
    if not text.startswith("---\n"):
        return None, "フロントマター（--- で始まるブロック）がありません"
    end = text.find("\n---", 4)
    if end < 0:
        return None, "フロントマターが閉じられていません"
    block = text[4:end]
    data: dict = {}
    key = None
    lines = block.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$", line)
        if m and not line.startswith(" "):
            key, val = m.group(1), m.group(2).strip()
            if val in (">", "|", ">-", "|-"):
                buf = []
                i += 1
                while i < len(lines) and (lines[i].startswith(" ") or not lines[i].strip()):
                    buf.append(lines[i].strip())
                    i += 1
                data[key] = (" " if val.startswith(">") else "\n").join(x for x in buf if x)
                continue
            if val == "":
                data[key] = []
            elif val.startswith("[") and val.endswith("]"):
                data[key] = [x.strip().strip("'\"") for x in val[1:-1].split(",") if x.strip()]
            else:
                data[key] = val.strip("'\"") if (val[:1] in "'\"" and val[-1:] == val[:1]) else val
            i += 1
            continue
        m = re.match(r"^\s+-\s+(.*)$", line)
        if m and key is not None:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(m.group(1).strip().strip("'\""))
            i += 1
            continue
        if line.startswith(" ") and key is not None:
            # 入れ子の値（hooks など）は中身を検査しない
            if not isinstance(data.get(key), dict):
                data[key] = {"_nested": True}
            i += 1
            continue
        return None, f"フロントマターを解釈できない行: {line!r}"
    return data, None


def tool_names(value):
    if isinstance(value, str):
        value = [v.strip() for v in value.split(",")]
    return [v for v in value or [] if v]


def cmd_agents(rep):
    project_skills = {p.parent.name for p in SKILLS_DIR.glob("*/SKILL.md")}
    agent_names = set()
    for path in sorted(AGENTS_DIR.glob("*.md")):
        where = rel(path)
        text = path.read_text(encoding="utf-8")
        fm, err = parse_frontmatter(text)
        if err:
            rep.err(where, err)
            continue
        for k in ("name", "description"):
            if not fm.get(k):
                rep.err(where, f"必須項目 '{k}' がありません")
        if fm.get("name") and fm["name"] != path.stem:
            rep.err(where, f"name '{fm['name']}' はファイル名 '{path.stem}' と同じにしてください")
        agent_names.add(fm.get("name"))
        for k in fm:
            if k not in AGENT_FIELDS:
                rep.err(where, f"'{k}' はサブエージェントのフロントマターにない項目です")
        model = fm.get("model")
        if model and model not in MODEL_ALIASES and not str(model).startswith("claude-"):
            rep.err(where, f"model '{model}' は不正です（{', '.join(sorted(MODEL_ALIASES))} かモデル ID）")
        for t in tool_names(fm.get("tools")) + tool_names(fm.get("disallowedTools")):
            base = t.split("(")[0]
            if base not in KNOWN_TOOLS and not base.startswith("mcp__"):
                rep.warn(where, f"ツール名 '{t}' を確認してください")
        for s in fm.get("skills") or []:
            if ":" in s:
                continue  # プラグインのスキル（存在はローカル環境に依存）
            if s not in project_skills:
                rep.err(where, f"skills の '{s}' が .claude/skills/ にありません")
        desc = fm.get("description", "")
        if len(desc) > 1000:
            rep.warn(where, f"description が長いです（{len(desc)}字）")
        body = text[text.find("\n---", 4) + 4:]
        for m in re.finditer(r"`((?:standards|templates|research|project|examples|scripts|site|docs)/[^`\s]+)`", body):
            target = ROOT / m.group(1).split("#")[0]
            if "*" not in m.group(1) and "<" not in m.group(1) and not target.exists():
                rep.err(where, f"参照先 {m.group(1)} がありません")
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        where = rel(path)
        text = path.read_text(encoding="utf-8")
        fm, err = parse_frontmatter(text)
        if err:
            rep.err(where, err)
            continue
        if fm.get("name") and fm["name"] != path.parent.name:
            rep.err(where, f"name '{fm['name']}' はディレクトリ名 '{path.parent.name}' と同じにしてください")
        if not fm.get("description"):
            rep.err(where, "description がありません（自動で使われなくなります）")
        for k in fm:
            if k not in SKILL_FIELDS:
                rep.err(where, f"'{k}' はスキルのフロントマターにない項目です")
        total = len(fm.get("description", "")) + len(fm.get("when_to_use", ""))
        if total > 1536:
            rep.err(where, f"description と when_to_use の合計が {total} 字です（1,536字で切り詰められる）")
        if fm.get("context") and fm["context"] != "fork":
            rep.err(where, "context に指定できるのは fork だけです")
        if fm.get("agent") and fm["agent"] not in agent_names:
            rep.warn(where, f"agent '{fm['agent']}' が .claude/agents/ にありません（組み込みエージェントなら問題なし）")
        n = text.count("\n")
        if n > 500:
            rep.warn(where, f"SKILL.md が {n} 行あります（500行以内を推奨）")
        body = text[text.find("\n---", 4) + 4:]
        for m in re.finditer(r"`((?:standards|templates|research|project|examples|scripts|site|docs|\.claude)/[^`\s]+)`", body):
            target = ROOT / m.group(1).split("#")[0]
            if "*" not in m.group(1) and "<" not in m.group(1) and not target.exists():
                rep.err(where, f"参照先 {m.group(1)} がありません")
        for m in re.finditer(r"\]\((?!https?:)([^)#]+)", body):
            target = path.parent / m.group(1)
            if not target.exists():
                rep.err(where, f"補助ファイル {m.group(1)} がありません")
    check_ownership(rep)


def check_ownership(rep):
    """Write・Edit を持つエージェントが編集範囲の表にあるかと、フックの判定（自己テスト）を確かめる。"""
    own_path = ROOT / "scripts" / "hooks" / "ownership.json"
    owners = load_json(own_path)["agents"]
    for path in sorted(AGENTS_DIR.glob("*.md")):
        fm, err = parse_frontmatter(path.read_text(encoding="utf-8"))
        if err:
            continue
        tools = {t.split("(")[0] for t in tool_names(fm.get("tools"))}
        if tools & {"Write", "Edit"} and fm.get("name") not in owners:
            rep.err(rel(path), f"Write・Edit を使えるのに、{rel(own_path)} に編集範囲がありません")
    for name in owners:
        if not (AGENTS_DIR / f"{name}.md").exists():
            rep.warn(rel(own_path), f"{name} の定義が .claude/agents/ にありません")
    sys.path.insert(0, str(ROOT / "scripts" / "hooks"))
    import selftest  # noqa: E402
    for failure in selftest.run():
        rep.err("scripts/hooks/guard_paths.py", f"自己テストの失敗: {failure}")


# ---------------------------------------------------------------- レビュー報告

def cmd_reviews(rep):
    schema_path = ROOT / "templates" / "review-report.schema.json"
    if not schema_path.exists():
        return
    schema = load_json(schema_path)
    for path in sorted(REVIEWS_DIR.rglob("*.json")):
        try:
            data = load_json(path)
        except Exception as ex:  # noqa: BLE001
            rep.err(rel(path), f"JSON として読めません: {ex}")
            continue
        kind = "decisions" if path.name.endswith("-decisions.json") else "report"
        node = schema["$defs"][kind]
        e, w = validate(data, node, schema, "$")
        for x in e:
            rep.err(rel(path), x)
        for x in w:
            rep.warn(rel(path), x)


# ---------------------------------------------------------------- 振り分け

def cmd_file(paths, rep):
    for f in paths:
        p = Path(f).resolve()
        if not p.exists():
            continue
        r = rel(p)
        if r.startswith("docs/") and p.suffix == ".html":
            cmd_content([str(p)], rep)
            cmd_terms([str(p)], rep)
        elif r.startswith("research/") and p.suffix == ".json":
            cmd_research(rep)
        elif r.startswith("examples/") and p.suffix == ".json":
            cmd_examples(rep)
        elif r.startswith(".claude/agents/") or (r.startswith(".claude/skills/") and p.name == "SKILL.md"):
            cmd_agents(rep)
        elif r.startswith("project/reviews/") and p.suffix == ".json":
            cmd_reviews(rep)
        elif p.suffix == ".json":
            try:
                load_json(p)
            except Exception as ex:  # noqa: BLE001
                rep.err(r, f"JSON として読めません: {ex}")
        if not r.startswith("local/"):
            cmd_public([str(p)], rep)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    rep = Report()
    if cmd == "all":
        cmd_content([], rep)
        cmd_terms([], rep)
        cmd_research(rep)
        cmd_examples(rep)
        cmd_agents(rep)
        cmd_reviews(rep)
        cmd_public([], rep)
    elif cmd == "content":
        cmd_content(rest, rep)
    elif cmd == "terms":
        cmd_terms(rest, rep)
    elif cmd == "research":
        cmd_research(rep)
    elif cmd == "examples":
        cmd_examples(rep)
    elif cmd == "agents":
        cmd_agents(rep)
    elif cmd == "reviews":
        cmd_reviews(rep)
    elif cmd == "public":
        cmd_public(rest, rep)
    elif cmd == "file":
        cmd_file(rest, rep)
    else:
        print(__doc__)
        return 2
    rep.print()
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

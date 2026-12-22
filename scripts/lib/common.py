"""scripts/ 配下のスクリプトが共通で使う関数群（Python 標準ライブラリのみ）。"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
SITE = ROOT / "site"
RESEARCH = ROOT / "research"
EXAMPLES = ROOT / "examples"
STANDARDS = ROOT / "standards"

META_RE = re.compile(
    r'<script\s+type="application/json"\s+id="page-meta">(.*?)</script>', re.S
)

# 記事のメタデータで必須の項目
REQUIRED_META = ("id", "title", "description", "section", "type", "status", "updated")
PAGE_TYPES = ("home", "guide", "concept", "technique", "howto", "artifact", "problem", "example", "reference", "utility")
# 記事ではないページ（トップ、検索など）。レビュー状態や結論ボックスの検査の対象外
NON_ARTICLE_TYPES = ("home", "utility")
PAGE_STATUSES = ("draft", "review", "published")

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
    "source", "track", "wbr",
}


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def rel(path: Path) -> str:
    """リポジトリルートからの相対パス（表示用）。"""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def parse_page(path: Path):
    """記事ファイルを (meta, body, meta_error) に分ける。body はメタデータを除いた HTML 断片。"""
    text = path.read_text(encoding="utf-8")
    m = META_RE.search(text)
    if not m:
        return None, text, "page-meta（<script type=\"application/json\" id=\"page-meta\">）がありません"
    try:
        meta = json.loads(m.group(1))
    except json.JSONDecodeError as e:
        return None, text, f"page-meta の JSON が不正です: {e}"
    body = text[: m.start()] + text[m.end():]
    return meta, body.strip("\n"), None


def iter_pages():
    """docs/ 配下の記事ファイル（.html）を列挙する。"""
    return sorted(p for p in DOCS.rglob("*.html") if p.is_file())


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


class TextExtractor(HTMLParser):
    """HTML 断片から文章を取り出す。コード・スクリプト・Mermaid・引用原文などは除外する。

    blocks には (種類, テキスト, 元の行番号) を積む。種類は heading2..6 / p / li / tr / caption / dt / dd。
    """

    SKIP_TAGS = {"script", "style", "pre", "svg", "template", "math"}
    BLOCK_TAGS = {
        "p": "p", "li": "li", "dt": "dt", "dd": "dd", "figcaption": "caption",
        "caption": "caption", "summary": "summary", "th": "cell", "td": "cell",
        "h2": "heading2", "h3": "heading3", "h4": "heading4", "h5": "heading5", "h6": "heading6",
    }

    def __init__(self, skip_classes=("mermaid", "quote-original", "no-proofread")):
        super().__init__(convert_charrefs=True)
        self.skip_classes = set(skip_classes)
        self.skip_depth = 0
        self.skip_stack: list[str] = []
        self.blocks: list[tuple[str, str, int]] = []
        self.stack: list[tuple[str, list[str], int]] = []
        self.row: list[str] | None = None
        self.row_line = 0
        self.in_code = 0

    def _skip_this(self, tag, attrs):
        if tag in self.SKIP_TAGS or tag == "blockquote":
            return True
        cls = dict(attrs).get("class") or ""
        return any(c in self.skip_classes for c in cls.split())

    def handle_starttag(self, tag, attrs):
        if self.skip_depth:
            if tag not in VOID_TAGS:
                self.skip_depth += 1
            return
        if self._skip_this(tag, attrs):
            if tag not in VOID_TAGS:
                self.skip_depth = 1
            return
        line = self.getpos()[0]
        if tag == "tr":
            self.row = []
            self.row_line = line
        if tag == "code":
            self.in_code += 1
            self._append("`")
        if tag == "br":
            self._append(" ")
        if tag in self.BLOCK_TAGS:
            # li の中の p などの入れ子は外側のブロックにまとめる
            if self.stack and tag not in ("th", "td") and self.stack[-1][0] in ("li", "dd"):
                return
            self.stack.append((tag, [], line))

    def handle_endtag(self, tag):
        if self.skip_depth:
            self.skip_depth -= 1
            return
        if tag == "code" and self.in_code:
            self.in_code -= 1
            self._append("`")
        if self.stack and self.stack[-1][0] == tag:
            t, buf, line = self.stack.pop()
            text = re.sub(r"\s+", " ", "".join(buf)).strip()
            if t in ("th", "td"):
                if self.row is not None:
                    self.row.append(text)
            elif text:
                self.blocks.append((self.BLOCK_TAGS[t], text, line))
        if tag == "tr" and self.row is not None:
            if any(self.row):
                self.blocks.append(("tr", " | ".join(self.row), self.row_line))
            self.row = None

    def handle_data(self, data):
        if self.skip_depth:
            return
        self._append(data)

    def _append(self, s):
        if self.stack:
            self.stack[-1][1].append(s)


def extract_blocks(html_text: str, skip_classes=("mermaid", "quote-original", "no-proofread")):
    p = TextExtractor(skip_classes=skip_classes)
    p.feed(html_text)
    p.close()
    return p.blocks


def blocks_to_markdown(blocks):
    """抽出したブロックを Markdown 風テキストに変換し、(テキスト, md行→html行の対応) を返す。"""
    lines: list[str] = []
    mapping: dict[int, int] = {}
    prev_kind = None
    for kind, text, src_line in blocks:
        if kind.startswith("heading"):
            level = int(kind[-1])
            out = "#" * level + " " + text
        elif kind == "li":
            out = "- " + text
        elif kind == "tr":
            out = "| " + text + " |"
        else:
            out = text
        # 段落・見出しの前には空行を入れる（箇条書きと表の行は連続させる）
        if lines and not (kind == prev_kind and kind in ("li", "tr")):
            lines.append("")
        lines.append(out)
        mapping[len(lines)] = src_line
        prev_kind = kind
    return "\n".join(lines) + "\n", mapping


def strip_tags(html_text: str) -> str:
    text = re.sub(r"<(script|style|pre|svg)\b.*?</\1>", " ", html_text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    import html as _html

    return re.sub(r"\s+", " ", _html.unescape(text)).strip()

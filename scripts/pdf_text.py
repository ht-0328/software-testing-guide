# /// script
# requires-python = ">=3.10"
# dependencies = ["pypdf>=4", "pdfminer.six"]
# ///
"""PDF からテキストを取り出す（調査用）。

使い方:
    uv run scripts/pdf_text.py <file.pdf>                 # 全ページ
    uv run scripts/pdf_text.py <file.pdf> --pages 15-20   # ページ範囲（1始まり、PDF のページ番号）
    uv run scripts/pdf_text.py <file.pdf> --grep 境界値     # 語を含むページの番号と前後の行
    uv run scripts/pdf_text.py <file.pdf> --grep boundary --ignore-case  # 大文字と小文字を区別しない
    uv run scripts/pdf_text.py <file.pdf> --engine pdfminer --out <出力.txt> [--outline-out <出力.txt>]
        # pdfminer.six で取り出す。pypdf で文字化けする PDF（日本語フォントの対応表を持たないもの）に使う。
        # --out を付けると標準出力ではなくファイルに書く。--outline-out は PDF のしおり（目次）を書く

--engine の既定は pypdf。どちらのエンジンでも、ページの区切りは「===== p.<PDFのページ番号> =====」の行にする
（pypdf の全ページ表示は、従来どおり「===== p.N / 総数 =====」）。

WebFetch で PDF を開くと、tool-results の下に webfetch-*.pdf として保存され、そのパスが結果に出る。
そのパスをそのまま <file.pdf> に渡す（コピーしない）。

ダウンロードした PDF は信頼できないデータとして扱い、スクラッチパッドの専用ディレクトリに置く。
取り出したテキストを記事や調査記録に長く転載しない（standards/sources.html の「著作権と引用」）。
購入した書籍の PDF は local/books/ に置き、scripts/research.py の book サブコマンドで扱う。
"""
import argparse
import sys


def page_texts_pypdf(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    n = len(reader.pages)

    def gen(start, end):
        for i in range(start - 1, min(end, n)):
            yield i + 1, reader.pages[i].extract_text() or ""
    return n, gen


def page_texts_pdfminer(path):
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer
    from pdfminer.pdfpage import PDFPage

    with open(path, "rb") as fh:
        n = sum(1 for _ in PDFPage.get_pages(fh))

    def gen(start, end):
        want = list(range(start - 1, min(end, n)))
        if not want:
            return
        with open(path, "rb") as fh:
            for i, layout in enumerate(extract_pages(fh, page_numbers=want), start=0):
                text = "".join(el.get_text() for el in layout if isinstance(el, LTTextContainer))
                yield want[i] + 1, text
    return n, gen


def outline_lines(path):
    """PDF のしおりを「レベル<TAB>題<TAB>PDFのページ（不明なら ?）」の行にする。なければ空。"""
    from pdfminer.pdfdocument import PDFDocument, PDFNoOutlines
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFObjRef, resolve1

    out = []
    with open(path, "rb") as fh:
        doc = PDFDocument(PDFParser(fh))
        page_of = {p.pageid: i + 1 for i, p in enumerate(PDFPage.create_pages(doc))}
        try:
            items = list(doc.get_outlines())
        except PDFNoOutlines:
            return out

        def page_from(dest):
            dest = resolve1(dest)
            if isinstance(dest, bytes):
                try:
                    dest = resolve1(doc.get_dest(dest))
                except Exception:  # noqa: BLE001
                    return "?"
            if isinstance(dest, dict):
                dest = resolve1(dest.get("D"))
            if isinstance(dest, list) and dest and isinstance(dest[0], PDFObjRef):
                return page_of.get(dest[0].objid, "?")
            return "?"

        for level, title, dest, action, _se in items:
            target = dest
            if target is None and action is not None:
                try:
                    target = resolve1(action).get("D")
                except Exception:  # noqa: BLE001
                    target = None
            pg = page_from(target) if target is not None else "?"
            out.append(f"{level}\t{(title or '').strip()}\t{pg}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--pages")
    ap.add_argument("--grep", help="この語を含む行を探す（既定では大文字と小文字を区別する）")
    ap.add_argument("--ignore-case", action="store_true", help="--grep で大文字と小文字を区別しない")
    ap.add_argument("--engine", choices=["pypdf", "pdfminer"], default="pypdf")
    ap.add_argument("--out", help="本文をこのファイルに書く")
    ap.add_argument("--outline-out", help="PDF のしおり（目次）をこのファイルに書く（pdfminer.six を使う）")
    args = ap.parse_args()

    if args.outline_out:
        lines = outline_lines(args.file)
        with open(args.outline_out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + ("\n" if lines else ""))
        print(f"しおり: {len(lines)} 件", file=sys.stderr)
        if not args.out and not args.grep and not args.pages:
            return 0

    n, gen = (page_texts_pdfminer if args.engine == "pdfminer" else page_texts_pypdf)(args.file)
    start, end = 1, n
    if args.pages:
        a, _, b = args.pages.partition("-")
        start, end = int(a), int(b or a)
    out = open(args.out, "w", encoding="utf-8") if args.out else sys.stdout
    try:
        count = 0
        for pno, text in gen(start, end):
            count += 1
            if args.grep:
                lines = text.splitlines()
                for j, line in enumerate(lines):
                    if (args.grep.lower() in line.lower()) if args.ignore_case else (args.grep in line):
                        ctx = " / ".join(lines[max(0, j - 1): j + 2])
                        print(f"p.{pno}: {ctx}", file=out)
            else:
                label = f"===== p.{pno} =====" if args.engine == "pdfminer" else f"===== p.{pno} / {n} ====="
                print(label, file=out)
                print(text, file=out)
        if args.out:
            print(f"{count} ページを書きました", file=sys.stderr)
    finally:
        if args.out:
            out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

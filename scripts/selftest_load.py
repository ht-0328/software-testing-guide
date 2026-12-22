#!/usr/bin/env python3
"""check.py の「読む負担」の警告（standards/writing.html#load）の自己テスト。

小さな記事の断片を与えて、警告が出るべきものと出ないべきものを確かめる。
使い方: python3 scripts/selftest_load.py   （check.py content の全件実行からも呼ばれる）
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check  # noqa: E402

SPEC = {"id_conventions": [{"prefix": "BT"}, {"prefix": "RULE"}, {"prefix": "SC"}]}
CTX = {"specs": {"x": SPEC}}
CITE = '<a href="#ref-a">（出典 1）</a>'
S = "これは短い文です。"

# (名前, 本文, 警告に含まれるべき語（None なら警告なし）)
CASES = [
    ("段落: 5文", f"<h2 id='a'>A</h2><p>{S * 5}</p>", "長い段落"),
    ("段落: 4文で短い", f"<h2 id='a'>A</h2><p>{S * 4}</p>", None),
    ("段落: 300字超", f"<h2 id='a'>A</h2><p>{'あ' * 301}。</p>", "長い段落"),
    ("段落: 括弧の中の句点は数えない", f"<h2 id='a'>A</h2><p>{S * 3}「一。二。三。」</p>", None),
    ("段落: 出典の字数は数えない", f"<h2 id='a'>A</h2><p>{'あ' * 250}。<a href='#ref-a'>（{'x' * 100}）</a></p>", None),
    ("段落: 表のセルは対象外", f"<h2 id='a'>A</h2><table><tr><td>{S * 6}</td></tr></table>", None),
    ("段落: li は対象外", f"<h2 id='a'>A</h2><ul><li>{S * 6}</li></ul>", None),
    ("段落: サンプルの囲みは対象外", f"<h2 id='a'>A</h2><div class='sample'><p>{S * 6}</p></div>", None),
    ("識別子: p", "<h2 id='a'>A</h2><p>BT-02 を確かめます。</p>", "識別子"),
    ("識別子: 日本語に隣接", "<h2 id='a'>A</h2><p>確かめるのはRULE-20です。</p>", "識別子"),
    ("識別子: li", "<h2 id='a'>A</h2><ul><li>SC-01 を通す。</li></ul>", "識別子"),
    ("識別子: code は対象外", "<h2 id='a'>A</h2><p><code>BT-02</code> を確かめます。</p>", None),
    ("識別子: 表は対象外", "<h2 id='a'>A</h2><table><tr><td>BT-02</td></tr></table>", None),
    ("識別子: 図は対象外", "<h2 id='a'>A</h2><figure class='diagram'><pre class='mermaid'>A[BT-02]</pre><figcaption>図</figcaption></figure>", None),
    ("識別子: small の中は対象外", "<h2 id='a'>A</h2><p>未払い対応バッチ<small>BT-08</small>が動きます。</p>", None),
    ("識別子: 属性の値は対象外", "<h2 id='a'>A</h2><p><span data-spec-id='BT-08'>未払い対応バッチ</span>が動きます。</p>", None),
    ("識別子: 仕様にない接頭辞は対象外", "<h2 id='a'>A</h2><p>TC-01 を確かめます。</p>", None),
    ("出典: 1文に2つ", f"<h2 id='a'>A</h2><p>前半です{CITE}、後半です{CITE}。</p>", "出典の括弧"),
    ("出典: 連続する括弧は1組", f"<h2 id='a'>A</h2><p>説明です{CITE}{CITE}。</p>", None),
    ("出典: 文が違えば1つずつ", f"<h2 id='a'>A</h2><p>前半です{CITE}。後半です{CITE}。</p>", None),
    ("図: 長い記事に図がない", "<h2 id='a'>A</h2><ul><li>x</li></ul>" + "".join(f"<p>{'あ' * 250}。</p>" for _ in range(25)), "図がありません"),
    ("図: 図があれば記事全体の警告なし", "<h2 id='a'>A</h2><figure class='diagram'><pre class='mermaid'>A</pre><figcaption>図</figcaption></figure>"
        + "".join(f"<p>{'あ' * 250}。</p>" for _ in range(25)), None),
    ("節: 1500字超で図表なし", "<h2 id='long'>A</h2>" + "".join(f"<p>{'あ' * 250}。</p>" for _ in range(7)), "節「long」"),
    ("節: 表があれば警告なし", "<h2 id='long'>A</h2>" + "".join(f"<p>{'あ' * 250}。</p>" for _ in range(7)) + "<table><tr><td>x</td></tr></table>", None),
]


# check_page で確かめるケース: (名前, 本文, examples を付けるか, エラーに含まれるべき語（None ならエラーなし）)
PAGE_CASES = [
    ("tspan: 値が仕様と違う", "<svg><text><tspan data-spec='notice.days_after_due'>14</tspan></text></svg>", True, "data-spec 'notice.days_after_due'"),
    ("tspan: 値が仕様と同じ", "<svg><text><tspan data-spec='notice.days_after_due'>15</tspan></text></svg>", True, None),
    ("tspan: キーが仕様にない", "<svg><text><tspan data-spec='no.such.key'>1</tspan></text></svg>", True, "no.such.key"),
    ("data-spec-id: 仕様にある識別子", "<p><span data-spec-id='BT-08'>未払い対応バッチ</span></p>", True, None),
    ("data-spec-id: 仕様にない識別子", "<p><span data-spec-id='BT-99'>x</span></p>", True, "data-spec-id の 'BT-99'"),
    ("data-spec-id: 空白区切りの複数", "<table><tr><td data-spec-id='RULE-20 RULE-21'>x</td></tr></table>", True, None),
    ("data-spec-id: 複数のうち1つが誤り", "<table><tr><td data-spec-id='RULE-20 RULE-99'>x</td></tr></table>", True, "data-spec-id の 'RULE-99'"),
    ("data-spec-id: 接頭辞が仕様にない", "<p><span data-spec-id='FOO-01'>x</span></p>", True, "data-spec-id の 'FOO-01'"),
    ("data-spec-id: examples がない記事", "<p><span data-spec-id='BT-08'>x</span></p>", False, "examples"),
    ("識別子: 日本語が隣り合う誤り", "<p>確かめるのはRULE-99です。</p>", True, "RULE-99"),
    ("識別子: 日本語が隣り合う正しい例", "<p>確かめるのはRULE-20です。</p>", True, None),
    ("識別子: 表示される誤り", "<p>BT-99 を動かす。</p>", True, "BT-99"),
]


def run_pages() -> list[str]:
    import tempfile
    failures = []
    ctx = check.context()
    with tempfile.TemporaryDirectory() as tmp:
        for name, body, with_ex, want in PAGE_CASES:
            meta = {"id": "t", **({"examples": ["isp-billing"]} if with_ex else {})}
            f = Path(tmp) / "t.html"
            body = body.replace("'", '"')   # 検査は属性を二重引用符で書く前提
            f.write_text(f'{body}\n<script type="application/json" id="page-meta">{__import__("json").dumps(meta)}</script>\n', encoding="utf-8")
            rep = check.Report()
            check.check_page(f, ctx, rep)
            errs = [m for e in rep.errors for m in [e if isinstance(e, str) else " ".join(map(str, e))]
                    if "page-meta" not in m or "examples" in m]
            if want is None:
                if errs:
                    failures.append(f"{name}: エラーなしの想定が {errs[0][:90]}")
            elif not any(want in m for m in errs):
                failures.append(f"{name}: 「{want}」のエラーが出ませんでした（{[m[:60] for m in errs]}）")
    return failures


def run() -> list[str]:
    failures = run_pages()
    for name, body, want in CASES:
        rep = check.Report()
        check.check_load("t.html", body, 0, CTX, {}, rep)
        # 段落の警告は「長い段落」の文言で見分ける。想定外の種類の警告が混ざったら失敗にする
        got = rep.warnings
        if want is None:
            if got:
                failures.append(f"{name}: 警告なしの想定が {got[0][:80]}")
        elif not any(want in w for w in got):
            failures.append(f"{name}: 「{want}」の警告が出ませんでした（{[w[:60] for w in got]}）")
    return failures


def main() -> int:
    failures = run()
    for f in failures:
        print("NG", f)
    total = len(CASES) + len(PAGE_CASES)
    print(f"読む負担の警告と識別子・数値の検査の自己テスト: {total - len(failures)}/{total} 件合格")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

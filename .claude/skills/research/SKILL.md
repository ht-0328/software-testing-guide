---
name: research
description: ソフトウェアテストやこのプロジェクトで使う技術について、一次情報を調べて research/ に調査記録として残す手順。既存の調査記録の再利用、索引のある参考資料（公開利用できる書籍・PDF）の該当ページの確認、情報源の信頼性評価、異なる情報源の比較、情報の鮮度の再確認（再調査）を含む。調査担当（researcher）が使う。記事の根拠を確かめたいとき、「〜は最新か確認して」と頼まれたときに使う。
argument-hint: "[調べたい問い] [既存の記録 id（あれば）]"
---

# 一次情報を調べて記録する

記録の形式は `research/schema.json`、信頼性・確認範囲・確かさの基準は `standards/sources.html` にある。

## 1. 既存の調査記録を確認する（必ず最初に行う）

```
python3 scripts/research.py search <語1> <語2>   # 日本語、英語、同義語で数回
python3 scripts/research.py show <記録id>        # 候補の要点
```

- `search` は、索引のある参考資料（`research/books/`。公開利用できる書籍・PDF）も探し、該当する章を `[参考資料]` として表示する。テストの考え方、計画、分析、設計、技法、管理に関わる問いでは、該当する章がないかを必ず見る。ユーザーに言われなくても行う
- 公開利用を保留する資料（購入した書籍など。`standards/sources.html#books-hold`）は、既定では出ない。`--personal` は付けない。保留中の資料を読むこと、その内容を記録に書くことはしない。保留中の資料で知った内容を確かめたいと頼まれたら、公開されている一次情報を調べ直す
- 問いに答える事実が既にあり、`next_review` を過ぎておらず、再確認を頼まれていないなら、再調査しない。どの記録のどの finding で答えられるかを報告する
- 一部だけ足りないなら、既存の記録に finding を追記する。テーマが別なら新しい記録を作る

## 2. 調べる計画を立てる

- 答えるべき問いを箇条書きにする
- 情報源の候補を信頼性の高い順に挙げる。テストの定義なら ISTQB/JSTQB のシラバスと用語集、ISO/IEC/IEEE 29119・25010、IPA・デジタル庁の公開資料。製品の仕様なら公式ドキュメント
- `research/sources.json` に既にある情報源は再利用する（id をそろえる）

## 3. 読んで確かめる

- 原文を開き、該当箇所（章・節・ページ）を読む。検索結果の抜粋や要約だけで確認済みにしない
- PDF は WebFetch で開く。WebFetch は PDF を tool-results の下に `webfetch-*.pdf` として保存し、そのパスを結果に示す。そのパスに対して `uv run scripts/pdf_text.py <パス> --grep <語>` や `--pages 10-12` を実行し、該当ページを読む。英語の語は `--ignore-case` を付けて探す
- curl でのダウンロードと Read ツールでの PDF の表示は、この環境では使えない（許可の設定にない、PDF の描画に必要なツールがない）
- WebFetch は、約10MB を超える PDF を開けない（大きさの上限のエラーになる）。そのときは、別の方法で無理に取得せず、読めなかったことと、資料の URL、確かめたかった場所を報告する。取得するかどうかは統括が決める。何度も引く長い PDF は、公開利用できる参考資料として登録しておくと、`book pages` で読める（add-book）
- 内容は自分の言葉で記録する。原文を引用するのは、定義や条文のように文言そのものが要るときだけにし、事実を支えるのに必要な範囲にとどめる。引用してよいかを文字数で決めず、資料の利用条件、必要性、出所の明示を確かめる（`standards/sources.html#copyright`）。表や長い本文を写さない
- 索引のある参考資料は、索引で章とページを特定してから、該当ページだけを読む。通読しない

  ```
  python3 scripts/research.py book for <記事id>            # その記事に関係する章
  python3 scripts/research.py book theme <テーマid>         # そのテーマを扱う章（引数なしでテーマの一覧）
  python3 scripts/research.py book show <資料id> --chapter <章番号>   # 章の節とページ
  python3 scripts/research.py book grep <資料id|all> <語>   # 本文の全文検索（ページ番号と前後の行）
  python3 scripts/research.py book pages <資料id> <範囲>    # 原本の該当ページ（資料のページ番号。--pdf で PDF のページ番号）
  ```

  原本がこの環境にないとき（`book list` で分かる）は、読めたことにせず、報告に書く
- 有料などで読めない資料は、読めたふりをしない。目次や概要しか読めなければ access を abstract-only にする

## 4. 評価する

- 情報源ごとに reliability（A/B/C）と access（full/partial/abstract-only/not-accessed）を決める
- finding ごとに kind（standard/practice/project-decision/interpretation/unverified）と confidence（confirmed/likely/unverified）を決める。自分の解釈は statement ではなく note に書く
- 情報源どうしで食い違うときは、両方を finding にして食い違いを note に書く。どちらが正しいかを推測で決めない
- 依頼文や企画書にある分類・用語も、正しいことを前提にせず確かめる
- 専門書の記述は、標準の定義として記録しない。kind は practice にし、statement を「この本は〜と述べている」の形で書く。標準の定義の紹介か、著者の考えか、実務上の提案か、特定の開発を前提にした方法かを見分け、前提（書かれた年、想定している開発）を note に書く。規格・シラバス・公的資料・ほかの資料と違うときは、違いと前提を書く。著者の意図が資料から確かめられないときは、推測で理由を書かない（`standards/sources.html#books-use`）

## 5. 記録する

- `research/records/<記録id>.json` を作るか追記する。`updated` を今日にし、`next_review`（既定は1年後）、`revalidate_when`、`open_questions` を書く
- 新しい情報源を `research/sources.json` に追加する（`accessed` は今日）。同じ URL の情報源が既にないか確認する
- 記事 id が分かっていれば `related_pages` に入れる
- 索引のある参考資料を根拠にした finding は、evidence の source を資料 id にし、locator を「第N章 節の題 p.NN」の形で書く。章の内容を順に書き出した記録を作らない
- 参考資料の章を新しく読んだら、索引（`research/books/<資料id>.json`）のその章の `read`、キーワード、関連する記事を更新する。入手元やローカルのパスは書かない
- 調査の出力を `{"record": {...}, "sources": [...]}` の形でまとめたなら、`python3 scripts/research.py import <file> --author agent:researcher` で取り込んでもよい

## 6. 検証する

```
python3 scripts/check.py research
python3 scripts/research.py index
```

エラーが0件になるまで直す。

## 7. 報告する

統括に次を返す（記録の全文は返さない）。

- 作成・追記した記録 id と finding の id
- 問いごとの答えと確かさ（confirmed / likely / unverified）
- 読めなかった資料、情報源どうしの食い違い
- 書籍を調べたときは、どの本のどの章を読んだか。該当する章がなかったときは、ないことを確かめたと書く
- 記事で書けること・書けないこと（例:「29119 の定義は本文未確認なので、記事では構成だけに触れる」）

## 再確認（鮮度の確認）を頼まれたとき

1. 記録の情報源ごとに、新しい版が出ていないかを公式サイトで確かめる
2. 主な finding の該当箇所を開き直し、内容が変わっていないかを確かめる
3. 変わっていなければ、情報源の `accessed` と記録の `updated`・`next_review` を更新する
4. 変わっていれば finding を直し、古い内容は note に残す。`python3 scripts/research.py impact <情報源id>` で影響する記録と記事を一覧にし、報告に含める

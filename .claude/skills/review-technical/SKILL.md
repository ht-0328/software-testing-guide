---
name: review-technical
description: 記事の技術的な正確さをレビューする手順。標準の定義と出典の一致、出典が主張を支えているか、根拠のない断定、誤った一般化、情報の性質（標準・慣行・提案など）の取り違え、用語の誤用、記事間の矛盾、具体例と理論・架空の仕様の整合、コード例の正しさを確認し、JSON のレビュー報告を書く。技術レビュー担当（tech-reviewer）が使う。
argument-hint: "[記事のパス] [ラウンド] [full|diff]"
---

# 技術レビュー

確認項目（T1〜T10）・重大度・判定の基準は `standards/review.html`、報告の形式は `templates/review-report.schema.json` にある。記事は編集しない。

## 1. 準備する

- 統括から受け取るもの: 記事のパスと id、ラウンド、scope、target_version、調査記録の id、保存先。再レビューなら前回の報告・判断記録・差分
- `python3 scripts/check.py content <記事>` を実行し、機械的に分かる問題（ID・数値の不一致など）を先に把握する

## 2. 主張を洗い出して根拠と照らす

1. 記事を読み、事実・定義・数値を述べている文を抜き出す
2. 各主張について、page-meta の `research` にある調査記録を `python3 scripts/research.py show <id> --full` で確かめる。調査記録にない事実は、根拠がないものとして扱う
   - 参考資料を根拠にした主張は、著者の考えや提案として書かれているかを見る。標準の定義のように読めたら T5、参考資料の前提（書かれた年、想定している開発）を落として一般化していたら T4 の指摘にする。記事に関係する参考資料の章（`python3 scripts/research.py book for <記事id>`）が記事の説明と食い違っていないかも確かめ、必要なら原本の該当ページを読む（`book pages <資料id> <範囲>`）。参考資料の文章、例、図表の転載も指摘する。対象は公開利用できる資料だけで、`--personal` は付けない（`standards/sources.html#books`）
3. 標準の定義を述べている主張（T1）と、結論を左右する主張は、情報源の原文を開いて該当箇所を確かめる（WebFetch、PDF は `uv run scripts/pdf_text.py`）。情報源の access が abstract-only・not-accessed なのに中身を述べていたら T2 の指摘にする
4. 確かさの書き分け（T3）、条件の脱落や過度の一般化（T4）、情報の性質の取り違え（T5）を見る。情報の性質は、ラベルの有無ではなく本文の書き方から読み取れるかで判断する。ラベルがないことを指摘しない。標準の定義のように読める独自の整理や、一般的な慣行のように読める架空のルールを指摘する

## 3. サイト全体との整合を見る

- 用語と分類軸（T6）: `standards/terms.json` と JSTQB の訳語、テストレベルとテストタイプなどの軸の混同
- 記事間の矛盾（T7）: 記事で定義している用語を `grep -rn "<用語>" docs/` で探し、他の記事の定義と比べる
- 具体例（T8）: 技法の適用が定義どおりか。架空の仕様と一致するか。記事に出てくる ID は `python3 scripts/spec.py show <ID> <ID> …`、パラメータは `python3 scripts/spec.py param <キー> <キー> …` でまとめて表示し、日付は基準日ごとに `python3 scripts/spec.py days <基準日> <日数> <日数> …` で1回に確かめる。`data-spec` で囲んだ値は手順1の `check.py content` が仕様と照合しているので、手で確かめ直すのは、計算で出した値と日付だけにする
- コード例（T9）: API・アノテーションが実在するか、テスト名と検証内容が一致するか
- 業務ルールの根拠（T10）: 記事が業務ルールを法令・業務慣行・架空のどれとして書いているかを、仕様の `basis` と比べる（`python3 scripts/spec.py show <RULE-ID>`）。法令と書いた内容は、`sources` の事実を `python3 scripts/research.py show <記録id> --facts F1` で確かめる

## 4. 報告を書く

- 保存先: `project/reviews/<記事id>/<YYYYMMDD>-technical-r<ラウンド>.json`（lens は technical、reviewer は tech-reviewer）
- coverage に T1〜T10 をすべて書く（ok / issue / n/a と短いメモ）
- 指摘には、場所（見出しの id と文の抜粋）、問題、根拠（情報源 id と該当箇所、基準の項目）、修正案、確信度を書く。原文を確かめられなかった指摘は確信度を low にする
- 再レビュー（diff）では、前回の blocker・major ごとに解消したか（resolved）を書き、差分の箇所だけを新たに確かめる
- `python3 scripts/check.py reviews` でエラーが0件になるまで直す

## 5. 統括に返す

判定、重大度ごとの件数、blocker と major の要旨（1件1〜2行）、原文を確かめた主張と確かめられなかった主張を返す。

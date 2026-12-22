---
name: review-cycle
description: 記事のレビューを独立した担当に並列で行わせ、指摘を統合し、執筆担当に修正させ、終了条件まで再確認する手順。統括（メインの会話）が使う。new-article と revise-article から呼ばれる。ユーザーの「レビューして」は revise-article が受け、この手順を使う。修正の無限ループを防ぐ終了条件と、未解決の指摘の扱いを定める。
argument-hint: "[記事のパス] [観点: technical,readability,practice]"
---

# レビューと修正のサイクル

合否の基準と確認項目は `standards/review.html`、報告の形式は `templates/review-report.schema.json` にある。ここには進め方だけを書く。

## 1. 観点を選ぶ

- 新しい記事・大きな書き直し: technical・readability・practice の3つ
- 既存の記事の改善で、本文の3割以上を変えたか、分量が1割以上増えた: readability は差分ではなく全体（scope: full）で見る。差分だけを見ると、足された文で記事全体が読みにくくなったことに気づけない
- 文章だけの修正: readability。言い換えで意味が変わる恐れがあるなら technical も
- 事実・定義・具体例の追加や変更: technical（必要なら practice）
- 手順・判断基準・成果物の追加や変更: practice と technical

## 2. レビューする版を記録する

`sha256sum <記事> | cut -c1-12` の値を target_version として各担当に渡す。記事をコミットしているなら、コミットのハッシュでもよい。

## 3. レビュー担当を並列で起動する

選んだ観点の担当（tech-reviewer・readability-reviewer・practice-reviewer）を、1つのメッセージで同時に起動する。各担当に渡すもの:

- 記事のパスと記事 id、ラウンド番号、scope（初回は full）、target_version
- 記事の page-meta にある調査記録の id
- 報告の保存先: `project/reviews/<記事id>/<YYYYMMDD>-<lens>-r<ラウンド>.json`

初回（scope: full）では、統括が先に `python3 scripts/build.py` と `python3 scripts/browser_check.py --out <リポジトリの外> --pages <記事> --widths 1280,390 --sections` で画面の画像を撮り、保存先を readability-reviewer と practice-reviewer に渡す。2人は、取り出した文章だけでなく、画像でも読みやすさを確かめる（`standards/review.html#independence`）。

構成案や執筆担当の作業メモは渡さない。レビュー担当どうしで結果を共有させない。

## 4. 指摘を統合して判断する

全員の報告がそろったら、統括が次を行う。

1. 同じ箇所への重なった指摘をまとめる
2. 指摘ごとに accept（直す）・reject（直さない）・defer（課題にして今回は直さない）・question（ユーザーか調査で確かめる）を決め、理由を書く。nit は原則 reject か defer にする
3. 観点どうしでぶつかる指摘は、技術的な正確さ → 実務での有用性 → 読みやすさの順で優先する。読みやすさのための言い換えで技術的な意味が変わる案は採らない
4. 判断を `project/reviews/<記事id>/<YYYYMMDD>-r<ラウンド>-decisions.json` に保存し、`python3 scripts/check.py reviews` を通す
5. question のうち事実の確認が必要なものは researcher に、ユーザーにしか決められないものは完了報告で聞く

## 5. 修正する

修正で本文が1割以上増えたら、統括が、足された文で段落が詰まっていないか、結論が埋もれていないかを確かめる。レビューのたびに文を足すと、正しくても読みにくい記事になる。

accept した指摘があれば writer に修正を依頼する。入力: 記事のパス、判断記録のパス、各指摘の内容。writer は accept した指摘だけを直し、指摘ごとに何を変えたかを返す。修正はすべて writer が行い、統括やレビュー担当は記事を直接編集しない（S 規模で統括が自分で直す場合を除く）。

## 6. 再レビューする

- 対象: 前のラウンドで blocker か major を accept した観点だけ
- scope は diff。前回の報告、判断記録、記事の差分（`git diff` か修正前の写しとの差分）を渡す
- 担当が確認するのは、前回の blocker・major が解消したか、差分の箇所に新しい問題がないか、の2点だけ

## 7. 終了条件

次のどれかで終える。

- 選んだすべての観点で、未解消の blocker・major が0件になった → 合格
- 再レビューを2回行っても blocker・major が残る（初回を含めて3ラウンド） → 打ち切る
- 同じ箇所について、修正と指摘が2回続けて食い違った → その箇所は統括が最終判断し、以降のラウンドの対象から外す

再レビューで見つかった、差分と関係のない箇所の新しい指摘は、blocker だけを扱い、それ以外は課題（`project/backlog.json`）に回す。minor・nit は一度直したら再レビューしない。

## 8. 打ち切ったとき・未解決の指摘

- blocker が残る: 記事を公開しない（status は review のまま）。未解決の指摘、試した修正、選択肢を完了報告に書き、ユーザーの判断を待つ
- major が残る: 統括が、自分の判断で直すか、課題に回して status を review にとどめるかを決め、判断記録の unresolved に理由を書く
- 課題に回した指摘は `project/backlog.json` に登録する（id、記事、内容、優先度）

## 9. 合格したら

- writer に page-meta の `reviewed` に観点ごとのレビュー完了日を書かせ、status を `standards/quality.html` の条件に合わせて更新させる
- 同じ種類の指摘が過去の記事でも出ていないか、判断記録を見て確かめる。繰り返しているなら improve-agents スキルで基準や手順に反映する

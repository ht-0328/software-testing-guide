---
name: commit-pr
description: 変更をコミットし、プッシュして、プルリクエストを作る手順。ブランチ名（feature/〜）、コミットを目的ごとに分ける粒度、コミットメッセージの形（feat: / fix: / docs: / chore: で始める）と PR の本文の書き方（AI の署名行や生成ツールの宣伝の行を入れない）、PR のテンプレートの使い方を定める。統括（メインの会話）が使う。「コミットして」「プッシュして」「PRを作って」「プルリクエストを出して」と頼まれたときに使う。頼まれていないのにコミットやプッシュをしない。
---

# コミットして PR を作る

コミット、プッシュ、PR の作成は、ユーザーに頼まれたときだけ行う。マージはユーザーが行う。

## 1. 先に確かめる

1. publish-check の手順1と2（`python3 scripts/check.py all`、`python3 scripts/build.py`、公開してよい情報か）を通す。エラーがあれば、直してから進む
2. `git status --short --untracked-files=all` で、入るファイルを一覧にする。`local/` の下のファイル、PDF、画面の画像、作業用のファイルが入っていないことを確かめる

## 2. ブランチ

- main に直接コミットしない
- ブランチ名は `feature/<内容を表す短い英語>` にする（例: `feature/direction-review`、`feature/unit-testing-article`）。英小文字、数字、ハイフンを使う
- 作業中のブランチがこの形でなければ、プッシュの前に `git branch -m feature/<名前>` で変える。すでにプッシュしたブランチの名前は、ユーザーに確かめてから変える

## 3. コミットを分ける

1つのコミットは、1つの目的で説明できる変更にする。レビューする人が、コミットごとに「何のための変更か」を読める粒度にする。

| まとまり | 入れるファイルの例 |
|---|---|
| 方針・基準・雛形 | `project/policy.html`、`standards/`、`templates/` |
| 情報設計とコンテンツ計画 | `site/data/sections.json`、`site/data/taxonomy.json`、`project/content-plan.*`、`project/site-structure.html` |
| 仕組み（スクリプト、検査、フック） | `scripts/`、関係する基準と規則 |
| エージェントとスキル | `.claude/`、`CLAUDE.md`、`project/ai-architecture.html`、`project/usage.html`、`tests/agents/` |
| サイトの表示 | `site/assets/`、`site/layouts/`、`standards/site.html` |
| 調査記録 | `research/records/`、`research/sources.json`、`research/index.json` |
| 架空の仕様 | `examples/isp-billing/` と、その構成案 |
| 記事 | `docs/` の記事と、その構成案（`project/briefs/`）、レビュー記録（`project/reviews/`）。記事ごとに分けられるなら分ける |
| 管理資料 | `project/decisions.html`、`requirements.html`、`roadmap.html`、`backlog.json`、`verification.html` |

- 表は目安である。変更が小さく、目的が1つなら、1つのコミットでよい
- 1つのファイルに複数の目的の変更が混ざっていて、行単位で分けると壊れやすいときは、そのファイルを主な目的のコミットに入れる。複数の作業の経過をまとめて書く管理資料は、最後のコミットにまとめる
- 順序は、後のコミットが前のコミットに頼る向きにする（基準 → 仕組み → 記事 → 管理資料）
- `git add -A` や `git add .` は使わず、パスを指定して足す。足したあと `git status --short` で、そのコミットに入るものを確かめる
- すべてコミットしたあと、`git status --short` に残りがないことを確かめる

## 4. コミットメッセージ

- 1行目は `<種類>: <何を、どうしたか>` の形にする。種類は次の4つから選ぶ。説明は日本語で50字ほどにし、「〜する」で終える（例: `feat: 境界値分析の記事に、仕様に数字がない境界の節を足す`）

| 種類 | 使う変更 |
|---|---|
| `feat` | 新しいものを足す、内容を広げる。記事の追加と改善、スキル・エージェント・スクリプト・検査・サイトの部品の追加 |
| `fix` | 誤りや不具合を直す。記事や調査記録の誤り、スクリプトの不具合、表示の崩れ |
| `docs` | 読む人の理解のための文書だけを変える。方針、基準、管理資料、README、判断記録、検証結果。公開記事の変更は `feat` か `fix` にする |
| `chore` | 上のどれでもない雑務。設定、索引の再生成、検証の実行結果の記録、ファイルの移動 |

- 1つのコミットに複数の種類が混ざるときは、コミットを分けられないかを先に考える。分けられなければ、主な目的の種類にする
- 本文は、1行空けて、変更の理由と主な内容を書く。箇条書きでよい。1行目で足りるなら本文は書かない
- AI の署名や共著者の行（`Co-Authored-By:` など）と、生成ツールの宣伝の行を入れない
- 公開してよい情報だけを書く（CLAUDE.md の基本ルール9）。保留中の資料の題や id、ローカルのパスを書かない

## 5. プッシュして PR を作る

1. `git push -u origin feature/<名前>`
2. PR の本文は、`.github/PULL_REQUEST_TEMPLATE.md` の見出しに沿って書く。本文はリポジトリの外（作業用の場所）のファイルに書き、`gh pr create --base main --title "<題>" --body-file <ファイル>` で渡す
3. 題は、PR 全体で何をしたかを日本語で1行に書く
4. 本文に、生成ツールの宣伝の行（「Generated with 〜」など）や AI の署名を入れない
5. 確認していないことは、「確認していないこと」の欄に理由と一緒に書く。動かしていない検証を、確認済みと書かない
6. コミット、プッシュ、PR の作成は、フック（`scripts/hooks/guard_publish.py`）が `check.py public` を実行する。止められたら、指摘を直してからやり直す

## 6. 報告

コミットの一覧（1行目）、PR の URL、通した検査の結果、確認していないことを、ユーザーに返す。

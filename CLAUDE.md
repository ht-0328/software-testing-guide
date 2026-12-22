# software-testing-guide

ソフトウェアテストの基礎知識と、実務での考え方・判断・進め方をまとめたドキュメントサイト「ソフトウェアテスト実践ガイド」を作るリポジトリ。専門的な技術書、経験のあるエンジニアの技術ブログ、困ったときに引くハンドブックを合わせたものを目指す。講座や資格試験の教材の形にはしない（`project/policy.html`）。記事の調査・執筆・レビュー・品質管理は、このリポジトリのサブエージェントとスキルで行う。

- 公開サイト: https://ht-0328.github.io/software-testing-guide/（GitHub Pages、`.github/workflows/site.yml`）
- 読者: 開発現場でテストに携わる人。特に、試験工程や結合試験の範囲、テストケースの作り方、テストデータ、他チームとの調整に迷っている人
- 記事の形: 記事ごとに読者の疑問の順に組み立て、決まった見出しやまとめ・チェックリストで固定しない（`standards/writing.html`）

## ディレクトリ

| パス | 中身 |
|---|---|
| `docs/` | 公開記事（HTML 断片 + page-meta）。ビルドで `_site/` に出力され、公開される |
| `site/` | レイアウト、CSS、JS、サイトの設定、区分（`data/sections.json`）と導線（`data/taxonomy.json`） |
| `standards/` | 基準（根拠の扱い、執筆、レビュー、品質、サイト開発、用語） |
| `templates/` | 記事・構成案の雛形、部品カタログ、レビュー報告のスキーマ |
| `research/` | 調査記録（`records/*.json`）、情報源一覧（`sources.json`）、公開利用できる参考資料（書籍・PDF）の索引（`books/*.json`） |
| `local/` | git に入れないローカルの資料。書籍・PDF の原本と本文のキャッシュ、公開利用を保留する資料の索引とメモ（`local/books/`）、公開しない語の一覧 |
| `examples/isp-billing/` | 共通の具体例「架空の ISP 料金システム」の仕様（`spec.json` が正本） |
| `project/` | 管理資料（方針、要求、構成案、ロードマップ、判断記録、課題、レビュー記録、検証結果） |
| `scripts/` | ビルド、検査、調査・仕様・日本語の補助スクリプト、フック |
| `tests/agents/` | エージェントとスキルの検証ケース |
| `.claude/` | サブエージェント（`agents/`）、スキル（`skills/`）、パス限定ルール（`rules/`）、設定 |

管理資料の入口は `project/index.html`。HTML の管理資料は `python3 -m http.server` で開くと JSON の一覧も表示される。

## 基本ルール

1. **事実は根拠から**: 記事に書く事実は、調査記録（`research/`）か架空の仕様にあるものだけにする。AI の回答は根拠にしない。読めなかった資料を確認済みとして書かない
2. **情報の性質を書き分ける**: 標準の定義・実務慣行・プロジェクトで決めること・このサイトの提案・架空の具体例を区別する。区別は構成案と調査記録で管理し、記事ではラベルを並べずに文章で書き分ける（`standards/sources.html`、`standards/writing.html#nature`）
3. **日本語は natural-japanese で**: 公開記事、調査記録、管理資料、見出し、図表の説明、レビュー報告、ユーザーへの報告は、natural-japanese プラグインの規則で書く。まとまった文章を書く・直すときは Skill ツールで `natural-japanese:natural-japanese` を使う。記事はです・ます体、管理資料と基準はである体
4. **校正で意味を変えない**: 技術的な意味、条件・例外、数値、期待結果、規格の定義、確かさを変えない。タグ、コード、識別子、URL、引用原文は校正しない
5. **編集の分担**: 記事（`docs/`）を直すのは writer。レビュー担当は記事を編集しない。担当外のファイルの編集はフックで止まる（`scripts/hooks/ownership.json`）
6. **仕様の正本は1つ**: 具体例の値・ID は `examples/isp-billing/spec.json` から取り、記事では `data-spec` で書く。仕様を変えるのは test-expert
7. **検証してから完了と言う**: 動かしていない検証を完了扱いにしない。実行できなかった確認は、未確認であることと理由を書く
8. **判断を残す**: 重要な判断は `project/decisions.html`、後回しにした課題は `project/backlog.json` に書く
9. **公開してよい情報だけを書く**: リポジトリは公開する。実在の組織・案件を特定できる情報、依頼文やユーザーの発言に出てきた案件の業務仕様・構成・社内の用語、個人の情報、認証情報、ローカル環境のパスを、記事にも管理資料にも書かない。具体例の業務ルールは、法令（一次情報で確認）・業務慣行・架空を区別する（`standards/sources.html#public-info`）。コミット・プッシュの前に `python3 scripts/check.py public` を通す（フックでも止まる）
10. **参考資料は、公開利用できるものだけを記事の工程で使う**: 書籍や長い PDF は、索引で章とページを特定して読む。資料ごとに公開利用の区分を持つ。公開利用できる資料（cleared。索引は `research/books/`）は、新しい記事を作るとき、既存の記事をレビュー・改善するときに、関係する章がないかを毎回確かめる（`python3 scripts/research.py search`、`book for <記事id>`）。購入した書籍のように公開利用を保留する資料（hold。索引も内容も `local/books/`）は、調査記録・構成案・記事・レビュー・管理資料を作る作業で読まず、内容も id も git に入るファイルに書かない。保留中の資料を読むのは、ユーザーが自分の理解のために内容を尋ねたときに、統括が `--personal` を付けて会話の中で答える場合だけにする。利用条件は、注意点や禁止行為のページまで読んで確かめ、文面から決まらないことを都合よく解釈しない。原本と取り出した本文は、どの資料でも git に入れない。引用してよいかを文字数で決めない。記事は独自の文章、独自の具体例、独自の図で書く（`standards/sources.html#books`、`#copyright`）

## 依頼の振り分け（統括の役割）

メインの会話が統括を担う。依頼を受けたら、次の表で手順（スキル）を選び、その手順に沿ってサブエージェントに作業を渡し、結果を統合して日本語で報告する。

| 依頼の例 | 使うスキル |
|---|---|
| 「〜についてページを作成して」「〜の記事を書いて」 | new-article |
| 「〜の記事を直して」「〜を追記して」「〜は最新か確認して」 | revise-article |
| 「この記事をレビューして」「既存の記事をレビューして」 | revise-article（review。中で review-cycle を使う） |
| 「〜について調べて」 | research（researcher に依頼） |
| 「このPDFを参考文献に追加して」「この本を参考にできるようにして」 | add-book（利用条件を確かめ、公開利用できるか保留かを決める） |
| 「この本では〜はどう書かれている？」（購入した書籍の内容を、自分の理解のために尋ねる） | 統括が `--personal` で該当ページを読み、会話の中で答える。git に入るファイルには書かない |
| 「構成を見直して」「コンテンツ一覧を更新して」 | content-architect に依頼（plan-content） |
| 「具体例の仕様に〜を足して」 | isp-billing-example（test-expert に依頼） |
| 「図を描いて」 | diagram |
| 「部品を追加して」「表示が崩れる」「ビルドを直して」 | site-developer に依頼 |
| 「公開前に確認して」 | publish-check |
| 「コミットして」「PRを作って」 | commit-pr（ブランチ名は `feature/〜`、コミットの粒度、`feat:` などで始めるメッセージ、PR の書き方） |
| 「エージェントを見直して」「スキルが使われない」 | improve-agents |

## サブエージェント

| 名前 | 担当 | モデル |
|---|---|---|
| researcher | 一次情報の調査と調査記録 | sonnet |
| test-expert | 構成案、テストの内容の設計、架空の仕様の管理 | opus |
| content-architect | 区分・導線・コンテンツ一覧・記事の配置 | sonnet |
| writer | 記事の執筆と修正（唯一の記事編集者） | 統括と同じ |
| tech-reviewer | 技術レビュー（T1〜T10） | opus |
| readability-reviewer | 可読性レビュー（R1〜R10、natural-japanese の診断） | sonnet |
| practice-reviewer | 実務レビュー（P1〜P10） | sonnet |
| site-developer | サイトの仕組み、ビルド、検査、公開 | sonnet |

役割の詳細は各定義（`.claude/agents/`）と `project/ai-architecture.html` にある。

## コストを抑える

- 誤字、1文の修正、リンクの追加のような小さな作業は、サブエージェントを使わずに統括が直し、`python3 scripts/check.py file <パス>` だけ通す
- 調査の前に `python3 scripts/research.py search` で既存の記録と参考資料の索引を探す。記録で足りるなら調べ直さない。参考資料は通読せず、索引で特定したページだけを読む
- レビューは変更の種類に合う観点だけを選ぶ。再レビューは差分だけにする（review-cycle）
- 記事や仕様を丸ごと読まない。見出しは `grep -n "<h2"`、仕様は `scripts/spec.py show <ID>`、調査は `scripts/research.py show <id>` で必要な部分だけを見る
- 並列にできる作業（独立した調査、3観点のレビュー）は1つのメッセージで同時に起動する

## よく使うコマンド

```
python3 scripts/check.py all                 # すべての検査（content, terms, research, examples, agents, reviews, public）
python3 scripts/check.py file <パス>          # 1ファイルの検査（編集後のフックと同じ）
python3 scripts/check.py public              # 公開してよい内容か（メールアドレス、ローカルのパス、認証情報、local/confidential-terms.txt の語）
python3 scripts/build.py                     # _site/ にビルド
python3 -m http.server -d _site 8000         # ビルド結果をローカルで表示
python3 scripts/research.py search <語>       # 調査記録と、公開利用できる参考資料の索引の検索（show / impact / stale / index / import）
python3 scripts/research.py book for <記事id>  # 記事に関係する参考資料の章（book list / show / theme / grep / pages / add）
python3 scripts/research.py book pages <資料id> 45-50  # 参考資料の該当ページの本文（原本は local/books/。本文は公開しない。保留中の資料は --personal が要り、記事の工程では使わない）
python3 scripts/research.py show <id> --facts F25,F26  # 調査記録の事実を、根拠と引用つきで表示
python3 scripts/spec.py show <ID>             # 架空の仕様の要素と関係する要素（summary / param / search）
python3 scripts/spec.py days <基準日> 9 10 11  # 基準日から n 日後の日付と曜日（当日を0日。--to で日数）
uv run scripts/pdf_text.py <PDF> --grep <語>  # PDF の該当ページ（WebFetch が保存した webfetch-*.pdf を渡す）
python3 scripts/ja_text.py lint <記事>        # natural-japanese の lint（HTML の行番号で表示）
python3 scripts/ja_text.py extract <記事>     # 記事から校正対象の文章だけを取り出す
```

Python は標準ライブラリだけで動く。natural-japanese の lint と PDF の読み取りは `uv` を使う。

コマンドはリポジトリのルートで1つずつ実行し、スクリプトは `python3 scripts/<名前>.py` の形（相対パス）で呼ぶ。絶対パス、`python3 -c`、`cd` で始まるコマンド、`for` や `&&` で長くつないだコマンドは、許可の設定に合わずに拒否されることがある。JSON の中身は Read ツールか、上のスクリプトのサブコマンドで見る。拒否されたら Bash をあきらめず、単純なコマンドに分けてもう一度実行する。

## natural-japanese が使えないとき

natural-japanese はユーザー単位のプラグインとして入れる（`.claude/settings.json` に宣言済み）。`/plugin` で有効になっていなければ、`claude plugin marketplace add coji/natural-japanese` と `claude plugin install natural-japanese@natural-japanese` で入れる。入れられないときは `standards/writing.html` の日本語の規則だけで書き、使えなかったことを報告に書く。

## 参照先

- 基準: `standards/sources.html`（根拠）、`standards/writing.html`（執筆）、`standards/review.html`（レビュー）、`standards/quality.html`（品質）、`standards/site.html`（サイト）、`standards/terms.json`（用語）
- 管理資料: `project/workflow.html`（作業フロー）、`project/usage.html`（使い方）、`project/roadmap.html`、`project/verification.html`（検証結果）

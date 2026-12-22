# software-testing-guide

ソフトウェアテストの基礎知識と、実務での考え方・判断・進め方をまとめたドキュメントサイト「ソフトウェアテスト実践ガイド」を作るリポジトリ。専門的な技術書、経験のあるエンジニアの技術ブログ、困ったときに引くハンドブックを合わせたものを目指す。記事の調査・執筆・レビュー・品質管理は、Claude Code のサブエージェントとスキルで行う。

- 公開サイト: https://ht-0328.github.io/software-testing-guide/
- 状態: 作成中。設計と AI の作業基盤ができ、代表記事3本（結合試験、何をテストすればよいか、境界値分析）がレビュー中である（[ロードマップ](project/roadmap.html)）

## 読者

開発現場でテストに携わる人。特に、試験工程や結合試験の範囲、テストケースの作り方、テストデータ、他チームとの調整に迷っている人を想定している。

記事では、標準の定義・実務慣行・プロジェクトで決めること・このサイトの提案・架空の具体例を書き分ける。具体例には、架空の ISP 料金システムを使う。

## ディレクトリ

| パス | 中身 |
|---|---|
| `docs/` | 公開する記事（HTML の断片と page-meta） |
| `site/` | レイアウト、CSS、JavaScript、区分と分類のデータ |
| `standards/` | 根拠の扱い、執筆、レビュー、品質、サイト開発、用語の基準 |
| `templates/` | 記事と構成案の雛形、部品のカタログ |
| `research/` | 調査記録、情報源の一覧、公開利用できる参考資料の索引 |
| `local/` | git に入れない資料（書籍・PDF の原本など）。リポジトリには含まれない |
| `examples/isp-billing/` | 共通の具体例「架空の ISP 料金システム」の仕様 |
| `project/` | 方針、要求、構成案、ロードマップ、判断記録、課題、検証結果などの管理資料 |
| `scripts/` | ビルド、検査、補助スクリプト、フック |
| `tests/agents/` | エージェントとスキルの検証ケース |
| `.claude/` | サブエージェント、スキル、パス限定ルール、設定 |

管理資料の入口は [project/index.html](project/index.html)。

## 手元でビルドする

Python 3.12 の標準ライブラリだけで動く。

```
python3 scripts/check.py all          # 検査
python3 scripts/check.py public       # 公開してよい内容か（コミット・プッシュの前。フックでも止まる）
python3 scripts/build.py              # _site/ に出力
python3 -m http.server -d _site 8000  # http://localhost:8000/ で表示
```

管理資料の JSON の一覧を表示するときは、リポジトリのルートで `python3 -m http.server` を実行し、http://localhost:8000/project/ を開く。

main ブランチにプッシュすると、GitHub Actions（`.github/workflows/site.yml`）が検査とビルドを行い、GitHub Pages に公開する。

リポジトリは公開している。実在の組織や案件を特定できる情報、個人の情報、認証情報、ローカル環境のパスは書かない。基準は [根拠と記述の区分の基準](standards/sources.html#public-info) にある。公開しない語の一覧は、Git で管理しない `local/confidential-terms.txt` に置くと `check.py public` が検出する。

## AI の仕組みを使う

リポジトリのルートで Claude Code を起動し、「境界値分析についてページを作成して」のように短く頼む。メインの会話が統括になり、手順を選んでサブエージェントに作業を渡す。指示の出し方は [使い方](project/usage.html)、担当と手順は [AI の構成](project/ai-architecture.html) と [作業フロー](project/workflow.html) にある。

日本語の文章は、Claude Code のプラグイン [natural-japanese](https://github.com/coji/natural-japanese) の規則で書く。導入の手順は [natural-japanese の導入と使い方](project/natural-japanese.html) にある。

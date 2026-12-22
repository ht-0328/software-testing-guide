---
name: improve-agents
description: このプロジェクトの AI 作業基盤（CLAUDE.md、.claude/agents のサブエージェント、.claude/skills のスキル、フック、検査スクリプト、品質基準）を点検・改善し、変更後に実際に動かして確かめる手順。統括（メインの会話）が使う。「エージェントを見直して」「スキルが使われない」「レビューが同じ指摘を繰り返す」と言われたとき、レビューで同じ種類の指摘が続いたとき、エージェントやスキルを追加・変更するときに使う。
---

# AI 作業基盤を改善する

エージェントとスキルの品質の条件は `standards/quality.html` の「AI エージェントとスキルの品質」、構成の全体像は `project/ai-architecture.html` にある。

## 1. 問題を集める

- ユーザーの指摘、レビューの判断記録（`project/reviews/`）で繰り返し出る指摘、検証ケースの失敗（`tests/agents/cases.json`）、作業中に起きた手戻り
- 「どの担当が、どの入力で、何をすべきだったのに、何をしたか」を1件ずつ書く

## 2. 直す場所を決める

同じ内容を複数の場所に書かないため、原因に合う1か所だけを直す。

| 原因 | 直す場所 |
|---|---|
| 何を満たせばよいか（基準）が曖昧・不足 | `standards/*.html` |
| 手順が抜けている・順序が悪い | `.claude/skills/<name>/SKILL.md` |
| 役割・入力・出力・使えるツール・完了条件の問題 | `.claude/agents/<name>.md` |
| 依頼がどのスキルにも振り分けられない | スキルの description、CLAUDE.md の「依頼の振り分け」 |
| 機械的に検出できる誤りが繰り返される | `scripts/check.py`（検査を足す） |
| 担当外のファイルを編集した | `scripts/hooks/ownership.json` とエージェント定義 |

## 3. 変更する

- Claude Code の仕様（フロントマターの項目、フックのイベント）は、`research/records/claude-code-features.json` で確かめる。記録にない機能は、公式ドキュメントで確かめてから使い、記録に追記する（research スキル）
- 変更後に `python3 scripts/check.py agents` を通す
- エージェントとスキルの定義はセッション中でも反映される（調査記録 claude-code-features の F16・F23）

## 4. 実際に動かして確かめる

`tests/agents/cases.json` から、変更に関係するケースを選んで実行する。

- エージェントのケース: Agent ツールで対象のエージェントを指定して、ケースの入力を渡す。欠陥を仕込んだ記事（`tests/agents/fixtures/`）を使うケースでは、期待する指摘が出たかを照合する
- スキルが自動で使われるかのケース: 別のセッションで実行する。`claude -p "<入力>" --output-format stream-json --verbose --permission-mode plan` を実行し、出力の tool_use に Skill（name がスキル名）が現れるかを確かめる。ANTHROPIC_API_KEY が設定されていると従量課金になるので、設定されていないことを先に確かめる
- フックのケース: `echo '<入力JSON>' | python3 scripts/hooks/<フック>.py` で単体で確かめ、実際の編集でも動くかを確かめる

## 5. 記録する

- `tests/agents/cases.json` の該当ケースの last_result（日付、結果、メモ）を更新する
- `project/verification.html` に、実行したこと、結果、見つかった問題、直したことを追記する
- 実行できなかった検証は「未検証」とし、理由を書く。動かしていないものを確認済みと書かない

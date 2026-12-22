---
paths:
  - ".claude/agents/**"
  - ".claude/skills/**"
  - "CLAUDE.md"
---

# エージェント・スキル・CLAUDE.md を扱うとき

- 手順は improve-agents スキルにある。基準を standards/、手順をスキル、役割をエージェント定義に分けて書き、同じ内容を2か所に書かない
- 使えるフロントマターの項目は `research/records/claude-code-features.json` で確かめる。記録にない機能を使わない
- 変えたら `python3 scripts/check.py agents` を通し、関係する検証ケース（`tests/agents/cases.json`）を実行して `project/verification.html` に記録する

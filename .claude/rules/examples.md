---
paths:
  - "examples/**"
---

# 具体例の仕様（examples/）を扱うとき

- 手順と決まりは isp-billing-example スキルにある。仕様の正本は `examples/isp-billing/spec.json`
- 仕様を変えたら `python3 scripts/check.py examples` を通し、`grep -rl "<ID>" docs/` で影響する記事を一覧にする

---
paths:
  - "project/**"
  - "standards/**"
---

# 管理資料・基準（project/、standards/）を扱うとき

- 文章はである体で、natural-japanese の規則で書く。まとまった文章は Skill ツールで `natural-japanese:natural-japanese` を使って直す
- HTML の管理資料は `../site/assets/css/main.css` を相対パスで読み込む。JSON の一覧は `project/assets/viewer.js` で表示する
- 基準（standards/）を変えたら、その基準を参照しているスキルとエージェント定義に矛盾がないかを `grep -rn "<基準のファイル名>" .claude/` で確かめる

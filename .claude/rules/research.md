---
paths:
  - "research/**"
---

# 調査記録（research/）を扱うとき

- 手順は research スキル、形式は `research/schema.json`、信頼性と確かさの基準は `standards/sources.html` にある
- 記録を変えたら `python3 scripts/check.py research` と `python3 scripts/research.py index` を実行する
- 情報源を変えたら `python3 scripts/research.py impact <情報源id>` で影響する記録と記事を確かめる
- 索引のある参考資料（書籍・PDF）は、公開利用できるもの（cleared）だけを `research/books/` に置く。公開利用を保留するもの（購入した書籍など）は、索引も内容も `local/books/`（git 管理外）にだけ置き、id も内容も `research/` に書かない。原本、取り出した本文、詳しい要約、入手元、ローカルのパスは、どの資料でも `research/` に書かない（`standards/sources.html#books`）

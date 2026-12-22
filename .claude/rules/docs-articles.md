---
paths:
  - "docs/**"
---

# 公開記事（docs/）を扱うとき

- 記事を書く・直す手順は write-article スキル、基準は `standards/writing.html` と `standards/sources.html` にある
- 記事を編集するのは writer。統括が直接直すのは、誤字や1文の修正のような小さな作業だけにする
- 文章を変えたら `python3 scripts/check.py file <記事>` と `python3 scripts/ja_text.py lint <記事>` を通す
- 事実・数値を足すときは、調査記録か架空の仕様に根拠があることを確かめる

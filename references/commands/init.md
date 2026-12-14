# init

`wiki init <登録名> --project-root <絶対パス>` で実ルートを登録する。共有トピックには `--shared` を使う。初期ファイルと作成日・更新日は CLI が生成する。[初回の概要・一覧](../project-inventory.md)に沿って内容を仕上げる。

開発開始時は対象ルートで `wiki ensure`。既存なら `created: false` と保存先、新規なら `created: true` と未記述ファイルを返す。Git 管理前は `wiki ensure --project-root <開発ルート>`。

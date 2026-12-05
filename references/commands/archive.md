# archive

`wiki archive topic <登録名>` で統合索引と全体 lint の対象から外す。記事は同じ場所で保管する。`wiki archive list` で保管中の登録名を表示し、`wiki archive restore <登録名>` で復元する。

開発機のユーザータイマー `project-wiki-archive.timer` は毎日03:00（日本時間）に `wiki archive auto --apply` を実行し、成功後に `wiki lint` で保管中を除く全登録先を検査する。lint の結果は同じサービスの journal に記録される。登録済みプロジェクトに次のいずれかが当てはまれば保管する。

- `wiki archive complete <登録名>` で終了を明示した。`wiki archive reopen <登録名>` で保管前の終了指定を取り消せる。
- Wiki の更新と Git のコミットがともに90日以上前で、未追跡ファイルを含め作業ツリーがクリーンである。復元後は復元日からも90日を数える。

`wiki archive auto` は候補をプレビューする。Git 履歴を確認できない場合は無更新による自動保管を見送る。保管済みの Wiki は `wiki archive restore <登録名>` で復元する。

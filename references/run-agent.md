# run の委譲

親が依頼の対象ホストとチェックアウトを確定し、単独で意味が通る用途を1つ書く。ローカルは `local`、SSH は確認済みの接続名を使う。以下はエージェントへの依頼形式。

```text
run "コミット予定の差分を表示する" in "dev-host:/srv/projects/app"
run "フロントエンドの型をチェックする" in "local:C:\work\app"
```

## 起動と返答

[Wiki 探索役の選定基準](search-agent.md)と同じく、対象環境にアクセスできる軽量・高速なモデルを選ぶ。毎回新しい子を起動し、親の会話履歴や既存エージェントの履歴を渡さない。[実行役の固定プロンプト](../assets/claude/project-wiki-run.md)の本文と依頼1行が入力のすべて。操作の選定・実行・成功確認は子に任せる。

- Codex は `spawn_agent` に `fork_turns: "none"` を必ず指定し、上記ファイルの frontmatter より後の本文と依頼1行を `message` に渡す。現在のツール定義からモデルを選ぶ。
- Claude Code は同じ固定プロンプトを `project-wiki-run` として新規に起動し、依頼1行を渡す。導入時は探索役と同じ設置範囲・モデル選定手順を使い、`assets/claude/project-wiki-run.md` を対応する `.claude/agents/project-wiki-run.md` に配置して frontmatter に環境で使える軽量モデルの `model` を設定する。検索役と実行役は別々のファイルに置く。

親は起動不可の場合、または子が対象環境へ到達できず未実行と分かり、親からアクセスできる場合に同じ手順を担当する。用途が曖昧な BLOCKED は不足する判断だけ解決し、FAIL や実行有無が不明な結果はそのまま引き取る。二重実行を避け、必要な次の操作を親が決める。

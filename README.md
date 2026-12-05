# project-wiki

## 3行でわかる project-wiki

- 開発の手順・設計判断・障害の解決方法を、根拠付きの Markdown Wiki に残す。
- チャットで「`$project-wiki 起動手順を根拠付きでまとめて。`」。検索は `find "session" -rn in src` の一行で頼める。[検索の書き方](references/search-protocol.md)
- ZIP を展開し、使う環境にスキルを置けば始められる。[導入ガイド](INSTALL.md)

## 導入

Windows と Linux のどちらにも単体でインストールできます。Windows の PowerShell と Linux のシェルで使うコマンドは [導入ガイド](INSTALL.md) を参照してください。

[配布用 ZIP](https://github.com/N3wb13GG/project-wiki/raw/refs/heads/main/dist/project-wiki.zip) を展開して設置するか、Git でこのリポジトリを取得してください。Windows から外部 Linux を操作する場合は [SSH プロジェクト](references/ssh.md)、同じ PC の Linux を使う場合は [WSL 2](references/wsl.md) にも対応します。

## 使い方

対象プロジェクトを Codex で開き、次のように依頼します。

> $project-wiki ソースから確認できた起動手順を、プロジェクトの Wiki にまとめて。

新規プロジェクトの記事は `project-wiki/` に保存し、共通の目次は `~/.project-wiki/INDEX.md` に作ります。解説・手順・判断・参照・ツール・トラブルシュートの6分類を使えます。ツール記事を更新すると用途別の早見表にも反映されます。

`INDEX.md` と `TOOLS.md` は毎回ファイル全体を生成します。残したいメモは記事に書いてください。Obsidian では `[type:tools]` で早見表を検索できます。

「型チェックして」のような操作依頼はtools役に渡します。たとえば `run "コミット予定の差分を表示する" in "local:/srv/projects/app"` と指定できます。tools役は対象のWikiから操作を選び、ステータスと結果を返します。[tools役の手順](assets/claude/project-wiki-tools.md)

ローカルの Obsidian では `~/.project-wiki/` の総合索引、または対象プロジェクトの `project-wiki/` を開けます。Windows の Obsidian で Linux の Wiki をまとめて閲覧する場合は [Samba または WSL 2 の統合保管庫](references/obsidian-samba.md) から登録済みプロジェクトをまとめて開けます。外部で追加したファイルの反映とソースの閲覧には共有保管庫で Code Viewer と Vault File Refresh を有効化します。[Docker 内で Codex を使う場合](references/docker.md) は、ホストの bind mount と同梱の補助コマンドで Linux 側にも登録できます。

必要なときだけ、図や表を含むオフライン閲覧用の単一 HTML に書き出せます。セッションの自動記録は任意です。

## 同梱ソフトウェア

LLM Wiki の補助機能、Mermaid、Mistune のライセンスはそれぞれ [upstream/LICENSE](upstream/LICENSE)、[mermaid.LICENSE](assets/html/mermaid.LICENSE)、同梱 wheel 内の `dist-info/licenses/LICENSE` にあります。

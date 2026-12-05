# project-wiki

## 3行でわかる project-wiki

- 開発の手順・設計判断・障害の解決方法を、根拠付きの Markdown Wiki に残す。
- チャットで「`$project-wiki 起動手順を根拠付きでまとめて。`」。検索は `find "session" -rn in src` の一行で頼める。[検索の書き方](references/search-protocol.md)
- ZIP を展開し、使う環境にスキルを置けば始められる。[導入ガイド](INSTALL.md)

## 導入

Windows と Linux のどちらにも単体でインストールできます。Windows の PowerShell と Linux のシェルで使うコマンドは [導入ガイド](INSTALL.md) を参照してください。

[配布用 ZIP](https://github.com/N3wb13GG/project-wiki/raw/refs/heads/main/dist/project-wiki.zip) を展開して設置するか、Git でこのリポジトリを取得してください。Windows から外部 Linux を操作する場合は [SSH プロジェクト](references/ssh.md)、同じ PC の Linux を使う場合は [WSL 2](references/wsl.md) にも対応します。

## 使い方

対象プロジェクトを Codex または Claude Code で開き、次のように依頼します。

> $project-wiki ソースから確認できた起動手順を、プロジェクトの Wiki にまとめて。

新規プロジェクトの記事は `project-wiki/` に保存し、共通の目次は `~/.project-wiki/INDEX.md` に作ります。解説・手順・判断・参照・ツール・トラブルシュートの6分類を使えます。ツール記事を更新すると用途別の早見表にも反映されます。

`INDEX.md` と `TOOLS.md` は毎回ファイル全体を生成します。残したいメモは記事に書いてください。Obsidian では `[type:tools]` で早見表を検索できます。

### 調べる・記録する

Wiki役は実装や設定を調べ、確認できた知識を記事に残します。記事IDが分かっていれば `wiki get <記事ID>` で直接読み、文字列検索には `wiki find`、参照関係には `wiki refs`、ファイル間の経路には `wiki trace` を使います。プロジェクト固有の記録ルールは対象Wikiの `SCHEMA.MD` に置きます。[Wiki役の手順](assets/claude/project-wiki-knowledge.md)・[CLIの呼び方](references/cli.md)

### 操作を実行する

「開発サーバーの待受ポートを確認して」のように頼むと、親セッションが対象ホストと作業場所を指定してtools役に渡します。同じプロジェクトで関連作業が続く間は、役ごとに同じ担当を再利用します。

```text
run "フロントエンドとバックエンドの待受ポート番号をこの順で返して" in "local:/srv/projects/app"
```

`local` は現在の作業ホストです。tools役は `wiki where` で登録先を照合し、`wiki tools` で用途に合う記事を探します。親への返答は `ステータス | 結果` の形式です。たとえば上の依頼なら `OK | 3000, 8080`、失敗時は `FAIL | 原因`、実行に必要な情報や権限が足りなければ `BLOCKED | 不足事項` と返します。[tools役の手順](assets/claude/project-wiki-tools.md)

### Wikiを保守する

- `wiki put` は記事の作成日・更新日を管理し、保存時に記事を検査します。`wiki lint` は記事と案内ファイルの日付、索引のリンク切れを検査し、見直し候補を更新日の古い順に表示します。[保存](references/commands/put.md)・[lint](references/commands/lint.md)
- `wiki archive auto` で保管候補を確認できます。同梱のsystemdユーザータイマーを有効にすると、毎日03:00（日本時間）に自動保管を実行し、成功後に保管中を除く全Wikiをlintします。[保管条件と復元](references/commands/archive.md)
- 取り込み済みのファイルに含まれるトークンなどは `wiki retract <登録名>` で検出箇所を確認し、`--apply` で伏せ字にできます。[retractの検査対象](references/commands/retract.md)

### 閲覧・書き出し

ローカルの Obsidian では `~/.project-wiki/` の総合索引、または対象プロジェクトの `project-wiki/` を開けます。Windows の Obsidian で Linux の Wiki をまとめて閲覧する場合は [Samba または WSL 2 の統合保管庫](references/obsidian-samba.md) から登録済みプロジェクトをまとめて開けます。外部で追加したファイルの反映とソースの閲覧には共有保管庫で Code Viewer と Vault File Refresh を有効化します。[Docker 内で Codex を使う場合](references/docker.md) は、ホストの bind mount と同梱の補助コマンドで Linux 側にも登録できます。

`wiki export-html` で、図や表を含むオフライン閲覧用の単一HTMLに書き出せます。[HTML書き出し](references/commands/export-html.md) セッションの自動記録は任意です。

## 同梱ソフトウェア

LLM Wiki の補助機能、Mermaid、Mistune のライセンスはそれぞれ [upstream/LICENSE](upstream/LICENSE)、[mermaid.LICENSE](assets/html/mermaid.LICENSE)、同梱 wheel 内の `dist-info/licenses/LICENSE` にあります。

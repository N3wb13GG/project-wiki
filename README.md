# project-wiki

Codex がプロジェクトごとに手順・設計判断・障害の解決方法を Markdown に記録するスキルです。各記事に問いと根拠を残し、次の作業で再利用できます。

## 導入

Linux の Codex 環境で次を実行します。Windows からは [同じ PC の WSL 2](references/wsl.md) または [外部 Linux への SSH](references/ssh.md) を使い、利用する Linux 側に設置します。

```sh
git clone --depth 1 https://github.com/N3wb13GG/project-wiki.git ~/.codex/skills/project-wiki
```

[配布用ZIP](https://github.com/N3wb13GG/project-wiki/raw/refs/heads/main/dist/project-wiki.zip) からも導入できます。対応環境と初回設定は [導入ガイド](INSTALL.md) を参照してください。

## 使い方

対象プロジェクトを Codex で開き、次のように依頼します。

> $project-wiki ソースから確認できた起動手順を、プロジェクトの Wiki にまとめて。

新規プロジェクトの記事は `project-wiki/` に保存し、共通の目次は `~/.project-wiki/INDEX.md` に作ります。解説・手順・判断・参照・ツール・トラブルシュートの6分類を使えます。ツール記事を更新すると用途別の早見表にも反映されます。

`INDEX.md` と `TOOLS.md` は毎回ファイル全体を生成します。残したいメモは記事に書いてください。Obsidian では `[type:tools]` で早見表を検索できます。

Windows の Obsidian では [Samba または WSL 2 の統合保管庫](references/obsidian-samba.md) から登録済みプロジェクトをまとめて開けます。外部で追加したファイルの反映とソースの閲覧には共有保管庫で Code Viewer と Vault File Refresh を有効化します。[Docker 内で Codex を使う場合](references/docker.md) は、ホストの bind mount と同梱の補助コマンドで Linux 側にも登録できます。

必要なときだけ、図や表を含むオフライン閲覧用の単一 HTML に書き出せます。セッションの自動記録は任意です。

## 同梱ソフトウェア

LLM Wiki の補助機能、Mermaid、Mistune のライセンスはそれぞれ [upstream/LICENSE](upstream/LICENSE)、[mermaid.LICENSE](assets/html/mermaid.LICENSE)、同梱 wheel 内の `dist-info/licenses/LICENSE` にあります。

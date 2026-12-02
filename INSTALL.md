# project-wiki 導入ガイド

Codex がプロジェクトごとの Markdown Wiki を読み書きするスキルです。プロジェクトの `project-wiki/` に記事と出典を保存し、ホームの `~/.project-wiki/INDEX.md` から各プロジェクトを開けます。

## インストール

記事管理と HTML 書き出しは Linux 用です。動作確認環境は Arch Linux、Python 3.13、Git、Codex CLI です。Windows の Codex で外部 Linux の Wiki を使う場合は、接続先にスキルを配置してください。[SSH プロジェクトを開いたチャット](references/ssh.md#codex-デスクトップの-ssh-プロジェクト)で使えます。また、Windows 側にもスキルを配置しておくと、[ローカルチャットで名前を指定された登録済み SSH プロジェクト](references/ssh.md#ローカルチャットから登録済み-ssh-プロジェクトを操作する)でも使えます。独立した環境として [同じ PC の WSL 2](references/wsl.md) でも使えます。[手動で SSH 接続する手順](references/ssh.md#初回接続)もあります。HTML 用の Markdown パーサーと図の表示ライブラリは同梱しています。

ZIP を展開し、中の `project-wiki` フォルダを Codex のスキルディレクトリに置きます。標準の配置は `~/.codex/skills/project-wiki/SKILL.md` です。新規導入時は ZIP のあるディレクトリで実行できます。

```bash
mkdir -p ~/.codex/skills
bsdtar -kxf project-wiki.zip -C ~/.codex/skills
```

ここでは Arch Linux に付属する `bsdtar` を使います。ほかの Linux で `unzip` が利用できる場合は `unzip -n project-wiki.zip -d ~/.codex/skills` でも展開できます。Python 3 だけで展開する場合は、`preview="$(mktemp -d)"` で一時ディレクトリを作り、`python3 -m zipfile -e project-wiki.zip "$preview"` で展開し、中の `project-wiki` フォルダを設置します。

旧版から更新する場合は、既存のスキルフォルダを別の場所に退避してから展開します。

Docker 内の Codex から使う場合は [Docker の導入・運用手順](references/docker.md) を参照してください。

## 最初のプロジェクトで使う

対象プロジェクトで Codex の新しい会話を開き、次のように依頼します。

> $project-wiki このプロジェクトを Wiki に登録して、ソースから確認できた起動手順を記事にして。

初回にセッション記録用のフックを設定するか聞かれます。辞退しても記事は読み書きできます。有効にする場合は、登録後に Codex の `/hooks` で内容を確認して信頼してください。

プロジェクトを自分で登録する場合は、そのルートで次を実行します。`my-project` は自分の登録名に置き換えます。

```bash
python3 ~/.codex/skills/project-wiki/scripts/wiki.py init my-project --project-root "$PWD"
python3 ~/.codex/skills/project-wiki/scripts/wiki.py list
```

## 閲覧と HTML 出力

`project-wiki/INDEX.md` がプロジェクトの目次です。Obsidian ではプロジェクトの `project-wiki/` を保管庫として開きます。記事があるプロジェクト内で次を実行すると、`project-wiki/exports/日付/` にオフラインで読める単一 HTML が生成されます。

```bash
python3 ~/.codex/skills/project-wiki/scripts/export_html.py
```

Windows で複数のプロジェクトを一つの Samba 保管庫として開くには、[統合保管庫の導入手順](references/obsidian-samba.md) を参照してください。設定を生成するコマンド、登録の自動検出と公開に使うスクリプト、systemd unit、Obsidian の設定例を同梱しています。

この ZIP に導入元の Wiki 記事、プロジェクト登録、セッション履歴は含まれません。第三者ライセンスは `upstream/LICENSE`、`assets/html/mermaid.LICENSE`、Mistune の wheel 内に同梱しています。

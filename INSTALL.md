# project-wiki 導入ガイド

Codex と Claude Code からプロジェクトごとの Markdown Wiki を読み書きするスキルです。Windows と Linux で、それぞれのローカルプロジェクトに `project-wiki/` を作れます。各環境の `~/.project-wiki/INDEX.md` は、その環境のプロジェクトと共有トピックの入口です。

## 親エージェントが担当を選ぶ手順

導入先で親が読む指示ファイル（Codex の `AGENTS.md`、Claude Code の `CLAUDE.md`）には次の運用を記す。

> 登録済みプロジェクトでは、依頼に Wiki の指定がなくても `project-wiki` スキルに従う。実装箇所・設定・根拠の調査だけなら短い探索でも Wiki役のみ、既知の手順でテストなどを実行するだけなら tools役のみを使う。定例の成否だけでは Wiki役に回さない。
>
> 再検証して知識を残す場合は tools役の結果を Wiki役に渡す。事前調査が必要なら先に Wiki役に依頼し、結果の記録には同じ Wiki役を再利用する。観測事実と未確認点を分けて記録する。
>
> 同一案件では必要な役だけを各1人まで起動し、既存担当を再利用する。依存する作業は前段の報告を待ち、独立した作業だけ必要に応じて並列に進める。担当間で直接連絡しても権限は追加しない。
>
> 依頼者が明示したモデル・担当・実行環境で起動・実行できなければ対象の作業を停止し、原因と代替案を返す。承認を得るまで親の代行や別モデル・別担当・別環境への切り替えは行わない。指定がなく既定の担当を起動できない場合は親が同じ手順を引き取る。

## Windows 単体でインストールする

PowerShell から Python 3.9 以降、Git、ripgrep を利用できることを確認します。以下は Python Launcher（`py.exe`）を使う例です。Launcher がなく、コマンド名が `python` の場合は `py -3` を `python` に置き換えます。

```powershell
py -3 --version
git --version
rg --version
```

公開 ZIP をダウンロードし、`$zip` を保存したファイルに合わせます。既存のスキルを更新する場合は、先に保存先を確認して退避します。次は未設置の環境向けです。

```powershell
$zip = Join-Path $HOME 'Downloads/project-wiki.zip'
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skills = Join-Path $codexHome 'skills'
$target = Join-Path $skills 'project-wiki'
if (Test-Path -LiteralPath $target) { throw "既存のスキルを退避してください。 $target" }
$null = New-Item -ItemType Directory -Force -Path $skills
Expand-Archive -LiteralPath $zip -DestinationPath $skills
Get-Item -LiteralPath (Join-Path $target 'SKILL.md')
```

Windows 上にある対象プロジェクトの Git ルートで Codex を開き、次のように依頼します。

> $project-wiki このプロジェクトを Wiki に登録して、ソースから確認できた起動手順を記事にして。

PowerShell で直接確認する例です。`my-project` は登録名に置き換えます。

```powershell
$wiki = Join-Path $target 'scripts/wiki.py'
py -3 -B $wiki init my-project --project-root (Get-Location).Path
py -3 -B $wiki list
```

Windows 単体では、登録簿も Markdown も Windows 側に保存されます。Obsidian の「保管庫としてフォルダを開く」で `$HOME/.project-wiki` を選び、直下の `INDEX.md` を開きます。NTFS の標準的な構成では、登録時に各 Wiki へのジャンクションを管理者権限なしで作成します。個別 Wiki を開く場合やジャンクションを使えない場合は、対象プロジェクトの `project-wiki` を保管庫として開けます。既存登録のリンクを作り直すには、同じ PowerShell で `py -3 -B $wiki index` を実行します。

## Linux 単体でインストールする

Linux のシェルで Python 3.9 以降、Git、ripgrep を利用できることを確認します。

```bash
python3 --version
git --version
rg --version
```

ZIP のあるディレクトリで実行します。設置先がすでに存在する場合は既存ファイルを保護し、未更新を標準エラーに表示して終了コード 1 を返します。更新時は設置先と中の Wiki の有無を確認し、先に退避します。展開には Python 標準ライブラリを使います。

```bash
(
set -eu
skills="${CODEX_HOME:-$HOME/.codex}/skills"
target="$skills/project-wiki"
if test -e "$target" || test -L "$target"; then
  printf '未更新。既存のスキルを確認してください。 %s\n' "$target" >&2
  exit 1
fi
mkdir -p "$skills"
preview="$(mktemp -d "$skills/.project-wiki.XXXXXXXX")"
python3 -m zipfile -e project-wiki.zip "$preview"
test -f "$preview/project-wiki/SKILL.md"
mv -nT -- "$preview/project-wiki" "$target"
if test -e "$preview/project-wiki"; then
  printf '未更新。展開中に設置先が作成されました。 %s\n' "$target" >&2
  exit 1
fi
rmdir -- "$preview"
test -f "$target/SKILL.md"
)
```

対象リポジトリの Git ルートで Codex を開き、`$project-wiki` を使います。CLI を使う場合は次のように実行します。

```bash
skill="${CODEX_HOME:-$HOME/.codex}/skills/project-wiki"
python3 -B "$skill/scripts/wiki.py" ensure
python3 -B "$skill/scripts/wiki.py" list
```

Linux 単体では、登録簿も Markdown も Linux 側に保存されます。デスクトップの Obsidian では、`~/.project-wiki/` の総合索引から、または対象プロジェクトの `project-wiki/` を直接開けます。

## 共通の使い方

- 読み書き、競合検出、索引生成、HTML 出力は、選んだ環境の中で動きます。HTML の Markdown パーサーと図のライブラリは同梱され、既定の出力先は対象 Wiki の `exports/YYYY-MM-DD/` です。
- ソースへの相対参照を含めて扱う場合は、[Obsidian の手順](references/obsidian.md)を参照してください。
- セッション記録は任意です。[初回のフック設定](upstream/FIRST-USE.md)で状態を確認できます。セッション記録を使わなくても Wiki の読み書きができます。

記事を一つ以上作成したら、対象プロジェクトで HTML に書き出せます。

```powershell
py -3 -B (Join-Path $target 'scripts/wiki.py') export-html
```

```bash
python3 -B "$skill/scripts/wiki.py" export-html
```

## 役別プロンプトの導入

Codex は SKILL.md の起動手順から役別プロンプトを参照する。Claude Code は [Wiki役](assets/claude/project-wiki-knowledge.md) と [tools役](assets/claude/project-wiki-tools.md) を、使用する範囲の `.claude/agents/` に同じファイル名で配置する。両プロファイルは `model: haiku` と `effort: low` を含む。配置後に `/agents` で両役のモデルを確認する。

初回のセッションフックは[初回設定](upstream/FIRST-USE.md)で登録状況を確認し、有効化はユーザーの意思を確認する。

## 必要に応じて別環境と連携する

- Windows の Codex から外部 Linux の Wiki を扱う場合は [Codex の SSH プロジェクト](references/ssh.md#codex-デスクトップの-ssh-プロジェクト)、または [ローカルチャットからの登録済みプロジェクト指定](references/ssh.md#ローカルチャットから登録済み-ssh-プロジェクトを操作する)を使います。
- [WSL 2](references/wsl.md) と [Docker](references/docker.md) には、それぞれの実行環境にスキルを置きます。
- 外部 Linux の Wiki を Windows の Obsidian からまとめて開く場合は [Samba 統合保管庫](references/obsidian-samba.md)を構成できます。

この ZIP にはスキルと設定例を収録しています。第三者ライセンスは `upstream/LICENSE`、`assets/html/mermaid.LICENSE`、Mistune の wheel 内にあります。

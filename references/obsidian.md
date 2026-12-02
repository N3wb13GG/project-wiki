# Obsidian で統合 Wiki を読む・書く

## 総合索引とプロジェクトのフォルダ

Windows・Linux 単体では、各環境の `~/.project-wiki` を「保管庫としてフォルダを開く」で選び、直下の総合 `INDEX.md` から登録済み Wiki と共通知識を開く。Wiki の記事・早見表・出典・生成 HTML の実体は、各プロジェクトの `project-wiki/` にある。

総合索引は、Windows では NTFS のジャンクション、Linux ではシンボリックリンクを使い、`<登録名>/INDEX.md` を指す。リンク先が異なる同名の実ファイルやディレクトリは保持する。リンクを作れない場合は `file:///...` で実体を示す。Obsidian ではリンク先同士や保管庫と重ならないフォルダをたどれる。リンク先の重なりなどで一括表示できない場合は、プロジェクトの `project-wiki/` を個別の保管庫として開く。[Obsidian のリンクに関する制約](https://obsidian.md/help/symlinks)同じ名前の索引は親フォルダで識別する。[保管庫を開く](https://help.obsidian.md/vault)

リンクやタグ・バックリンク、グラフは開いている保管庫内で解決される。総合索引のプロジェクト一覧は各行にプロジェクト名のリンクを一つ表示する。プロジェクト間でファイルを複製する必要はない。用途からツールを選ぶときは対象の `TOOLS.md` を開く。

## Samba 保管庫からソースを開く

統合保管庫の公開・自動更新を構成する場合は [Linux と Windows の導入手順](obsidian-samba.md) を参照する。

Samba が提供する統合保管庫では、プロジェクトごとの `<登録名>/FILES.md` のファイル名から元のソースを開ける。保管庫内の参照先は `_project-files/<登録名>/` 配下にあり、Code Viewer はそのファイルを読み取り用に表示する。Wiki 本文とファイル一覧の説明は従来どおり編集できる。

ハブ直下の `.obsidian-source-links` がある環境では、CLI が一覧に保管庫内の参照先を追加する。「元のパス」はプロジェクト内の相対リンクで、通常の Markdown ビューア向けに使える。末尾が `#L` と行番号の相対リンクも保持する。Code Viewer で該当箇所を確認するときはファイルを開き、リンクの表示ラベルにある行番号を探す。

拡張子なしのファイルは保管庫内で `.txt` を付け、ドットで始まるパス要素には `_` を付ける。公開対象から除外されたファイルには「元のパス」にあたる従来のリンクだけが残る。

## 目的に合う記事を探す

- 左の検索（Linux では `Ctrl+Shift+F`）で対象保管庫を絞る。プロジェクトの `project-wiki/` を保管庫として開いた例なら `path:"wiki/tool/"`、プロジェクトルートを開いた例なら `path:"project-wiki/wiki/tool/"` と指定する。そこへ `"競合"` のような語句、`tag:#wiki`、または `[category:tool]` を追加して絞る。[検索演算子](https://help.obsidian.md/plugins/search)
- ある手順がどこから使われるか確認したいときは、そのノートを開き、右側の「バックリンク」で実際にリンクしているノートをたどる。タブが見えなければコマンドパレットから `Backlinks: Show backlinks` を実行する。[バックリンク](https://help.obsidian.md/plugins/backlinks)

## 関連記事、見出し、埋め込み

リンク先は保管庫のルートからのパスと実在するファイル名で指定する。次はプロジェクトの `project-wiki/` を単独の保管庫として開き、そこにある早見表を指す例。

```md
[[TOOLS|このプロジェクトのツールを用途から選ぶ]]
[[TOOLS#ツール用途別早見表|確認環境を調べる]]
```

早見表を記事内でそのまま見せたいときは `![[TOOLS#ツール用途別早見表]]` と書く。元の表が更新されると埋め込みにも反映される。ツール記事自身から早見表全体を毎回埋め込むと長くなるので、通常は短いリンクで足りる。表のセル内で表示名を付ける場合は `[[TOOLS\|早見表]]` と縦棒をエスケープする。[内部リンク](https://help.obsidian.md/links) ・ [埋め込み](https://help.obsidian.md/embeds)

他の Markdown ビューアでも同じリンクをたどりたいときは相対リンクを使う。同じプロジェクトの `wiki/tool/` 内の記事から早見表を指す例は `[用途と確認環境](../../TOOLS.md)`。空白を含むリンク先は `%20` と書く。リンク先が改名されたら記事のリンクと見出しも確認する。[内部リンクの形式](https://help.obsidian.md/links)

## 記事の属性と書き込み

総合目次と各 Wiki の `INDEX.md`・`TOOLS.md` は全体を自動生成する。Properties は表示名 `title`、種類 `type`（`index` または `tools`）、対象 `wiki`（登録名、総合目次は `hub`）。検索例は `[type:tools]`。

統合 CLI の `put` に渡す JSON で、`category` を主な問いに合う1種類、`tags` を検索に使う0〜3個の文字列にする。例は `"category": "tool", "tags": ["wiki", "arch-linux"]`。保存すると記事先頭に YAML の Properties が生成される。Obsidian ではタグをクリックして横断検索できる。新規記事・更新はスキルの `put` を使うと、用途別早見表・索引・根拠へのリンクも一緒に更新される。[Properties](https://help.obsidian.md/properties)

`body` に見出し・図・表・コードを書く。本文の中にもう一つ Properties を作る必要はない。適用範囲や未確認点を一目で認識したいときは Callout を使う。たとえば次の形で条件を明示する。[Callout](https://help.obsidian.md/callouts)

```md
> [!note] 確認環境
> この手順は該当する Linux 環境で実際に動作を確認してから適用する。
```

## 分岐や構成を図で伝える

通常のコードフェンスの言語を `mermaid` にすると、Obsidian の閲覧ビューで図として読める。以下は更新競合を扱う手順に使える図。直後に判定条件と操作を一文で添えておくと、AIが Markdown を直接読んでも次の行動が分かる。[図と表](https://help.obsidian.md/Editing+and+formatting/Advanced+formatting+syntax)

```mermaid
flowchart TD
    G["get で記事と hash を取得"] --> P["put に --expect を指定"]
    P --> C{"更新競合を検出したか"}
    C -->|はい| M["最新版を読み、差分を統合"] --> P
    C -->|いいえ・保存成功| I["索引と早見表に反映"]
```

別の書き手が更新していたら最新版と自分の変更を統合し、取得し直した hash で再実行する。成功時は更新された早見表を確認する。

構成を示す図なら `flowchart LR` で入力・処理・出力を左から並べる。たとえば「根拠付きの記事を保存すると、索引と早見表が記事から生成される」という関係は次の形になる。重要なリンクや根拠は図の外の本文にも置く。

```mermaid
flowchart LR
    W["wiki.py put"] --> A["Markdown 記事"]
    A --> I["INDEX.md"]
    A --> T["TOOLS.md"]
```

## 表と実行例

複数の条件に対する操作を並べるなら表、コピーするコマンドなら言語付きコードフェンスを使う。ツール早見表に出す実行例は別途 `uses[].example`、確認した環境は `uses[].environment` に入れる。[基本記法](https://help.obsidian.md/syntax) ・ [表の記法](https://help.obsidian.md/Editing+and+formatting/Advanced+formatting+syntax)

| 確認したいこと | 開くもの |
| --- | --- |
| 用途に合うツールと確認環境 | プロジェクトの `TOOLS.md` |
| 確認の根拠 | 各記事末尾の「根拠」リンク |

```sh
# 登録済みプロジェクトのディレクトリで実行する
python3 ~/.codex/skills/project-wiki/scripts/wiki.py list
```

```powershell
# Windows の PowerShell では同じプロジェクト内で実行する
py -3 -B (Join-Path $HOME '.codex/skills/project-wiki/scripts/wiki.py') list
```

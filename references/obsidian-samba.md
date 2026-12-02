# Arch Linux の統合 Wiki を Windows の Obsidian で開く

## 保管庫と自動更新の構成

Linux の `~/.project-wiki/projects.json` にプロジェクトの実ルートと Wiki の保存先があり、`wikis.json` は共通知識なども含む経路情報。プロジェクトは別々の親フォルダやホーム外に置ける。通常どおり対象プロジェクトでスキルを使うと、初回に CLI が `projects.json` に実ルートと保存先を記録する。Samba の更新サービスは登録された場所を直接参照する。追加や移動で登録簿が更新されると、その場所が探索ルートの外でも自動で反映される。未登録の Wiki を先回りして検出したい範囲だけ、任意で探索ルートを指定する。

| 更新対象 | 更新経路 |
| --- | --- |
| 未登録のプロジェクト | Linux の inotify 監視と5分間隔の補完検索が、指定した探索ルートにある `project-wiki/` を検出する。既存の `INDEX.md` または Markdown 記事があるものを登録する。 |
| Windows に公開する保管庫 | 登録簿と総合索引の変更を systemd の path unit が検出する。30秒間隔の補完更新がソースファイルの差し替えも反映する。 |
| Windows のノート一覧と表示 | Vault File Refresh が既定の8秒間隔で保管庫を再確認する。Samba のディレクトリリースを無効にして外部からの更新を Windows 側に伝える。 |
| ソース参照 | CLI が `FILES.md` に保管庫内の相対リンクを生成する。Samba 保管庫の `_project-files/` は対象ファイルを読み取り専用で公開し、Code Viewer が表示する。 |

Samba の共有先は専用の `/srv/project-wiki-view`。プロジェクト Wiki・共通知識・`.obsidian` は Linux 上の実体を bind mount する。Markdown の編集は元のファイルに書き戻る。総合索引と保管庫表示用の登録簿は、公開できた範囲から生成する。元の登録簿は Linux 側に置く。ファイルのコピーや Windows の定期同期タスクは必要ない。

公開サービスは、登録ルートと保存先を Wiki ユーザーの UID・GID・補助グループでたどる。所有者とアクセス権を検証し、そのユーザーが実際に開けたディレクトリやファイルの記述子で bind mount する。シンボリックリンク経由、対象ユーザーが所有しないルート・Wiki・ソース、隠しディレクトリや OS の管理領域は公開対象から外れる。Markdown の編集権限には元の Unix 権限と Samba の認証を使う。

## Linux 側の準備と設定の生成

外部 Linux ホストを Windows から操作する場合は [PowerShell からの SSH 接続と ZIP 転送](ssh.md) を参照する。同じ Windows PC の WSL 2 の場合は [WSL 用の導入手順](wsl.md) を使う。以下のネットワーク設定は外部 Linux ホスト向け。

外部 Linux ホスト（x86-64）、Linux 5.12 以降、systemd、Samba、Python 3、Git、rg が前提。`/usr/local/bin`、`/etc/project-wiki`、`/etc/systemd/system` と専用の `/srv/project-wiki-view` は root が管理する。導入時の作業は実際の Wiki ユーザーから実行する。以下の `install`・`systemctl` は管理者が対象ホストと既存設定を確認してから実行する。

[通常の導入](../INSTALL.md)を済ませ、任意のプロジェクトで通常どおりスキルを使う。`skill` は Linux 上のインストール済みスキルの実パス。Windows からソースも開く場合は、既存の一覧へソースの相対リンクを追加する。

```bash
skill='/absolute/path/to/project-wiki'
mkdir -p "$HOME/.project-wiki/topics" "$HOME/.project-wiki/.obsidian"
touch "$HOME/.project-wiki/.obsidian-source-links"
python3 -B "$skill/scripts/wiki.py" index
```

既存の Windows クライアントが書き込む場合も Wiki と `.obsidian` はこの Samba アカウントに所有・書き込み権限をそろえる。

同梱の [stage.py](../assets/obsidian-samba/stage.py) は新しいディレクトリにファイルを生成する。登録簿の内容は次で確認できる。

```bash
stage_tool="$skill/assets/obsidian-samba/stage.py"
python3 -B "$stage_tool" --account "$(id -un)" --list-registered
```

インターフェース名と許可する LAN の IPv4 CIDR を実機の値に置き換える。下の例の `--root` は、登録簿をまだ持たない既存フォルダも `Team Work` 配下から検出したい場合の指定。登録簿に記録されたプロジェクトの公開には不要。

```bash
stage="$(mktemp -d)/project-wiki"
python3 -B "$stage_tool" --account "$(id -un)" --interface enp1s0 \
  --lan 192.0.2.0/24 \
  --root "/srv/Team Work" "$stage"
cat "$stage/linux/roots.json"
testparm -s "$stage/samba/smb.conf.example"
```

探索ルートは対象 Linux ユーザーが所有し、シンボリックリンクを含まないディレクトリにする。`--root` を省略した場合、通常どおり登録簿から公開する。`--root` は繰り返せる。親の範囲内にある探索ルートの重複はまとめる。空白を含むパスは引用符で囲む。Wiki の格納先は各ルートの任意の深さに置ける。探索は隠しディレクトリ、`node_modules`、`__pycache__` を飛ばす。既存名と衝突する場合は親パスを含む名前または連番を使う。

### スクリプト、systemd、Samba の設置

設定ファイルと既存の同名スクリプト・unit がある環境では、先に差分を確認し、復元用のコピーを保管する。管理者が生成結果を確認して設置する。

```bash
(
set -eu
sudo install -o root -g root -m 0755 "$stage/linux/project-wiki-samba-view" /usr/local/bin/
sudo install -o root -g root -m 0644 "$stage/linux/obsidian_catalog.py" /usr/local/bin/
sudo install -o root -g root -m 0644 "$stage"/systemd/project-wiki-samba-view.* /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/project-wiki-samba-view.*
sudo systemctl daemon-reload
sudo systemctl start project-wiki-samba-view.service
sudo systemctl enable --now project-wiki-samba-view.path project-wiki-samba-view.timer
)
```

### 未登録 Wiki の探索サービスを使う

`--root` で未登録プロジェクトの検出を使う場合は、監視と補完タイマーを有効にする。探索サービスは `/etc/project-wiki/roots.json` と `~/.local/share/project-wiki/skill` を使う。登録だけを自動化し、ファイル一覧や概要は通常の Wiki ワークフローで作る。

```bash
(
set -eu
python3 -B "$skill/scripts/link_service_skill.py"
sudo install -d -o root -g root -m 0755 /etc/project-wiki
sudo install -o root -g root -m 0644 "$stage/linux/roots.json" /etc/project-wiki/roots.json
install -d -m 0755 "$HOME/.local/lib/project-wiki"
install -m 0755 "$stage/linux/discover.py" "$stage/linux/watch.py" "$HOME/.local/lib/project-wiki/"
sudo install -o root -g root -m 0644 "$stage"/systemd/project-wiki-discovery* /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/project-wiki-discovery*
sudo systemctl daemon-reload
sudo systemctl enable --now project-wiki-discovery-watch.service project-wiki-discovery.timer
)
```

同じ場所にスキルを更新するときはリンクをそのまま使える。別の場所に移す場合は、既存のリンク先を確認・退避してからリンク作成コマンドを実行する。

生成した Samba 設定例の `[wiki]` と必要な `[global]` の値を `/etc/samba/smb.conf` に統合する。既存の共有は残す。LAN とインターフェース指定、SMB3、署名必須、`smb3 directory leases = no`、認証付き書き込み、`follow symlinks = no` を確認する。ディレクトリリースはサーバー全体の設定。未登録の Samba ユーザーは管理者が `sudo smbpasswd -a "$(id -un)"` で作成する。パスワードは対話で入力する。これらの設定を確認してから反映する。

```bash
sudo testparm -s /etc/samba/smb.conf
sudo systemctl enable --now smb.service
sudo systemctl restart smb.service
```

プロジェクトが追加されるか登録簿内の保存場所が変わると、path unit または補完タイマーが共有を更新する。過去の登録名を維持して実フォルダを移した場合は、移動先で通常どおりスキルを使う。旧ルートが存在せず、同じ Git リモート由来の識別子と現存する Wiki が確認できる場合、CLI の初期化が同じ登録を更新できる。登録簿から消えた項目や、登録先に実体が存在しない項目は共有の索引・マウントから外れる。探索ルートを変更する場合だけ `roots.json` と探索用 unit を更新し、`daemon-reload` 後に監視サービスを再起動する。

## Windows の Obsidian の設定

外部 Linux ホストの Samba 共有と、同じ PC の WSL 共有に共通する設定。

1. 外部 Linux ホストならエクスプローラーで `\\SERVER\wiki` に接続して Samba の資格情報を入力する。[WSL 2 の場合](wsl.md#統合保管庫を-windows-から開く)は `\\wsl.localhost\DISTRO\srv\project-wiki-view` に接続する。Obsidian デスクトップ版の「保管庫としてフォルダを開く」で同じ共有を選び、ルートの `INDEX.md` を開く。
2. **共有保管庫を開いた状態で**「設定 → コミュニティプラグイン → 閲覧」に進む。次の2本を名前で検索し、それぞれ公開版の「インストール」→「有効化」を押す。インストール済みで無効なら有効化し、すでに有効ならそのまま進む。
   - **Code Viewer**（`code-viewer`）は `FILES.md` から開くソースを表示する。確認した版は 1.0.6、対応する Obsidian は 1.13.4 以上。 [公式コミュニティ掲載ページ](https://community.obsidian.md/plugins/code-viewer)
   - **Vault File Refresh**（`vault-file-refresh`）は Linux 側で追加・更新された項目をデスクトップ版の保管庫に反映する。確認した版は 1.2.0、既定で8秒間隔。 [公式コミュニティ掲載ページ](https://community.obsidian.md/plugins/vault-file-refresh)
3. Code Viewer の **Enable code editing** をオフにする。`txt` と利用するソースの拡張子を **File extensions** に含める。確認環境と同じ一覧を使う場合は、Obsidian を閉じ、既存の設定を控えてから [設定例](../assets/obsidian-samba/obsidian/code-viewer-data.json) を保管庫の `.obsidian/plugins/code-viewer/data.json` に置く。設定後に保管庫を再読み込みする。
4. ファイルエクスプローラーの表示を揃えるには [CSS スニペット](../assets/obsidian-samba/obsidian/project-wiki-source-folder.css) を `.obsidian/snippets/` に置き、「設定 → 外観 → CSS スニペット」で `project-wiki-source-folder` を有効にする。`_project-files/` と表示用登録簿をツリーから隠し、ノート内のリンクは使える。ファイルの公開範囲は Linux 側の設定が決める。
5. コアプラグインの「ファイルエクスプローラー」「検索」などは通常どおり使える。必要ならデフォルトの編集モードを閲覧ビューに設定する。プラグインの実行コード、個人のワークスペース状態、資格情報はスキルに含まれない。
6. 共有の `INDEX.md` からプロジェクトの `FILES.md` を開き、ソースのファイル名をクリックして Code Viewer に表示されることを確認する。共有保管庫を開いたまま Linux 側に試験用 Markdown を追加し、再起動せず Explorer に出ることを確認する。確認後に試験用 Markdown を片付ける。

## 動作確認・切り戻し

- Linux で `systemctl list-timers 'project-wiki-*'`、`systemctl status project-wiki-samba-view.path`、`journalctl -u project-wiki-samba-view.service -u project-wiki-discovery-watch.service -n 50` を確認する。未登録 Wiki の探索範囲は `/etc/project-wiki/roots.json`、共有の元になる登録済みルートは Linux の `projects.json`、公開済みの項目は Samba 側 `INDEX.md` と `findmnt` で確認する。
- Windows で総合索引 → プロジェクトの `INDEX.md` → `FILES.md` → ソースを開く。通常のノートの編集が Linux の実体へ反映され、`_project-files` のファイルは読み取り専用であることを確認する。拡張子がないファイルは `.txt`、先頭がドットの要素はアンダースコア付きになる。ファイル名からそのプロジェクトのソースを開く。行番号付きの項目は Code Viewer の行番号を参照する。ソースの公開前に `FILES.md` と `.gitignore` を確認する。一般的な秘密ファイルの除外に加え、機密を置く別名のファイルは一覧から外す。
- 探索を試す場合は任意設定した探索ルートに試験用のプロジェクトを作り、`project-wiki/` に試験用 Markdown を追加する。監視ログ、登録簿、Samba INDEX、開いたままの Obsidian が順に更新されるか確認する。SMB で新規項目が見えるのに Obsidian が更新されない場合は Vault File Refresh の有効状態を確認する。
- 停止する場合は、導入した path・timer・watch を `systemctl disable --now` し、実行中の oneshot を停止する。クライアントを切断してから `[wiki]` と変更した Samba 設定を導入前に戻し、`testparm` 後にサービスへ反映する。専用パス以下のマウントだけを `findmnt -l -o TARGET,SOURCE,OPTIONS` で照合し、深い順に個別に `umount` する。マウントが残る間は専用パスを再帰削除しない。ソース向けリンクも止める場合は `.obsidian-source-links` を退避し、`wiki.py index` で再生成する。

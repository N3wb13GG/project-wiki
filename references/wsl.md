# 同じ Windows PC の WSL 2 で project-wiki を使う

Windows PowerShell から対象ディストリビューションを選ぶ。CLI は WSL 内部の Linux ファイルシステムで動かす。プロジェクト、Wiki ハブ、スキルは WSL ユーザーの `$HOME` や Linux 側の別の作業ディレクトリに置く。

```powershell
wsl --list --verbose
$distro = 'DISTRO' # 一覧の NAME に置き換える
wsl -d $distro --exec sh -lc 'id -un; uname -m; uname -r; ls -ld "$HOME"; for tool in python3 git rg bsdtar; do command -v "$tool" || printf "%s\n" "missing: $tool"; done'
```

`--list --verbose` の VERSION が 2 であることを確認する。足りない場合だけディストリビューションのパッケージ管理を使う。Debian／Ubuntu の例は `sudo apt install python3 git ripgrep libarchive-tools`、Arch Linux の例は `sudo pacman -Syu python git ripgrep libarchive`。[WSL コマンド](https://learn.microsoft.com/windows/wsl/reference)

## Windows の ZIP を取り込む

PowerShell で ZIP のパスを置き換える。既存ファイルへ触れないよう WSL の一時ディレクトリに転送する。

```powershell
$zip = 'C:\Downloads\Project Wiki\project-wiki.zip'
$linuxZip = wsl -d $distro --exec wslpath -a -u $zip
if ($LASTEXITCODE -ne 0 -or -not $linuxZip) { throw 'ZIP パスの変換に失敗しました。' }
$transfer = wsl -d $distro --exec mktemp -d /tmp/project-wiki-transfer.XXXXXXXX
if ($LASTEXITCODE -ne 0 -or "$transfer" -notmatch '^/tmp/project-wiki-transfer\.[A-Za-z0-9]{8}$') {
    throw '転送ディレクトリを作成できませんでした。'
}
wsl -d $distro --exec cp -- $linuxZip "$transfer/project-wiki.zip"
if ($LASTEXITCODE -ne 0) { throw 'ZIP の転送に失敗しました。' }
(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
wsl -d $distro --exec sha256sum "$transfer/project-wiki.zip"
$transfer
wsl -d $distro
```

ハッシュを照合し、Linux シェルで実際の一時ディレクトリ名を使って `bsdtar -tf /tmp/project-wiki-transfer.REPLACE/project-wiki.zip` で内容を確認する。[導入ガイド](../INSTALL.md) に沿って WSL ユーザーのスキルディレクトリへ展開する。更新時は旧版を退避する。`bsdtar` がなく Python 3 だけで展開する場合は、`python3 -m zipfile -l "$archive"` で内容を確認し、`python3 -m zipfile -e "$archive" "$transfer/preview"` で空の確認用ディレクトリへ展開する。ここで `archive="$transfer/project-wiki.zip"` とし、`transfer` には実際に生成された一時ディレクトリを指定する。

対象プロジェクトのディレクトリで Codex を起動し、通常どおり `$project-wiki` を使う。CLI を直接使う例は [SSH の運用手順](ssh.md#接続して-wiki-を使う) の Linux シェル部分と同じ。WSL の操作は PowerShell の `wsl -d $distro` から行える。

## 統合保管庫を Windows から開く

Windows で個別の Wiki を見る場合は `wslpath -w "$PWD/project-wiki"` が示す共有パスを Obsidian の「保管庫としてフォルダを開く」で選ぶ。複数の登録済み Wiki とソースを一つにまとめる場合は、WSL で同梱のビュー生成サービスを利用する。

統合ビューは WSL 2、x86-64、Linux 5.12 以降、systemd を前提とする。対象ディストリビューションで `ps -p 1 -o comm=` と `systemctl list-unit-files --type=service` を確認する。systemd が必要なら既存の `/etc/wsl.conf` の値を保ち、`[boot]` に `systemd=true` を加える。保存後はアプリを閉じ、PowerShell で対象ディストリビューションだけ `wsl --terminate $distro` してから入り直す。[WSL の systemd](https://learn.microsoft.com/windows/wsl/systemd/)

Linux シェルで以下を実行する。`skill` は WSL 内のインストール済みスキルの実パス。Wiki を作業する Linux アカウントと、Windows が WSL の共有を開く際のディストリビューション既定ユーザーをそろえる。`--wsl` は Samba 設定を生成せず、ビュー用サービスを準備する。

```bash
skill='/absolute/path/to/project-wiki'
mkdir -p "$HOME/.project-wiki/topics" "$HOME/.project-wiki/.obsidian"
touch "$HOME/.project-wiki/.obsidian-source-links"
python3 -B "$skill/scripts/wiki.py" index

stage="$(mktemp -d)/project-wiki"
python3 -B "$skill/assets/obsidian-samba/stage.py" --wsl --account "$(id -un)" "$stage"
sudo install -o root -g root -m 0755 "$stage/linux/project-wiki-samba-view" /usr/local/bin/
sudo install -o root -g root -m 0644 "$stage/linux/obsidian_catalog.py" /usr/local/bin/
sudo install -o root -g root -m 0644 "$stage"/systemd/project-wiki-samba-view.* /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/project-wiki-samba-view.*
sudo systemctl daemon-reload
sudo systemctl start project-wiki-samba-view.service
sudo systemctl enable --now project-wiki-samba-view.path project-wiki-samba-view.timer
test -r /srv/project-wiki-view/INDEX.md
findmnt -l -o TARGET,SOURCE,OPTIONS | rg '^/srv/project-wiki-view(/| )'
```

すでに登録されたプロジェクトの公開は `projects.json` から行う。指定範囲の未登録 Wiki も検出したい場合は `stage.py --wsl` に `--root` を追加し、[探索サービスの導入手順](obsidian-samba.md#未登録-wiki-の探索サービスを使う)の該当する探索用スクリプト・設定・unit を設置する。

Windows PowerShell でビューと登録済みプロジェクトの索引が見えるか確認する。

```powershell
$vault = "\\wsl.localhost\$distro\srv\project-wiki-view"
Test-Path -LiteralPath (Join-Path $vault 'INDEX.md')
Get-ChildItem -LiteralPath $vault -Directory
```

Windows から索引とプロジェクトの中まで開けたら、Obsidian の「保管庫としてフォルダを開く」で同じパスを選ぶ。そこで **Code Viewer** と **Vault File Refresh** を [共有保管庫の GUI 手順](obsidian-samba.md#windows-の-obsidian-の設定)に沿ってインストール・有効化する。Linux から見えるマウントが Windows から見えない場合は、上の個別 Wiki パスを開き、ビューは WSL で状態を切り分ける。[WSL のファイル共有](https://learn.microsoft.com/windows/dev-environment/wsl-interop)

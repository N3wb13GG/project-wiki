# Windows PowerShell から外部 Linux の project-wiki を使う

同じ Windows PC の WSL 2 は [WSL 用の手順](wsl.md) を使う。外部 Linux ホストへの SSH は Linux 側で Codex や Wiki CLI を実行し、ZIP を転送するために使う。Windows の Obsidian で読む場合は [Samba の導入手順](obsidian-samba.md) に沿って `\\SERVER\wiki` を開き、その共有保管庫で **Code Viewer** と **Vault File Refresh** をインストール・有効化する。SSH で CLI だけを使う場合は Obsidian の準備を省ける。

## Codex デスクトップの SSH プロジェクト

1. Codex で接続先の SSH プロジェクトを開き、そのプロジェクトを選んでチャットを開始する。この章の実行先は、そのチャットで開いた Linux の作業環境。スキルと Wiki は接続先に置く。
2. チャットのシェルで `pwd` と `git rev-parse --show-toplevel` を確認し、対象のリポジトリ、接続先の `~/.codex/skills/project-wiki/SKILL.md`、`~/.project-wiki/projects.json` を照合する。選択中の作業フォルダにリポジトリが複数あるときは、対象を特定してから、そのリポジトリへ移動する。
3. 対象の作業ディレクトリで [読み書きする](../SKILL.md#読み書きする) の `wiki list`、`wiki get`、`wiki put` を実行する。CLI は既存の登録から対象を解決するので、登録済みなら `init` を繰り返す必要はない。既存記事の編集には取得したハッシュを `--expect` に渡す。対象や接続先が曖昧な場合は Wiki 操作を止める。

同じ操作は接続先のファイルに直接反映される。Windows 側の Wiki コピーや保管庫の用意は不要。

## ローカルチャットから登録済み SSH プロジェクトを操作する

1. ユーザーが登録済みプロジェクト名を対象に、実作業を依頼したときに使う。Codex のプロジェクト一覧ツール（`list_projects`）を呼び、現在の登録を確認する。ChatGPT のプロジェクトは候補に含めない。同名のローカルと SSH チェックアウト、複数の SSH 接続先など、別の場所が候補に残るときはどれを使うか確認する。
2. 一覧が示す SSH 接続と Linux 作業パスを使う。現在の一覧に `remote-ssh-discovered:<接続名>` 形式のホスト ID がある場合は、同梱ヘルパーでその接続名を OpenSSH に渡せる。一覧ツールの実際の JSON ペイロード（`projects` を含むオブジェクト）を一時ファイルに保存する。名称、ID、接続名、パスを手書きで補わない。一覧に必要な情報がない場合は、明示された対象について接続先と作業パスを確認できるまで待つ。
3. ヘルパーを引数 `--inventory` と `--label` で実行し、読み取り確認で Linux 側の作業場所を確認する。複数候補から対象が確認できたら `--label` の代わりに一覧の `--project-id` を使える。鍵認証と検証済みのホスト鍵が必要。鍵の検証に失敗した場合は接続設定を確認する。
4. 対象が確定したら、依頼された変更と検証、必要な Wiki の読み書きを接続先で行う。以下の例のように、実行したい処理をローカルの一時 Bash スクリプトに保存し、`--script` で標準入力から送れる。スクリプトは指定された作業パスで実行される。既存登録の Wiki には、対象リポジトリから接続先の CLI を使う。

Windows PowerShell から実行する例。引数の変数には上の手順で確認した値または一時ファイルのパスを渡す。実行には Python 3.9 以降と OpenSSH が必要。

```powershell
$route = Join-Path $HOME '.codex/skills/project-wiki/scripts/codex_ssh_project.py'
py -3 $route --inventory $inventory --label $projectLabel
py -3 $route --inventory $inventory --label $projectLabel --script $taskScript
```

ヘルパーを使える接続形式か確認できない場合は、プロジェクトを特定できる Codex の接続情報を確認する。準備後は、現在のチャットを続けて作業できる。

以下は手動で SSH を接続し、接続先を準備する場合の手順。

## 初回接続

PowerShell でクライアントを確認する。未導入の場合は管理者 PowerShell で追加する。

```powershell
Get-Command ssh, scp, ssh-keygen
# 未導入の場合
Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0
```

外部 Linux ホストのコンソールでサーバーを確認する。Arch Linux の場合は次のコマンドを使う。インストールと有効化は未導入・停止時に行う。LAN または既存の VPN 内から接続する。ホスト鍵の指紋はコンソールなど別の信頼できる経路で受け取る。

```bash
pacman -Q openssh
# 未導入の場合は通常のシステム更新に合わせて導入
sudo pacman -Syu openssh
# sshd.service が停止している場合
sudo systemctl enable --now sshd.service
systemctl is-active sshd.service
sudo ssh-keygen -E sha256 -lf /etc/ssh/ssh_host_ed25519_key.pub
```

PowerShell で接続先を指定する。表示された SHA256 指紋がコンソールで確認した値と一致したときに接続を承認する。既知の鍵が変わった場合は管理者に確認する。

```powershell
$sshServer = 'linux-host.example'
$sshUser = 'linux-user'
$sshTarget = "$sshUser@$sshServer"
ssh -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=ask $sshTarget
```

Debian／Ubuntu 系では `sudo apt install openssh-server`、サービス確認には `systemctl is-active ssh.service` を使う。

[Windows OpenSSH](https://learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse) · [Arch Linux の OpenSSH](https://archlinux.org/packages/core/x86_64/openssh/) · [OpenSSH の接続設定](https://man.openbsd.org/ssh_config)

## 公開鍵と接続名

すでに公開鍵で接続できる場合はその鍵を使う。新規の場合は既存ファイルと重ならない名前を選び、パスフレーズを設定する。

```powershell
$identity = Join-Path $HOME '.ssh/id_ed25519_project_wiki'
$null = New-Item -ItemType Directory -Force (Split-Path -Parent $identity)
if ((Test-Path -LiteralPath $identity) -or (Test-Path -LiteralPath "$identity.pub")) {
    throw '既存の鍵を使うか、別のファイル名を指定してください。'
}
ssh-keygen -t ed25519 -f $identity -C 'project-wiki'
```

新しい公開鍵を加えるときは、サーバー指紋を確認済みで、既存の方法で対象ユーザーにログインできることを確認する。次のコマンドは対象 Linux ホストに Python 3 があり、通常の `~/.ssh/authorized_keys` を使う場合の例。公開鍵だけを読み込み、同じ鍵があれば既存行とそのオプションを保つ。初回ログインができない場合は信頼できる管理経路で公開鍵を登録する。

```powershell
$public64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes("$identity.pub"))
$appendKey = @'
python3 - <<'PY'
import base64, fcntl, os, shlex, stat
from pathlib import Path

public = base64.b64decode('__PUBLIC_KEY__', validate=True).strip()
fields = public.split()
if b'\n' in public or b'\r' in public or len(fields) < 2 or fields[0] != b'ssh-ed25519':
    raise SystemExit('expected one Ed25519 public key')
pair = [part.decode('ascii') for part in fields[:2]]

os.umask(0o077)
folder = Path.home() / '.ssh'
folder.mkdir(exist_ok=True)
directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
try:
    os.fchmod(directory, 0o700)
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open('authorized_keys', flags, 0o600, dir_fd=directory)
    with os.fdopen(fd, 'a+b') as authorized:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise SystemExit('authorized_keys is not a regular file owned by this user')
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        authorized.seek(0)
        before = authorized.read()
        for line in before.decode('utf-8', errors='replace').splitlines():
            try:
                fields = shlex.split(line, comments=True)
            except ValueError:
                continue
            if fields[:2] == pair or fields[1:3] == pair:
                break
        else:
            if before and not before.endswith(b'\n'):
                authorized.write(b'\n')
            authorized.write(public + b'\n')
finally:
    os.close(directory)
PY
'@
$appendKey = $appendKey.Replace([string][char]13, '').Replace('__PUBLIC_KEY__', $public64)
$script64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($appendKey))
ssh $sshTarget "printf %s $script64 | base64 -d | sh"
if ($LASTEXITCODE -ne 0) { throw '公開鍵の登録に失敗しました。' }
```

接続名を付ける場合は `%USERPROFILE%\.ssh\config` をテキストエディターで開き、既存設定を保ちながら該当ブロックだけ追加・更新する。下の値を置き換え、具体的なブロックは汎用の `Host *` より前に置く。

```sshconfig
Host project-wiki-dev
    HostName linux-host.example
    User linux-user
    IdentityFile ~/.ssh/id_ed25519_project_wiki
    IdentitiesOnly yes
```

必要なら管理者 PowerShell で `ssh-agent` を開始する。

```powershell
Set-Service -Name ssh-agent -StartupType Manual
Start-Service -Name ssh-agent
```

通常の PowerShell で鍵を追加して接続を確認する。

```powershell
ssh-add $identity
$sshAlias = 'project-wiki-dev'
ssh -o BatchMode=yes $sshAlias 'id -un; hostname'
```

接続名なしでも `ssh -i $identity -o IdentitiesOnly=yes $sshTarget` で接続できる。鍵のパスフレーズを対話で入力する場合は `BatchMode=yes` を外す。

## 接続して Wiki を使う

PowerShell から `ssh -t $sshAlias` で接続する。以下は接続後の Linux シェル。初回は対象フォルダで Codex を起動し `$project-wiki` を使うと、CLI が登録簿を更新する。直接実行する場合は初回だけ `init` を呼ぶ。

```bash
cd "$HOME/work/Team Project"
skill="$HOME/.codex/skills/project-wiki"
# CLI で初回セットアップする場合
python3 -B "$skill/scripts/wiki.py" init team-project --project-root "$PWD"
python3 -B "$skill/scripts/wiki.py" list
```

探索範囲外のプロジェクトでもこの登録簿で Samba の自動更新が動く。読み取り確認は PowerShell からもできる。

```powershell
ssh -o BatchMode=yes $sshAlias 'set -e; id -un; test -r "$HOME/.codex/skills/project-wiki/SKILL.md"; test -r "$HOME/.project-wiki/projects.json"; ls -ld "$HOME/.codex/skills/project-wiki" "$HOME/.project-wiki"; systemctl list-timers "project-wiki-*" --no-pager'
```

Samba 導入後の読み取り診断には Linux 側で `systemctl status project-wiki-samba-view.path --no-pager`、`findmnt -l -o TARGET,SOURCE,OPTIONS`、`journalctl -u project-wiki-samba-view.service -n 30 --no-pager` を使う。登録済みルートは [Samba の導入手順](obsidian-samba.md) の `stage.py --list-registered` で確認できる。

## ZIP の転送と確認

配布元と SHA-256 を確認する。以下は毎回サーバーのホームに新しい転送先を作る。Windows の ZIP パスに空白があっても一つの引数として渡す。

```powershell
$zip = 'C:\Downloads\Project Wiki\project-wiki.zip'
$transfer = ssh $sshAlias 'cd "$HOME" && mktemp -d project-wiki-transfer.XXXXXXXX'
if ($LASTEXITCODE -ne 0 -or "$transfer" -notmatch '^project-wiki-transfer\.[A-Za-z0-9]{8}$') {
    throw '転送ディレクトリを作成できませんでした。'
}
scp -- $zip "${sshAlias}:$transfer/project-wiki.zip"
if ($LASTEXITCODE -ne 0) { throw 'ZIP の転送に失敗しました。' }
(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
ssh $sshAlias "sha256sum $transfer/project-wiki.zip"
```

ハッシュが一致したら Linux に入り、`project-wiki-transfer.REPLACE` を先ほど生成した名前に置き換えて内容を確認する。

```bash
transfer="$HOME/project-wiki-transfer.REPLACE"
archive="$transfer/project-wiki.zip"
bsdtar -tf "$archive"
mkdir "$transfer/preview"
bsdtar -kxf "$archive" -C "$transfer/preview"
test -f "$transfer/preview/project-wiki/SKILL.md"
```

導入や更新は [導入ガイド](../INSTALL.md) に沿って行う。既存スキルは別の場所に退避してから ZIP を展開する。共有サービスを構成する場合は [Samba の設定生成と稼働確認](obsidian-samba.md) に進み、まず同梱の `stage.py` で設定例を生成する。

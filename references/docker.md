# Docker コンテナで project-wiki を使う

コンテナ内の作業パスと Linux ホスト上の実ルートは一致しなくてよい。Wiki はプロジェクトの書き込み可能な bind mount に置き、ホスト側の補助コマンドが Docker のマウント情報から実ルートを特定する。コンテナの登録簿はコンテナ内に置く。ホストの登録簿 `~/.project-wiki/projects.json` にはホストから直接開ける `root` と `store` が記録される。ホストの探索対象外のディレクトリでも同じように動く。

指定ラベルを付けた信頼できるコンテナのみ対象。Linux ホスト上で、現在のユーザーが通常どおり `docker info` と `docker ps` を実行できるローカル Docker Engine を使う。同じ Windows PC なら [WSL](wsl.md) 上のネイティブ Docker Engine、外部 Linux なら [SSH](ssh.md) で入った先の Engine を使う。TCP・SSH で別ホストを向く Docker コンテキストや Docker Desktop の VM は、コンテナに見えるパスとローカル実体の同一性を保証できないため対象外。外部ホストの Engine はそのホストに入って操作する。 [Docker の bind mount](https://docs.docker.com/engine/storage/bind-mounts/)

## コンテナを準備する

既存の Dev Container や Compose では、実プロジェクトを作業ディレクトリ全体に読み書き可能でマウントし、ホスト Wiki ユーザーと同じ UID/GID で記事を書く。Git 作業ツリーのルートを `working_dir` にする。スキルはコンテナ側で使う開発エージェントにインストールするか、既存イメージで利用できるようにする。ホストの登録簿と Docker ソケットをコンテナにマウントする必要はない。

以下は Compose の該当サービスに加える例。`WORKSPACE_HOST_PATH`、`WORKSPACE_UID`、`WORKSPACE_GID` はローカルの値に置き換える。この例の名前を既存サービスに合わせ、既存の設定を維持する。

```yaml
services:
  coding:
    working_dir: /workspace
    user: "${WORKSPACE_UID}:${WORKSPACE_GID}"
    labels:
      org.project-wiki.enabled: "true"
    volumes:
      - type: bind
        source: "${WORKSPACE_HOST_PATH}"
        target: /workspace
```

`docker run` の場合は `--label org.project-wiki.enabled=true --workdir /workspace` を使う。`working_dir` を変えられない場合は `org.project-wiki.path=/workspace` を追加してプロジェクトディレクトリを明示する。ホストのシェルで UID/GID は `id -u` と `id -g`、プロジェクトルートは `pwd -P` で確認できる。

コンテナには、ホストと共有しない書き込み可能な Linux ユーザーの `$HOME` を用意する。コンテナ内のエージェントで `project-wiki` を読み込む。CLI を使う場合は `skill` をコンテナ内のスキル設置先に置き換え、 `/workspace` から実行する。

```bash
cd /workspace
skill='/absolute/path/to/project-wiki'
python3 -B "$skill/scripts/wiki.py" init workspace --project-root "$PWD"
python3 -B "$skill/scripts/wiki.py" list
```

コンテナ内 CLI の登録名は任意。ホスト側の登録名は既存の登録名か実ルート名に由来し、重複時に連番を付ける。ホストに Wiki 保存先 `project-wiki/INDEX.md` が見えたら追加される。コンテナで使える `$HOME` にセッション記録も残したい場合は、コンテナ用の独立したホームを永続化する。

## Linux ホストから確認して自動反映する

ホストの通常ユーザーで実行する。`skill` はホスト側のインストール済みスキルの実パス。コンテナ名は `docker ps` で確認する。`inspect` は登録簿を変更せず、`follow --once` は現在の対象を1回処理する。

```bash
skill='/absolute/path/to/project-wiki'
container='CONTAINER'
python3 -B "$skill/scripts/docker_wiki.py" inspect "$container"
python3 -B "$skill/scripts/docker_wiki.py" follow --once
```

JSON の `host_project` が実プロジェクトを指していることを確認する。作業ディレクトリ配下の別マウントは、ソースや Wiki がホストから見える内容と違うため対象外。読み取り専用の bind や Git 作業ツリーのサブディレクトリも対象外になる。構成修正後にコンテナを再作成して再確認する。

今後も対象コンテナを拾うには、Linux ホストで `python3 -B "$skill/scripts/docker_wiki.py" follow` を前景で実行する。systemd のユーザーサービスを使う場合は、インストール済みスキルから次のコマンドを実行する。サービスは `~/.local/share/project-wiki/skill` 経由でスキルを開く。リンクは同じ場所なら再利用し、既存リンクが別の場所を指す場合や通常のファイル・ディレクトリがある場合は保持する。

```bash
(
set -eu
python3 -B "$skill/scripts/link_service_skill.py"
units="$HOME/.config/systemd/user"
mkdir -p "$units"
unit="$units/project-wiki-docker.service"
if ! test -e "$unit" && ! test -L "$unit"; then
    install -m 0644 "$skill/assets/docker/project-wiki-docker.service" "$unit"
elif ! cmp -s "$skill/assets/docker/project-wiki-docker.service" "$unit"; then
    printf '%s\n' '既存の unit を確認し、必要な場合は更新してください。' >&2
    exit 1
fi
systemctl --user daemon-reload
systemctl --user enable --now project-wiki-docker.service
journalctl --user -u project-wiki-docker.service -n 20 --no-pager
)
```

既存の unit に古い設置先が記載されている場合は、差分を確認して退避した上で同梱の unit に更新する。同じ場所でスキルを更新した場合、リンクはそのまま使える。別の場所に移す場合は、既存の参照先を確認し、自分で設置した古いリンクを退避してからリンク作成コマンドを再実行する。更新済みの unit を読み込む場合は `daemon-reload` の後に `systemctl --user restart project-wiki-docker.service` を使う。停止する場合は `systemctl --user disable --now project-wiki-docker.service`。ユーザーサービスの実行中に検出される。WSL の停止中は次に起動してユーザーサービスが再開するまで待つ。

ホストの登録済み実パスは `python3 -B "$skill/assets/obsidian-samba/stage.py" --account "$(id -un)" --list-registered` で確認できる。Windows の共有保管庫まですでに構成済みなら、索引を開き、`FILES.md` のソース参照と新規ノートの反映も確認する。[外部 Linux の共有](obsidian-samba.md) · [WSL の統合ビュー](wsl.md)

## 名前付きボリューム・コンテナ内の一時レイヤー

ボリュームやコンテナ内部だけにあるプロジェクトは、自動ではホスト Wiki に公開しない。作業を続ける場所としてホスト bind に移すことを決めた場合は、元のコンテナ・ボリュームを保持してから、書き込みを止めた状態で対象ディレクトリだけ新しい場所へコピーする。`--rm` 付きのコンテナは停止前にデータをコピーする。

次はコピー先をまだ他で使っていない場合の例。対象ユーザーとして実行する。`project_parent` は Linux 側のアクセス可能な実ディレクトリに置き換える。`container_root` は `docker inspect` で確認したプロジェクトの絶対パス。末尾の `/.` は隠しファイルを含めたディレクトリの中身の指定。

```bash
container='CONTAINER'
container_root='/workspace'
project_parent="$HOME/projects"
mkdir -p "$project_parent"
new_root=$(mktemp -d "$project_parent/project-import.XXXXXXXX")
check=$(mktemp -d)
docker cp "${container}:${container_root}/." "$new_root/"
docker cp "${container}:${container_root}/." "$check/"
diff -qr --no-dereference -- "$check" "$new_root"
test -r "$new_root/project-wiki/INDEX.md"
printf '%s\n' "$new_root"
```

2回のコピーの一致と Wiki の内容・所有者を確認してから、この新しい実ルートを作業パスへ bind mount するコンテナを別名で作る。元ボリュームや元コンテナを残した状態で、使用するエージェントからの編集、ホストの実ファイル、必要なら Obsidian での表示を確認する。元の Wiki が別のネストしたマウントならそのマウントを別の空ディレクトリへ同様にコピーし、両方を比較してから新しい実ルートにまとめる。既存の Wiki や同名ファイルに上書きコピーしない。Git worktree の管理ファイルが別のルートを指す場合は、移動先で Git ルートを確認して作業ツリーとして開ける状態に整える。 [Docker cp](https://docs.docker.com/reference/cli/docker/container/cp/) · [Docker ボリューム](https://docs.docker.com/engine/storage/volumes/)

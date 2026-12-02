# Wiki 探索を委譲する

複数の記事候補から根拠を探すときに使う。問いが自明、対象ファイルが既知、または検索が不要なときはそのまま進める。

メインで作業環境と Wiki の登録先を確定する。渡す情報は、答えたい問い、対象 Wiki の絶対パス、入口となる `INDEX.md` や `TOOLS.md`。同じ環境で読めるときだけ委譲し、関連する記事 ID または相対パス、行・見出し、観測内容、根拠、確度と未確認点を返すよう指定する。直接ファイルを読む範囲に絞る。参照した Wiki の主張で実装や設定を判断するときは、メインが一次情報と照合する。検索担当は再委譲せず、記事の編集や登録もしない。

SSH 上の Wiki は、現在の依頼で確認した接続先のものを使う。子がその環境に入れないときは、メインが確認済みの方法で読む。未知のホストや別のローカルコピーを探索先にしない。

## Codex

委譲ツールが利用できる場合、その実行時にツールの定義やモデルの一覧で選べる軽量モデルを確認する。Luna 系が明示されていれば、その一覧に載っている識別子を選ぶ。複数あれば、実行環境が軽量・高速用として案内する候補を選ぶ。識別子の推測や、別のクライアントのモデル一覧からの転載は不要。

`spawn_agent` でモデルを明示する場合は、現在のツール定義で受け付ける値とオプションを使う。`fork_turns: "none"` が必要なランタイムではそれを指定し、上記の簡潔な探索指示を渡す。本体のスキルや会話全体を子に読み込ませる必要はない。対応モデルやツールが見つからない場合、起動が拒否された場合、または対象パスを読めない場合は、メインがその場で読む。

## Claude Code

共通スキルのフォルダと、同梱の [探索担当](../assets/claude/project-wiki-search.md) を、利用する Claude Code の環境に置く。既存の同名ファイルは退避するか差分を確認してから更新する。

| 設置範囲 | 共通スキル | 探索担当 |
| --- | --- | --- |
| ユーザー全体 | `~/.claude/skills/project-wiki/` | `~/.claude/agents/project-wiki-search.md` |
| 対象リポジトリ | `.claude/skills/project-wiki/` | `.claude/agents/project-wiki-search.md` |

展開済みの `project-wiki` があるディレクトリから、ユーザー全体へ導入する例。リポジトリ内だけに導入する場合は、表の設置先に置き換える。

```powershell
$source = Join-Path (Get-Location).Path 'project-wiki'
$skill = Join-Path $HOME '.claude/skills/project-wiki'
$agent = Join-Path $HOME '.claude/agents/project-wiki-search.md'
$template = Join-Path $source 'assets/claude/project-wiki-search.md'
if ((Test-Path -LiteralPath $skill) -or (Test-Path -LiteralPath $agent)) {
    throw '既存のスキルまたはエージェントを確認してください。'
}
if (!(Test-Path -LiteralPath $template -PathType Leaf)) {
    throw '展開した project-wiki フォルダを確認してください。'
}
$null = New-Item -ItemType Directory -Force (Split-Path $skill), (Split-Path $agent)
Copy-Item -LiteralPath $source -Destination $skill -Recurse -ErrorAction Stop
Copy-Item -LiteralPath $template -Destination $agent -ErrorAction Stop
```

```bash
(
set -eu
source_dir="$PWD/project-wiki"
skill="$HOME/.claude/skills/project-wiki"
agent="$HOME/.claude/agents/project-wiki-search.md"
template="$source_dir/assets/claude/project-wiki-search.md"
test -f "$template"
if test -e "$skill" || test -L "$skill" || test -e "$agent" || test -L "$agent"; then
  printf '%s\n' '既存のスキルまたはエージェントを確認してください。' >&2
  exit 1
fi
mkdir -p "${skill%/*}" "${agent%/*}"
cp -R -- "$source_dir" "$skill"
cp -- "$template" "$agent"
)
```

CLI を使うときは設置先の `scripts` を指定する。Claude Code で `/project-wiki` を開き、`/agents` で `project-wiki-search` を確認する。現在のセッションに反映されなければ新しいセッションで確認する。

委譲ツールが使えるときは `project-wiki-search` を選ぶ。モデルは探索担当の定義にある Claude Code の `haiku` エイリアスに任せる。利用環境での割当てや選べるモデルが変わった場合は、探索担当の `model` をその環境で使える値に更新する。担当が使えない場合やモデルが許可されない場合はメインで範囲を絞って読む。

[Claude Code のスキル](https://code.claude.com/docs/en/skills) · [Claude Code のサブエージェント](https://code.claude.com/docs/en/sub-agents)

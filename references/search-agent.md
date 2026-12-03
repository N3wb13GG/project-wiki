# Wiki 探索を委譲する

Wiki から候補・根拠・答えを探す依頼は、質問の長さや対象件数を問わず探索役へ渡す。入口のパスが既知でも、その中で答えを探す作業は委譲する。探索結果が届いた後の根拠の照合や、場所も変更内容も確定したファイルの編集は親が担当する。

メインで作業環境と Wiki の登録先を確定する。[共通の検索手順](search-protocol.md)に沿って、答えたい問いか短い検索依頼、確認済みのプロジェクトの絶対パス、必要な場合は対象 Wiki の絶対パス、入口となる `INDEX.md` や `TOOLS.md` を渡す。同じ環境で読めるときだけ委譲する。短い検索依頼には共通の検索手順の形式で、1行に1件を返す。自然文の調査を依頼する場合は、関連する記事 ID または相対パス、行・見出し、根拠と未確認点を返すよう指定する。直接ファイルを読む範囲に絞る。参照した Wiki の主張で実装や設定を判断するときは、メインが一次情報と照合する。検索担当は再委譲せず、記事の編集や登録もしない。

「このコードはどこ？」は自然文でも短い場所検索として委譲する。親は元の問いと返答形式（実装箇所なら `相対パス:行`）を指定する。呼び出し経路や画面側までたどるのは、その関係も聞かれたときに限る。探索役は途中報告を送らず、確認できた結果を最後に1回返す。

SSH 上の Wiki は、現在の依頼で確認した接続先のものを使う。子がその環境に入れないときは、メインが確認済みの方法で読む。未知のホストや別のローカルコピーを探索先にしない。

## 探索役・実行役のモデル選定

対象環境にアクセスでき、依頼を処理できる候補を現在のツール定義で確認する。短い探索や定型操作には、高速かつ低コストと明記された軽量モデルを第一候補にする。同じ系列にこの条件を満たす世代が複数あれば、その系列で利用できる最新世代を選ぶ。該当候補がないときは、短い作業向けの高速な候補を使う。

## Codex

委譲ツールが利用できる場合は、上の基準で選んだモデルを指定する。実行環境に速さの目安や探索向けの案内がなければ、メインで必要な箇所を読む。

`spawn_agent` でモデルを明示する場合は、現在のツール定義で受け付ける値とオプションを使う。`fork_turns: "none"` が必要なランタイムではそれを指定し、上記の簡潔な探索指示を渡す。短い探索では、選んだモデルとともに `reasoning_effort: "low"` を起動引数に明示する。本体のスキルや会話全体を子に読み込ませる必要はない。対応モデルやツールが見つからない場合、起動が拒否された場合、または対象パスを読めない場合は、メインがその場で読む。

## Claude Code

共通スキルのフォルダを、利用する Claude Code の環境に置く。導入時に上の基準でモデルを選び、その識別子を環境変数 `PROJECT_WIKI_SEARCH_MODEL` に指定する。同梱の [探索テンプレート](../assets/claude/project-wiki-search.md) にこの値を加え、ローカルの探索担当を作る。既に探索担当がある場合はその設定を使う。モデルを選べない場合は共通スキルだけを設置し、メインで探索する。

| 設置範囲 | 共通スキル | 探索担当 |
| --- | --- | --- |
| ユーザー全体 | `~/.claude/skills/project-wiki/` | `~/.claude/agents/project-wiki-search.md` |
| 対象リポジトリ | `.claude/skills/project-wiki/` | `.claude/agents/project-wiki-search.md` |

展開済みの `project-wiki` があるディレクトリから、ユーザー全体へ導入する例。先に `PROJECT_WIKI_SEARCH_MODEL` を設定する。リポジトリ内だけに導入する場合は、表の設置先に置き換える。

```powershell
$source = Join-Path (Get-Location).Path 'project-wiki'
$skill = Join-Path $HOME '.claude/skills/project-wiki'
$agent = Join-Path $HOME '.claude/agents/project-wiki-search.md'
$template = Join-Path $source 'assets/claude/project-wiki-search.md'
$model = $env:PROJECT_WIKI_SEARCH_MODEL
if ($model -cnotmatch '\A[A-Za-z0-9][A-Za-z0-9._:/@-]*\z') {
    throw 'PROJECT_WIKI_SEARCH_MODEL に利用するモデル識別子を設定してください。'
}
if ((Test-Path -LiteralPath $skill) -or (Test-Path -LiteralPath $agent)) {
    throw '既存のスキルまたはエージェントを確認してください。'
}
if (!(Test-Path -LiteralPath $template -PathType Leaf)) {
    throw '展開した project-wiki フォルダを確認してください。'
}
$null = New-Item -ItemType Directory -Force (Split-Path $skill), (Split-Path $agent)
Copy-Item -LiteralPath $source -Destination $skill -Recurse -ErrorAction Stop
$profile = (Get-Content -LiteralPath $template -Encoding UTF8 -Raw) -replace '\A---\r?\n', "---`nmodel: '$model'`n"
$stream = [IO.File]::Open($agent, [IO.FileMode]::CreateNew)
$writer = [IO.StreamWriter]::new($stream)
try { $writer.Write($profile) } finally { $writer.Dispose() }
```

```bash
(
set -eu
source_dir="$PWD/project-wiki"
skill="$HOME/.claude/skills/project-wiki"
agent="$HOME/.claude/agents/project-wiki-search.md"
template="$source_dir/assets/claude/project-wiki-search.md"
export LC_ALL=C
model="${PROJECT_WIKI_SEARCH_MODEL:-}"
case "$model" in
  ''|[!A-Za-z0-9]*|*[!A-Za-z0-9._:/@-]*)
    printf '%s\n' 'PROJECT_WIKI_SEARCH_MODEL に利用するモデル識別子を設定してください。' >&2
    exit 1
    ;;
esac
test -f "$template"
if test -e "$skill" || test -L "$skill" || test -e "$agent" || test -L "$agent"; then
  printf '%s\n' '既存のスキルまたはエージェントを確認してください。' >&2
  exit 1
fi
mkdir -p "${skill%/*}" "${agent%/*}"
cp -R -- "$source_dir" "$skill"
set -C
{ printf -- "---\nmodel: '%s'\n" "$model"; tail -n +2 -- "$template"; } > "$agent"
)
```

CLI を使うときは設置先の `scripts` を指定する。Claude Code で `/project-wiki` を開き、`/agents` で `project-wiki-search` を確認する。現在のセッションに反映されなければ新しいセッションで確認する。

委譲ツールが使えるときは、実行時にモデルを再指定せず `project-wiki-search` を選ぶ。使用モデルを変える場合はローカルの探索担当の `model` を更新する。担当が使えない場合やモデルが許可されない場合はメインで範囲を絞って読む。

[Claude Code のスキル](https://code.claude.com/docs/en/skills) · [Claude Code のサブエージェント](https://code.claude.com/docs/en/sub-agents)

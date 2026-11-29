# 初回のセッションフック設定

新しい環境でこのスキルを初めて使ったときは、軽い開発依頼でも、記事を扱う判断より先に設定状況を調べる。下のパスはこのスキルのフォルダを基準にする。Arch は `python3 upstream/hooks/setup.py status`、Windows は `py -3 upstream/hooks/setup.py status`。スキルのフォルダ以外で実行するときはスクリプトの絶対パスを渡す。

- `ready` は Codex が6件すべてを有効・信頼済みとして報告した状態。既存の LLM Wiki プラグインが提供する同等のフックも認識する。
- `unconfigured` または `partial` で `action: offer` の場合は、同じコマンドの末尾を `prompt` に替える。`action: ask` のときに一度だけ「この環境の Codex で、会話の開始・入力・ツール実行・圧縮前後・応答終了の6タイミングに Wiki のセッション記録を設定しますか？」と聞く。一部設定済みの場合は `missing` にあるものだけを補うことを伝える。
- 明示的に「はい」と答えたときだけ `allow` を実行する。「いいえ」は `decline`。未回答の `pending` は保留のままにし、通常の作業を続ける。同じ質問を繰り返さない。後日ユーザーが設定したいと言えば `allow` を使える。
- `action: retry` は同じ環境で許可済み。失敗した登録を再開するときに `retry` を実行する。`review_trust` の場合、Codex 内の `/hooks` で対象を確認して信頼すると実行が始まる。信頼と記事編集の判断は独立している。`disabled`、`capture_disabled`、`repair_required`、`unavailable` の場合は原因を示し、既存の設定を維持する。勝手に有効化したり同じフックを追加したりしない。
- 選択は端末ごとに `$CODEX_HOME/project-wiki/setup-*.json` へ保存する。Windows と Linux の保管庫やプロジェクトに選択を引き継ぐ必要はない。設定したフックが記録するのはセッション情報。記事化は親スキルの根拠確認と編集ルールに従う。


既存プラグインが別の保管庫を使う場合は `plugin_uses_different_hub` と表示する。同じセッションに二重登録しないよう、両方の保存先を確認する。

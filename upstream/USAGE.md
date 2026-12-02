# LLM Wiki 補助ツール

プラグイン版 1.0.0 の補助機能を単独スキルに同梱。出典は nvk/llm-wiki（MIT、同梱 LICENSE）。
日常の操作は現在の Windows または Linux の Wiki ハブで行う。下のコマンド例は Linux 向け。Windows の PowerShell では `py -3 (Join-Path $HOME ".codex/skills/project-wiki/upstream/hooks/llm_wiki_session.py") --help` でセッション補助の使い方を確認できる。日常の記事作成、6分類、索引・早見表の更新には親スキルの手順を使う。

- セッション記録と再開は `python3 ~/.codex/skills/project-wiki/upstream/hooks/llm_wiki_session.py --help` を起点とする。6種類のユーザーフックは同じスクリプトを使う。記録場所は `~/.project-wiki/.sessions/`。会話や実行結果の全文を記事へ流し込まない。
- 資料の取り込み、調査、一覧管理、データセットやアーカイブの詳細は `references/` の該当文書を参照する。旧版の3分類や記事承認手順に関しては、現在の親スキルの分類・自動編集方針を適用する。
- 旧形式プロジェクトの専用 CLI は `python3 ~/.codex/skills/project-wiki/upstream/bin/llm-wiki --help` で確認できる。旧スキーマ専用の修復・移行コマンドは統合版の記事・索引生成には使用しない。

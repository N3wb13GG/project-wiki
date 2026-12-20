# schema

`wiki schema <登録名>` でプロジェクト固有の記録ルールを読む。作成・更新時は本文を UTF-8 Markdown にして `wiki schema <登録名> --input <ファイル>` に渡す。標準入力は `--input -`。日付は CLI が設定し、[retract](retract.md) と同じ形式で検出できた認証情報を保存前に伏せる。入力に秘密値を含めない。共通ルールは各プロジェクトに複製しない。

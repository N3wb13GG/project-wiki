# CLI の呼び方

スキル設置先の scripts/wiki.py にコマンドと引数を渡す。登録済みプロジェクト内では登録名を省略できる。環境ごとの wiki 関数は次の通り。

```bash
wiki() { python3 -B "$skill_dir/scripts/wiki.py" "$@"; }
```

```powershell
function wiki { py -3 -B (Join-Path $skillDir "scripts/wiki.py") @args }
```

引数は `wiki <コマンド> --help` で確認する。

[関連検索・鮮度・担当・引き継ぎ・保守・効果測定](insights.md)

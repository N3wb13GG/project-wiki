# CLI の呼び方

スキル設置先の `scripts/wiki.py` にコマンドと引数を渡す。次の例の `skill_dir` または `skillDir` に、使用するスキルの絶対パスを設定する。

```bash
wiki() { python3 -B "$skill_dir/scripts/wiki.py" "$@"; }
```

```powershell
function wiki { py -3 -B (Join-Path $skillDir "scripts/wiki.py") @args }
```

## 対象の指定

- 現在地の照合は `wiki where`。登録済みなら `wiki list`、`wiki get <記事ID>`、`wiki put <記事ID> --input -` は現在地の Wiki を使う。別のトピックを指定する場合はコマンドの直後に登録名を置く。
- `wiki tools "用途"` と拡張コマンドは `--topic <登録名>` で対象を指定する。
- 1件の再生成と検査には `wiki index <登録名>` と `wiki lint <登録名>` を使う。登録名を省略すると全登録先が対象になり、`index` は統合索引も書き換える。
- 検証では一時プロジェクトで `wiki --vault <一時ハブの絶対パス> ensure` を実行し、以後もサブコマンドの前に同じ `--vault` を付ける。プロジェクトの記事は作業ルート内に作られるので、ハブと作業ルートの両方を実データから分離する。

引数は `wiki <コマンド> --help` で確認する。

[関連検索・鮮度・担当・引き継ぎ・保守・効果測定](insights.md)

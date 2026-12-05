# export-html

登録済みプロジェクト内で `wiki export-html` を実行すると、全記事を単一の HTML に書き出し、保存先を表示する。別の場所からは登録名を指定する。

```text
wiki export-html <登録名>
wiki export-html <登録名> <記事ID> [記事ID ...] --output <保存先.html>
```

既定の保存先は対象 Wiki の `exports/YYYY-MM-DD/`。毎回新しいファイルを作成する。`--output` で指定したファイルが既に存在する場合はエラーになる。

# wiki tools

`wiki tools "用途" [--topic 登録名] [--limit 件数] [--with-article]` は active なツール記事を検索する。用途・タイトルの完全一致を先頭に、用途・条件・実行例・環境・タイトル・タグに空白区切りの全語がそろう候補を返す。全語一致が0件なら、用途またはタイトルに一部の語を含む候補を、一致語数の多い順に返す。既定は5件。

応答には where と同じ topic・cwd・project_root・wiki・archived が含まれる。登録ルートは project_root、実行場所は記事の example で確認する。使える候補がなければ対象 Wiki の TOOLS.md で記事を探す。

`--with-article` は用途候補の総数が1件のときだけ、`wiki get` と同じ記事を応答の `article` に含める。判定には `--limit` 適用前の件数を使う。候補と記事の `freshness` は同じ基準で判定する。変更あり・未確認なら実行前に現行の手順を確認する。親への報告形式は [tools役の手順](../../assets/claude/project-wiki-tools.md) に従う。

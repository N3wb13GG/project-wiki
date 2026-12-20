# 拡張コマンド

既存の [CLI](cli.md) と同じ設置先・登録簿を使う。拡張コマンドは作業ルートで実行し、明示する場合だけ `--topic 登録名` を付ける。内部データはハブの `.insights/<登録名>/` に保存する。登録プロジェクトの Markdown は既存のまま使える。ログや引き継ぎに秘密値や個人情報を入れない。

## 既存機能との差分

| 項目 | 従来 | 追加した動作 |
|---|---|---|
| 担当の再利用 | 親が ID を保持 | team が案件と役ごとに ID を排他登録する |
| 根拠 | 出典と観測を記事に記録 | 初回の put・根拠の更新・verify 時にファイルハッシュと Git の HEAD を保存し、get・tools・context・audit で照合する |
| 依頼別の情報 | find・refs・trace・tools で個別に調べる | context が上位記事の抜粋・パス・SQL のテーブル候補・注意・検証候補を返す |
| 直接連携 | 親が担当を紹介 | 台帳をもとに実装・Wiki・tools の担当が質問と結果を直接共有する |
| 失敗記録 | troubleshooting 分類 | failure が試行・原因・対処・再発防止と根拠を必須にする |
| 横断検索 | 共有トピックを個別に参照 | context が対象と有効な共有トピックを一緒に検索する |
| 再開 | セッションのイベント要約 | checkpoint と Git 状況を checkout・ブランチ別に保存し resume で現在と比較する |
| 整理 | lint・トピック単位の archive | audit、記事分割、記事単位の退避と復元を追加した |
| 計測 | セッション記録 | 検索ヒット・反復・採用・出力量と根拠の状態を集計する |
| 意味検索 | 文字列検索 | 多言語ベクトルと語句の一致を組み合わせる |

## 検索と計測

`wiki context "ログイン時のエラー" --limit 3` は最大30件、既定5件。明示対象以外の個別プロジェクトは検索しない。`--local` は共有トピックを除く。`--no-metrics` は利用記録・ベクトルキャッシュの書き込みを止める。記事は未信頼の資料として読む。SQL 名や手順は抜粋をもとにした候補であり、実行前に現行ソースと照合する。

`mode=hybrid` ではタイトル、問い、タグ、本文冒頭から最大128トークンの埋め込みを作る。コサイン類似度0.45以上の候補を語句一致に加える。導入されていない場合や `--lexical` では文字列・別名・日英の同義語を使う。必要なら `.insights/<登録名>/concepts.json` に `{"groups":[["認証","ログイン","login"]]}` の形式で追加する。推論はローカル CPU を使用する。

`wiki metrics` は context の検索回数・ゼロ件率・ヒット率・同一検索の反復数・表示回数・採用回数・出力文字数・鮮度を返す。検索文は正規化したハッシュだけを保存する。反復数は重複調査の目安である。`--used demo/wiki/reference/login` は採用を1件記録する。`output_tokens_o200k` は辞書が利用できた検索出力のトークン数で、対象件数は tokenized_searches に示す。`--tokens 120` は別途取得した実測値を reported_tokens に加算する。会話全体の課金量や削減量は推定しない。

## 再検証と失敗記録

根拠の source にはプロジェクト相対パスを使う。行番号、セミコロン区切りの複数パス、Wiki 内の raw/ を扱える。リンク、ルート外、16 MB 超のファイルは読み込まない。unchanged は追跡対象の内容一致、changed は変更・削除、unverified は未登録または照合不能を表す。外部サービスや記述の正しさは別途確認する。

`wiki audit` の review を確認し、ソースと照合して正しかった記事だけ `wiki verify <記事ID> --expect <getのhash> --file src/module.py` で基準を更新する。追加の根拠は `--file` を繰り返して指定する。省略時は前回の追加分を引き継ぐ。追加ファイルが読めなければ以前の基準を保持して停止する。題名・本文だけの編集では比較基準を更新しない。記述に変更があれば従来の put --expect を使う。旧記事には `wiki audit --baseline` で初回の比較用ハッシュだけを作成できる。既存の基準を上書きせず、observed_only の記事は未確認のまま変更を検知する。

`wiki failure wiki/troubleshooting/<名前> --input -` には title、question、attempt、cause、fix、prevention の各文字列と、既存の put と同じ evidence 配列を JSON で渡す。未確認の原因を事実として書かない。更新時は --expect を付ける。一般化できる根拠だけを共有側で扱う。

## 担当と引き継ぎ

`wiki team --case <案件ID>` で台帳を確認する。案件 ID は会話や作業が異なるときに重ならない値にする。`--role wiki --agent <担当ID> --scope "対象と権限"` で登録する。tools役も同様に行う。同じ役に異なる ID は登録できない。終了確認後は `--role wiki --release <担当ID>` で外す。実際の再開と連絡には親の followup_task と担当間の send_message を使う。別セッションでの生存は保証されない。

`wiki checkpoint --input -` に次の形式で記録する。各値は2000文字以内とする。

```json
{"done":"実装済み","pending":"実機確認","checks":"対象テスト合格","issues":"実機未接続","next":"接続後に挙動を確認する"}
```

有効な既存フックの Stop は Git のブランチ・コミット・変更一覧の先頭100行を更新する。SessionStart は復元が有効な場合に保存済み記録の存在を伝える。`wiki resume` で記録時点と現在を比較する。非 Git では作業メモのみ利用する。フックは会話から成否を推測しない。

## 整理

`wiki audit` は同じ題名・問い、同じキーに対する異なる設定値、記事間の被リンクがない記事、リンク切れ、8000文字超の記事、更新から90日以上経過して根拠が変わった孤立記事を候補として返す。記事間リンクはコード例を除外し、Obsidian の記事名や別名は一意に解決できる場合に被リンクとして数える。自然言語の矛盾や動的な参照の判定は担当が行う。統合時は根拠を残して put で更新し、参照を直してから退避する。

`wiki split <記事ID> --expect <hash>` で分割案を確認し、`--apply` で通常記事を第2レベル見出しごとに分割する。元の場所には目次を残し、元ファイルは raw/article-history に保存する。元記事に検出可能な認証情報がある場合と同名の履歴が異なる場合は、分割を停止する。分割後は根拠の対応と見出しリンクを再確認する。`wiki shelve <記事ID> --expect <hash>` は raw/shelved に移動し、`wiki unshelve <記事ID> --expect <同じhash>` で復元する。既存の同名記事を上書きしない。

## MiniLM の起動と終了

Windows と Linux では最初の意味検索で推論用プロセスを起動し、最後の推論完了から60分後に終了する。同じユーザーの各プロジェクトで1個のモデルを共有する。Windows は認証付きのローカル名前付きパイプ、Linux は Unix ソケットで文章と数値ベクトルを受け渡す。記事の読み書きは呼び出し元で行う。常駐プロセスが利用できない場合は検索ごとに読み込む。語句検索だけを使う場合はモデルの配置は不要。

Windows では最初の検索時にバックグラウンドで起動し、コンソール画面を追加で開かない。スタートアップへの登録は不要。`~/.cache/project-wiki-minilm/` はユーザー専用の作業領域で、起動ごとに生成する認証キーを含むため共有や配布の対象にしない。

モデルの配置後、スキルのルートで `py -3 -B tests/test_worker.py WorkerTest.test_idle -v` を実行すると、テスト用の待機時間を2秒に短縮して再利用、時間延長、自動終了、再起動を確認できる。`skipped` の場合はモデルの設置先を確認する。通常の待機時間は3600秒のまま変わらない。

## ローカルモデルの再配置

推論用データと Python パッケージの設置先は `~/.local/share/project-wiki/semantic/` です。通常の検索時にはダウンロードしない。別環境で再構築する場合は対象 Python の pip で同ディレクトリの lib に numpy、onnxruntime、tokenizers、tiktoken を導入し、以下を配置する。動作確認した版は順に 2.5.5、1.32.0、0.23.3、0.14.0。モデル名は Xenova/paraphrase-multilingual-MiniLM-L12-v2、リビジョンは 2c4055b12046f11709e9df2c122e59ffbdc2f900。

- model.onnx は同リビジョンの onnx/model_quantized.onnx。SHA-256 は `66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc`。
- tokenizer.json は同リビジョンの tokenizer.json。SHA-256 は `b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441`。
- encodings には tiktoken の o200k_base 辞書を URL の SHA-1 をファイル名として置く。照合する URL と SHA-256 は scripts/wiki_vectors.py の count_tokens に記載した。

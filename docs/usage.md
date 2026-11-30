# ZizAI Python最小基盤

## 初回セットアップ

[環境構築Notebook](../examples/setup-zizai.ipynb)を開き、冒頭のPowerShell手順で先に `.venv` を作成して `ipykernel` を導入します。Notebook右上で `.venv\Scripts\python.exe` をカーネルに選び、0と①を実行します。

「使うコネクタを選ぶ」のコードセルを実行します。チェックボックスが表示されたら使うものにチェックを入れます。入力が求められたら `csv,excel` のように入力します。②で選んだコネクタの追加ライブラリをインストールし、③で同じPython環境に登録します。カーネルを再起動して0と④を実行すると、フォームに登録済みのコネクタが表示されます。選択を変えるときは「使うコネクタを選ぶ」から③まで再実行します。すでに入っているライブラリはそのまま利用できます。

②の導入成功後、ZizAIルート直下のビルド作業フォルダーと確認できた `build/` を削除します。保持したい場合は、0で `clean_build = False` にします。

セットアップ手順⑤でスニペットを登録できます。カーネルを起動・再起動したら `@ziz_load` で読み込み、フォームを開くときに `@ziz_form` を使います。

## NotebookをPythonファイルに書き出す

VS Codeで対象のNotebookを保存し、そのNotebookのセルで `%export` を実行します。カーネルを起動した直後は、いつもどおり `%load_ext ziz.forms` を一度実行します。

```ipython
%export
```

たとえば `売上分析.ipynb` なら、同じフォルダーに `売上分析.py` が作られます。マジックコマンドを含むセルは丸ごと除外し、残ったPythonコードをNotebookの順序で書き出します。出力先と同名のファイルがある場合はエラーになります。標準Pythonで実行できない記法が残っている場合は、該当するセル番号を表示します。

<a id="connector-magics"></a>
## コネクタ別に開く・SQLを実行する

カーネルを起動したら `@ziz_load` の `%load_ext ziz.forms` を1回実行します。

| スニペット | マジック | 動作 |
| --- | --- | --- |
| `@bq` | `%bq` | BigQueryを選択したフォームを開く |
| `@duck` | `%duck` | DuckDBを選択したフォームを開く |
| `@csv` | `%csv` | CSVを選択したフォームを開く |
| `@excel` | `%excel` | Excelを選択したフォームを開く |

BigQueryとDuckDBでSQLを実行するときは、フォーム用スニペットで入った `%bq` または `%duck` に `%` を1つ足して、`%%bq` または `%%duck` にします。SQLはその次の行に書きます。

BigQueryには追加ライブラリ `bigquery` と既存のApplication Default Credentials、DuckDBには `duckdb` と既存のDBファイルが必要です。SQLの前にPythonセルで接続先を指定します。

```python
zizai_bq_project = "YOUR_GCP_PROJECT"
zizai_duck_db = "C:/data/local.duckdb"
```

BigQueryでセルに結果を表示する例です。

```sql
%%bq
SELECT 1 AS value
```

DuckDBで結果を `df` に代入する例です。接続先の既存DB内で実行します。

```sql
%%duck > df
SELECT 1 AS value
```

両方のSQLマジックで `> result.csv` または `> result.xlsx` を指定すると、新規ファイルに保存します。相対パスはカーネルの作業フォルダーから解決します。空白を含むパスは `> "sales result.xlsx"` のように指定できます。`.xlsx` の出力には `excel` の追加ライブラリが必要です。

フォームの「SQL実行（直接入力）」では、接続先、SQL本文、出力先を入力して「コード生成」を押します。生成結果をPythonセルの先頭から貼り付けて実行します。接続先はBigQueryの `--project-id` またはDuckDBの `--db-file` に入り、出力先は `>` の後に入ります。出力先を空欄にするとセルに結果を表示します。

```sql
%%bq --project-id "YOUR_GCP_PROJECT" > result
SELECT 1 AS value
```

SQL本文に値を差し込む場合は、`%%bq` と `%%duck` の先頭行に `--param:名前=値` を指定し、本文に `{名前}` と書きます。`--param` は複数指定できます。Pythonセルで `start_date = "2026-11-01"` を定義してから、次のように使えます。

```sql
%%bq --param:店舗="東京 本店" --param:開始日=$start_date --param:件数=10 > df
SELECT '{店舗}' AS store, DATE '{開始日}' AS start_date
LIMIT {件数}
```

`$start_date` は現在のNotebookのPython変数を文字列に変換します。空白を含む値や `$` で始まる文字列を直接渡すときは、引数を二重引用符で囲みます。値はSQLにそのまま差し込むため、文字列を囲むシングルクォートなどはSQL本文に書き、信頼できる値を使ってください。

`%%bq`、`%%duck`、`%%vec` の引数は、行末に `\` を置いて次の行に続けられます。最後の引数行に `\` は付けず、その次の行からSQLや検索文を書きます。

```sql
%%bq --project-id "YOUR_GCP_PROJECT" \
  --param:開始日=$start_date \
  > df
SELECT DATE '{開始日}' AS start_date
```

### SQLファイルを並行実行する

フォームでは、BigQueryまたはDuckDBの **SQL実行（ファイル）** を選びます。**参照…** でSQLファイルをまとめて選ぶか、ファイルの絶対パスを１行に１件ずつ入力します。**同時実行数** の初期値は３です。選んだ文字コードは全ファイルに適用され、BigQueryでは出力スキーマも適用されます。生成したコードを実行すると、１ファイルならDataFrame、複数ならファイルのパスをキーとするDataFrameの辞書を得られます。

SQLファイルを実行するときは、`%bq` / `%duck` の後にファイル名やパスを並べます。空白を含むパスは引用符で囲みます。同時実行数は既定で最大３件で、`--max-threads` で変更できます。行末の `\` で次の行に引数を続けられます。

```python
%bq 01_売上.sql \
    02_在庫.sql \
    03_配送.sql \
    > results
```

```python
%duck "集計 A.sql" "集計 B.sql" --max-threads 2 > results
```

SQLファイルはUTF-8で読み込み、相対パスはカーネルの作業フォルダーが基準です。`--param:名前=値` はすべてのファイルに適用できます。接続先はNotebookの `zizai_bq_project` / `zizai_duck_db`、または既存の `--project-id` / `--db-file` で指定します。

複数ファイルの結果は、指定したパスをキーとするDataFrameの辞書です。たとえば `results["01_売上.sql"]` で取り出せます。ファイルを１つ指定した場合はDataFrameを返し、`> ファイル名.csv` / `> ファイル名.xlsx` も使えます。

並行実行には、互いの完了を待つ必要がないSQLを指定します。DuckDBで同じ行やテーブルに更新が重なる場合は、`--max-threads 1` で指定順に実行できます。SQL実行中のエラーにはファイル名が表示されます。各ファイルのSQLは独立して実行されるため、他のファイルで完了したDB更新はそのまま残ります。

CSVとExcelのフォーム表示は `%csv` と `%excel` で行えます。`%%` で書く場合は、IPythonのセルマジックに必要な本文として次の行にコメントを置きます。

<a id="gcs-connector"></a>
## GCSでファイルをアップロード・ダウンロードする

セットアップNotebookで `gcs` を選び、②でライブラリを導入して③で登録します。カーネルを再起動し、`%load_ext ziz.forms` と `%form` を順に実行して、**GCS → ファイルをアップロード**を選びます。

1. **アップロードするファイル**でローカルのファイルを1つ選びます。
2. **バケット名**に、作成済みのバケットの名前を入力します。たとえば `gs://team-archive` の場合は `team-archive` です。
3. **保存先オブジェクト名**に `reports/売上.csv` のように入力します。空欄の場合は、元のファイル名でバケットの直下に保存します。
4. 「コード生成」を押し、生成されたコードをPythonセルで実行します。返り値のDataFrameには `gs_uri`、バケット名、オブジェクト名、サイズ、世代番号が入ります。

認証には既存の[Application Default Credentials](https://cloud.google.com/docs/authentication/provide-credentials-adc)を使います。送信先でオブジェクトの作成権限が必要です。送信先に同名のオブジェクトがある場合はエラーになります。

GCSから受け取るときは、**GCS → ファイルをダウンロード**を選びます。**バケット名**と **ダウンロードするオブジェクト名**（例 `reports/売上.csv`）、**保存先フォルダー**を指定します。**保存ファイル名**を空欄にすると、この例では保存先フォルダーの直下に `売上.csv` として保存します。実行するアカウントには対象オブジェクトの読み取り権限が必要です。同名のローカルファイルがある場合はエラーになり、ダウンロードが中断された場合も部分ファイルは保存されません。結果のDataFrameには `gs_uri` と `file_path` などが入ります。

### Notebookから %gcs を使う

`%load_ext ziz.forms` を実行したあと、`%gcs` だけでGCSフォームを開けます。直接転送する場合はGCS URIを先に書き、`<` でアップロード、`>` でダウンロードします。

```ipython
%gcs "gs://team-archive/reports/売上.csv" < "C:/出力/売上.csv"
%gcs "gs://team-archive/reports/売上.csv" > "C:/受信/今月の売上.csv"
```

ローカルファイルはファイル名まで指定します。Pythonセルで文字列や `pathlib.Path` を定義して、`$変数名` で参照できます。変数に入れたパスに空白があっても引用符は不要です。結果はセルにDataFrameで表示します。

```ipython
from pathlib import Path

uploadfile = Path("C:/出力/売上.csv")
downloadfile = "C:/受信/今月の売上.csv"
%gcs "gs://team-archive/reports/売上.csv" < $uploadfile
%gcs "gs://team-archive/reports/売上.csv" > $downloadfile
```

<a id="slides-connector"></a>
## MarkdownをPPTXへ変換

Notebookで `%ziz_form` を開き、**スライド → MarkdownをPPTXに変換** を選びます。「直接入力」でMarkdown本文を貼るか、「ファイル指定」で `.md` を選びます。保存先とPPTXファイル名を指定し、生成したPythonコードをセルで実行すると編集可能なPPTXを新規作成します。

### 配置と初期設定

スライドコネクタは、変換エンジンと組み込みCSSを含む [connectors/slides/](../connectors/slides/) 全体を使います。共通フォルダーに新しく置いた場合は、既存のセットアップでコネクタ共通フォルダーを登録してカーネルを再起動します。

### CSSのパス

| 指定 | 読み込むCSS |
| --- | --- |
| CSS欄が空欄（直接入力） | [connectors/slides/zizai_slides/assets/slide.css](../connectors/slides/zizai_slides/assets/slide.css) |
| CSS欄が空欄（ファイル指定） | `report.md` の隣の `report.css` があれば使用し、なければ組み込みCSSを使用 |
| 自作CSSを指定 | [connectors/slides/config/custom.example.css](../connectors/slides/config/custom.example.css) を別名でコピーして編集し、その絶対パスをCSS欄に指定 |

フォームには実際の既定CSSとひな形のパスが表示されます。相対画像パスの基準は、ファイル指定ではMarkdownのフォルダー、直接入力ではカーネルの作業フォルダーです。上流の版とライセンスは [references/](../connectors/slides/references/) を参照してください。

### スライドに図や表を入れる

図・表の記法を使う場合は、上流の [Zizai Diagrams v0.7.0](https://github.com/tomohiro-ono-works/marp-css-design/tree/1517d94cdba45b6acab52466f00b2eaf2b7290a6/zizai-diagrams) をNotebookと同じPython環境に導入します。上流をローカルに取得済みの場合は、その `zizai-diagrams` フォルダーを `python -m pip install` に指定します。通常のMarkdownは組み込みエンジンで変換できます。

スライドのMarkdownに、図を参照する行や表を記述します。

```markdown
# 進捗報告

:::: graph src="process.md" height=320px

---

# 進捗一覧

::: table standard
| 項目 | 状態 |
| --- | --- |
| データ集計 {icon=gcp.bigquery} | 完了 |
:::
```

`process.md` にはスイムレーン、BPMN、ガントチャートなどの図を１つ記述します。参照先は入力Markdownのフォルダー内に置きます。直接入力の場合はカーネルの作業フォルダーが基準です。フォームのCSS欄、またはMarkdownと同名のCSSで図や表の見た目も設定できます。図と表はPowerPointで個別に編集できる図形やテキストになり、図の矢印はコネクタになります。 [記法とサンプル](https://github.com/tomohiro-ono-works/marp-css-design/tree/1517d94cdba45b6acab52466f00b2eaf2b7290a6/zizai-diagrams/examples)

独自のSVGアイコンを使う場合は、PNG互換画像の生成に CairoSVG と Cairo が必要です。組み込みアイコンは図示パッケージに含まれています。

### PPTXの文字と画像を取得する

セットアップNotebookで **スライド** を選ぶと、読み込みと画像配置に必要な依存ライブラリも入ります。フォームで **PPTXから文字・画像を読み込む** を選び、元の `.pptx` を指定します。

- `text_df` にスライド番号、図形名、タイトル・見出しなどの種類、本文が入ります。PowerPointの表はセルごとに行番号と列番号も取得します。
- `images_df` に配置ごとの画像データ、スライド番号、位置、サイズ、回転、トリミングが入ります。**画像ファイルの保存先** を選ぶと、同じ画像を１ファイルにまとめて保存し、パスを `image_path` に記録します。画像の配置ごとの行は残ります。

**画像をPPTXに配置する** で `images_df` を選ぶと、元と同じ枚数・サイズの新しいPPTXに画像を配置します。グループ化した画像の位置も保存します。位置とサイズの列はEMU単位です（1 cmは360,000 EMU）。

読み込み対象はスライド上の文字、PowerPointの表、埋め込み画像です。画像内の文字にはOCRが必要です。SVGが互換画像付きで保存されている場合は、互換画像を取得します。新しいPPTXへの再配置は画像が対象で、取得した文字はDataFrameから利用できます。

## Windowsのファイル操作（TASK-027）

Notebookのカーネルに `[forms,windows]` 付きのwheelを導入します。[Windows資産](../connectors/windows/)のPythonとYAMLを共通フォルダーの `windows/` へ置き、`configure_connectors` で登録します。

`%ziz_form` の「Windows」から、ファイル名検索、ファイル内の文字列検索、Markdown作成、ファイル名の変更・移動を選べます。生成したコードをNotebookのPythonセルで実行すると、検索結果は `df`、保存や移動の結果は `result` に入ります。移動先に同名ファイルがあると停止します。Markdownは既定で新規作成し、追記・上書きは書き込み方法で選びます。

「クリック」「文字入力」「キー入力」には操作の前後それぞれに待機秒数を指定できます（既定は0秒）。ローカルWindowsで生成コードを実行すると、指定座標や操作時点のカーソル位置・入力先が対象になります。アプリを切り替える場合は、操作前の待機中に切り替えてください。

## Windowsバッチファイル実行（TASK-018）

`[forms,shell]` 付きのwheelを導入し、[Shell資産](../connectors/shell/)を共通フォルダーへ登録します。`%ziz_form` の「Shell」→「バッチファイル実行」で、`参照…` から `.bat` を選びます。引数が必要な場合は `["入力 1", "入力 2"]` のようなJSON配列を入力します。生成コードを実行すると標準出力・標準エラー・終了コードを受け取れます。

## Python実行（TASK-016）

`[forms,python]` 付きのwheelを導入し、[Python資産](../connectors/python/)を共通フォルダーの `python/` へ配置して `configure_connectors` で再登録します。`%ziz_form` の「Python」→「Python実行（ファイル）」で、引数なしの `main()` を持つ `.py` ファイルを `参照…` から選びます。

生成コードを実行すると、Notebookのカーネルと同じPython環境で `main()` が動き、戻り値が出力変数（初期値 `result`）に入ります。スクリプトが利用するライブラリはカーネルの環境に導入してください。

## 繰り返し文を生成する（TASK-040）

**Python → 繰り返し文を生成**を選び、対象を「回数」または「DataFrame」に切り替えます。回数は0以上で、0なら処理は実行されません。DataFrameでは、各行を `itertuples(index=False)` で順に取り出します。繰り返し変数はどちらも `i` です。本文は手入力するか他のフォームで生成したコードを貼り付けます。本文が空欄かコメントだけの場合は `pass` を補います。

## データの整合性を検証する（TASK-041）

**データ統合 → データの整合性を検証**を選び、主キー・外部キー・数量の条件・キー別合計の比較から検証方法を選びます。複数のキー列は1行に1列を入力し、外部キーと合計比較では入力・参照先のキー列を対応する順にそろえます。NULLの許可と、数量の上限・下限に等しい値を含めるかはフォームで指定できます。

出力の `passed` が合否、`reason` が理由です。`row_number` は元のDataFrameの先頭を1とした位置で、`row_index` は元のインデックスです。`side` が `reference` の行は参照先の問題です。キー別合計では、グループごとの合計を比較し、片側にしかないキーや数量に不正な値があるグループも報告します。

## Knowledgeで依存先と処理順を取得する（TASK-042）

**Knowledge → 依存先と処理順を取得**を選び、SQLiteファイル、対象グラフ、起点URI、依存関係を表すプロパティURIを指定します。たとえば `A dependsOn B` なら、`B` が `A` より先です。起点は1行に1件を入力できます。登録確認用のプロパティURIを指定すると、到達した各ノードがそのプロパティを持つかも確認します。

結果は `nodes`、`edges`、`order`、`issues` のDataFrameを持つ辞書です。循環、自己依存、登録条件を満たさないノード、探索上限などの問題がある場合、`order` は空になります。

## RENAMEリストで列名変更（TASK-015）

RENAMEの「参照…」は、まだファイルが選ばれていなければ `connectors/dataintegration/references/` から開きます。[RENAME.example.csv](../connectors/dataintegration/references/RENAME.example.csv) を別名でコピーし、列名の対応を書いて使えます。

カーネルと同じPython環境にwheelを`[forms,dataintegration]`付きで導入します。[データ統合資産](../connectors/dataintegration/)を共通フォルダーの`dataintegration/`へ配置し、`configure_connectors`で再登録します。`%ziz_form`の「データ統合」→「RENAMEリストで列名変更」で入力変数を指定し、`参照…`からRENAMEのCSVファイルを選びます。生成コードをPythonセルで実行すると、変更後のDataFrameが初期値 `renamed_df` の出力変数に入ります。

```csv
origin_name,replaced_name,description,ziz_datatype
商品名,product,商品名,STRING
数量,amount,数量,INT64
```

変換結果の列名が重複する場合はエラーになります。必要なクレンジング項目だけを選択してください。

## DataFrameの条件・値加工（TASK-021・TASK-022）

`%ziz_form` の「データ統合 → 条件・値加工」で入力DataFrameを選びます。処理一覧の下のフォームで対象列、処理分類、操作の順に選びます。「編集」を押すと、その処理の直下にフォームが表示されます。

生成コードは一覧の上から順に全行を処理し、元表を保持したまま結果を `processed_df` に返します。例えば、値を加算してから条件を設定すると、加算後の値で抽出します。

「新しく作る」を対象列で選ぶと、新しい列名を入力できます。「計算式」は選択欄の下の複数行入力欄に `数量 + 1` や `数量 * 単価` と記述します。空白などを含む列名はバッククォートで囲みます。

たとえば `東京-001` から `001` を取り出すには、「正規表現で抽出」で `-(\d+)$` とグループ番号 `1` を指定します。「区切って取り出す」では区切り文字 `-` と位置 `2` でも同じ結果になります。

## DataFrameの列操作（TASK-020）

Notebookのカーネルに `[forms,dataintegration]` 付きの更新wheelを導入し、共通フォルダーにあるデータ統合のPythonとYAMLを更新してカーネルを再起動します。DataFrameを作成したあとに `%ziz_form` を表示し、「データ統合」→「列操作」から入力の変数を選びます。

列見出しを右クリックすると削除と型変換を選べます。型変換は表の上で変換先を選び、「変更を追加」で確定します。削除予定の列は灰色になり、右クリックの「元に戻す」で復元できます。列名はダブルクリックで編集し、Enterで確定します。並び替えは列見出しをドラッグ＆ドロップします。

列名左の型アイコン（`ABC`、`123`、`1.2`、カレンダー）からも型を選べます。候補を選ぶとその場で先頭30行のプレビューとアイコンが更新されます。

先頭30行で結果を確認し、「コード生成」で作ったコードをPythonセルで実行すると、全行を加工した結果が `processed_df` に入ります。出力変数名はフォームで変更できます。

## BigQueryフォーム（TASK-014）

カーネルと同じ環境に開発版のwheelを`[forms,bigquery]`付きで導入します。[BigQuery資産](../connectors/bigquery/)を共通フォルダーの `bigquery/` に置き、`configure_connectors` で再登録します。`%ziz_form` のBigQueryから「SQL実行（ファイル）」または「データロード」を選んでコードを生成します。SQL実行では `参照…` から `.sql` を選びます。出力変数の初期値は `result` です。生成コードを実行すると、指定したプロジェクトと既存のApplication Default Credentialsを使用します。

ロードの初期値は「新規／空テーブル」です。既存データを追記・置換する場合は対応するモードを選択します。任意のロード用スキーマは `[{"name":"id","type":"INTEGER"}]` のようなBigQuery形式です。

## DuckDBフォーム（TASK-013）

Notebookのカーネルと同じPython環境に開発版のwheelを `[forms,duckdb]` 付きで導入します。[DuckDB資産](../connectors/duckdb/)を共通フォルダーの `duckdb/` に置き、`configure_connectors` で登録してからカーネルを再起動します。`%ziz_form` で「DuckDB」→「DBファイル作成」を選び、保存先フォルダーとファイル名を指定します。生成コードを実行するとDBファイルの情報が `result` に入ります。既存DBを指定した場合は中のテーブルを保持します。

「SQL実行（ファイル）」では、既存のDBとSQLファイルをそれぞれ `参照…` から選びます。SQLからはそのDB内のテーブルを参照できます。SQLファイルの文字コードはUTF-8、Shift_JIS、CP932から選べます。

「テーブル作成」では、既存のDBを選び、CSVやExcelを取り込んだDataFrameを入力変数として指定します。初期設定の「新規作成」では同名テーブルがあるとエラーになり、既存データを保持します。「置換」を選ぶと、生成コードの実行時に指定したテーブルを上書きします。出力変数の初期値は3アクションとも `result` です。

## Excelフォーム（TASK-012、開発版）

`zizai_runtime-0.0.3.dev0-py3-none-any.whl[forms,excel]`をNotebookのカーネルと同じPython環境に導入します。CSVも使う場合は`[forms,csv,excel]`を指定します。[Excel資産の正本](../connectors/excel/)の`excel_connector.py`と`excel_definition.yaml`を共通フォルダーの`excel/`へ配置します。既にCSVを登録した環境でも、Excelを追加したら`configure_connectors`で同じ共通フォルダーを再登録し、カーネルを再起動してください。

`%load_ext ziz.forms`と`%ziz_form`でフォームを表示します。「読み込み」と「範囲読み込み」は、入力ファイル欄の`参照…`から`.xlsx`を選びます。「書き出し」は保存先フォルダーとファイル名を指定します。生成コードをPythonセルへ貼って実行してください。範囲読み込みのヘッダー行とデータ開始行は、指定範囲の先頭を1とします。書き出し先の既定は`output.xlsx`の`シート1`です。`create_or_replace`は対象シートを置換し、`create_or_insert`は既存の対象シートの末尾にヘッダーなしで追記します。生成コードは通常の`import excel_connector`を使います。

### CSV・Excelの行プレビュー

通常読み込みで入力ファイルを選び、`行を確認` を押すと先頭30行・最大40列を表示します。横にスクロールしても、左端の行番号から右クリックで `ヘッダー行に設定` または `データ開始行に設定` を選べます。`確定` を押してから `コード生成` へ進みます。`キャンセル` を押すと元の設定と生成結果に戻ります。表の表示範囲外の行番号はフォームへ直接入力できます。

## CSVフォーム（TASK-011、開発版0.0.3.dev0）

操作ボタンはコード欄下で`コード生成`→`コードをコピー`の順に横配置します。Windowsのコピーは標準`Set-Clipboard`を非表示プロセスで呼び、コードをUTF-8の標準入力データとして渡します。54テストと、実フォームの1クリックコピーを別プロセスから読む確認が合格。コピーのためのTkウィンドウはWindowsでは作りません。以前のTk方式・コピー未確認という記述は当時の履歴です。ユーザー試用とmain反映は継続中です。

外観は薄灰色とグリーン、上置きラベル、36pxの入力欄・プルダウン・ボタンに統一しています。フォーム内だけへ適用する`form.css`を配布物へ同梱します。Python53テスト、配布導入、VS Code上の色・高さ・配置とコード生成の確認が合格。専用Notebook`csv-form-current-20261116.ipynb`で表示しています。既存表示の更新には、フォーム表示セルで`%reload_ext zizai.forms`の後に`%form`を実行してください。実クリップボードとネイティブダイアログの前面維持、利用者の最終確認、main反映は未完了です。

参照画面が背面へ回る報告を受け、Tk親を選択中だけ最前面にする修正を追加しました。関連フォーム13テスト合格、試用環境へ導入済み。実画面での改善は確認待ちです。既に開いている選択画面には反映されないため、いったん選択／取消後、カーネル再起動と`%form`再実行で反映してください。

読み込みは「入力ファイル」横の`参照…`からCSVファイルを選択します。書き出しは「保存先」横の`参照…`からフォルダーを選択し、別欄でファイル名を指定します。入力ファイルは絶対パスの手入力もできます。

区切りはカンマ（`,`）、タブ（`\t`）、パイプ（`|`）、ダブルパイプ（`||`）から選ぶか、直接入力できます。複数文字は入力したとおりの区切りとして、読み込み・行プレビュー・書き出しに使います。

追加変更：文字コード・区切り文字を横配置とし、`sjis`を候補へ追加しました。読込は`df = csv_connector.read_csv(...)`、生成結果はコード欄と「コードをコピー」ボタンで表示します。コピーはローカルPythonの標準Tkを使い、ボタン押下時だけ行います。関連51テストが合格。画面描画と実クリップボード操作は未確認で、保存先ダブルクリックは未実装です。試用環境のカーネルを再起動し、`%form`を実行すると更新が反映されます。

2026-11-16の追加指示により、生成コードはパス・設定値を変数へ代入してから引数へ渡します。関連47テストと更新wheelの導入・生成確認が合格。起動中のカーネルには再起動後に反映します。この変更後のNotebook操作は未確認です。

CSVの読込・書出と、通常の`import csv_connector`を使うコード生成を追加しています。関連45テスト、実wheelの導入・登録と2つのcwdからの通常import、同じVS Codeプロファイルでフォーム→生成コードの入力・実行→CSV読込・書出が合格しました。利用者の手動確認・main反映は未完了です。

CSV依存は2026-11-15に公開情報・PyPI／OSVで既知脆弱性を確認した最新安定版のpandas 3.1.1／NumPy 2.5.4へ更新しました。動作確認済みのVS Codeで、フォームの生成コードをセルへ入力・実行するCSV読込→書出のPlaywright確認も合格しています。これを利用者の手動確認や他環境の合格へ振り替えません。

選択するPython環境へ`zizai_runtime-0.0.3.dev0-py3-none-any.whl[forms,csv]`を導入します。[CSV資産の正本](../connectors/csv/)の`csv_connector.py`・`csv_definition.yaml`を任意の共通フォルダーの`csv/`へ一度配置します。CSV本体はwheelへ同梱せず、各分析プロジェクトへの複製も不要です。

```python
from zizai.connectors import configure_connectors
configure_connectors("D:/shared/connectors")  # このPython環境へ一度登録
```

選択したPython環境の`site-packages/zizai-connectors.json`と`zizai-connectors.pth`へ保存します。Notebookごとの登録ではありません。登録後に新しいカーネルを使うと、初期化コードなしで通常importできます。共有フォルダーを移動したら再登録し、Python環境を変えたらその環境でも登録します。初回設定にはPython環境への書込権限が必要です。既存の同名.pthがZizAI管理でなければ変更しません。明示パス、`ZIZAI_CONNECTORS_DIR`、保存設定の順でフォームの定義を参照し、`ZIZAI_CONFIG_FILE`による設定分離・従来のYAML直接指定も維持します。旧`%APPDATA%/ZizAI/settings.json`は環境内設定がない場合のみ参照します。

定義ファイルや`ZIZAI_CONNECTORS_DIR`を切り替えても、Pythonの検索先は自動変更しません。別の共有元のコードを使うときは、そのPython環境で再登録してください。標準importの名前衝突や読み込み済みモジュールの扱いは、Pythonの通常の動作に従います。

```python
%load_ext ziz.forms
%ziz_form
```

CSV・読み込みを選んで設定し、生成コードを通常のPythonセルへコピーして実行するとDataFrameを返します。書き出しでは入力変数・保存先・ファイル名を確認して実行します。既存ファイルは上書きされます。同じフォームでアクションを切り替えると有効な値を保持するため、ファイル名も確認してください。生成だけではモジュールimportやファイルの読み書きはしません。存在・権限等は実行時にPythonが確認します。

外部YAMLは`module_file: csv_connector.py`で同じフォルダーのPythonモジュールを指定します。生成コードは通常の`import csv_connector`です。登録・フォーム表示・生成だけでコネクタをimportせず、利用者が生成コードを実行したときに読み込みます。共有元の同名モジュールに注意し、更新後はカーネルを再起動してください。外部定義が未配置のコネクタは同梱定義の仮表示です。[CSVの未実行サンプル](../examples/csv-form.ipynb)を参照してください。

### キャッシュ

`PYTHONPYCACHEPREFIX`をカーネル起動前に設定すると、キャッシュを指定先へ集約できます。初回登録で作る`.pth`の最小起動設定は、未指定の`sys.pycache_prefix`だけを利用者PC側の`%LOCALAPPDATA%/ZizAI/pycache`へ設定します。既存の指定は尊重します。登録したPython環境のプロセス全体へ適用され、共通フォルダーへのキャッシュ生成を避けます。コネクタ・業務コードは起動時に実行しません。CSV処理本体を高速化する機能ではありません。[採用方針・根拠](features/requirements.md)を参照してください。

## Notebookフォーム（TASK-010当時の記録、開発版0.0.1.dev0）

独自VS Code拡張を使わず、Pythonコードセルの`%form`から出力欄へフォームを表示する実装を追加しています。**現在の生成結果は`{csv.importのコードを生成}`等の仮表示です。実際のCSV／Excel処理コードを生成・実行する機能はありません。** Python関連24テストと配布確認、専用Windows／VS Code InsidersでのPlaywright操作確認を実施済みです。利用者が実際のフォルダー選択・取消時の保持・仮表示の選択とコピーを確認しました。[検証範囲と制限](research/notebook-ui/evidence/python-form-preview-20261112.json)を参照してください。

### 導入と表示

ローカルPython 3.12以降と既存のVS Code Python／Jupyter環境を使用します。開発・CLI確認環境はWindows／Python 3.14です。フォームにはipywidgets 8.1.9とPyYAML 6.0.3を使い、通常の最小基盤からはオプションとして分離しています。Jupyter公式プロジェクトと公式依存の採用条件・出典は[要件](features/requirements.md)に記録しています。

選択カーネルに配布wheelのforms extraを導入します。NotebookのPythonセルからの例（実際のwheelパスへ置き換える）：

```python
%pip install "C:/配布先/zizai_runtime-0.0.1.dev0-py3-none-any.whl[forms]"
```

必要に応じて標準のカーネル再起動後、次を実行します。

```python
%load_ext ziz.forms
%form
```

上部のコネクタ・アクション・フォルダー選択・生成ボタンは横並びで、幅が狭い場合は折り返します。コネクタに応じてアクション候補を、コネクタ・アクションの組み合わせに応じて詳細設定を切り替えます。有効な選択・同じ型の設定は保持し、無効な選択は解除します。

`*`は必須項目です。未選択・必須の空欄・不正な値では生成できません。生成すると、フォームの下にコピー可能な仮表示を出します。入力を変えると古い仮表示を消し、次に生成した結果で置き換えます。Notebookのセル追加・source書換え・処理の自動実行は行いません。

フォルダー選択ボタンはPython標準TkのOSダイアログを開きます。ローカルGUIとTkが必要です。選択結果は絶対パス、取消では既存値を保持します。絶対パスの手入力も可能です。リモートカーネルでは利用者PCのダイアログになるとは限らず、Remote／WSL／他OSは未確認です。

### 設定ファイル

省略時はセットアップで登録した定義を読み込みます。共通フォルダーが未登録の場合は、各コネクタに同梱した `form/sample.yaml` を使います。独自のファイルを指定すると、その全体を使います。拡張機能用の `.vscode/zizai-definitions.yaml` は別形式です。

```python
%form "C:/設定/zizai-form.yaml"
```

相対パスはカーネルの作業ディレクトリー基準です。Notebookの保存場所を自動判定しません。設定を変更したら`%form`を再実行してください。既に表示したフォームは自動更新しません。

```yaml
version: 1
output_template: "{connector}.{action}のコードを生成"
connectors:
  csv:
    label: CSV
    actions:
      import:
        label: 読み込み
        fields:
          folder: {label: 入力フォルダー, type: folder, required: true}
          encoding: {label: 文字コード, type: choice, choices: [utf-8, cp932], default: utf-8}
          start_row: {label: 開始行, type: integer, default: 1, minimum: 1}
```

| 設定 | 意味 |
| --- | --- |
| `connectors`／`actions`のキー | 選択ID。英字・数字・アンダースコア。表示文の置換に使う |
| `label` | 画面上の日本語等の表示名 |
| `fields` | そのアクションで表示する入力項目 |
| `type` | `text`、`choice`、`folder`、`integer` |
| `required` | 必須なら`true`。省略時は`false` |
| `choices` | `choice`用の重複しない文字列一覧 |
| `default` | 初期値。整数は省略時に`minimum`または0、選択は未選択、文字列は空欄 |
| `minimum` | `integer`の下限 |
| `output_template` | `{connector}`と`{action}`だけを置換する仮表示の文。外側に`{…}`が付く |

入力値はPython側のモデルで受け取ります。YAMLの内容・表示文・入力値をPythonとして評価しません。1MiB超・重複キー・alias・独自オブジェクトタグ・不正な形式は拒否します。HTMLへ表示する結果はエスケープします。

### Python APIと実装の責務

```python
from IPython.display import display
from zizai.forms import create_form

form = create_form()  # またはcreate_form("C:/設定/zizai-form.yaml")
display(form.root)
# 画面で選択した後、form.model.valuesで入力値、form.resultで生成結果を参照できる
```

`form_definition.py`は設定読込、`form_model.py`は選択・入力確認・仮表示、`forms.py`は表示・フォルダー選択・マジック登録を担当します。importだけでUIやダイアログを開かず、`%form`も明示した`%load_ext`まで登録しません。同名の他のマジックは上書きしません。カーネル再起動後は再登録・再表示が必要で、フォーム設定の自動復元は未実装です。

[未実行サンプルNotebook](../examples/python-form.ipynb)と[フォームのCLI確認](../tests/unit/python/README.md)を参照してください。フォーム用extraを選ばなければ従来の最小基盤の通常importにUI依存を要求しません。

## 保持した最小基盤の記録

> 2026-11-08：本書は保持した既存Python最小基盤の説明です。旧設計へのリンクは履歴参照であり、新方式への採用・完成を意味しません。

distributionは`zizai-runtime`、importは`zizai`です。当時の`0.0.0.dev0`はパッケージ入口を確認する開発版で、個別コネクタ・業務処理・契約生成器は含みません。現在のフォーム追加は上記に区別します。

## 正本から配布物への経路

| 正本 | wheel内 |
| --- | --- |
| `src/__init__.py` | `zizai/__init__.py` |
| `src/core/__init__.py` | `zizai/core/__init__.py` |
| `src/connectors.py` | `zizai/connectors.py` |
| `connectors/<id>/form/` のコード生成・フォーム補助 | `zizai/connector_forms/<id>/` |

ビルド時に `setup.py` が `connectors/*/form/__init__.py` を検出し、フォルダー名でフォーム部品を登録します。コネクタを追加したらセットアップNotebookで選び、②で再インストール、③で登録し、同じカーネルを再起動します。③の選択はPython環境ごとの `zizai-connectors.json` に保存します。

`*_definition.yaml` に表示名・アクション・項目を記載します。`form/__init__.py` は `GENERATION_FIELDS` と `generate` を公開し、必要に応じて `MAGIC_NAME` やフォーム専用コントロールを宣言します。業務モジュールの `*_connector.py` は従来どおり登録して通常のPython importで使います。

wheelやsdistは上記正本から再生成します。基本APIのimportは、Host・UI・個別コネクタ・追加SDKの読込を伴いません。

実行依存は最小基盤では空です。個別アクションを追加した際に必要な直接依存を宣言します。この開発版を、全コネクタに必要な依存や契約資産が揃った製品版として扱いません。共通関数は実際に複数の利用箇所が必要になった時点で追加します。

## 独立確認

リポジトリ直下で、setuptoolsとpipがあるPython環境から実行します。標準unittestを使い、pytestは不要です。テスト用pipは`--python`に対応する22.3以降を使います。

```sh
python -m unittest discover -s tests/unit/python -p 'test_*.py' -v
```

テストはソースを一時領域へコピーし、既存のsetuptools backendでwheel・sdistを生成します。別cwd・日本語と空白を含む使い捨てvenvへの手動導入を確認し、依存のネットワーク取得や既存Python環境への導入は行いません。詳しくは[独立テストの手順](../tests/unit/python/README.md)を参照してください。

setuptoolsが導入済みの開発環境でwheelを作る最小入口は、リポジトリ直下から次を実行する方法です。build backendを直接使うコマンドであり、006の標準frontend・固定版・製品配布コマンドが確定した意味ではありません。

```sh
python -c 'from setuptools.build_meta import build_wheel; build_wheel("dist")'
```

作成したwheelは、Notebookで選択するカーネルと同じPythonへ明示的に手動導入します。生成される通常セルへpip・展開先・sys.path操作を埋め込みません。カーネル再起動後は通常の初期化セルを再実行します。

## 確認範囲

この最小基盤のPython要件は3.12以降です。製品全体の正式な最低版・対応範囲とは区別します。初回検証基準候補のWindows／Python3.14、選択Jupyterカーネル、VSIX／ZIP全体、個別処理・SDK・認証の適合は別途確認します。

[設計](https://github.com/tomohiro-ono-works/vscode-extension-zizai/blob/65631504f146a4dfa2ab52d557e58db53c2e6a00/docs/research/python-import/TASK-003-02.md)と[最小実装計画](https://github.com/tomohiro-ono-works/vscode-extension-zizai/blob/65631504f146a4dfa2ab52d557e58db53c2e6a00/docs/research/python-import/TASK-003-03-plan.md)を参照してください。

### Vectorの登録・検索

新しい設定の構築・検索では、[connectors/vector/config/vector-db/](../connectors/vector/config/vector-db/) が最初に表示されます。既存のDBは、フォームの「参照…」でそのフォルダーを指定できます。試用DBの置き場は [connectors/vector/references/](../connectors/vector/references/) を参照してください。

Notebookのカーネル環境に開発版のwheelを `[forms,vector]` 付きで導入し、[Vector資産](../connectors/vector/) のPythonとYAMLを共通フォルダーの `vector/` に置いて `configure_connectors` で登録します。`%ziz_form` の「Vector」から「ベクトルDB構築・更新」または「ベクトル検索」を選べます。初回実行時に埋め込みモデルがローカルにない場合は、モデルの取得が発生します。アクセス先とモデルは利用する環境で確認してください。

Notebookで `%load_ext ziz.forms` を実行すると、`%%vec` でも検索できます。1行目にコレクション名を書き、2行目から検索文を書きます。本文は改行を含めて1件の検索文になり、上位5件をDataFrameとしてセルに表示します。

```text
%%vec 社内FAQ
出張旅費を精算する方法を知りたいです。
領収書を紛失した場合の手続きも教えてください。
```

コレクション名だけを指定すると、登録したVectorコネクタの `config/vector-db/` から探します。ファイル名とコレクション名を指定する場合は、ファイル名を先に書きます。

```text
%%vec "C:/データ/社内FAQ.vector.duckdb" 社内FAQ
領収書を紛失した場合の手続きを教えてください。
```

ZizAIのベクトルDBは1ファイルにつき1コレクションです。コレクション名を指定した場合は、ファイル名から `.vector.duckdb` を除いた名前と一致する必要があります。ファイル名だけでも検索できます。

ベクトルを登録したあと、検索フォームの「検索方法」でコサイン類似度・ユークリッド距離・マンハッタン距離をその都度選びます。登録の「補正検索の詳細設定」で補正を有効にすると、「コサイン類似度（補正込み）」と「コサイン類似度（補正前後を比較）」も使えます。

# hino-town-docs（日野町の公開資料の台帳）

滋賀県日野町のホームページで公開されている資料のうち、計画と議会以外のもの（予算・決算・財政、監査、教育委員会の会議録、広報ひのなど）と、施設や事業ごとの構想・計画のうち shiga-hino-plans で扱わないもの、shiga-hino-plans が持たない計画の前の版（[DOCS_SCHEMA.md](DOCS_SCHEMA.md) §3 の jigyo）、防災の資料のうち計画でないもの（指定避難所の一覧など。§3 の bosai）について、原典の所在と中身を確認できる形で記録する（非公式）。

- 原典の PDF などは、このリポジトリに入れない。町のサイトの URL と、取得したときの sha256 を台帳に記録する
- 原典から機械で取り出した文字（テキスト）を入れる。論点ノート（hino-ronten）などが、版を固定して読むため
- 計画は shiga-hino-plans、議会（会議録・議会だより）は hino-council-search と council-dashboard で扱う。ここでは扱わない（施設や事業ごとの構想・計画で shiga-hino-plans の計画の一覧に無いものと、shiga-hino-plans が持たない計画の前の版は、jigyo としてここで扱う）

| 文書 | 内容 |
| --- | --- |
| [DOCS_SCHEMA.md](DOCS_SCHEMA.md) | 資料の id、台帳の列、テキストの形、取得と検収の決まり |
| [CLAUDE.md](CLAUDE.md) | 作業の手順と制約 |
| [LICENSE-DATA.md](LICENSE-DATA.md) | データの扱い |

## 中身

| 場所 | 内容 |
| --- | --- |
| `data/inventory/` | 町のサイトで調べた資料の一覧とページの一覧（調べた日ごと。取得する前の一覧） |
| `data/watch_ignore.tsv` | 巡回の Issue に出さないものの表（様式・入札・議会など） |
| `data/sources.tsv` | 取得した資料の台帳 |
| `data/text/` | 原典から取り出した文字（PDF は pdftotext。Excel はシートごとの TSV を `data/text/<id>/` に、町のサイトのページは本文の文字） |
| `data/text_raw/` | 同じ原典から、PDF の中で書かれた順に取り出した文字（pdftotext -raw。表や縦書きの段で文がつながりやすい） |
| `data/ocr/` | ページの画像から機械で読んだ文字（OCR の下書き。数字の桁の違いを含む読み違いがあり、数字の出典には使わない） |
| `data/struct/` | 補正予算・決算・財政指標の数字と名前を、回と行のキーで持つ表と、その検収の台帳（構造化の層。下の「構造化の層」。2026-12-11 時点で、表 24（うち固定資産台帳の施設へのまとめの3表は見出しだけ）、検収の台帳 `audit/` 12、原典の誤りの記録 `issues/` 10、施策検証の AI 2人の読み `yomi/`） |

文字は、原典の文字・OCR の下書き・校正済みの読みの3つの層に分けて置く（[DOCS_SCHEMA.md](DOCS_SCHEMA.md) §9）。OCR の下書きは、国立国会図書館の [NDLOCR-Lite](https://github.com/ndl-lab/ndlocr-lite)（CC BY 4.0。同梱の学習済みモデルは DINOv3 License に従う）で作る。

## 構造化の層

補正予算の概要・決算の資料・財政状況資料集の数字と名前を、回と行のキーで指せる表にして `data/struct/` に置く。固定資産台帳の資産の行の値（全行）と、資産の行と計画の施設の対応もここに置く（§13.14）（[DOCS_SCHEMA.md](DOCS_SCHEMA.md) §13）。原典の文字の層とは別の層で、原典を見て起票し、行ごとに検収する。

| 表 | 中身 |
| --- | --- |
| `hosei-kai.tsv`・`hosei-shiryo.tsv` | 補正予算の回（年度・会計・号。例 `r6-ippan-03`）と、回と資料のページの対応 |
| `hosei-kan.tsv`・`hosei-maru.tsv`・`hosei-jiko.tsv`・`hosei-kaikei.tsv` | 款の表の行、歳出の主な内容の○の行と特別会計・企業会計の主な内容の行、繰越明許費・債務負担行為・地方債の事項、会計ごとの額 |
| `kessan-kai.tsv`・`kessan-gaku.tsv`・`kessan-uchiwake.tsv` | 決算の回（年度・会計。例 `r6-ippan`）と、会計ごとの歳入歳出の額、一般会計の内訳 |
| `zaisei-shihyo.tsv`・`zaisei-futsu.tsv`・`zaisei-ichi.tsv` | 財政状況資料集の指標（年度を列にする）、普通会計の状況、値の原典の中の位置 |
| `kotei-shisan.tsv`・`kotei-shisetsu.tsv`・`kotei-taio.tsv`・`kotei-nashi.tsv` | 固定資産台帳の資産の行の値（財産番号と財産枝番の組ごとに全行。1円の行の区分を付ける）、計画の施設の表、資産の行と施設の対応（依頼者が確かめた行だけ。台帳の「施設名称」の列と同じく1行に1施設）、台帳に施設の行が無いと確かめた組。資産の行の値は令和6年度末の台帳の9,896行。施設の表・対応表・対応なしの表はまだ見出しだけ。財務書類の附属明細書との照合は道具の検算で、表は作らない |
| `kansa-kekka.tsv`・`kansa-jiko.tsv` | 監査の結果の報告（1本1行。告示の番号・公表の日・監査の日・対象・指摘事項と、`data/text/` の中の監査の結果の本文の行の範囲）と、監査の事項（定期監査の○の項目、財政援助団体等の監査の名目と額）。台帳の check が ok の80本（§13.15） |
| `kessan-iken.tsv` | 決算審査の意見（各会計決算審査意見書の令和3〜7年度。各会計のまとめと健全化判断比率・資金不足比率の節の、番号の付いた意見1つか文のまとまり1つが1行）。番号・ページ・印刷のページ番号と、`data/text/` の中の行の範囲を持ち、意見の文は写さない（§13.16） |
| `senryaku-sheet.tsv`・`senryaku-kpi.tsv`・`senryaku-bun.tsv`・`senryaku-tantou.tsv`・`senryaku-ichiran.tsv` | 総合戦略（第2期）施策検証結果報告書（令和3〜7年度）の施策検証シート（シート1枚1行）、KPI の年度ごとの値、質的検証の欄の項目、担当部署の欄と、施策検証結果一覧表の施策ごと・年度ごとの点と区分（§13.17） |
| `senryaku1-sheet.tsv`・`senryaku1-kpi.tsv`・`senryaku1-bun.tsv`・`senryaku1-tantou.tsv`・`senryaku1-ichiran.tsv`・`senryaku1-ichiran-comment.tsv`・`senryaku1-minaoshi.tsv` | 総合戦略（第1期）施策検証結果報告書（平成27〜令和2年度の6冊）の施策検証シート、KPI の値、施策内容と内部検証・外部検証の欄の項目、担当部署の欄、施策検証結果一覧表と、平成28年度の一覧表のコメントと KPI の見直しの欄。ページの画像を AI 2人が別々に読み、2人の読みが同じ値と3人めの読みが画像で決めた値だけ（読みは `yomi/senryaku1/`。§13.18） |
| `audit/`・`issues/` | 検収の台帳と、原典の誤りの記録 |

- `python3 -B tools/kozo.py hosei-kian r6`：令和6年度の補正予算の概要の原典の文字（`data/text_raw/`）から、補正予算の6つの表を起票する。既存の行の key は保つ。道具が値を出せなかった列で人が書いた値（回の表の label_mae・label_hosei、主な内容の行の amount・sub、事項の amount、款の行の額）も保つ（DOCS_SCHEMA.md §13.9・§13.11）
- `python3 -B tools/kozo.py hosei-check r6`：表を原典の文字で照合・検算し（段1）、検収の台帳 `data/struct/audit/hosei-r6.tsv` を書く。合わない項目があれば終了コード 1。H2・H4 の抜き取りの印も付ける
- `python3 -B tools/kozo.py selftest`：表を一時の場所に写して誤りを1つずつ入れ、段1 が見つけることを確かめる（表が無ければ検査の見本で確かめる）
- `python3 -B tools/kozo.py zaisei-kian`：財政状況資料集10本のセルの値と図形の字から、`zaisei-shihyo.tsv`・`zaisei-futsu.tsv`・`zaisei-ichi.tsv` を起票する。値の位置は見出しの字で決め、当たらないものは空にして note に書く
- `python3 -B tools/kozo.py zaisei-check`：財政指標の表をセルの値と図形の字で照合・検算し（段1）、検収の台帳 `data/struct/audit/zaisei.tsv` を書く。合わない項目があれば終了コード 1。図形の字で一致しなかった行は段2 に回し、H2・H4 の抜き取りの印も付ける
- `python3 -B tools/kozo.py zaisei-selftest`：セルの値・前年度の列・図形の字・label_cell に誤りを1つずつ入れ、段1 が見つけることを確かめる
- `python3 -B tools/kozo.py kessan-kian`：決算審査意見書・決算の概要・財政状況資料集のシート03 から、決算の回・額・一般会計の内訳の3つの表を起票する（tools/kozo_kessan.py）。既存の行の key と、画像で確かめた行の値と note は保つ
- `python3 -B tools/kozo.py kessan-check`：決算の表を原典の文字で照合し、選ばなかった出典と丸めの範囲で突き合わせ（段1）、検収の台帳 `data/struct/audit/kessan.tsv` を書く。合わない項目があれば終了コード 1。段2 に回す行と H2・H4 の抜き取りの印も付ける
- `python3 -B tools/kozo.py kessan-selftest`：決算の表を一時の場所に写して誤りを1つずつ入れ、段1 が見つけることを確かめる（表が無ければ検査の見本で確かめる）
- `python3 -B tools/kozo.py kansa-kian`：台帳の check が ok の監査等の結果（kansa）の原典の文字（`data/text_raw/`）から、`kansa-kekka.tsv`・`kansa-jiko.tsv` を起票する（tools/kozo_kansa.py）。見出しの字で値の位置を決め、読めない値は空にして note に書き、列ごとに読めなかった本の数を出す。人が書いた値は保つ（DOCS_SCHEMA.md §13.15）
- `python3 -B tools/kozo.py kansa-check`：表を原典の文字で読み直し、`data/text/` の字と照らし、額・合計・曜日を検算して（段1）、検収の台帳 `data/struct/audit/kansa.tsv` を書く。合わない行は「要人確認:段1」にし、年度と種類の組ごとに1本に H4 の印を付ける
- `python3 -B tools/kozo.py kansa-selftest`：監査の結果の表に誤りを1つずつ入れ、段1 が見つけることを確かめる
- `python3 -B tools/kozo.py iken-kian`：各会計決算審査意見書の原典の文字（`data/text_raw/`）から、まとめと節を意見ごとの行に分け、`data/text/` の行の番号に当てて `kessan-iken.tsv` を起票する（tools/kozo_kessan_iken.py）。人が書いた値は保つ（DOCS_SCHEMA.md §13.16）
- `python3 -B tools/kozo.py iken-check`：表を原典の文字で読み直し、番号の並び・行の範囲の最初と最後の字・範囲の重なりとすき間・ページを確かめて（段1）、検収の台帳 `data/struct/audit/kessan-iken.tsv` を書く。合わない行は「要人確認:段1」にし、年度ごとに部分を3つ選んで H4 の印を付ける
- `python3 -B tools/kozo.py iken-selftest`：決算審査の意見の表に誤りを1つずつ入れ、段1 が見つけることを確かめる
- `python3 -B tools/kotei.py kian`：固定資産台帳の原典の文字（`data/text/zaisei-r6-kotei/01.tsv`）から `kotei-shisan.tsv` を全行起票する。取得年度の西暦の読み替えと1円の行の区分を付け、検算が1行でも合わなければ書かない（DOCS_SCHEMA.md §13.14）
- `python3 -B tools/kotei.py zaimu`：一般会計の資産の行を、財務書類の一般会計等の附属明細書（①有形固定資産の明細、②行政目的別明細）と比べる。原典の誤りの記録（`issues/zaisei-r6-kotei.tsv`）に書いた差だけを許し、ほかに差があれば終了コード 1
- `python3 -B tools/kotei.py check`：資産の行の値を原典の文字で照合・検算し（段1）、施設の表・対応表・対応なしの表の形を確かめて、検収の台帳 `data/struct/audit/kotei.tsv` を書く。`python3 -B tools/kotei.py mei` は、資産名称に「宅」「氏」の字のある行を一覧にするだけ

検収は shiga-hino-plans の段1〜段4 を写して使う。論点ノート（hino-ronten）は、検収の済んだ行だけを、`hs:`・`hj:`・`hk:`・`hz:` のキーで指す。2026-12-11 時点で、上の表のうち固定資産台帳の施設へのまとめの3表を除く表に行があり（補正予算は令和3〜8年度の51本）、検収の台帳12の 27,963 行はすべて checked が ✓。

プルリクエストと main への push では、GitHub Actions（`.github/workflows/check.yml`）が、道具の検査（`python3 -B -m unittest discover -s tools`）と、構造化の層の段1 の検査（`kozo.py` の `hosei-check r3`〜`r8`・`kessan-check`・`zaisei-check`・`kansa-check`・`iken-check`・`senryaku-check`・`senryaku-ichiran-check`・`senryaku1-check`、`kotei.py check`・`zaimu`）を動かし、検査で書き直した検収の台帳がコミットされたものと同じかを確かめる。原典の PDF と町のサイトは使わない。

## 町のサイトの巡回

毎月1日 7:00 JST に、GitHub Actions（`.github/workflows/watch.yml`）が町のサイトの全体をたどり（約40分。1秒に1件以内）、資料の一覧とページの一覧を作り直して、`data/inventory/` のいちばん新しい一覧と台帳 `data/sources.tsv` とくらべる。見つけたものは、種類ごとに Issue になる（[DOCS_SCHEMA.md](DOCS_SCHEMA.md) §12）。

| Issue | 意味 | すること |
| --- | --- | --- |
| 新しい資料とページ N件 | 前の一覧にも台帳にも無い資料とページ（除外の表 `data/watch_ignore.tsv` に当たるものは除く） | 取り込む（依頼の TSV → `python3 -B tools/htd.py fetch`）、除外の表に足す、今は決めない、のどれかを決める |
| 台帳の資料の掲載が終わった N件 | 台帳の url が、どのページからもリンクされていない。掲載が終わる前の最後の保存版の URL の候補を添える | 差し替えの版を探す。掲載が終わった事情を確かめて、台帳の removed・removed_judgment・archive_url を書く（DOCS_SCHEMA.md §4） |
| 台帳の掲載ページの更新 N件 | 台帳の掲載ページの更新日が変わった | ページを見て、資料の版が変わっていれば新しい id で取り直す |
| 保存版の無い資料 N件 | Webアーカイブに保存版の無い資料（台帳と shiga-hino-plans の原典。[DOCS_SCHEMA.md](DOCS_SCHEMA.md) §14）。保存を頼んだもの・失敗したもの・次の月に回したもの。一覧に2回とも問い合わせられず確かめられなかったもの（保存は頼まない）の数と理由 | 失敗が続くものは、ブラウザで web.archive.org/save から頼むかを決める。確かめられなかったものは次の月に確かめ直す |
| 保存版の確かめに失敗した | 台帳が読めない、Webアーカイブの一覧で確かめられた url が1件も無い | 翌日以降に、入力「保存版の確かめだけを動かす」を選んで手で動かし直す |
| 巡回に失敗した | トップの分類が取れない、取れないページが5%以上 | 手元で `python3 -B tools/watch_docs.py` を動かして原因を見る |

巡回は見つけるだけで、台帳・テキスト・一覧は変えない。作った一覧は実行の成果物（artifact、90日）に残る。毎月1日の巡回のあとを「取り込みの日」とし、Issue を片付けてから一覧を `data/inventory/` にコミットする（Issue に手順がある）。コミットした一覧が、次の巡回でくらべる相手になる。巡回のあと、同じ workflow で、台帳の資料の保存版が Webアーカイブにあるかを確かめ、無いものは保存を頼む（DOCS_SCHEMA.md §14。結果の `data/archive.tsv` も取り込みの日にコミットする。2026-12-11 時点で `data/archive.tsv` は一度もコミットされていない。job archive は 2026-11-10 に入れてから、2026-12-01 の定期の実行と 2026-12-07 に手で動かした実行の2回とも失敗し、§14 の 7 により結果を作らなかった。2026-12-07 に決まりを改めた（PR #53）あとの実行はまだ無い）。取り込んだら、このリポジトリを読むリポジトリのうち、読むファイルの中身が変わったものだけ、inputs.lock.json を上げる（`python3 -B tools/lock_kakunin.py <inputs.lock.json> …` で確かめる。DOCS_SCHEMA.md §12）。

必要な設定：Settings → Actions → General → Workflow permissions を「Read and write permissions」にする。保存版の確かめが失敗した回の動かし直しは、手で動かすときの入力「保存版の確かめだけを動かす」を選ぶ（町のサイトの巡回はしない。DOCS_SCHEMA.md §14）。手で動かすときは Actions の画面の watch から「Run workflow」。`keepalive.yml` が毎月1日に定期実行を有効化し直す（60日間動きが無いと定期実行が止まるため）。

## ライセンス

対象ごとに扱いが異なる。詳しくは [LICENSE-DATA.md](LICENSE-DATA.md) を参照。

- プログラム（tools/）：GNU Affero General Public License v3.0 以降（AGPL-3.0-or-later、[LICENSE](LICENSE)）
- 台帳と一覧の構造（列の作り方、id、検収の記録）：CC BY 4.0
- 原典の資料名・本文から写したもの（一覧と台帳の資料名、`data/text/`・`data/text_raw/`・`data/ocr/` の文字、`data/struct/` の表のうち原典から写した数と名前）：このリポジトリのライセンスの対象外（著作権は日野町など各発行者にある）。`data/struct/` のキーと列の作り方は、台帳の構造と同じく CC BY 4.0

Copyright (C) 2026 Kenjiro HIGASHI

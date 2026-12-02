# 設計書

最終更新：2026-12-01

## 1. 目的

M-1グランプリ決勝のあと、出場者への関心がどう跳ねて、どう戻るのかをデータで明らかにする。
あわせて、BigQuery を中心にした小さなデータ基盤の作り方を身につけ、Zenn で発信する。

### 問い

1. 決勝に出ると、Wikipedia の閲覧数は何倍になるか
2. 優勝者と他の決勝進出者で、伸び方はどれくらい違うか
3. 跳ねた関心は何日で元に戻るか、それとも高い水準が続くか
4. 決勝当日、Google の急上昇ランキングに誰が入ったか

### 範囲

- 対象：2015年（M-1 復活）以降の決勝進出者（敗者復活からの進出も含む）
- 対象外：準決勝以前の出場者、他の賞レース（将来の拡張候補）

## 2. 全体の流れ

```
[1. 出場者マスタ取得]  Wikipedia 各大会の記事 → finalists.csv
          ↓
[2. 記事名の正規化]    MediaWiki API で転送を解決
          ↓
[3. 閲覧数取得]        Wikimedia Pageviews API → data/raw/pageviews/
          ↓
[4. 読み込み]          CSV → BigQuery
          ↓
[5. 加工]              SQL（staging → marts）  ←  Google トレンド公開データ
          ↓
[6. 可視化・発信]      Python（画像）/ Looker Studio（探索）
```

手元の CSV を正（source of truth）とし、BigQuery はいつでも作り直せる分析用の置き場とする。

## 3. データソース

| データ | 取得元 | 取得方法 | ライセンス |
|---|---|---|---|
| 出場者・順位・決勝日 | Wikipedia 日本語版の各大会の記事 | MediaWiki API（parse） | CC BY-SA 4.0 |
| 記事の閲覧数 | Wikimedia Pageviews API | REST API | CC0 |
| 急上昇ワード | `bigquery-public-data.google_trends` | BigQuery | Google の規約に準拠 |

### 守ること

- 公式 API と公開データだけを使う。スクレイピングはしない
- Wikimedia の規約に沿って、User-Agent にプロジェクト名とリポジトリの URL を書く
- 閲覧数は `agent=user`（人間の閲覧のみ）で取る
- `bigquery-public-data.wikipedia`（巨大な閲覧数テーブル）は使わない

## 4. 各処理の設計

### 4.1 出場者マスタの取得（`src/fetch_finalists.py`）

- 各大会の記事（例：`M-1グランプリ2023`）を MediaWiki API で取得し、決勝結果の表から出場者を抜き出す
- 記事名の形式と表の構成は、実装時に年ごとに確認する
- 表の形が年によって違う場合に備えて、年ごとの解析ルールを分けられる作りにする
- 自動で正しく取れない分は `data/master/overrides.csv` で手動補正する（自動取得の結果は上書きしない）

出力：`data/master/finalists.csv`

| 列 | 型 | 例 |
|---|---|---|
| year | int | 2023 |
| final_date | date | 2023-12-24 |
| combi_name | string | 令和ロマン |
| final_rank | int | 1 |
| is_wildcard | bool | false（敗者復活なら true） |
| wiki_title | string | 令和ロマン |

### 4.2 記事名の正規化（`src/resolve_titles.py`）

- MediaWiki API で転送（リダイレクト）を解決し、正式な記事名にそろえる
- 記事がない、または曖昧さ回避ページの場合は `title_status` にフラグを付ける
- 比較用に、大会全体の記事（`M-1グランプリ`）も取得対象に加える

### 4.3 閲覧数の取得（`src/fetch_pageviews.py`）

- 期間：各大会の決勝日の60日前〜180日後
- 粒度：日次
- 取得済みの分は再取得しない（再実行しても安全にする）
- API に負荷をかけないよう、リクエスト間隔を空ける

出力：`data/raw/pageviews/{year}/{wiki_title}.csv`（列：date, wiki_title, views）

### 4.4 BigQuery への読み込み（`src/load_bigquery.py`）

- 最初は BigQuery サンドボックスを使う（課金なし。テーブルは60日で消える）
- 読み込みはロードジョブで行う（ストリーミング挿入は使わない）
- データセット：`m1_afterglow`

| テーブル | 中身 |
|---|---|
| `raw_finalists` | 出場者マスタ |
| `raw_pageviews` | 閲覧数（日次） |

### 4.5 加工（`sql/`）

- `sql/staging/`：型をそろえ、決勝日からの日数（`day_offset`）を付ける
- `sql/marts/`：分析用の指標を計算する

| 指標 | 定義 |
|---|---|
| 基準値 | 決勝前30日間の閲覧数の中央値 |
| ピーク倍率 | 決勝後の最大値 ÷ 基準値 |
| 半減日数 | ピークから、基準値との差が半分になるまでの日数 |
| 定着率 | 決勝90日後の前後7日間の平均 ÷ 基準値 |

最初は SQL ファイルだけで管理し、必要になったら dbt を入れる。

### 4.6 Google トレンド（補足）

- `international_top_terms` / `international_top_rising_terms` から、日本の決勝前後数日の分を取り出し、出場者名と照合する
- 実装前に、日本のデータの有無と保存期間を確認する。古い大会の分がなければ、直近の大会だけで使う
- クエリは必ず `refresh_date` で絞る

### 4.7 可視化（`src/charts.py`）

- 画像用：同じ配色・フォント・サイズで画像を出力し、出典を画像内に必ず入れる
- 探索用：Looker Studio を BigQuery につなぐ

## 5. ディレクトリ構成

```
m1-afterglow/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── docs/design.md
├── data/
│   ├── master/       # finalists.csv, overrides.csv
│   └── raw/          # API から取った生データ
├── src/
├── sql/
│   ├── staging/
│   └── marts/
├── tests/
│   └── fixtures/     # API 応答のサンプル
├── outputs/charts/
└── .claude/
    ├── settings.json
    ├── hooks/
    └── skills/
```

## 6. 技術スタック

| 用途 | 使うもの |
|---|---|
| 言語・環境 | Python 3.12、uv |
| HTTP | httpx |
| データ処理 | pandas |
| BigQuery | google-cloud-bigquery、bq コマンド |
| 可視化 | matplotlib、Looker Studio |
| テスト・整形 | pytest、ruff |

## 7. ハーネス

AI（Claude Code）と一緒に開発するための仕組み。
CLAUDE.md で方針を伝え、破ると困るルールはフックで機械的に守らせる。

### 7.1 CLAUDE.md

- プロジェクトの目的と4つの問い
- データのルール（3章の「守ること」）
- BigQuery のルール：実行前に読み込み量を確認する、`SELECT *` を使わない
- 発信のルール：出場者を順位付けして揶揄しない、出典を必ず書く、非公式であることを明記する

### 7.2 フック

| タイミング | 内容 |
|---|---|
| Bash の実行前（実装済み） | `git push`・`gh pr create` など、リモートに反映する操作を止める（`.claude/hooks/block_push.py`） |
| `bq query` の実行前 | dry run で読み込み量を確認し、1GB を超えたら止める |
| `bq query` の実行前 | `bigquery-public-data.wikipedia` を含むクエリを止める |
| ファイル編集の前 | `data/raw/` と `data/master/finalists.csv` の直接編集を止める（取得スクリプト経由でのみ更新） |
| コミットの前 | 秘密情報らしき文字列やキーファイルが含まれていないか確認する |
| コード編集の後 | ruff と pytest を実行する |

### 7.3 スキル

同じ作業を3回したらスキルにする。候補は次のとおり。

- `/fetch-year <年>`：指定した大会のマスタと閲覧数を取得し、BigQuery に読み込む
- `/make-chart`：決まった形式で X 用の画像を作る
- `/check-post`：投稿文と画像を発信ルールに照らして確認する

### 7.4 権限

- 許可：Python の実行、pytest、ruff、`bq query --dry_run`、git の status / diff / log / add / commit / switch / branch
- 確認が必要：BigQuery への書き込み、ファイルの削除
- 禁止：`data/raw/` の削除、`git push` などリモートに反映する操作

### 7.5 git の運用

- 作業とコミットは Claude Code がローカルで行う
- push と公開は本人が自分のターミナルで行う（`.claude/settings.json` の deny ルールとフックの二重で防ぐ）

## 8. テストとデータ品質

| 種類 | 内容 |
|---|---|
| 取得処理 | `tests/fixtures/` の API 応答サンプルで試し、本物の API は呼ばない |
| 計算 | 小さな架空データで、倍率・半減日数・定着率が正しいか確かめる |
| マスタ | 各大会の決勝進出者が9〜10組、最終順位に重複がない、決勝日が12月 |
| 閲覧数 | 日付の抜けがない、閲覧数が負でない、全員の記事名が解決できている |

## 9. 進め方

| 段階 | 内容 | 完了の目安 |
|---|---|---|
| 1 | 環境構築とハーネスの土台（CLAUDE.md、フック） | テストとフックが動く |
| 2 | 出場者マスタの取得 | 2015年以降の全大会の finalists.csv ができる |
| 3 | 閲覧数の取得と BigQuery への読み込み | BigQuery で全データを集計できる |
| 4 | 指標の計算と可視化 | 4つの問いに答えるグラフができる |
| 5 | 今年の決勝（12月下旬）の追跡 | 決勝後の推移を過去大会と比べて発信する |

## 10. 未決事項

- Wikipedia の各大会の記事名と表の構成（年ごとの違い）
- Google トレンド公開データにおける日本のデータの有無と保存期間
- BigQuery を通常アカウントに切り替える時期（サンドボックスの60日制限との兼ね合い）
- dbt を導入するかどうか

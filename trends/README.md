# SPIDER Trend Probe v0.1

既存の有料 SocialData API に触れない、公開トレンド情報の取得・解析基盤。追加のAPIキーや外部Python依存なし。

- Google Trends 日本向け公式RSS: 検索急上昇ワード、フィード内順序、概算検索回数、発行日時
- Yahoo!リアルタイム検索: HTMLに含まれるトレンド順位と急上昇ワード（15分ごとに1回、解析済みキーワードのみ公開）

Googleのフィード内順序はXのランキング順位や検索量順ではない。Yahoo!もサービス側のランキングであり、X公式の正確な投稿数を意味しない。

## 手動検証

リポジトリルートで実行する。

```bash
python3 -m unittest trends.test_collect -v
python3 -m trends.collect --source google --show
python3 -m trends.collect --source yahoo --show
```

保存済みレスポンスを使ってネットワーク非接続で検証する場合は `--input /path/to/response` を追加する。取得/解析失敗は非ゼロ終了し、以前の最新結果を上書きしない。再試行やアクセス制限の回避は行わない。

## 出力

- `private/trends/latest/{source}.json`: 最新成功スナップショット
- `private/trends/history/{source}/YYYY-MM-DD.jsonl`: UTC日別の成功履歴

JSONには出典、取得時刻、前回取得時刻、キーワード、リスト区分、順位/フィード順序、前回位置、上昇幅、初回/新規/継続区分を記録する。Googleのみ概算トラフィック・発行日時の原表記を格納する。正の上昇幅は前回より上位になったことを示す。初回は比較基準のため全件 baseline とする。

ローカル既定出力は既存の .gitignore によって公開コミット対象外。定期実行は専用データブランチへ上記の解析結果のみ格納する。生HTML、人気ポストの本文、アカウント情報は保存しない。

## GitHub Actions

`Trend probe (manual, free sources)` はPRでネットワーク不要の単体テストのみ実行する。デフォルトブランチへ導入後は手動ディスパッチで単一ソースの疎通確認も可能。標準runnerを使用し、有料APIは利用しない。この手動ワークフローには定期実行、外部への投稿、データブランチ更新は設定しない。手動実行のログは取得件数のみ。

Yahoo!の自動取得にはサービス側の利用条件上の懸念が残る。対象ページへの単発リクエストを15分ごとに1回とし、失敗時の再試行、認証やアクセス制限の回避は行わない。利用条件に適合しない場合は停止・正式な取得経路へ切り替える。Googleトレンド公式ヘルプ: https://support.google.com/trends/answer/3076011?hl=ja

## 今後

対応ソースの追加、外部への配信、精度評価は運用状況を確認して進める。

## 定期運用・Dot連携

`SPIDER public trend collection` は標準GitHub-hosted runnerで日本のGoogle Trends公式RSSとYahoo!リアルタイム検索を毎時06・21・36・51分（15分間隔、UTC/JST共通の分）に収集。ソースごとの成功時のみ専用の公開 `trend-data` ブランチへ解析結果をコミットする。GitHub Actionsの混雑で遅延することがある。

- 最新: `trend-data:trends/latest/google.json` / `trend-data:trends/latest/yahoo.json`
- 履歴: `trend-data:trends/history/{google,yahoo}/YYYY-MM-DD.jsonl`（UTC日付、現行ツリー14日間）
- 最新JSON: https://raw.githubusercontent.com/pinogame1945-dotcom/SPIDER/trend-data/trends/latest/google.json

Dotは最新の取得時刻と直近4回程度の成功観測を参照する。60分以上古い結果は集客判断に利用しない。前回との差分は同じソース内の順位/フィード順序のみを比較する。

Yahoo!最新JSON: https://raw.githubusercontent.com/pinogame1945-dotcom/SPIDER/trend-data/trends/latest/yahoo.json

片方だけ失敗した場合は他方の成功データのみ更新し、失敗側の最後の成功データを保持する。両方失敗した場合はワークフローを失敗扱いにする。手動の疎通テスト結果は公開データブランチに書き込まない。

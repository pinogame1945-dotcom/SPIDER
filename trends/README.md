# SPIDER Trend Probe v0.1

既存の有料 SocialData API に触れない、公開トレンド情報の一回取得・解析試作。追加のAPIキーや外部Python依存なし。

- Google Trends 日本向け公式RSS: 検索急上昇ワード、フィード内順序、概算検索回数、発行日時
- Yahoo!リアルタイム検索: HTMLに含まれるトレンド順位と急上昇ワード（手動の一回取得検証のみ）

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

出力は既存の .gitignore によって公開コミット対象外。生HTML、人気ポストの本文、アカウント情報は保存しない。

## GitHub Actions

`Trend probe (manual, free sources)` はPRでネットワーク不要の単体テストのみ実行する。デフォルトブランチへ導入後は手動ディスパッチで単一ソースの疎通確認も可能。標準runnerを使用し、有料API、定期実行、外部への投稿、データブランチ更新は未設定。手動実行のログは取得件数のみ。

Yahoo!については自動収集に関するサービス側の利用条件を確認する必要があるため、定期運用には組み込まない。Googleトレンド公式ヘルプ: https://support.google.com/trends/answer/3076011?hl=ja

## 今後

定期実行の承認後、Google RSSなど利用可能なソースを対象に、公開用の最小限JSON、鮮度チェック、履歴保持方針、PLUTUSとの連携を別途追加する。

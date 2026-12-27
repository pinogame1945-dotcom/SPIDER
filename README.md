# SPIDER

公開ビジネスアカウントのフォロー関係を対象とするSNSネットワーク研究ツール。

## GitHub Actionsで接続確認

1. Settings → Secrets and variables → Actions → New repository secret
2. Name: `SOCIALDATA_API_KEY`、Secret: SocialDataのAPIキー
3. Actions → SocialData API probe (paid) → Run workflow
4. 公開の研究対象アカウントのハンドルを入力する（例: osabori_code）

手動のテストはプロフィールとフォロー先1ページを取得するため課金される場合がある。
また、main の `requests/probe.txt` を変更してコミットした場合も、ファイルに指定した1アカウントの有料接続テストが1回起動する。通常のコード変更では起動しない。
ログには件数と状態のみ表示し、生データは公開・保存しない。定期実行は未設定。

## VMなどでデータを蓄積する

Python 3.10以上、外部ライブラリ不要。

```bash
git clone https://github.com/pinogame1945-dotcom/SPIDER.git
cd SPIDER
read -rs SOCIALDATA_API_KEY
export SOCIALDATA_API_KEY
python spider.py collect osabori_code --pages 3
python spider.py report
```

- `private/spider.sqlite3`: 公開プロフィール、フォロー関係、取得状態
- `private/report/network.html`: 観測した関係の図
- `private/report/edges.csv`: 最新スキャンの観測エッジ
- `private/report/coverage.csv`: 取得件数・取得範囲

対象ごとに collect を手動実行する。上限は1〜10ページ。非公開アカウントは保存しない。同一IDのプロフィールは重複保存せず、スキャンごとに関係を重複排除する。途中終了したスキャンは完全な一覧と解釈しない。フォロー関係だけで協調行動や収益実績を断定しない。
フォロー一覧の概算費用は取得済み行数に暫定単価を掛けたもの。プロフィール費用などは含まない。実際の請求はSocialDataで確認する。

公開リポジトリにはコードとテストのみを置き、APIキー・収集データ・個別アカウントの分析成果物はコミットしない。
投稿の収集、再帰クロール、永続的なGitHub Actions収集はいずれも未実装。API利用条件を確認してから収集する。

## テスト

```bash
python -m unittest -v
```

模擬レスポンスでページング・重複排除・非公開除外・取得上限・レポートを検証する。実APIは別途手動テスト。

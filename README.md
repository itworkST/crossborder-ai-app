# 🚀 CrossBorder-AI

**日本のフリマ相場（ヤフオク / メルカリ）と海外EC（eBay）の価格差を自動検出し、無在庫（受注発注）で自動出品・自動監視・自動取り下げまでを完全ノータッチで行うAWSサーバーレス自動化システム。**

個人開発として要件定義・実装・本番デプロイ・障害対応までを一人で担当。ローカルPC常時起動が前提の初期実装から、**AWS Lambda + EventBridgeによる24時間サーバーレス運用**への移行、実際のeBay API仕様変更に起因する本番障害の発見・修正・再検証まで、一連の運用改善サイクルを継続的に実施している。

---

## 🏗️ 本番アーキテクチャ（AWS Lambda / サーバーレス）

```mermaid
graph TD
    EB1["EventBridge<br/>毎日12:00 JST"] -->|invoke| LambdaA["Lambda: crossborder-ai-autolist<br/>新規出品エンジン"]
    LambdaA -->|スクレイピング| Sources["ヤフオク / メルカリ<br/>相場データ"]
    LambdaA -->|為替取得| FX["ExchangeRate-API<br/>USD/JPY"]
    LambdaA -->|純利益3000円以上判定| Judge{"採算判定"}
    Judge -->|OK| EbayAPI1["eBay Trading API<br/>AddFixedPriceItem"]
    EbayAPI1 -->|実出品| Ebay["eBay 実出品"]
    LambdaA -->|出品履歴保存| DDB1["DynamoDB<br/>listings / history"]
    LambdaA -->|通知| Discord["Discord Webhook"]
    LambdaA -->|トークン期限自己診断| TokenCheck{"残り14日以内"}
    TokenCheck -->|Yes| Discord

    EB2["EventBridge<br/>5分間隔"] -->|invoke| LambdaB["Lambda: crossborder-ai-monitor<br/>在庫・売却監視エンジン"]
    DDB1 -->|出品中リスト取得| LambdaB
    LambdaB -->|1 GetItemで売却検知| SoldCheck{"売却済み"}
    SoldCheck -->|Yes| Discord
    LambdaB -->|2 404/売り切れワード/価格再取得| StockCheck{"仕入れ元に異常"}
    StockCheck -->|価格高騰で採算割れ含む| EbayAPI2["eBay Trading API<br/>EndFixedPriceItem"]
    EbayAPI2 -->|自動取り下げ| Ebay
    StockCheck -->|Yes| Discord
```

**設計上のポイント**
- 出品(daily)と監視(5分毎)を**別Lambdaに分離**し、障害の影響範囲を局所化
- 状態はDynamoDB（`crossborder-listings`=出品中リスト、`crossborder-history`=重複出品防止）に一元化し、ローカルPCの起動有無に一切依存しない
- eBay側の実出品数とDynamoDB監視対象数を突き合わせ、監視漏れ（サイレントに売却検知/自動取り下げが効かない出品）がないことを運用時に検証

---

## 🧩 このプロジェクトで実際に直面し、解決した課題

個人開発だが「動くものを作って終わり」ではなく、**本番運用で実際に起きた障害を発見→原因特定→修正→再検証**するサイクルを回している。

| 課題 | 原因 | 対応 |
|---|---|---|
| ローカルPC常時起動が前提で、Mac閉鎖時に自動出品が止まる | `launchd`によるローカル実行のみの設計だった | AWS Lambda + EventBridgeへ移行。移行時に**ローカルcronとAWS Lambdaの二重出品リスク**を発見し、ローカル側のスケジュール実行を完全停止 |
| 特定カテゴリ（トレーディングカード）でeBay出品APIが失敗 | eBayが2023-10-23に仕様変更し、`ConditionID`が旧値のままだと出品が無効化される | 実際の`AddFixedPriceItem`失敗レスポンスを解析し、`ConditionID`と`ConditionDescriptors`要件を修正。安全な`VerifyAddFixedPriceItem`（検証専用API）で全出品カテゴリを再検証する仕組み化 |
| eBayカテゴリIDが廃止され、出品時に警告 | eBay側のカテゴリ体系変更（旧ID→新IDへの統合） | `VerifyAddFixedPriceItem`で警告を検知し、新カテゴリIDへ修正 |
| Lambdaデプロイスクリプトが`ResourceConflictException`で失敗することがある | コード更新と設定更新のAPIを連続実行し、AWS側の反映待ちをしていなかった | `aws lambda wait function-updated`を挟むよう修正し、再現しないことを確認 |
| eBayトークン失効時に気づく手段がない | 失効に対する通知の仕組みが存在しなかった | 毎日の出品処理内で`GetTokenStatus`により残り日数を自己診断し、期限14日前からDiscordへ自動警告する仕組みを追加 |
| 監視間隔30分では売却検知が遅い | 初期実装のポーリング間隔が粗かった | 仕入れ元サイトへのアクセス負荷（ブロックリスク）とのトレードオフを踏まえ5分間隔へ短縮。EventBridgeルール切替時の権限設定漏れも実行後に検知・即修正 |

---

## 🛠️ 技術スタック

- **言語**: Python 3.12
- **クラウド**: AWS Lambda, Amazon EventBridge（cron/rate定期実行）, Amazon DynamoDB
- **外部API**: eBay Trading API（XML, `AddFixedPriceItem`/`EndFixedPriceItem`/`GetItem`/`UploadSiteHostedPictures`/`GetTokenStatus`）, ExchangeRate-API（為替）, Discord Webhook
- **スクレイピング**: requests / BeautifulSoup（Yahoo Auctions, PayPayフリマ, メルカリ）, JSON-LD構造化データ（`application/ld+json`）による価格再取得
- **監視・運用**: CloudWatch Logs, EventBridgeメトリクスによる障害検知

---

## 📁 ディレクトリ構造

```text
crossborder-ai-app/
├── lambda/                        # 【本番】AWSサーバーレスパイプライン
│   ├── handler.py                 # Lambda A: 毎日12:00 JST 新規出品エンジン
│   ├── monitor.py                 # Lambda B: 5分毎 売却検知・在庫/価格監視エンジン
│   ├── deploy.sh                  # 両Lambda + IAMロール + EventBridgeルールの冪等デプロイ
│   └── requirements.txt
├── scripts/                       # ローカル開発・検証用パイプライン（本番はlambda/側）
│   ├── fx_rates.py                # 為替レート(USD/JPY)取得
│   ├── real_scraper.py            # ヤフオク/メルカリ実スクレイピング
│   ├── price_checker.py           # 手数料・送料・純利益計算
│   ├── ai_copywriter.py           # 英文タイトル・商品説明のルールベース自動生成
│   ├── ebay_uploader.py           # eBay Trading API 出品（カテゴリ別ConditionID/ItemSpecifics管理）
│   ├── stock_monitor.py           # 在庫切れ・価格高騰の監視ロジック
│   ├── sale_checker.py            # GetItemによる売却検知
│   ├── listings_store.py          # 出品中リストのローカル永続化（本番はDynamoDB）
│   ├── notifier.py                # Discord Webhook通知
│   └── main.py                    # ローカル一括実行エントリーポイント
├── data/                          # ローカルパイプライン用の状態ファイル（本番はDynamoDB）
├── requirements.txt
└── CLAUDE.md                      # アーキテクチャ・運用判断の詳細ドキュメント
```

---

## 🛡️ 無在庫（自己資金0円）運用の安全機能

1. **初期費用0円モデル**: 海外で売れて入金された後に日本のフリマから仕入れるため、事前の商品購入資金は不要
2. **重複出品防止**: DynamoDB上の出品履歴と突き合わせ、同一商品を二重に出品しない
3. **在庫切れ・キャンセル防止**: 仕入れ元が売り切れた場合、海外出品を自動取り下げ（`EndFixedPriceItem`）
4. **仕入れ値高騰対策**: 仕入れ元の価格を再取得し、純利益が閾値を下回ったら自動取り下げ
5. **トークン失効の自己診断**: eBay認証トークンの残り有効期限を毎日チェックし、期限が近づくとDiscordへ警告

---

## 🚀 実行手順（ローカル検証用）

```bash
pip3 install -r requirements.txt
python3 scripts/main.py --mode search     # お宝商品発掘スキャンのみ
python3 scripts/main.py --mode monitor    # 出品中商品の売却/在庫監視のみ
```

本番相当のAWS Lambdaへのデプロイ:
```bash
bash lambda/deploy.sh
```

詳細な設計判断・運用ルールは [`CLAUDE.md`](./CLAUDE.md) を参照。

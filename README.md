# 🚀 Project CrossBorder-AI (CrossBorder Engine)

**「円安 × SEプログラミング × Antigravity AIエージェント」** による自動価格差発掘＆完全無在庫（受注発注）リスク管理を組み合わせた高利益率の越境物販（輸出・輸入EC）自動化システム。

---

## 📌 システムアーキテクチャ (完全無在庫・リスクゼロ運用)

```mermaid
graph TD
    Sub1[日本フリマ / ヤフオク相場] -->|価格・在庫データ| PythonBot[Python 利益価格差スクレーパー Bot]
    Sub2[海外EC / eBay相場 (USD)] -->|ドル相場データ| PythonBot
    FX[為替API (open.er-api)] -->|リアルタイムUSD/JPY| PythonBot
    
    PythonBot -->|純利益3,000円以上判定| DiscordAlert[Discord / コンソール高利益商品自動通知]
    PythonBot -->|商品メタデータ| AIEngine[AI 英文セールスコピー自動生成エンジン]
    AIEngine -->|自動生成タイトル・説明文| Listing[無在庫自動出品モジュール]
    
    %% 無在庫リスク管理ループ
    Listing -->|出品中商品リスト| StockMonitor[24時間 無在庫リスク自動監視Bot]
    StockMonitor -->|仕入れ元売り切れ検出| Cancel[🛑 海外出品を自動非公開/取り下げ]
    StockMonitor -->|仕入れ価格高騰検出| Reprice[📈 販売価格の自動値上げ補正]
```

---

## 📁 ディレクトリ構造

```text
crossborder-ai-app/
├── data/
│   └── sample_products.json       # テスト・シミュレーション用商品データ (仕入れ元URL・在庫状態含む)
├── scripts/
│   ├── fx_rates.py                # 為替レート(USD/JPY)自動取得モジュール
│   ├── price_checker.py           # プラットフォーム手数料・国際送料・純利益計算コア
│   ├── ai_copywriter.py           # 海外バイヤー向け英文タイトル・商品説明自動生成
│   ├── stock_monitor.py           # 🛡️ 無在庫リスク自動防止モジュール (在庫切れ・価格変更監視)
│   ├── notifier.py                # Discord Webhook & コンソール通知 (お宝発見 & リスク警報)
│   └── main.py                    # bot一括実行メインエントリーポイント
├── requirements.txt               # Python依存ライブラリ
└── README.md                      # 本ドキュメント
```

---

## 🛠️ 実行手順

### 1. 利益発掘 ＆ 無在庫リスク監視Botの実行 (一括実行)
```bash
python3 scripts/main.py
```

### 2. モード別実行
- **お宝商品発掘スキャンのみ** (`--mode search`):
  ```bash
  python3 scripts/main.py --mode search
  ```
- **出品中の無在庫リスク監視のみ** (`--mode monitor`):
  ```bash
  python3 scripts/main.py --mode monitor
  ```

---

## 🛡️ 無在庫（自己資金0円）運用の安全機能
1. **初期費用0円モデル**: 海外で売れて入金された後に日本のフリマから仕入れるため、事前の商品購入資金は不要です。
2. **在庫切れキャンセル防止**: 日本の仕入れ元で商品が売れた場合、海外出品を即座に自動取り下げ(`UNPUBLISH`)。
3. **仕入れ値高騰対策**: 日本の仕入れ値が上がった場合、販売価格を自動補正または利益割り込み時に自動取り下げ。

#!/bin/bash
# ============================================================
# CrossBorder-AI 起動スクリプト
# 使い方:
#   ./start.sh list   → お宝発掘 + eBay本番出品
#   ./start.sh watch  → 売却監視 + LINE通知 + 在庫切れ削除
#   ./start.sh all    → 出品 → そのまま監視ループ
#   ./start.sh cron   → crontab登録（毎日12時に自動出品）
# ============================================================

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

MODE="${1:-all}"

echo ""
echo "🚀 ============================================================"
echo "   CrossBorder-AI 全自動eBay物販システム"
echo "   ============================================================"
echo ""

# 依存ライブラリ確認
pip3 install -r requirements.txt -q

# cron登録モード
if [ "$MODE" = "cron" ]; then
    echo "⏰ 毎日12:00に自動実行するcronジョブを登録します..."
    CRON_CMD="0 12 * * * /bin/bash $PROJECT_DIR/start.sh list >> $PROJECT_DIR/output/cron.log 2>&1"
    # 既存のcronから重複を除いてから追加
    (crontab -l 2>/dev/null | grep -v "crossborder-ai-app"; echo "$CRON_CMD") | crontab -
    echo "✅ cronジョブ登録完了！毎日12:00に自動でお宝スキャン → eBay出品が実行されます。"
    echo "   確認: crontab -l"
    echo ""
    exit 0
fi

# Chrome接続確認
echo "🔌 ログイン済みChromeへの接続を確認中..."
if ! curl -s http://127.0.0.1:9222/json > /dev/null 2>&1; then
    echo ""
    echo "⚠️  Chromeが起動していません。以下のコマンドで起動してください:"
    echo ""
    echo '   /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222'
    echo ""
    echo "   起動後、eBay(itsu37)にログインしてから、もう一度このスクリプトを実行してください。"
    echo ""
    exit 1
fi

echo "✅ Chrome接続OK！"
echo ""

# メイン実行
case "$MODE" in
    list)
        echo "📋 モード: お宝発掘 + eBay本番出品"
        python3 scripts/run.py --list
        ;;
    watch)
        echo "🛡️ モード: 売却監視 + LINE通知 + 在庫切れ自動削除"
        python3 scripts/run.py --watch
        ;;
    all|*)
        echo "🔄 モード: 出品 + 売却監視（完全自動）"
        python3 scripts/run.py --all
        ;;
esac

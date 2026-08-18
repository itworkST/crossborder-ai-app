#!/bin/bash
# 毎日 12:00 に「1日1商品限定」で自動探索・本物写真取得・出品・Discord通知を行うcronジョブの自動登録

PROJECT_DIR="/Users/sotanagai/Desktop/crossborder-ai-app"
CRON_CMD="0 12 * * * cd $PROJECT_DIR && /usr/bin/python3 $PROJECT_DIR/scripts/main.py --scrape --auto-list --max-items 1 >> $PROJECT_DIR/daily_cron.log 2>&1"

# 既存のcrontabを取得し重複防止
(crontab -l 2>/dev/null | grep -v "crossborder-ai-app" ; echo "$CRON_CMD") | crontab -

echo "✅ 毎日昼12:00に「1日1商品のみ自動出品・Discord通知」を行うスケジュールを設定完了しました！"

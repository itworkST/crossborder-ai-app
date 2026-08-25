#!/bin/bash
# macOS標準推奨スケジューラ launchd (LaunchAgent) の自動設定
# cronのパーミッションエラー (Operation not permitted) を完全回避

PLIST_PATH="$HOME/Library/LaunchAgents/com.crossborder.autolist.plist"
PROJECT_DIR="/Users/sotanagai/Desktop/crossborder-ai-app"
PYTHON_BIN="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"

cat <<EOF > "$PLIST_PATH"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.crossborder.autolist</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON_BIN</string>
        <string>$PROJECT_DIR/scripts/main.py</string>
        <string>--scrape</string>
        <string>--auto-list</string>
        <string>--max-items</string>
        <string>1</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$PROJECT_DIR</string>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>12</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>
    <key>StandardOutPath</key>
    <string>$PROJECT_DIR/launchd_output.log</string>
    <key>StandardErrorPath</key>
    <string>$PROJECT_DIR/launchd_error.log</string>
</dict>
</plist>
EOF

# 既存のサービスをアンロードしてから新規ロード
launchctl unload "$PLIST_PATH" 2>/dev/null
launchctl load "$PLIST_PATH"

echo "✅ macOS推奨 launchd デーモンの登録を完了しました！毎日 12:00 に全自動で起動します。"

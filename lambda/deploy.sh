#!/bin/bash
# CrossBorder-AI Lambda デプロイスクリプト
# 使い方: bash lambda/deploy.sh
# crossborder-ai-autolist (handler.py, 毎日12:00 JST) と
# crossborder-ai-monitor (monitor.py, 30分ごと) の両方をデプロイする。

set -e

REGION="ap-northeast-1"
ACCOUNT_ID="396608807878"
FUNCTION_NAME="crossborder-ai-autolist"
ROLE_NAME="crossborder-ai-lambda-role"
RUNTIME="python3.12"
TIMEOUT=300    # 5分
MEMORY=512     # 512MB
BUILD_DIR="/tmp/crossborder-lambda-build"
ZIP_FILE="/tmp/crossborder-lambda.zip"

MONITOR_FUNCTION_NAME="crossborder-ai-monitor"
MONITOR_BUILD_DIR="/tmp/crossborder-lambda-monitor-build"
MONITOR_ZIP_FILE="/tmp/crossborder-lambda-monitor.zip"

echo "🚀 CrossBorder-AI Lambda デプロイ開始..."

# ========== Step 1: IAMロール作成 ==========
echo "📋 Step 1: IAMロール確認・作成..."
ROLE_ARN=$(aws iam get-role --role-name "$ROLE_NAME" --query 'Role.Arn' --output text 2>/dev/null || echo "")

if [ -z "$ROLE_ARN" ]; then
    echo "  → IAMロールを新規作成します..."
    TRUST_POLICY='{
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Service": "lambda.amazonaws.com"},
            "Action": "sts:AssumeRole"
        }]
    }'
    ROLE_ARN=$(aws iam create-role \
        --role-name "$ROLE_NAME" \
        --assume-role-policy-document "$TRUST_POLICY" \
        --query 'Role.Arn' --output text)
    aws iam attach-role-policy \
        --role-name "$ROLE_NAME" \
        --policy-arn "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
    echo "  → IAMロール作成完了: $ROLE_ARN"
    sleep 10  # IAMロールの伝播を待機
else
    echo "  → 既存IAMロールを使用: $ROLE_ARN"
fi

# ========== Step 2: 依存パッケージのインストール & zip作成 ==========
echo "📦 Step 2: パッケージビルド & zipパッケージ作成..."
rm -rf "$BUILD_DIR" && mkdir -p "$BUILD_DIR"

# 依存パッケージをLambda(Linux x86_64 Python3.12)向けバイナリでインストール
pip3 install -r lambda/requirements.txt \
    -t "$BUILD_DIR" \
    --platform manylinux2014_x86_64 \
    --python-version 3.12 \
    --only-binary=:all: \
    --quiet

# ハンドラーをコピー
cp lambda/handler.py "$BUILD_DIR/handler.py"

# zipを作成
cd "$BUILD_DIR"
zip -r "$ZIP_FILE" . > /dev/null
cd - > /dev/null

echo "  → zipサイズ: $(du -sh $ZIP_FILE | cut -f1)"

# ========== Step 3: Lambda関数の作成 or 更新 ==========
echo "⚡ Step 3: Lambda関数のデプロイ..."
EXISTING=$(aws lambda get-function --function-name "$FUNCTION_NAME" --region "$REGION" 2>/dev/null || echo "")

if [ -z "$EXISTING" ]; then
    echo "  → 新規Lambda関数を作成します..."
    aws lambda create-function \
        --function-name "$FUNCTION_NAME" \
        --runtime "$RUNTIME" \
        --role "$ROLE_ARN" \
        --handler "handler.handler" \
        --zip-file "fileb://$ZIP_FILE" \
        --timeout "$TIMEOUT" \
        --memory-size "$MEMORY" \
        --region "$REGION" \
        --description "CrossBorder-AI 毎日12:00 JST 全自動出品エンジン" \
        > /dev/null
    echo "  → Lambda関数 作成完了!"
else
    echo "  → 既存Lambda関数のコードを更新します..."
    aws lambda update-function-code \
        --function-name "$FUNCTION_NAME" \
        --zip-file "fileb://$ZIP_FILE" \
        --region "$REGION" \
        > /dev/null
    echo "  → Lambda関数 更新完了!"
fi

aws lambda wait function-updated --function-name "$FUNCTION_NAME" --region "$REGION"

# ========== Step 4: 環境変数の設定 ==========
echo "🔐 Step 4: Lambda環境変数（APIキー）を設定..."

# .envファイルから読み込み
source "$(dirname "$0")/../.env" 2>/dev/null || true

aws lambda update-function-configuration \
    --function-name "$FUNCTION_NAME" \
    --region "$REGION" \
    --environment "Variables={
        EBAY_USER_TOKEN=$EBAY_USER_TOKEN,
        DISCORD_WEBHOOK_URL=$DISCORD_WEBHOOK_URL,
        EBAY_APP_ID=$EBAY_APP_ID,
        EBAY_DEV_ID=$EBAY_DEV_ID,
        EBAY_CERT_ID=$EBAY_CERT_ID
    }" \
    > /dev/null

echo "  → 環境変数の設定完了!"

# ========== Step 5: EventBridgeルールの設定 ==========
echo "⏰ Step 5: EventBridgeスケジュール（毎日12:00 JST）を設定..."

RULE_NAME="crossborder-daily-noon"

# ルールを作成（cron: 毎日 03:00 UTC = 12:00 JST）
RULE_ARN=$(aws events put-rule \
    --name "$RULE_NAME" \
    --schedule-expression "cron(0 3 * * ? *)" \
    --state ENABLED \
    --description "CrossBorder-AI 毎日12:00 JST 自動トリガー" \
    --region "$REGION" \
    --query 'RuleArn' --output text)

# LambdaへのEventBridge実行権限を付与
aws lambda add-permission \
    --function-name "$FUNCTION_NAME" \
    --statement-id "eventbridge-daily-trigger" \
    --action "lambda:InvokeFunction" \
    --principal "events.amazonaws.com" \
    --source-arn "$RULE_ARN" \
    --region "$REGION" \
    > /dev/null 2>&1 || true  # 既存の場合はスキップ

# EventBridgeターゲットにLambdaを設定
LAMBDA_ARN="arn:aws:lambda:$REGION:$ACCOUNT_ID:function:$FUNCTION_NAME"
aws events put-targets \
    --rule "$RULE_NAME" \
    --region "$REGION" \
    --targets "Id=CrossBorderLambda,Arn=$LAMBDA_ARN" \
    > /dev/null

echo "  → EventBridgeスケジュール設定完了! (毎日 03:00 UTC = 12:00 JST)"

# ========== Step 6: monitor.py のパッケージビルド & zip作成 ==========
echo "📦 Step 6: crossborder-ai-monitor パッケージビルド & zipパッケージ作成..."
rm -rf "$MONITOR_BUILD_DIR" && mkdir -p "$MONITOR_BUILD_DIR"

pip3 install -r lambda/requirements.txt \
    -t "$MONITOR_BUILD_DIR" \
    --platform manylinux2014_x86_64 \
    --python-version 3.12 \
    --only-binary=:all: \
    --quiet

# monitor.py を handler.py としてコピー(Handlerは両関数とも handler.handler)
cp lambda/monitor.py "$MONITOR_BUILD_DIR/handler.py"

cd "$MONITOR_BUILD_DIR"
zip -r "$MONITOR_ZIP_FILE" . > /dev/null
cd - > /dev/null

echo "  → zipサイズ: $(du -sh $MONITOR_ZIP_FILE | cut -f1)"

# ========== Step 7: crossborder-ai-monitor 関数の作成 or 更新 ==========
echo "⚡ Step 7: crossborder-ai-monitor 関数のデプロイ..."
MONITOR_EXISTING=$(aws lambda get-function --function-name "$MONITOR_FUNCTION_NAME" --region "$REGION" 2>/dev/null || echo "")

if [ -z "$MONITOR_EXISTING" ]; then
    echo "  → 新規Lambda関数を作成します..."
    aws lambda create-function \
        --function-name "$MONITOR_FUNCTION_NAME" \
        --runtime "$RUNTIME" \
        --role "$ROLE_ARN" \
        --handler "handler.handler" \
        --zip-file "fileb://$MONITOR_ZIP_FILE" \
        --timeout 120 \
        --memory-size "$MEMORY" \
        --region "$REGION" \
        --description "CrossBorder-AI 30分ごと 無在庫リスク監視・売却検知エンジン" \
        > /dev/null
    echo "  → Lambda関数 作成完了!"
else
    echo "  → 既存Lambda関数のコードを更新します..."
    aws lambda update-function-code \
        --function-name "$MONITOR_FUNCTION_NAME" \
        --zip-file "fileb://$MONITOR_ZIP_FILE" \
        --region "$REGION" \
        > /dev/null
    echo "  → Lambda関数 更新完了!"
fi

aws lambda wait function-updated --function-name "$MONITOR_FUNCTION_NAME" --region "$REGION"

# ========== Step 8: crossborder-ai-monitor の環境変数設定 ==========
echo "🔐 Step 8: crossborder-ai-monitor 環境変数（APIキー）を設定..."
source "$(dirname "$0")/../.env" 2>/dev/null || true

aws lambda update-function-configuration \
    --function-name "$MONITOR_FUNCTION_NAME" \
    --region "$REGION" \
    --environment "Variables={
        EBAY_USER_TOKEN=$EBAY_USER_TOKEN,
        DISCORD_WEBHOOK_URL=$DISCORD_WEBHOOK_URL
    }" \
    > /dev/null

echo "  → 環境変数の設定完了!"

# ========== Step 9: crossborder-ai-monitor 用 EventBridgeルール（5分ごと）==========
echo "⏰ Step 9: EventBridgeスケジュール（5分ごと）を設定..."

MONITOR_RULE_NAME="crossborder-monitor-5min"

MONITOR_RULE_ARN=$(aws events put-rule \
    --name "$MONITOR_RULE_NAME" \
    --schedule-expression "rate(5 minutes)" \
    --state ENABLED \
    --description "CrossBorder-AI 5分ごと在庫監視" \
    --region "$REGION" \
    --query 'RuleArn' --output text)

aws lambda add-permission \
    --function-name "$MONITOR_FUNCTION_NAME" \
    --statement-id "eventbridge-monitor-5min-trigger" \
    --action "lambda:InvokeFunction" \
    --principal "events.amazonaws.com" \
    --source-arn "$MONITOR_RULE_ARN" \
    --region "$REGION" \
    > /dev/null 2>&1 || true

MONITOR_LAMBDA_ARN="arn:aws:lambda:$REGION:$ACCOUNT_ID:function:$MONITOR_FUNCTION_NAME"
aws events put-targets \
    --rule "$MONITOR_RULE_NAME" \
    --region "$REGION" \
    --targets "Id=CrossBorderMonitor,Arn=$MONITOR_LAMBDA_ARN" \
    > /dev/null

echo "  → EventBridgeスケジュール設定完了! (5分ごと)"

# ========== Step 10: 動作テスト（手動invoke）==========
echo ""
echo "✅ =========================================="
echo "   デプロイ完了!"
echo "   Lambda関数①: $FUNCTION_NAME (毎日 12:00 JST / 03:00 UTC)"
echo "   Lambda関数②: $MONITOR_FUNCTION_NAME (5分ごと)"
echo "   リージョン: $REGION"
echo "==========================================="
echo ""
echo "🧪 $FUNCTION_NAME (出品) のテスト実行を行いますか？ ※実際にeBayへ本番出品されます (y/n)"
read -r TEST_CONFIRM
if [ "$TEST_CONFIRM" = "y" ]; then
    echo "⚡ Lambda関数を今すぐテスト実行します..."
    aws lambda invoke \
        --function-name "$FUNCTION_NAME" \
        --region "$REGION" \
        --log-type Tail \
        /tmp/lambda-test-response.json | python3 -c "
import sys, json, base64
r = json.load(sys.stdin)
if 'LogResult' in r:
    print(base64.b64decode(r['LogResult']).decode('utf-8', errors='replace'))
"
    echo "✅ テスト実行完了! Discordの通知をご確認ください！"
fi

echo ""
echo "🧪 $MONITOR_FUNCTION_NAME (売却検知・在庫監視) のテスト実行を行いますか？ (y/n)"
read -r MONITOR_TEST_CONFIRM
if [ "$MONITOR_TEST_CONFIRM" = "y" ]; then
    echo "⚡ Lambda関数を今すぐテスト実行します..."
    aws lambda invoke \
        --function-name "$MONITOR_FUNCTION_NAME" \
        --region "$REGION" \
        --log-type Tail \
        /tmp/lambda-monitor-test-response.json | python3 -c "
import sys, json, base64
r = json.load(sys.stdin)
if 'LogResult' in r:
    print(base64.b64decode(r['LogResult']).decode('utf-8', errors='replace'))
"
    echo "✅ テスト実行完了!"
fi

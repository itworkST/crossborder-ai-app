import os
import json
import requests
import logging
from typing import Dict, Any
from dotenv import load_dotenv
from price_checker import ProfitAnalysis
from stock_monitor import StockMonitor, StockAlert

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

logger = logging.getLogger(__name__)

class Notifier:
    """利益通知 ＆ 無在庫・在庫リスク警報モジュール (Discord Webhook & LINE Messaging API)"""

    def __init__(self):
        self.discord_webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
        self.line_channel_access_token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
        self.line_user_id = os.getenv("LINE_USER_ID")

    def notify_profit_item(self, item_analysis: ProfitAnalysis, ai_copy: Dict[str, str]):
        """高利益判定された商品を通知（Discord & LINE）"""
        self._print_profit_to_console(item_analysis, ai_copy)
        
        # 1. Discord Webhook (完全無料・制限なし・リッチカード通知)
        if self.discord_webhook_url:
            self._send_profit_to_discord(item_analysis, ai_copy)

        # 2. LINE Messaging API
        if self.line_channel_access_token and self.line_user_id:
            self._send_profit_to_line_messaging_api(item_analysis, ai_copy)

    def notify_stock_alert(self, alert: StockAlert):
        """無在庫取引における在庫切れ・価格変動警報を通知"""
        self._print_stock_alert_to_console(alert)

        if self.discord_webhook_url and alert.action_required != "OK":
            self._send_stock_alert_to_discord(alert)

        if self.line_channel_access_token and self.line_user_id and alert.action_required != "OK":
            self._send_stock_alert_to_line_messaging_api(alert)

    def _send_profit_to_discord(self, item: ProfitAnalysis, ai_copy: Dict[str, str]):
        """Discord Webhook へのリッチ埋め込みカード送信（1タップで購入先URLへ移動可能）"""
        source_url = item.source_url if item.source_url else "https://auctions.yahoo.co.jp/"
        
        payload = {
            "username": "CrossBorder-AI 発掘Bot",
            "avatar_url": "https://cdn-icons-png.flaticon.com/512/3063/3063823.png",
            "embeds": [
                {
                    "title": f"🔥 【お宝出品完了】 {item.title_jp}",
                    "url": source_url,
                    "color": 5814783,  # エメラルドグリーン
                    "description": f"✨ **想定純利益: +¥{item.net_profit_jpy:,.0f}** (利益率: {item.profit_margin_percent:.1f}%)\n仕入れ元で売却・価格高騰があった場合は自動で無在庫ガードが作動します。",
                    "fields": [
                        {"name": "💴 日本仕入れ価格", "value": f"¥{item.buy_price_jpy:,.0f}", "inline": True},
                        {"name": "💵 海外想定売価", "value": f"${item.sale_price_usd:.2f}", "inline": True},
                        {"name": "💱 為替レート", "value": f"1 USD = {item.usd_jpy_rate:.2f} 円", "inline": True},
                        {"name": "🔗 仕入れ元URL (タップして即購入)", "value": f"[仕入れ先商品ページを開く]({source_url})", "inline": False},
                        {"name": "📝 eBay掲載英文タイトル", "value": f"`{ai_copy.get('title_en', '')}`", "inline": False}
                    ],
                    "footer": {
                        "text": "Project CrossBorder-AI Engine • ノータッチ全自動運用中",
                        "icon_url": "https://cdn-icons-png.flaticon.com/512/1055/1055644.png"
                    }
                }
            ]
        }
        try:
            res = requests.post(self.discord_webhook_url, json=payload, timeout=5)
            if res.status_code in [200, 204]:
                logger.info("Successfully sent Discord profit webhook with source URL!")
                print("📱 【Discord送信成功】リッチ通知をDiscordチャンネルへ即時送信しました！")
            else:
                logger.warning(f"Discord webhook failed with status {res.status_code}: {res.text}")
        except Exception as e:
            logger.error(f"Error sending Discord profit webhook: {e}")

    def _send_stock_alert_to_discord(self, alert: StockAlert):
        """Discord Webhook への無在庫・在庫切れ防止通知送信"""
        payload = {
            "username": "CrossBorder-AI RiskGuard",
            "avatar_url": "https://cdn-icons-png.flaticon.com/512/10337/10337060.png",
            "embeds": [
                {
                    "title": f"🛡️ 【無在庫リスク防止自動対応】 [{alert.action_required}]",
                    "url": alert.source_url,
                    "color": 15158332,  # レッド警報
                    "description": f"**理由**: {alert.reason}",
                    "fields": [
                        {"name": "対象商品名", "value": alert.title_jp, "inline": False},
                        {"name": "仕入れ元URL", "value": f"[該当ページ]({alert.source_url})", "inline": False}
                    ],
                    "footer": {"text": "Project CrossBorder-AI Risk Guard"}
                }
            ]
        }
        try:
            requests.post(self.discord_webhook_url, json=payload, timeout=5)
        except Exception as e:
            logger.error(f"Error sending Discord stock alert webhook: {e}")

    def _send_profit_to_line_messaging_api(self, item: ProfitAnalysis, ai_copy: Dict[str, str]):
        source_url_display = item.source_url if item.source_url else "仕入れ先ページリンク"
        msg_text = f"""🔥【高利益お宝商品 出品完了アラート】
--------------------------------
📦 商品名: {item.title_jp}
🌐 カテゴリ: {item.category}
💴 仕入れ額: {item.buy_price_jpy:,.0f} 円
💵 海外売価: ${item.sale_price_usd:.2f} (約 {item.gross_revenue_jpy:,.0f} 円)
💰 想定純利益: ✨ +{item.net_profit_jpy:,.0f} 円 ✨ ({item.profit_margin_percent:.1f}%)
--------------------------------
🔗 仕入れ元URL (購入先):
{source_url_display}
--------------------------------
📝 英文タイトル:
{ai_copy.get('title_en', '')}"""
        self._push_line_message(msg_text)

    def _send_stock_alert_to_line_messaging_api(self, alert: StockAlert):
        msg_text = f"""🛡️【無在庫リスク自動防止警報】
--------------------------------
📦 対象商品: {alert.title_jp}
⚡ アクション: 🛑 {alert.action_required}
💬 理由: {alert.reason}
--------------------------------
🔗 仕入れ元URL:
{alert.source_url}"""
        self._push_line_message(msg_text)

    def _push_line_message(self, text: str):
        url = "https://api.line.me/v2/bot/message/push"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.line_channel_access_token}"
        }
        payload = {
            "to": self.line_user_id,
            "messages": [{"type": "text", "text": text}]
        }
        try:
            res = requests.post(url, headers=headers, json=payload, timeout=5)
            if res.status_code == 200:
                print("📱 【LINE送信成功】仕入れ元URLを含めたPush通知をスマホに送信しました！")
            else:
                print(f"⚠️ 【LINE送信制限】Status: {res.status_code}")
        except Exception as e:
            logger.error(f"Error sending LINE Push Message: {e}")

    def _print_profit_to_console(self, item: ProfitAnalysis, ai_copy: Dict[str, str]):
        border = "============================================================"
        print(f"\n{border}")
        print(f"🔥 【高利益お宝商品 発掘アラート】 ID: {item.item_id}")
        print(f"📦 商品名 (日): {item.title_jp}")
        print(f"🌐 カテゴリ   : {item.category}")
        print(f"🔗 仕入れ元URL: {item.source_url}")
        print(f"------------------------------------------------------------")
        print(f"💴 日本仕入れ額 : {item.buy_price_jpy:,.0f} 円 (国内送料: {item.domestic_shipping_jpy:,.0f} 円)")
        print(f"💵 海外想定売価 : ${item.sale_price_usd:.2f} (国際送料: ${item.international_shipping_usd:.2f})")
        print(f"💱 適用為替レート: 1 USD = {item.usd_jpy_rate:.2f} JPY")
        print(f"📊 想定総売上  : {item.gross_revenue_jpy:,.0f} 円")
        print(f"💸 プラットフォーム手数料 (14%): {item.platform_fee_jpy:,.0f} 円")
        print(f"------------------------------------------------------------")
        print(f"💰 想定純利益   : ✨ +{item.net_profit_jpy:,.0f} 円 ✨ (利益率: {item.profit_margin_percent:.1f}%)")
        print(f"------------------------------------------------------------")
        print(f"📝 英文タイトル : {ai_copy.get('title_en')}")
        print(f"{border}\n")

    def _print_stock_alert_to_console(self, alert: StockAlert):
        if alert.action_required == "OK":
            return
        border = "************************************************************"
        print(f"\n{border}")
        print(f"🛡️ 【無在庫リスク自動防止アラート】 ID: {alert.item_id}")
        print(f"📦 商品名: {alert.title_jp}")
        print(f"⚡ 必要アクション: 🛑 {alert.action_required}")
        print(f"💬 理由: {alert.reason}")
        print(f"🔗 仕入れ元URL: {alert.source_url}")
        print(f"{border}\n")

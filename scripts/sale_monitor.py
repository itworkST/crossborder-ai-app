#!/usr/bin/env python3
"""
CrossBorder-AI: eBay売却監視 & LINE通知 & 在庫切れ自動削除エンジン
- eBay Seller Hub の「販売中の出品」画面をポーリングして売却を検知
- 売れたらLINEに「商品名 + 仕入れURL」を通知
- 仕入れ元が売り切れ → eBayの出品を自動削除
"""

import os
import time
import logging
import requests
from typing import Dict, List, Optional
from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

logger = logging.getLogger(__name__)


class SaleMonitor:
    """
    eBay出品中リストをポーリング監視し、
    売れた商品・仕入れ元在庫切れをリアルタイム検知する
    """

    def __init__(self, driver: webdriver.Chrome, listed_items: List[Dict]):
        self.driver = driver
        # listed_items = [{"item_id": "YAHOO-001", "title_jp": "...", "source_url": "...", "listing_url": "..."}, ...]
        self.listed_items = {item["item_id"]: item for item in listed_items}
        self.sold_items = set()

        self.line_token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
        self.line_user_id = os.getenv("LINE_USER_ID")

    def run_loop(self, interval_seconds: int = 300):
        """
        指定間隔でeBay Seller Hubをチェックし続ける無限ループ。
        Ctrl+Cで停止。
        """
        logger.info(f"🛡️ Sale Monitor started. Checking every {interval_seconds}s...")
        while True:
            try:
                self._check_sold_items()
                self._check_source_stock()
            except Exception as e:
                logger.error(f"Monitor loop error: {e}")
            time.sleep(interval_seconds)

    # ---------------------------------------------------------------
    # 売却検知
    # ---------------------------------------------------------------

    def _check_sold_items(self):
        """eBay Seller Hub の注文ページをチェックして売却を検知"""
        try:
            self.driver.get("https://www.ebay.com/sh/ord/")
            time.sleep(3)

            # 「新着注文」の注文番号を取得
            order_rows = self.driver.find_elements(By.CSS_SELECTOR, "[class*='order-row'], [class*='OrderRow'], tr[data-order-id]")
            for row in order_rows:
                order_id = row.get_attribute("data-order-id") or row.text[:20]
                if order_id not in self.sold_items:
                    self.sold_items.add(order_id)
                    self._handle_sale(row)

        except Exception as e:
            logger.error(f"Sold item check failed: {e}")

    def _handle_sale(self, order_row):
        """売却処理: LINE通知 + 仕入れURL送信"""
        try:
            row_text = order_row.text
            logger.info(f"🎉 SOLD detected: {row_text[:80]}")

            # 対応する仕入れURLを探す
            source_url = "仕入れ元URLを確認してください"
            title_jp = "商品名を確認してください"
            for item_id, item_data in self.listed_items.items():
                if item_data.get("title_jp", "") in row_text or item_id in row_text:
                    source_url = item_data.get("source_url", source_url)
                    title_jp = item_data.get("title_jp", title_jp)
                    break

            self._send_sale_notification(title_jp, source_url)

        except Exception as e:
            logger.error(f"Handle sale error: {e}")

    def _send_sale_notification(self, title_jp: str, source_url: str):
        """LINEに売却通知 + 仕入れURLを送信"""
        msg = f"""🎉🎉🎉 【祝！eBayで売れました！】 🎉🎉🎉
━━━━━━━━━━━━━━━━━━━━━━
📦 売れた商品: {title_jp}
━━━━━━━━━━━━━━━━━━━━━━
🛒 今すぐ仕入れてください！
🔗 仕入れ先URL:
{source_url}
━━━━━━━━━━━━━━━━━━━━━━
※ 購入後、eBayのメッセージで発送状況を更新してください"""

        self._push_line(msg)

    # ---------------------------------------------------------------
    # 在庫切れ検知 & 自動削除
    # ---------------------------------------------------------------

    def _check_source_stock(self):
        """仕入れ元URLにアクセスし、在庫切れを検知 → eBay出品を自動削除"""
        for item_id, item_data in list(self.listed_items.items()):
            source_url = item_data.get("source_url", "")
            if not source_url:
                continue

            try:
                # 仕入れ元ページを取得して在庫状況を確認
                res = requests.get(source_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
                page_text = res.text.lower()

                sold_keywords = ["売り切れ", "soldout", "sold out", "在庫なし", "取引済み", "購入済み"]
                is_sold_out = any(kw in page_text for kw in sold_keywords)

                if is_sold_out:
                    logger.warning(f"⚠️ Source SOLD OUT: {item_id} → {source_url}")
                    self._send_stockout_notification(item_data)
                    # eBayの対応する出品を削除
                    listing_url = item_data.get("listing_url", "")
                    if listing_url:
                        self._delete_ebay_listing(listing_url, item_id)

            except Exception as e:
                logger.debug(f"Source check skipped ({item_id}): {e}")

    def _delete_ebay_listing(self, listing_url: str, item_id: str):
        """eBay出品を削除(End listing)する"""
        try:
            self.driver.get("https://www.ebay.com/sh/lst/active")
            time.sleep(3)

            # Seller Hubで該当商品の「End」操作
            end_btns = self.driver.find_elements(By.XPATH, "//button[contains(text(),'End') or contains(text(),'終了')]")
            if end_btns:
                end_btns[0].click()
                time.sleep(2)
                # 確認ダイアログ
                confirm_btns = self.driver.find_elements(By.XPATH, "//button[contains(text(),'Confirm') or contains(text(),'確認')]")
                if confirm_btns:
                    confirm_btns[0].click()
                logger.info(f"✅ eBay listing ended for {item_id}")
                del self.listed_items[item_id]
            else:
                logger.warning(f"End button not found for {item_id}")

        except Exception as e:
            logger.error(f"Failed to end listing {item_id}: {e}")

    def _send_stockout_notification(self, item_data: Dict):
        """仕入れ元在庫切れをLINEに通知"""
        msg = f"""🛑【仕入れ元在庫切れ警告】
━━━━━━━━━━━━━━━━━━━━━━
📦 商品: {item_data.get('title_jp', '不明')}
🔗 仕入れ元: {item_data.get('source_url', '')}
━━━━━━━━━━━━━━━━━━━━━━
⚡ eBayの出品を自動削除しました。"""
        self._push_line(msg)

    def _push_line(self, text: str):
        """LINE Messaging APIへPush送信"""
        if not self.line_token or not self.line_user_id:
            logger.warning("LINE credentials not set")
            return
        try:
            res = requests.post(
                "https://api.line.me/v2/bot/message/push",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.line_token}"},
                json={"to": self.line_user_id, "messages": [{"type": "text", "text": text}]},
                timeout=10
            )
            if res.status_code == 200:
                logger.info("✅ LINE message sent!")
            else:
                logger.warning(f"LINE error: {res.status_code} {res.text}")
        except Exception as e:
            logger.error(f"LINE push error: {e}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("SaleMonitor ready.")

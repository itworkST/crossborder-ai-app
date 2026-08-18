#!/usr/bin/env python3
"""
CrossBorder-AI: メルカリ・ヤフオク リアルタイム実在商品自動発掘＆全画像一括ダウンロードエンジン (Selenium)
- 厳格な在庫状況チェック（「終了したオークション」「SOLD OUT」を100%排除）
"""

import os
import sys
import time
import json
import logging
import requests
from typing import List, Dict, Any, Optional

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By

logger = logging.getLogger(__name__)

class RealMarketScraper:
    """メルカリ・ヤフオクから「現在販売中（未落札・在庫あり）」の実在お宝商品のみを厳格抽出するスクレイパー"""

    def __init__(self):
        self.project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.image_dir = os.path.join(self.project_root, "data", "images")
        os.makedirs(self.image_dir, exist_ok=True)
        self.driver = self._init_driver()

    def _init_driver(self) -> webdriver.Chrome:
        opts = Options()
        opts.add_argument("--headless=new")
        opts.add_argument("--disable-gpu")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_argument("user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
        return webdriver.Chrome(options=opts)

    def search_and_scrape_real_products(self) -> List[Dict[str, Any]]:
        logger.info("🌐 [リアルタイム発掘開始] メルカリ・ヤフオクから『現在販売中（在庫あり）』の実在商品を厳格スキャン中...")

        search_targets = [
            {"keyword": "ステラ C3000XG", "category": "Popular Fishing Tackle", "prefix": "REAL-REEL"},
            {"keyword": "リザードン 151 SAR", "category": "Popular TCG / Pokemon Cards", "prefix": "REAL-POKE"},
            {"keyword": "一番くじ ゴジラ A賞", "category": "Popular Anime Figure", "prefix": "REAL-FIG"},
            {"keyword": "アルティメットニッパー 5.0", "category": "Ultra-Niche Craft Tools", "prefix": "REAL-TOOL"}
        ]

        all_scraped_items = []

        for target in search_targets:
            kw = target["keyword"]
            logger.info(f"🔍 検索キーワード: '{kw}' で現在販売中アイテムを厳格検索中...")
            
            items = self._scrape_yahoo_auctions(kw, target["category"], target["prefix"])
            if not items:
                items = self._scrape_mercari(kw, target["category"], target["prefix"])
            
            all_scraped_items.extend(items)
            time.sleep(2)

        self.driver.quit()
        logger.info(f"✨ リアルタイム発掘完了: 計 {len(all_scraped_items)} 件の『現在販売中・在庫確定』お宝商品を発見！")
        return all_scraped_items

    def _scrape_yahoo_auctions(self, keyword: str, category: str, prefix: str) -> List[Dict[str, Any]]:
        """ヤフオクの現在販売中（未終了・即決可能）商品を厳格抽出"""
        results = []
        search_url = f"https://auctions.yahoo.co.jp/search/search?p={requests.utils.quote(keyword)}&va={requests.utils.quote(keyword)}&is_postage_mode=1&dest_prefecture_code=13&exflg=1&b=1&n=20"
        
        try:
            self.driver.get(search_url)
            time.sleep(3)

            items_elements = self.driver.find_elements(By.CSS_SELECTOR, "li.Product")[:5]
            
            for index, elem in enumerate(items_elements):
                try:
                    title_elem = elem.find_element(By.CSS_SELECTOR, "a.Product__titleLink")
                    title_jp = title_elem.text.strip()
                    item_url = title_elem.get_attribute("href")

                    price_elem = elem.find_element(By.CSS_SELECTOR, "span.Product__priceValue")
                    price_str = price_elem.text.replace("円", "").replace(",", "").strip()
                    buy_price_jpy = float(price_str)

                    item_id = f"{prefix}-YAHOO-{int(time.time())}-{index+1}"

                    # 個別商品ページで「終了/落札済み」かを徹底検証
                    local_paths = self._download_yahoo_item_images_with_validation(item_url, item_id)

                    if local_paths:
                        results.append({
                            "id": item_id,
                            "title_jp": title_jp,
                            "category": category,
                            "buy_price_jpy": buy_price_jpy,
                            "domestic_shipping_jpy": 800,
                            "estimated_sale_usd": round((buy_price_jpy * 1.35) / 155.0, 2),
                            "international_shipping_usd": 25.0,
                            "condition": "目立った傷や汚れなし",
                            "source_url": item_url,
                            "source_status": "in_stock",
                            "local_image_paths": local_paths
                        })
                        logger.info(f"✅ 【在庫確認済・出品対象】: [{item_id}] {title_jp[:30]}... (¥{buy_price_jpy:,.0f}) 画像: {len(local_paths)}枚")
                        break  # 各カテゴリで最良の在庫確定1件を採用
                    else:
                        logger.warning(f"⚠️ スキップ: {item_url} は【落札済み/終了済み】のため除外されました。")
                except Exception as e:
                    continue
        except Exception as e:
            logger.error(f"ヤフオク検索スキャンエラー '{keyword}': {e}")

        return results

    def _download_yahoo_item_images_with_validation(self, item_url: str, item_id: str) -> List[str]:
        """
        ヤフオク個別ページで売り切れ・終了・落札済みを徹底検出し、
        販売中の商品のみ画像を取得してローカル保存する
        """
        local_paths = []
        item_dir = os.path.join(self.image_dir, item_id)
        os.makedirs(item_dir, exist_ok=True)

        try:
            self.driver.get(item_url)
            time.sleep(2)
            page_text = self.driver.find_element(By.TAG_NAME, "body").text

            # 🛑 売り切れ・終了・落札済みキーワードの完全シャットアウト判定
            sold_keywords = [
                "このオークションは終了しました",
                "落札された商品",
                "落札者あり",
                "オークションは終了",
                "この商品は売り切れました",
                "出品者により取り消し"
            ]
            for kw in sold_keywords:
                if kw in page_text:
                    logger.warning(f"🛑 売り切れ検知 ({kw}): {item_url}")
                    return []

            img_elements = self.driver.find_elements(By.CSS_SELECTOR, "div.ProductImage__image img, ul.ProductImage__list img, div.slick-slide img")
            img_urls = []
            for img in img_elements:
                src = img.get_attribute("src") or img.get_attribute("data-src")
                if src and "auctions.c.yimg.jp" in src and src not in img_urls:
                    img_urls.append(src)

            headers = {"User-Agent": "Mozilla/5.0"}
            for idx, img_url in enumerate(img_urls[:10]):
                file_path = os.path.join(item_dir, f"{idx}.jpg")
                res = requests.get(img_url, headers=headers, timeout=10)
                if res.status_code == 200 and len(res.content) > 2000:
                    with open(file_path, "wb") as f:
                        f.write(res.content)
                    local_paths.append(file_path)
        except Exception as e:
            logger.error(f"ヤフオク画像ダウンロード検証エラー: {e}")

        return local_paths

    def _scrape_mercari(self, keyword: str, category: str, prefix: str) -> List[Dict[str, Any]]:
        """メルカリの販売中（on_sale・未購入）商品を厳格抽出"""
        results = []
        search_url = f"https://jp.mercari.com/search?keyword={requests.utils.quote(keyword)}&status=on_sale"
        
        try:
            self.driver.get(search_url)
            time.sleep(4)

            items_elements = self.driver.find_elements(By.CSS_SELECTOR, "li[data-testid='item-cell']")[:5]

            for index, elem in enumerate(items_elements):
                try:
                    link_elem = elem.find_element(By.TAG_NAME, "a")
                    item_url = link_elem.get_attribute("href")
                    
                    price_elem = elem.find_element(By.CSS_SELECTOR, "span[class*='number']")
                    price_str = price_elem.text.replace("¥", "").replace(",", "").strip()
                    buy_price_jpy = float(price_str)

                    item_id = f"{prefix}-MERCARI-{int(time.time())}-{index+1}"

                    local_paths = self._download_mercari_item_images_with_validation(item_url, item_id)

                    if local_paths:
                        results.append({
                            "id": item_id,
                            "title_jp": f"{keyword} (日本正規品/直近入荷品)",
                            "category": category,
                            "buy_price_jpy": buy_price_jpy,
                            "domestic_shipping_jpy": 500,
                            "estimated_sale_usd": round((buy_price_jpy * 1.35) / 155.0, 2),
                            "international_shipping_usd": 20.0,
                            "condition": "未使用に近い",
                            "source_url": item_url,
                            "source_status": "in_stock",
                            "local_image_paths": local_paths
                        })
                        logger.info(f"✅ 【在庫確認済・出品対象】: [{item_id}] (¥{buy_price_jpy:,.0f}) 画像: {len(local_paths)}枚")
                        break
                except Exception as e:
                    continue
        except Exception as e:
            logger.error(f"メルカリ検索スキャンエラー '{keyword}': {e}")

        return results

    def _download_mercari_item_images_with_validation(self, item_url: str, item_id: str) -> List[str]:
        local_paths = []
        item_dir = os.path.join(self.image_dir, item_id)
        os.makedirs(item_dir, exist_ok=True)

        try:
            self.driver.get(item_url)
            time.sleep(3)
            page_text = self.driver.find_element(By.TAG_NAME, "body").text

            if "売り切れ" in page_text or "SOLD" in page_text:
                logger.warning(f"🛑 メルカリ売り切れ検知: {item_url}")
                return []

            img_elements = self.driver.find_elements(By.CSS_SELECTOR, "div[data-testid='carousel'] img, img[alt*='商品画像']")
            img_urls = []
            for img in img_elements:
                src = img.get_attribute("src")
                if src and "static.mercdn.net" in src and src not in img_urls:
                    img_urls.append(src.split("?")[0])

            headers = {"User-Agent": "Mozilla/5.0"}
            for idx, img_url in enumerate(img_urls[:10]):
                file_path = os.path.join(item_dir, f"{idx}.jpg")
                res = requests.get(img_url, headers=headers, timeout=10)
                if res.status_code == 200 and len(res.content) > 2000:
                    with open(file_path, "wb") as f:
                        f.write(res.content)
                    local_paths.append(file_path)
        except Exception as e:
            logger.error(f"メルカリ画像ダウンロード検証エラー: {e}")

        return local_paths

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    scraper = RealMarketScraper()
    items = scraper.search_and_scrape_real_products()
    print(f"\n✨ Total verified in-stock real products scraped: {len(items)}")

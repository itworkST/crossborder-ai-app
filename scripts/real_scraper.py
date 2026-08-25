#!/usr/bin/env python3
"""
CrossBorder-AI: メルカリ・ヤフオク リアルタイム実在商品自動発掘＆全画像一括ダウンロードエンジン
- 重複出品自動防止フィルター(Already Listed Excluder)組み込み
- 500px以上の高解像度メイン実物画像厳密判定フィルター組み込み
- 過去・現在出品済み商品の100%スキップと多種多様なカテゴリローテーション
"""

import os
import sys
import time
import json
import io
import random
import logging
import requests
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup
from PIL import Image

logger = logging.getLogger(__name__)

class RealMarketScraper:
    """メルカリ・ヤフオクから「未出品の新しい販売中商品」のみを厳格抽出するスクレイパー"""

    def __init__(self):
        self.project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.image_dir = os.path.join(self.project_root, "data", "images")
        self.history_file = os.path.join(self.project_root, "data", "listed_history.json")
        os.makedirs(self.image_dir, exist_ok=True)
        
        self.listed_history = self._load_history()
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept-Language": "ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7",
        })

    def _load_history(self) -> List[str]:
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def save_history(self, source_url: str):
        if source_url and source_url not in self.listed_history:
            self.listed_history.append(source_url)
            try:
                with open(self.history_file, "w", encoding="utf-8") as f:
                    json.dump(self.listed_history, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.error(f"Failed to save history: {e}")

    def search_and_scrape_real_products(self) -> List[Dict[str, Any]]:
        logger.info("🌐 [リアルタイム発掘開始] メルカリ・ヤフオクから『未出品の販売中お宝商品』を検索中...")

        search_targets = [
            {"keyword": "リザードン 151 SAR", "category": "Popular TCG / Pokemon Cards", "prefix": "REAL-POKE"},
            {"keyword": "一番くじ ゴジラ A賞", "category": "Popular Anime Figure", "prefix": "REAL-FIG"},
            {"keyword": "アルティメットニッパー 5.0", "category": "Ultra-Niche Craft Tools", "prefix": "REAL-TOOL"},
            {"keyword": "ステラ C3000XG", "category": "Popular Fishing Tackle", "prefix": "REAL-REEL"},
            {"keyword": "ピカチュウ 151 AR", "category": "Popular TCG / Pokemon Cards", "prefix": "REAL-POKE2"},
            {"keyword": "Canon EF 50mm F1.8", "category": "Ultra-Niche Craft Tools", "prefix": "REAL-CAM"},
            {"keyword": "Insta360 GO 3S", "category": "Ultra-Niche Craft Tools", "prefix": "REAL-CAM2"},
            {"keyword": "Rome SDS ビンディング", "category": "Ultra-Niche Craft Tools", "prefix": "REAL-SNOW"}
        ]

        random.shuffle(search_targets)
        all_scraped_items = []

        for target in search_targets:
            kw = target["keyword"]
            logger.info(f"🔍 検索キーワード: '{kw}' で未出品アイテムをスキャン中...")
            
            items = self._scrape_yahoo_auctions(kw, target["category"], target["prefix"])
            if not items:
                items = self._scrape_mercari(kw, target["category"], target["prefix"])
            
            all_scraped_items.extend(items)
            time.sleep(1.5)

        logger.info(f"✨ リアルタイム発掘完了: 計 {len(all_scraped_items)} 件の『未出品・販売中』お宝商品を発見！")
        return all_scraped_items

    def _scrape_yahoo_auctions(self, keyword: str, category: str, prefix: str) -> List[Dict[str, Any]]:
        results = []
        search_url = f"https://auctions.yahoo.co.jp/search/search?p={requests.utils.quote(keyword)}&va={requests.utils.quote(keyword)}&is_postage_mode=1&dest_prefecture_code=13&exflg=1&b=1&n=20"
        
        try:
            res = self.session.get(search_url, timeout=12)
            if res.status_code != 200:
                return []

            soup = BeautifulSoup(res.text, "html.parser")
            items = soup.select("li.Product")[:10]

            for index, item in enumerate(items):
                try:
                    title_elem = item.select_one("a.Product__titleLink")
                    if not title_elem:
                        continue

                    title_jp = title_elem.text.strip()
                    item_url = title_elem.get("href", "")

                    if item_url in self.listed_history:
                        logger.info(f"⏩ スキップ: {title_jp[:25]} は【すでに出品済み】です。")
                        continue

                    price_elem = item.select_one("span.Product__priceValue")
                    if not price_elem:
                        continue

                    price_str = price_elem.text.replace("円", "").replace(",", "").strip()
                    buy_price_jpy = float(price_str)

                    item_id = f"{prefix}-YAHOO-{int(time.time())}-{index+1}"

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
                        logger.info(f"✅ 【未出品・新規発掘成功】: [{item_id}] {title_jp[:30]}... (¥{buy_price_jpy:,.0f}) 画像: {len(local_paths)}枚")
                        break
                except Exception as e:
                    continue
        except Exception as e:
            logger.error(f"ヤフオク検索スキャンエラー '{keyword}': {e}")

        return results

    def _download_yahoo_item_images_with_validation(self, item_url: str, item_id: str) -> List[str]:
        local_paths = []
        item_dir = os.path.join(self.image_dir, item_id)
        os.makedirs(item_dir, exist_ok=True)

        try:
            res = self.session.get(item_url, timeout=10)
            if res.status_code != 200:
                return []

            page_text = res.text

            sold_keywords = [
                "このオークションは終了しました", "落札された商品", "落札者あり",
                "オークションは終了", "この商品は売り切れました", "出品者により取り消し"
            ]
            for kw in sold_keywords:
                if kw in page_text:
                    logger.warning(f"🛑 売り切れ検知 ({kw}): {item_url}")
                    return []

            soup = BeautifulSoup(page_text, "html.parser")
            img_urls = []
            
            for img in soup.find_all("img"):
                src = img.get("src") or img.get("data-src") or ""
                if "auctions.c.yimg.jp" in src and "square" not in src and "thumbnail" not in src and src not in img_urls:
                    img_urls.append(src)

            for idx, img_url in enumerate(img_urls[:12]):
                img_res = self.session.get(img_url, timeout=8)
                if img_res.status_code == 200 and len(img_res.content) > 5000:
                    try:
                        # 縦横解像度が 500px 以上のメイン実物写真のみ厳選
                        image_obj = Image.open(io.BytesIO(img_res.content))
                        w, h = image_obj.size
                        if w >= 500 and h >= 500:
                            file_path = os.path.join(item_dir, f"{len(local_paths)}.jpg")
                            with open(file_path, "wb") as f:
                                f.write(img_res.content)
                            local_paths.append(file_path)
                    except Exception:
                        continue
        except Exception as e:
            logger.error(f"ヤフオク画像ダウンロード検証エラー: {e}")

        return local_paths

    def _scrape_mercari(self, keyword: str, category: str, prefix: str) -> List[Dict[str, Any]]:
        results = []
        search_url = f"https://jp.mercari.com/search?keyword={requests.utils.quote(keyword)}&status=on_sale"
        
        try:
            res = self.session.get(search_url, timeout=12)
            if res.status_code != 200:
                return []

            soup = BeautifulSoup(res.text, "html.parser")
            items = soup.select("li[data-testid='item-cell']")[:10]

            for index, item in enumerate(items):
                try:
                    a_elem = item.find("a")
                    if not a_elem:
                        continue
                    item_url = "https://jp.mercari.com" + a_elem.get("href", "") if a_elem.get("href", "").startswith("/") else a_elem.get("href", "")
                    
                    if item_url in self.listed_history:
                        logger.info(f"⏩ スキップ: メルカリ {item_url} は【すでに出品済み】です。")
                        continue

                    price_elem = item.select_one("span[class*='number']")
                    price_str = price_elem.text.replace("¥", "").replace(",", "").strip() if price_elem else "0"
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
                        logger.info(f"✅ 【未出品・新規発掘成功】: [{item_id}] (¥{buy_price_jpy:,.0f}) 画像: {len(local_paths)}枚")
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
            res = self.session.get(item_url, timeout=10)
            if res.status_code != 200:
                return []

            page_text = res.text
            if "売り切れ" in page_text or "SOLD" in page_text:
                return []

            soup = BeautifulSoup(page_text, "html.parser")
            img_urls = []
            for img in soup.find_all("img"):
                src = img.get("src") or ""
                if "static.mercdn.net" in src and src not in img_urls:
                    img_urls.append(src.split("?")[0])

            for idx, img_url in enumerate(img_urls[:12]):
                img_res = self.session.get(img_url, timeout=8)
                if img_res.status_code == 200 and len(img_res.content) > 5000:
                    try:
                        image_obj = Image.open(io.BytesIO(img_res.content))
                        w, h = image_obj.size
                        if w >= 500 and h >= 500:
                            file_path = os.path.join(item_dir, f"{len(local_paths)}.jpg")
                            with open(file_path, "wb") as f:
                                f.write(img_res.content)
                            local_paths.append(file_path)
                    except Exception:
                        continue
        except Exception as e:
            logger.error(f"メルカリ画像ダウンロード検証エラー: {e}")

        return local_paths

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    scraper = RealMarketScraper()
    items = scraper.search_and_scrape_real_products()
    print(f"\n✨ Total verified in-stock real products scraped: {len(items)}")

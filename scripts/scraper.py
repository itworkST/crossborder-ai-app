#!/usr/bin/env python3
"""
CrossBorder-AI: 仕入れ元（メルカリ・ヤフオク）から本物の商品写真を全枚数取得するスクレイパー

【動作フロー】
1. 仕入れ先商品URLにrequests+BeautifulSoupでアクセス
2. ページのHTMLから全商品画像URLを抽出
3. 各画像をローカルへバイナリダウンロード（/data/images/商品ID/0.jpg, 1.jpg...）
4. ダウンロード済みのローカルファイルパスリストをebay_uploaderへ渡す
"""

import os
import sys
import json
import time
import logging
import requests
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class ProductScraper:
    """メルカリ・ヤフオクから本物の商品画像を全枚数取得するスクレイパー"""

    def __init__(self, config_path: str = None):
        self.project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.image_dir = os.path.join(self.project_root, "data", "images")
        os.makedirs(self.image_dir, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7",
        })

    def fetch_all_target_categories(self) -> List[Dict[str, Any]]:
        """
        ターゲット商品リストを定義し、各仕入れ先URLから本物の画像を全枚数取得
        """
        logger.info("Starting REAL product image scraping from source sites...")

        target_items = [
            {
                "id": "MERCARI-POKE-001",
                "title_jp": "ポケモンカード151 リザードンex SAR (美品/自引き品)",
                "category": "Popular TCG / Pokemon Cards",
                "buy_price_jpy": 18000,
                "domestic_shipping_jpy": 500,
                "estimated_sale_usd": 210.0,
                "international_shipping_usd": 10.0,
                "condition": "未使用に近い",
                "source_url": "https://jp.mercari.com/item/m94729375972",
            },
            {
                "id": "YAHOO-REEL-002",
                "title_jp": "シマノ 22 ステラ C3000XG スピニングリール (日本正規品/極美品)",
                "category": "Popular Fishing Tackle",
                "buy_price_jpy": 68000,
                "domestic_shipping_jpy": 1000,
                "estimated_sale_usd": 680.0,
                "international_shipping_usd": 30.0,
                "condition": "未使用に近い",
                "source_url": "https://page.auctions.yahoo.co.jp/jp/auction/q1184671551",
            },
            {
                "id": "MERCARI-FIG-003",
                "title_jp": "一番くじ ゴジラ-1.0 A賞 ゴジラ (2023) SOFVICS フィギュア",
                "category": "Popular Anime Figure",
                "buy_price_jpy": 14500,
                "domestic_shipping_jpy": 1200,
                "estimated_sale_usd": 185.0,
                "international_shipping_usd": 28.0,
                "condition": "新品、未使用",
                "source_url": "https://jp.mercari.com/item/m19253826738",
            },
            {
                "id": "YAHOO-TOOL-006",
                "title_jp": "ゴッドハンド アルティメットニッパー 5.0 GH-SPN-120 (国内正規品)",
                "category": "Ultra-Niche Craft Tools",
                "buy_price_jpy": 5800,
                "domestic_shipping_jpy": 500,
                "estimated_sale_usd": 88.0,
                "international_shipping_usd": 12.0,
                "condition": "新品、未使用",
                "source_url": "https://page.auctions.yahoo.co.jp/jp/auction/d1161099741",
            },
        ]

        results = []
        for item in target_items:
            logger.info(f"Scraping images for [{item['id']}]: {item['source_url']}")
            local_paths = self._scrape_and_download_all_images(item["source_url"], item["id"])
            
            if local_paths:
                item["local_image_paths"] = local_paths
                logger.info(f"[{item['id']}] Downloaded {len(local_paths)} real product images to local disk.")
            else:
                logger.warning(f"[{item['id']}] Failed to scrape images. Item will be skipped.")
                continue

            results.append(item)
            time.sleep(1.5)  # リクエスト間隔を空けてサーバーへの負荷を避ける

        logger.info(f"Scraping complete. Got {len(results)} items with REAL product images.")
        return results

    def _scrape_and_download_all_images(self, url: str, item_id: str) -> List[str]:
        """
        指定URLのページから全商品画像URLを抽出してローカルダウンロードし、
        ローカルファイルパスのリストを返す
        """
        local_paths = []
        item_image_dir = os.path.join(self.image_dir, item_id)
        os.makedirs(item_image_dir, exist_ok=True)

        try:
            res = self.session.get(url, timeout=15)
            if res.status_code != 200:
                logger.warning(f"HTTP {res.status_code} for {url}")
                return []

            soup = BeautifulSoup(res.text, "html.parser")
            image_urls = []

            # ーーーー メルカリ用の画像抽出 ーーーー
            if "mercari.com" in url:
                # OGP (og:image) から取得
                og_images = soup.find_all("meta", property="og:image")
                for og in og_images:
                    src = og.get("content", "")
                    if src and "static.mercdn.net" in src:
                        # 最高画質URLへ変換: サフィックスを削除
                        src = src.split("?")[0]
                        if src not in image_urls:
                            image_urls.append(src)

                # メルカリのギャラリー画像 (picture > source)
                for source in soup.find_all("source"):
                    srcset = source.get("srcset", "")
                    for part in srcset.split(","):
                        src = part.strip().split(" ")[0]
                        if "static.mercdn.net" in src and src not in image_urls:
                            image_urls.append(src.split("?")[0])

                # img タグから取得
                for img in soup.find_all("img"):
                    src = img.get("src", "") or img.get("data-src", "")
                    if "static.mercdn.net" in src and src not in image_urls:
                        image_urls.append(src.split("?")[0])

            # ーーーー ヤフオク用の画像抽出 ーーーー
            elif "yahoo.co.jp" in url:
                # OGP
                og_images = soup.find_all("meta", property="og:image")
                for og in og_images:
                    src = og.get("content", "")
                    if src and ("auctions.c.yimg.jp" in src or "auction.yahoo" in src):
                        if src not in image_urls:
                            image_urls.append(src)

                # ヤフオクの商品画像ギャラリー
                for img in soup.find_all("img"):
                    src = img.get("src", "") or img.get("data-src", "")
                    if src and ("auctions.c.yimg.jp" in src or "auction-item-thumbnail" in src):
                        if src not in image_urls:
                            image_urls.append(src)

            logger.info(f"[{item_id}] Found {len(image_urls)} image URLs from source page.")

            # 全画像をローカルへダウンロード
            for i, img_url in enumerate(image_urls[:12]):  # 最大12枚
                file_path = os.path.join(item_image_dir, f"{i}.jpg")
                success = self._download_image(img_url, file_path)
                if success:
                    local_paths.append(file_path)

        except Exception as e:
            logger.error(f"Scraping failed for {url}: {e}")

        return local_paths

    def _download_image(self, url: str, file_path: str) -> bool:
        """画像URLからバイナリをダウンロードしてローカルに保存"""
        try:
            res = self.session.get(url, timeout=10)
            if res.status_code == 200 and len(res.content) > 1000:
                with open(file_path, "wb") as f:
                    f.write(res.content)
                logger.info(f"Downloaded: {os.path.basename(file_path)} ({len(res.content)} bytes) from {url[:60]}")
                return True
        except Exception as e:
            logger.warning(f"Download failed {url}: {e}")
        return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    scraper = ProductScraper()
    items = scraper.fetch_all_target_categories()
    for item in items:
        print(f"\n[{item['id']}] {item['title_jp']}")
        for p in item.get("local_image_paths", []):
            print(f"  → {p}")

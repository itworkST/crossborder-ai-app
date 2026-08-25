"""
CrossBorder-AI: eBayアクティブ出品の永続ストア (data/active_listings.json)
eBay ItemID をキーに、仕入れ元URL・商品情報・ステータスを保持する。
売却検知(sale_checker.py)・在庫監視(stock_monitor.py経由のmain.py)の両方から参照される。
"""

import os
import json
import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)

_STORE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "active_listings.json"
)


def load_active_listings() -> Dict[str, Any]:
    if not os.path.exists(_STORE_PATH):
        return {}
    try:
        with open(_STORE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load active listings store: {e}")
        return {}


def _save(listings: Dict[str, Any]):
    try:
        with open(_STORE_PATH, "w", encoding="utf-8") as f:
            json.dump(listings, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Failed to save active listings store: {e}")


def add_listing(ebay_item_id: str, item_data: Dict[str, Any], analysis, listed_at: str):
    """eBayへの出品成功時に登録。以後、売却検知・在庫監視の対象になる。"""
    listings = load_active_listings()
    listings[ebay_item_id] = {
        "our_item_id": analysis.item_id,
        "title_jp": analysis.title_jp,
        "category": analysis.category,
        "buy_price_jpy": analysis.buy_price_jpy,
        "sale_price_usd": analysis.sale_price_usd,
        "source_url": item_data.get("source_url", analysis.source_url),
        "source_status": item_data.get("source_status", "in_stock"),
        "domestic_shipping_jpy": analysis.domestic_shipping_jpy,
        "international_shipping_usd": analysis.international_shipping_usd,
        "listed_at": listed_at,
        "status": "active",
    }
    _save(listings)
    logger.info(f"📌 Registered active listing: eBay ItemID={ebay_item_id}")


def mark_sold(ebay_item_id: str):
    listings = load_active_listings()
    if ebay_item_id in listings:
        listings[ebay_item_id]["status"] = "sold_notified"
        _save(listings)


def remove_listing(ebay_item_id: str):
    listings = load_active_listings()
    if ebay_item_id in listings:
        del listings[ebay_item_id]
        _save(listings)

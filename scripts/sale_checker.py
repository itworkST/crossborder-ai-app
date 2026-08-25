"""
CrossBorder-AI: eBay売却検知エンジン
アクティブ出品の各eBay ItemIDに対して GetItem を呼び、QuantitySold を確認する。
ブラウザ常駐(sale_monitor.py)不要でヘッドレス実行できるため、
毎日の自動実行(launchd/lambda)に組み込める。
"""

import logging
import requests
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_API_ENDPOINT = "https://api.ebay.com/ws/api.dll"
_NS = {"e": "urn:ebay:apis:eBLBaseComponents"}


def get_item_sold_status(ebay_item_id: str, token: str) -> Optional[Dict[str, Any]]:
    """GetItem APIで対象出品のQuantitySold(売却済み数)と現在価格を取得"""
    headers = {
        "X-EBAY-API-SITEID": "0",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
        "X-EBAY-API-CALL-NAME": "GetItem",
        "Content-Type": "text/xml",
    }
    xml_body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{token}</eBayAuthToken>
  </RequesterCredentials>
  <ItemID>{ebay_item_id}</ItemID>
  <DetailLevel>ReturnAll</DetailLevel>
</GetItemRequest>"""

    try:
        res = requests.post(_API_ENDPOINT, headers=headers, data=xml_body.encode("utf-8"), timeout=15)
        root = ET.fromstring(res.text)

        qty_sold_str = root.findtext(".//e:Item/e:SellingStatus/e:QuantitySold", namespaces=_NS)
        current_price_str = root.findtext(".//e:Item/e:SellingStatus/e:CurrentPrice", namespaces=_NS)

        return {
            "quantity_sold": int(qty_sold_str) if qty_sold_str else 0,
            "sale_price_usd": float(current_price_str) if current_price_str else None,
        }
    except Exception as e:
        logger.error(f"GetItem failed for ItemID={ebay_item_id}: {e}")
        return None


def check_sold_items(active_listings: Dict[str, Dict[str, Any]], token: str) -> List[Tuple[str, Dict[str, Any]]]:
    """アクティブ出品のうち、新たに売却(QuantitySold > 0)されたものを検出"""
    newly_sold = []
    for ebay_item_id, meta in active_listings.items():
        status = get_item_sold_status(ebay_item_id, token)
        if status and status.get("quantity_sold", 0) > 0:
            newly_sold.append((ebay_item_id, {**meta, **status}))
    return newly_sold

#!/usr/bin/env python3
"""
eBay出品の全一括取り下げ・削除（EndItem / EndFixedPriceItem）スクリプト
写真が読み込めなかった古い出品を完全にクリーンアップします。
"""

import os
import logging
import requests
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def end_item(item_id: str, token: str) -> bool:
    endpoint = "https://api.ebay.com/ws/api.dll"
    headers = {
        "X-EBAY-API-SITEID": "0",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
        "X-EBAY-API-CALL-NAME": "EndFixedPriceItem",
        "Content-Type": "text/xml"
    }

    xml_body = f"""<?xml version="1.0" encoding="utf-8"?>
<EndFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{token}</eBayAuthToken>
  </RequesterCredentials>
  <ItemID>{item_id}</ItemID>
  <EndingReason>NotAvailable</EndingReason>
</EndFixedPriceItemRequest>"""

    try:
        res = requests.post(endpoint, headers=headers, data=xml_body.encode("utf-8"), timeout=10)
        if "<Ack>Success</Ack>" in res.text or "<Ack>Warning</Ack>" in res.text:
            logger.info(f"✅ Successfully ended eBay item: {item_id}")
            return True
        else:
            logger.warning(f"Failed to end item {item_id}: {res.text[:200]}")
            return False
    except Exception as e:
        logger.error(f"Error ending item {item_id}: {e}")
        return False

def get_active_item_ids(token: str) -> list:
    """現在販売中のアイテムIDリストを取得"""
    endpoint = "https://api.ebay.com/ws/api.dll"
    headers = {
        "X-EBAY-API-SITEID": "0",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
        "X-EBAY-API-CALL-NAME": "GetMyeBaySelling",
        "Content-Type": "text/xml"
    }

    xml_body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetMyeBaySellingRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{token}</eBayAuthToken>
  </RequesterCredentials>
  <ActiveList>
    <Include>true</Include>
  </ActiveList>
</GetMyeBaySellingRequest>"""

    try:
        res = requests.post(endpoint, headers=headers, data=xml_body.encode("utf-8"), timeout=15)
        import xml.etree.ElementTree as ET
        root = ET.fromstring(res.text)
        ns = {'e': 'urn:ebay:apis:eBLBaseComponents'}
        
        item_ids = []
        for item in root.findall('.//e:ActiveList/e:ItemArray/e:Item', ns):
            item_id_elem = item.find('e:ItemID', ns)
            if item_id_elem is not None and item_id_elem.text:
                item_ids.append(item_id_elem.text)
        return item_ids
    except Exception as e:
        logger.error(f"Failed to get active listings: {e}")
        return []

def main():
    token = os.getenv("EBAY_USER_TOKEN")
    if not token:
        logger.error("EBAY_USER_TOKEN not found in .env")
        return

    logger.info("Fetching active eBay items...")
    item_ids = get_active_item_ids(token)
    logger.info(f"Found {len(item_ids)} active items to inspect/clean.")

    ended_count = 0
    for item_id in item_ids:
        if end_item(item_id, token):
            ended_count += 1

    logger.info(f"✨ Cleanup completed! Ended {ended_count} items.")

if __name__ == "__main__":
    main()

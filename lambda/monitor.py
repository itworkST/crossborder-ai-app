import os
import sys
import re
import json
import logging
import boto3
from decimal import Decimal

sys.path.insert(0, '/tmp/packages')

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REGION = "ap-northeast-1"
LISTINGS_TABLE = "crossborder-listings"
TARGET_PROFIT_JPY = 3000.0
PLATFORM_FEE_RATE = 0.14
INTL_SHIPPING_USD = 25.0


def handler(event, context):
    """
    Lambda B: 30分ごとに起動。
    DynamoDBのアクティブ出品一覧を取得し、
    仕入れ先の売り切れ・価格高騰を検知してeBayから自動取り下げ(EndItem)する。
    """
    logger.info("CrossBorder-AI [Lambda B: 在庫監視エンジン] 起動!")

    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError as e:
        logger.error(f"Import error: {e}")
        return {"statusCode": 500, "body": str(e)}

    dynamodb = boto3.resource("dynamodb", region_name=REGION)
    listings_table = dynamodb.Table(LISTINGS_TABLE)

    ebay_token = os.environ.get("EBAY_USER_TOKEN", "")
    discord_webhook = os.environ.get("DISCORD_WEBHOOK_URL", "")

    if not ebay_token:
        return {"statusCode": 500, "body": "Missing EBAY_USER_TOKEN"}

    # 最新の為替レートを取得
    usd_jpy = _get_fx_rate()
    logger.info(f"USD/JPY: {usd_jpy:.2f}")

    # DynamoDB から status=active の出品一覧を取得
    try:
        scan_res = listings_table.scan(
            FilterExpression="#s = :active",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":active": "active"},
        )
        active_items = scan_res.get("Items", [])
        logger.info(f"Active listings to monitor: {len(active_items)} items")
    except Exception as e:
        logger.error(f"DynamoDB scan error: {e}")
        return {"statusCode": 500, "body": str(e)}

    if not active_items:
        logger.info("監視対象の出品なし。終了します。")
        return {"statusCode": 200, "body": "No active listings"}

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
        "Accept-Language": "ja-JP,ja;q=0.9",
    })

    ended_count = 0
    sold_count = 0

    for listing in active_items:
        ebay_item_id = listing.get("ebay_item_id")
        source_url = listing.get("source_url", "")
        title_jp = listing.get("title_jp", "")
        buy_price_jpy = float(listing.get("buy_price_jpy", 0))
        domestic_shipping = float(listing.get("domestic_shipping_jpy", 800))
        listed_price_usd = float(listing.get("listed_price_usd", 0))

        if not ebay_item_id:
            continue

        # ① eBay売却検知（GetItemでQuantitySoldを確認）
        sold_status = _get_item_sold_status(ebay_item_id, ebay_token)
        if sold_status and sold_status.get("quantity_sold", 0) > 0:
            logger.info(f"🎉 売却検知: {title_jp[:25]} eBay ItemID={ebay_item_id}")
            try:
                listings_table.update_item(
                    Key={"ebay_item_id": ebay_item_id},
                    UpdateExpression="SET #s = :sold",
                    ExpressionAttributeNames={"#s": "status"},
                    ExpressionAttributeValues={":sold": "sold_notified"},
                )
            except Exception as e:
                logger.error(f"DynamoDB update error (sold): {e}")

            sale_price = sold_status.get("sale_price_usd")
            price_line = f"${sale_price:.2f}" if sale_price else "(価格情報取得不可)"
            msg = (
                f"🎉 **【eBayで売れました！】**\n"
                f"📦 {title_jp[:40]}\n"
                f"💵 販売価格: {price_line}\n"
                f"💴 仕入れ価格: ¥{buy_price_jpy:,.0f}\n"
                f"🛒 今すぐ仕入れてください！\n"
                f"🔗 仕入れ先URL: {source_url[:80]}"
            )
            _send_discord(discord_webhook, msg)
            sold_count += 1
            continue  # 売却済みなので在庫チェックはスキップ

        if not source_url:
            continue

        reason_to_end = None

        try:
            page_res = session.get(source_url, timeout=10)

            # ② 404エラー（商品ページが存在しない）
            if page_res.status_code == 404:
                reason_to_end = "404_not_found"
                logger.warning(f"404検知: {title_jp[:25]} - {source_url[:50]}")

            # ③ 売り切れ・オークション終了キーワード検知
            elif any(k in page_res.text for k in [
                "このオークションは終了しました",
                "落札された商品",
                "落札者あり",
                "SOLD OUT",
                "売り切れました",
            ]):
                reason_to_end = "sold_out"
                logger.warning(f"売り切れ検知: {title_jp[:25]}")

            # ④ 価格高騰 → 赤字化チェック（JSON-LD構造化データから現在価格を取得）
            else:
                current_price = _extract_current_price_jpy(page_res.text)
                if current_price is not None and current_price > buy_price_jpy:
                    gross_jpy = listed_price_usd * usd_jpy
                    fee_jpy = gross_jpy * PLATFORM_FEE_RATE
                    shipping_jpy = INTL_SHIPPING_USD * usd_jpy
                    net_profit_jpy = gross_jpy - fee_jpy - shipping_jpy - current_price - domestic_shipping

                    if net_profit_jpy < TARGET_PROFIT_JPY:
                        reason_to_end = f"price_surge_profit_jpy_{int(net_profit_jpy)}"
                        logger.warning(f"価格高騰・赤字化検知: {title_jp[:25]} 現在価格=¥{current_price:,.0f} 利益=¥{net_profit_jpy:.0f}")

        except Exception as e:
            logger.warning(f"監視エラー ({ebay_item_id}): {e}")
            continue

        # 取り下げ対象の場合 → EndItem API を呼び出し
        if reason_to_end:
            success = _end_ebay_item(ebay_item_id, ebay_token)

            if success:
                # DynamoDB のステータスを "ended" に更新
                try:
                    listings_table.update_item(
                        Key={"ebay_item_id": ebay_item_id},
                        UpdateExpression="SET #s = :ended, ended_reason = :reason",
                        ExpressionAttributeNames={"#s": "status"},
                        ExpressionAttributeValues={
                            ":ended": "ended",
                            ":reason": reason_to_end,
                        },
                    )
                    logger.info(f"DynamoDB updated to 'ended': {ebay_item_id}")
                except Exception as e:
                    logger.error(f"DynamoDB update error: {e}")

                # Discord に取り下げ通知
                reason_ja = {
                    "404_not_found": "🗑️ 仕入れ先ページが存在しない（削除済み）",
                    "sold_out": "🛑 仕入れ先で売り切れ",
                }.get(reason_to_end, f"💸 価格高騰により利益不足")

                msg = (
                    f"⚠️ **【無在庫ガード作動 - 自動取り下げ完了】**\n"
                    f"📦 {title_jp[:40]}\n"
                    f"❌ 取り下げ理由: {reason_ja}\n"
                    f"🛒 eBay ItemID: {ebay_item_id}\n"
                    f"🔗 仕入れ先URL: {source_url[:60]}"
                )
                _send_discord(discord_webhook, msg)
                ended_count += 1

    logger.info(f"監視完了: 売却検知 {sold_count} 件 / 取り下げ {ended_count} 件")
    return {"statusCode": 200, "body": f"Sold {sold_count}, Ended {ended_count}"}


def _get_item_sold_status(item_id, token):
    """GetItem APIで対象出品のQuantitySold(売却済み数)と現在価格を取得"""
    import requests
    from xml.etree import ElementTree as ET

    headers = {
        "X-EBAY-API-SITEID": "0",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
        "X-EBAY-API-CALL-NAME": "GetItem",
        "Content-Type": "text/xml",
    }
    xml_body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{token}</eBayAuthToken></RequesterCredentials>
  <ItemID>{item_id}</ItemID>
  <DetailLevel>ReturnAll</DetailLevel>
</GetItemRequest>"""
    try:
        res = requests.post("https://api.ebay.com/ws/api.dll", headers=headers, data=xml_body.encode("utf-8"), timeout=15)
        root = ET.fromstring(res.text)
        ns = {"e": "urn:ebay:apis:eBLBaseComponents"}
        qty_sold_str = root.findtext(".//e:Item/e:SellingStatus/e:QuantitySold", namespaces=ns)
        current_price_str = root.findtext(".//e:Item/e:SellingStatus/e:CurrentPrice", namespaces=ns)
        return {
            "quantity_sold": int(qty_sold_str) if qty_sold_str else 0,
            "sale_price_usd": float(current_price_str) if current_price_str else None,
        }
    except Exception as e:
        logger.error(f"GetItem failed for ItemID={item_id}: {e}")
        return None


def _extract_current_price_jpy(page_text):
    """ページ内のJSON-LD構造化データ(schema.org Product/Offer)から現在の販売価格を取得"""
    try:
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', page_text, re.S):
            try:
                data = json.loads(m.group(1))
            except (json.JSONDecodeError, ValueError):
                continue

            entries = data if isinstance(data, list) else [data]
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                offers = entry.get("offers")
                offer_list = offers if isinstance(offers, list) else [offers]
                for offer in offer_list:
                    if isinstance(offer, dict) and "price" in offer:
                        try:
                            return float(offer["price"])
                        except (TypeError, ValueError):
                            continue
    except Exception as e:
        logger.debug(f"Price extraction failed: {e}")
    return None


def _get_fx_rate():
    try:
        import requests
        res = requests.get("https://open.er-api.com/v6/latest/USD", timeout=5)
        return res.json()["rates"]["JPY"]
    except Exception:
        return 158.0


def _end_ebay_item(item_id, token, reason="NotAvailable"):
    """eBay EndFixedPriceItem APIを呼び出して出品を取り下げる"""
    import requests
    xml_req = f"""<?xml version="1.0" encoding="utf-8"?>
<EndFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{token}</eBayAuthToken></RequesterCredentials>
  <ItemID>{item_id}</ItemID>
  <EndingReason>{reason}</EndingReason>
</EndFixedPriceItemRequest>"""
    headers = {
        "X-EBAY-API-SITEID": "0",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
        "X-EBAY-API-CALL-NAME": "EndFixedPriceItem",
        "Content-Type": "text/xml",
    }
    try:
        res = requests.post("https://api.ebay.com/ws/api.dll", headers=headers, data=xml_req.encode("utf-8"), timeout=15)
        success = "<Ack>Success</Ack>" in res.text or "<Ack>Warning</Ack>" in res.text
        if success:
            logger.info(f"EndItem success: {item_id}")
        else:
            logger.warning(f"EndItem failed: {item_id} - {res.text[:150]}")
        return success
    except Exception as e:
        logger.error(f"EndItem error {item_id}: {e}")
        return False


def _send_discord(webhook_url, message):
    import requests
    payload = {"content": message, "username": "CrossBorder-AI 監視Bot"}
    try:
        res = requests.post(webhook_url, json=payload, timeout=5)
        logger.info(f"Discord: {res.status_code}")
    except Exception as e:
        logger.error(f"Discord error: {e}")

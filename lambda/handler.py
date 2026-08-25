import os
import re
import sys
import json
import time
import random
import logging
import boto3
from datetime import datetime, timezone

sys.path.insert(0, '/tmp/packages')

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REGION = "ap-northeast-1"
LISTINGS_TABLE = "crossborder-listings"
HISTORY_TABLE = "crossborder-history"

CATEGORY_MAPPING = {
    "Popular TCG / Pokemon Cards": {
        "category_id": "183454",
        "condition_id": "4000",  # Ungraded (eBay 2023-10-23仕様変更: CCG Individual Cardsは4000/2750のみ許可)
        "condition_descriptor": {"name": "40001", "value": "400010"},  # Card Condition: Near mint or better
        "brand": "Pokemon",
        "specifics": {
            "Brand": "Pokemon",
            "Game": "Pokemon TCG",
            "Language": "Japanese",
            "Year Manufactured": "2023",
            "Card Type": "Pokemon",
        }
    },
    "Popular Fishing Tackle": {
        "category_id": "261028",
        "condition_id": "3000",
        "brand": "Shimano",
        "specifics": {
            "Brand": "Shimano",
            "Type": "Spinning",
            "Model": "Stella",
            "Country/Region of Manufacture": "Japan",
        }
    },
    "Popular Anime Figure": {
        "category_id": "260317",
        "condition_id": "1000",
        "brand": "Bandai",
        "specifics": {
            "Brand": "Bandai",
            "Theme": "Anime and Manga",
            "Country/Region of Manufacture": "Japan",
            "Material": "PVC",
            "Type": "Action Figure",
            "Compatible Brand": "Universal",
        }
    },
    "Ultra-Niche Craft Tools": {
        "category_id": "29402",
        "condition_id": "1000",
        "brand": "GodHand",
        "specifics": {
            "Brand": "GodHand",
            "Type": "Nipper",
            "Country/Region of Manufacture": "Japan",
            "Material": "Stainless Steel",
        }
    },
}

TARGET_PROFIT_JPY = 3000.0
PLATFORM_FEE_RATE = 0.14
INTL_SHIPPING_USD = 25.0
TOKEN_EXPIRY_WARNING_DAYS = 14


def handler(event, context):
    """Lambda A: 毎日12:00 JST に起動。新規お宝商品を発掘してeBayに出品する。"""
    logger.info("CrossBorder-AI [Lambda A: 新規出品エンジン] 起動!")

    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError as e:
        logger.error(f"Import error: {e}")
        return {"statusCode": 500, "body": f"Import error: {e}"}

    dynamodb = boto3.resource("dynamodb", region_name=REGION)
    listings_table = dynamodb.Table(LISTINGS_TABLE)
    history_table = dynamodb.Table(HISTORY_TABLE)

    ebay_token = os.environ.get("EBAY_USER_TOKEN", "")
    discord_webhook = os.environ.get("DISCORD_WEBHOOK_URL", "")

    if not ebay_token or not discord_webhook:
        logger.error("必須の環境変数が設定されていません")
        return {"statusCode": 500, "body": "Missing env vars"}

    _check_token_expiry(ebay_token, discord_webhook)

    usd_jpy = _get_fx_rate()
    logger.info(f"USD/JPY rate: {usd_jpy:.2f}")

    # DynamoDB から出品済みURLリストを取得（重複出品防止）
    listed_urls = set()
    try:
        scan_res = history_table.scan(ProjectionExpression="source_url")
        for item in scan_res.get("Items", []):
            listed_urls.add(item["source_url"])
        logger.info(f"Listed history: {len(listed_urls)} items")
    except Exception as e:
        logger.warning(f"履歴取得エラー: {e}")

    products = _scrape_products(listed_urls, usd_jpy)
    logger.info(f"Found {len(products)} products")

    if not products:
        _send_discord(discord_webhook, "No products found today.")
        return {"statusCode": 200, "body": "No products found"}

    listed_count = 0
    for item in products:
        buy_price = item["buy_price_jpy"]
        domestic_shipping = item.get("domestic_shipping_jpy", 800)
        sale_price_usd = item["estimated_sale_usd"]

        gross_jpy = sale_price_usd * usd_jpy
        fee_jpy = gross_jpy * PLATFORM_FEE_RATE
        shipping_jpy = INTL_SHIPPING_USD * usd_jpy
        net_profit_jpy = gross_jpy - fee_jpy - shipping_jpy - buy_price - domestic_shipping

        if net_profit_jpy < TARGET_PROFIT_JPY:
            logger.info(f"Skip (low profit): {item['title_jp'][:25]} (JPY {net_profit_jpy:.0f})")
            continue

        result = _list_on_ebay(item, sale_price_usd, ebay_token)

        if result.get("success") and result.get("item_id"):
            ebay_item_id = result["item_id"]

            try:
                listings_table.put_item(Item={
                    "ebay_item_id": ebay_item_id,
                    "source_url": item["source_url"],
                    "title_jp": item["title_jp"],
                    "category": item["category"],
                    "buy_price_jpy": str(buy_price),
                    "domestic_shipping_jpy": str(domestic_shipping),
                    "listed_price_usd": str(sale_price_usd),
                    "profit_jpy": str(round(net_profit_jpy)),
                    "usd_jpy_rate": str(usd_jpy),
                    "listed_at": datetime.now(timezone.utc).isoformat(),
                    "status": "active",
                })
                logger.info(f"DynamoDB saved: ItemID={ebay_item_id}")
            except Exception as e:
                logger.error(f"DynamoDB error: {e}")

            try:
                history_table.put_item(Item={
                    "source_url": item["source_url"],
                    "listed_at": datetime.now(timezone.utc).isoformat(),
                })
            except Exception as e:
                logger.warning(f"History save error: {e}")

            profit_rate = net_profit_jpy / gross_jpy * 100
            msg = (
                f"🔥 **【お宝出品完了】** 【Project CrossBorder-AI Engine・ノータッチ全自動運用中】\n"
                f"📦 {item['title_jp'][:45]}\n"
                f"✨ 想定純利益: **+¥{net_profit_jpy:,.0f}** (利益率: {profit_rate:.1f}%)\n"
                f"🟦 仕入れ: ¥{buy_price:,}　🌎 売価: ${sale_price_usd:.2f}　💱 1USD={usd_jpy:.2f}円\n"
                f"🔗 仕入れ先URL: {item['source_url']}\n"
                f"🛒 eBay掲載英文タイトル: {result.get('title', '')}"
            )
            _send_discord(discord_webhook, msg)
            logger.info(f"Listed and notified: {item['title_jp'][:30]}")
            listed_count += 1
            break

    return {"statusCode": 200, "body": f"Listed {listed_count} items"}


def _get_fx_rate():
    try:
        import requests
        res = requests.get("https://open.er-api.com/v6/latest/USD", timeout=5)
        return res.json()["rates"]["JPY"]
    except Exception:
        return 158.0


def _scrape_products(listed_urls, usd_jpy):
    import requests
    from bs4 import BeautifulSoup

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
        "Accept-Language": "ja-JP,ja;q=0.9",
    })

    search_targets = [
        {"keyword": "シマノ ステラ C3000XG 美品", "category": "Popular Fishing Tackle"},
        {"keyword": "シマノ ツインパワー C3000XG", "category": "Popular Fishing Tackle"},
        {"keyword": "リザードン 151 SAR", "category": "Popular TCG / Pokemon Cards"},
        {"keyword": "一番くじ ゴジラ A賞", "category": "Popular Anime Figure"},
        {"keyword": "アルティメットニッパー 5.0 ゴッドハンド", "category": "Ultra-Niche Craft Tools"},
        {"keyword": "ピカチュウ 151 AR", "category": "Popular TCG / Pokemon Cards"},
        {"keyword": "シマノ 23 ヴァンキッシュ C3000SDH", "category": "Popular Fishing Tackle"},
    ]
    random.shuffle(search_targets)

    results = []
    for target in search_targets:
        kw = target["keyword"]
        search_url = f"https://auctions.yahoo.co.jp/search/search?p={requests.utils.quote(kw)}&b=1&n=20"
        try:
            res = session.get(search_url, timeout=12)
            soup = BeautifulSoup(res.text, "html.parser")
            items = soup.select("li.Product")[:10]

            for item in items:
                try:
                    title_elem = item.select_one("a.Product__titleLink")
                    if not title_elem:
                        continue
                    title_jp = title_elem.text.strip()
                    item_url = title_elem.get("href", "")

                    if item_url in listed_urls:
                        continue

                    price_elem = item.select_one("span.Product__priceValue")
                    if not price_elem:
                        continue
                    price_str = price_elem.text.replace("円", "").replace(",", "").strip()
                    buy_price = float(price_str)

                    page_res = session.get(item_url, timeout=10)
                    sold_kws = ["このオークションは終了しました", "落札された商品", "落札者あり"]
                    if any(k in page_res.text for k in sold_kws):
                        continue

                    page_soup = BeautifulSoup(page_res.text, "html.parser")
                    img_urls = []
                    for img_tag in page_soup.select("img[src]"):
                        src = img_tag.get("src", "")
                        if "auctions.c.yimg.jp" in src or "image.auctions.yahoo.co.jp" in src:
                            clean = src.replace("_s.jpg", ".jpg").replace("_m.jpg", ".jpg")
                            if clean not in img_urls:
                                img_urls.append(clean)
                        if len(img_urls) >= 5:
                            break

                    results.append({
                        "id": f"LAMBDA-{int(time.time())}",
                        "title_jp": title_jp,
                        "category": target["category"],
                        "buy_price_jpy": buy_price,
                        "domestic_shipping_jpy": 800,
                        "estimated_sale_usd": round((buy_price * 1.6) / usd_jpy, 2),
                        "international_shipping_usd": 25.0,
                        "source_url": item_url,
                        "image_urls": img_urls,
                    })
                    break
                except Exception:
                    continue
        except Exception as e:
            logger.warning(f"Scrape error '{kw}': {e}")
        time.sleep(1)

    return results


def _upload_image_to_eps(ext_url, token):
    import requests
    from xml.etree import ElementTree as ET
    eps_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<UploadSiteHostedPicturesRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{token}</eBayAuthToken></RequesterCredentials>
  <ExternalPictureURL>{ext_url}</ExternalPictureURL>
  <PictureName>product_photo</PictureName>
</UploadSiteHostedPicturesRequest>"""
    headers = {
        "X-EBAY-API-SITEID": "0",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
        "X-EBAY-API-CALL-NAME": "UploadSiteHostedPictures",
        "Content-Type": "text/xml",
    }
    try:
        res = requests.post("https://api.ebay.com/ws/api.dll", headers=headers, data=eps_xml.encode(), timeout=15)
        if "FullURL" in res.text:
            root = ET.fromstring(res.text)
            ns = {"e": "urn:ebay:apis:eBLBaseComponents"}
            return root.findtext(".//e:FullURL", namespaces=ns)
    except Exception as e:
        logger.warning(f"EPS error: {e}")
    return None


def _list_on_ebay(item, price_usd, token):
    import requests
    from xml.etree import ElementTree as ET

    cat_info = CATEGORY_MAPPING.get(item["category"], {
        "category_id": "179949", "condition_id": "3000",
        "brand": "Unbranded",
        "specifics": {"Brand": "Unbranded", "Country/Region of Manufacture": "Japan"}
    })

    cat_id = cat_info["category_id"]
    cond_id = cat_info["condition_id"]

    specifics_xml = "<ItemSpecifics>\n"
    for k, v in cat_info["specifics"].items():
        k_e = str(k).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        v_e = str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        specifics_xml += f"  <NameValueList><Name>{k_e}</Name><Value>{v_e}</Value></NameValueList>\n"
    specifics_xml += "</ItemSpecifics>"

    condition_descriptor = cat_info.get("condition_descriptor")
    condition_descriptors_xml = ""
    if condition_descriptor:
        condition_descriptors_xml = f"""<ConditionDescriptors>
  <ConditionDescriptor>
    <Name>{condition_descriptor['name']}</Name>
    <Value>{condition_descriptor['value']}</Value>
  </ConditionDescriptor>
</ConditionDescriptors>"""

    title = item["title_jp"][:60].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    title = re.sub(r'[^\x00-\x7F\u3000-\u9FFF]', ' ', title)
    title = re.sub(r'[★☆♪【】■◆▲▼●◯◎※◇]', ' ', title).strip()
    unique_ref = str(int(time.time()))[-4:]
    title_en = f"[JAPAN EXCLUSIVE] {title} Ref{unique_ref}"[:80]

    ebay_image_urls = []
    for ext_url in item.get("image_urls", [])[:5]:
        full_url = _upload_image_to_eps(ext_url, token)
        if full_url:
            ebay_image_urls.append(full_url)
            logger.info(f"EPS OK: {full_url[:60]}")

    picture_detail_urls = ""
    for url in ebay_image_urls:
        picture_detail_urls += f"    <PictureURL>{url}</PictureURL>\n"
    if not picture_detail_urls:
        picture_detail_urls = "    <PictureURL>https://i.ebayimg.com/images/g/placeholder/s-l1600.jpg</PictureURL>"
    picture_xml = f"<PictureDetails>\n{picture_detail_urls}</PictureDetails>"

    brand = cat_info.get("brand", "Japanese Brand")
    description = (
        f"<![CDATA["
        f"<h2>{title_en}</h2>"
        f"<p>Authentic Japanese product sourced from Yahoo Auctions Japan. Ships directly from Japan with tracking.</p>"
        f"<ul>"
        f"<li><b>Brand:</b> {brand}</li>"
        f"<li><b>Condition:</b> Used - Good (carefully inspected before shipping)</li>"
        f"<li><b>Origin:</b> Japan</li>"
        f"<li><b>Shipping:</b> International EMS with tracking number provided</li>"
        f"<li><b>Dispatch:</b> Within 3 business days of purchase</li>"
        f"</ul>"
        f"<p>All items sourced from Japan. Please check compatibility before purchase.</p>"
        f"]]>"
    )

    xml_body = f"""<?xml version="1.0" encoding="utf-8"?>
<AddFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{token}</eBayAuthToken></RequesterCredentials>
  <Item>
    <Title>{title_en}</Title>
    <Description>{description}</Description>
    <PrimaryCategory><CategoryID>{cat_id}</CategoryID></PrimaryCategory>
    <ConditionID>{cond_id}</ConditionID>
    {condition_descriptors_xml}
    {specifics_xml}
    {picture_xml}
    <StartPrice currencyID="USD">{price_usd:.2f}</StartPrice>
    <Country>JP</Country>
    <Currency>USD</Currency>
    <DispatchTimeMax>3</DispatchTimeMax>
    <ListingDuration>GTC</ListingDuration>
    <ListingType>FixedPriceItem</ListingType>
    <Location>Japan</Location>
    <Quantity>1</Quantity>
    <ShippingDetails>
      <ShippingServiceOptions>
        <ShippingServicePriority>1</ShippingServicePriority>
        <ShippingService>EconomyShippingFromOutsideUS</ShippingService>
        <ShippingServiceCost currencyID="USD">0.00</ShippingServiceCost>
      </ShippingServiceOptions>
    </ShippingDetails>
    <ReturnPolicy>
      <ReturnsAcceptedOption>ReturnsNotAccepted</ReturnsAcceptedOption>
    </ReturnPolicy>
  </Item>
</AddFixedPriceItemRequest>"""

    headers = {
        "X-EBAY-API-SITEID": "0",
        "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
        "X-EBAY-API-CALL-NAME": "AddFixedPriceItem",
        "Content-Type": "text/xml",
    }

    res = requests.post("https://api.ebay.com/ws/api.dll", headers=headers, data=xml_body.encode("utf-8"), timeout=15)
    success = "<Ack>Success</Ack>" in res.text or "<Ack>Warning</Ack>" in res.text

    item_id = None
    if success:
        try:
            root = ET.fromstring(res.text)
            ns = {"e": "urn:ebay:apis:eBLBaseComponents"}
            item_id = root.findtext(".//e:ItemID", namespaces=ns)
        except Exception:
            pass
        logger.info(f"eBay listed: {title_en} [ItemID: {item_id}]")
    else:
        logger.warning(f"eBay listing failed: {res.text[:300]}")

    return {"success": success, "item_id": item_id, "title": title_en}


def _check_token_expiry(ebay_token, discord_webhook):
    """eBayトークンの有効期限をチェックし、期限が近い/切れている場合はDiscordに警告する。
    App/Dev/Cert IDが未設定の場合はチェック自体をスキップ(出品処理はブロックしない)。"""
    import requests

    app_id = os.environ.get("EBAY_APP_ID", "")
    dev_id = os.environ.get("EBAY_DEV_ID", "")
    cert_id = os.environ.get("EBAY_CERT_ID", "")
    if not app_id or not dev_id or not cert_id:
        logger.info("EBAY_APP_ID/DEV_ID/CERT_ID未設定のためトークン期限チェックをスキップ")
        return

    try:
        xml_body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetTokenStatusRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{ebay_token}</eBayAuthToken></RequesterCredentials>
</GetTokenStatusRequest>"""
        headers = {
            "X-EBAY-API-CALL-NAME": "GetTokenStatus",
            "X-EBAY-API-SITEID": "0",
            "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
            "X-EBAY-API-APP-NAME": app_id,
            "X-EBAY-API-DEV-NAME": dev_id,
            "X-EBAY-API-CERT-NAME": cert_id,
            "Content-Type": "text/xml",
        }
        res = requests.post("https://api.ebay.com/ws/api.dll", data=xml_body.encode(), headers=headers, timeout=15)
        ack = re.findall(r"<Ack>(.*?)</Ack>", res.text)
        if not ack or ack[0] not in ("Success", "Warning"):
            msg = re.findall(r"<LongMessage>(.*?)</LongMessage>", res.text)
            logger.warning(f"GetTokenStatus failed: {msg[:1]}")
            return

        status = re.findall(r"<Status>(.*?)</Status>", res.text)
        expiration = re.findall(r"<ExpirationTime>(.*?)</ExpirationTime>", res.text)
        if not expiration:
            logger.warning("GetTokenStatus: ExpirationTimeが取得できませんでした")
            return

        exp_dt = datetime.fromisoformat(expiration[0].replace("Z", "+00:00"))
        days_remaining = (exp_dt - datetime.now(timezone.utc)).days
        logger.info(f"eBayトークン状態: {status[0] if status else '?'} / 残り{days_remaining}日 (期限: {expiration[0]})")

        if days_remaining <= TOKEN_EXPIRY_WARNING_DAYS:
            _send_discord(
                discord_webhook,
                f"⚠️ **【eBayトークン期限警告】**\n"
                f"あと**{days_remaining}日**でeBayトークンが失効します（期限: {expiration[0]}）。\n"
                f"失効すると出品・監視が全てサイレントに止まります。developer.ebay.com/my/keys から更新してください。"
            )
    except Exception as e:
        logger.warning(f"トークン期限チェックエラー(処理は続行): {e}")


def _send_discord(webhook_url, message):
    import requests
    payload = {"content": message, "username": "CrossBorder-AI Bot"}
    try:
        res = requests.post(webhook_url, json=payload, timeout=5)
        logger.info(f"Discord: {res.status_code}")
    except Exception as e:
        logger.error(f"Discord error: {e}")

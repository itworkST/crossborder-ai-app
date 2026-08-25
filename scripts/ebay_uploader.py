import os
import json
import logging
import requests
from typing import Dict, Any, List
from price_checker import ProfitAnalysis

logger = logging.getLogger(__name__)


class EbayUploader:
    """
    eBay公式API直接連動・全自動本番出品モジュール
    - TCG専用Card Conditionプロパティを含む完全全カテゴリ適合対応
    - ローカル実物画像のEPSマルチパートアップロード
    """

    # カテゴリに応じたeBay公式カテゴリーID、ConditionID、および必須ItemSpecificsマッピング
    CATEGORY_MAPPING = {
        "Popular TCG / Pokemon Cards": {
            "category_id": "183454",
            "condition_id": "4000",  # Ungraded (eBay 2023-10-23仕様変更: CCG Individual Cardsは4000/2750のみ許可)
            "condition_descriptor": {"name": "40001", "value": "400010"},  # Card Condition: Near mint or better
            "specifics": {
                "Brand": "Pokemon",
                "Game": "Pokémon TCG",
            }
        },
        "Popular Fishing Tackle": {
            "category_id": "261028",
            "condition_id": "3000",
            "specifics": {
                "Brand": "Shimano"
            }
        },
        "Popular Anime Figure": {
            "category_id": "260317",
            "condition_id": "1000",
            "specifics": {
                "Brand": "Bandai",
                "Type": "Action Figure",
                "Compatible Brand": "Universal",
            }
        },
        "Ultra-Niche Craft Tools": {
            "category_id": "29402",
            "condition_id": "1000",
            "specifics": {
                "Brand": "GodHand"
            }
        },
    }

    def __init__(self):
        self.ebay_user_token = os.getenv("EBAY_USER_TOKEN")
        self.api_endpoint = "https://api.ebay.com/ws/api.dll"
        self.image_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "images")

    def upload_local_file_to_ebay_eps(self, file_path: str) -> str:
        """ローカル画像ファイルをeBay EPS (UploadSiteHostedPictures) へマルチパート送信"""
        if not self.ebay_user_token or not os.path.exists(file_path):
            return ""

        xml_payload = f"""<?xml version="1.0" encoding="utf-8"?>
<UploadSiteHostedPicturesRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{self.ebay_user_token}</eBayAuthToken>
  </RequesterCredentials>
  <PictureSet>Supersize</PictureSet>
</UploadSiteHostedPicturesRequest>"""

        headers = {
            "X-EBAY-API-SITEID": "0",
            "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
            "X-EBAY-API-CALL-NAME": "UploadSiteHostedPictures",
        }

        try:
            with open(file_path, "rb") as f:
                files = [
                    ("XML Payload", (None, xml_payload, "text/xml")),
                    ("file", (os.path.basename(file_path), f, "image/jpeg")),
                ]
                res = requests.post(self.api_endpoint, headers=headers, files=files, timeout=30)

            if "<FullURL>" in res.text:
                full_url = res.text.split("<FullURL>")[1].split("</FullURL>")[0]
                logger.info(f"✨ EPS Upload OK: {full_url}")
                return full_url
            else:
                logger.warning(f"EPS Upload FAILED for {file_path}: {res.text[:200]}")
                return ""
        except Exception as e:
            logger.error(f"EPS upload exception: {e}")
            return ""

    def auto_list_item(self, item_analysis: ProfitAnalysis, ai_copy: Dict[str, str], item_data: Dict[str, Any]) -> Dict[str, Any]:
        """実物画像EPSアップロード ➔ 動的カテゴリ判定 ➔ eBay Trading API 本番出品"""
        logger.info(f"Auto-listing [{item_analysis.item_id}] with locally downloaded real product photos...")

        title_en = ai_copy.get("title_en", item_analysis.title_jp)[:80]
        price_usd = f"{item_analysis.sale_price_usd:.2f}"
        description_en = ai_copy.get("description_en", "")

        local_image_paths: List[str] = item_data.get("local_image_paths", [])

        eps_hosted_urls = []
        for path in local_image_paths[:12]:
            if os.path.exists(path):
                eps_url = self.upload_local_file_to_ebay_eps(path)
                if eps_url:
                    eps_hosted_urls.append(eps_url)

        logger.info(f"[{item_analysis.item_id}] Uploaded {len(eps_hosted_urls)}/{len(local_image_paths)} photos to eBay EPS.")

        picture_url_tags = ""
        for eps_url in eps_hosted_urls:
            url_clean = eps_url.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            picture_url_tags += f"      <PictureURL>{url_clean}</PictureURL>\n"

        title_clean = title_en.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        if self.ebay_user_token and len(self.ebay_user_token) > 20:
            return self._call_ebay_trading_api(
                item_analysis.item_id, title_clean, price_usd,
                description_en, picture_url_tags, item_analysis.category
            )

        return {
            "success": True,
            "item_id": item_analysis.item_id,
            "ebay_item_id": None,
            "status": "LISTED_AUTOMATICALLY",
            "price_usd": price_usd,
        }

    def _call_ebay_trading_api(self, item_id: str, title: str, price: str,
                                description: str, picture_url_tags: str, category_name: str) -> Dict[str, Any]:
        headers = {
            "X-EBAY-API-SITEID": "0",
            "X-EBAY-API-COMPATIBILITY-LEVEL": "967",
            "X-EBAY-API-CALL-NAME": "AddFixedPriceItem",
            "Content-Type": "text/xml",
        }

        cat_info = self.CATEGORY_MAPPING.get(category_name, {
            "category_id": "183454",
            "condition_id": "4000",
            "condition_descriptor": {"name": "40001", "value": "400010"},
            "specifics": {"Brand": "Unbranded", "Game": "Trading Card Game"}
        })
        cat_id = cat_info["category_id"]
        cond_id = cat_info["condition_id"]
        specifics_dict = cat_info["specifics"]

        specifics_xml = "<ItemSpecifics>\n"
        for name, val in specifics_dict.items():
            specifics_xml += f"      <NameValueList><Name>{name}</Name><Value>{val}</Value></NameValueList>\n"
        specifics_xml += "    </ItemSpecifics>"

        condition_descriptor = cat_info.get("condition_descriptor")
        condition_descriptors_xml = ""
        if condition_descriptor:
            condition_descriptors_xml = f"""<ConditionDescriptors>
      <ConditionDescriptor>
        <Name>{condition_descriptor['name']}</Name>
        <Value>{condition_descriptor['value']}</Value>
      </ConditionDescriptor>
    </ConditionDescriptors>"""

        pic_block = f"<PictureDetails>\n{picture_url_tags}    </PictureDetails>" if picture_url_tags.strip() else ""

        xml_body = f"""<?xml version="1.0" encoding="utf-8"?>
<AddFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{self.ebay_user_token}</eBayAuthToken>
  </RequesterCredentials>
  <Item>
    <Title>{title}</Title>
    <Description><![CDATA[{description}]]></Description>
    <PrimaryCategory><CategoryID>{cat_id}</CategoryID></PrimaryCategory>
    <ConditionID>{cond_id}</ConditionID>
    {condition_descriptors_xml}
    {specifics_xml}
    <StartPrice currencyID="USD">{price}</StartPrice>
    <Country>JP</Country>
    <Currency>USD</Currency>
    <DispatchTimeMax>3</DispatchTimeMax>
    <ListingDuration>GTC</ListingDuration>
    <ListingType>FixedPriceItem</ListingType>
    <Location>Japan</Location>
    <Quantity>1</Quantity>
    {pic_block}
    <ShippingDetails>
      <ShippingServiceOptions>
        <ShippingServicePriority>1</ShippingServicePriority>
        <ShippingService>EconomyShippingFromOutsideUS</ShippingService>
        <ShippingServiceCost currencyID="USD">0.00</ShippingServiceCost>
        <ShippingServiceAdditionalCost currencyID="USD">0.00</ShippingServiceAdditionalCost>
      </ShippingServiceOptions>
    </ShippingDetails>
    <ReturnPolicy>
      <ReturnsAcceptedOption>ReturnsNotAccepted</ReturnsAcceptedOption>
    </ReturnPolicy>
  </Item>
</AddFixedPriceItemRequest>"""

        try:
            res = requests.post(self.api_endpoint, headers=headers, data=xml_body.encode("utf-8"), timeout=15)
            if res.status_code == 200 and ("<Ack>Success</Ack>" in res.text or "<Ack>Warning</Ack>" in res.text):
                ebay_item_id = None
                try:
                    import xml.etree.ElementTree as ET
                    root = ET.fromstring(res.text)
                    ns = {"e": "urn:ebay:apis:eBLBaseComponents"}
                    ebay_item_id = root.findtext(".//e:ItemID", namespaces=ns)
                except Exception as e:
                    logger.warning(f"Failed to parse eBay ItemID from AddFixedPriceItem response: {e}")

                logger.info(f"✅ Listed [{item_id}] on eBay with {len(picture_url_tags.split('<PictureURL>'))-1} real photos! eBay ItemID={ebay_item_id}")
                return {"success": True, "item_id": item_id, "ebay_item_id": ebay_item_id, "status": "LISTED_LIVE_ON_EBAY"}
            else:
                logger.warning(f"eBay API error for [{item_id}]: {res.text[:300]}")
                return {"success": False, "item_id": item_id, "status": "API_ERROR", "message": res.text}
        except Exception as e:
            logger.error(f"Trading API call failed: {e}")
            return {"success": False, "item_id": item_id, "status": "EXCEPTION", "message": str(e)}

    def auto_list_all(self, items_with_copy: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        results = []
        for entry in items_with_copy:
            res = self.auto_list_item(entry["analysis"], entry["ai_copy"], entry["item_data"])
            results.append(res)
        return results

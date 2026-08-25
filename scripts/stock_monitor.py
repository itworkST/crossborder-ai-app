import json
import re
import logging
import requests
from dataclasses import dataclass
from typing import Dict, Any, List, Optional
from price_checker import PriceChecker, ProfitAnalysis

logger = logging.getLogger(__name__)

@dataclass
class StockAlert:
    item_id: str
    title_jp: str
    action_required: str  # "UNPUBLISH" (取り下げ), "UPDATE_PRICE" (値上げ), "OK" (正常)
    reason: str
    original_price: float
    new_price: float
    source_url: str

class StockMonitor:
    """無在庫（ドロップシッピング）安全運用・在庫/価格自動巡回監視モジュール"""

    def __init__(self, target_profit_jpy: float = 3000.0):
        self.checker = PriceChecker(target_profit_jpy=target_profit_jpy)
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        })

    def _extract_current_price_jpy(self, page_text: str) -> Optional[float]:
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

    def check_item_stock(self, item_data: Dict[str, Any], usd_jpy_rate: float) -> StockAlert:
        """
        仕入れ元URLへ実際に通信して在庫状況・売り切れ・価格高騰をライブ検証
        """
        item_id = item_data.get("id", "UNKNOWN")
        title_jp = item_data.get("title_jp", "")
        source_url = item_data.get("source_url", "")
        buy_price = float(item_data.get("buy_price_jpy", 0))

        if not source_url:
            return StockAlert(item_id=item_id, title_jp=title_jp, action_required="OK",
                              reason="✅ 在庫あり", original_price=buy_price, new_price=buy_price, source_url="")

        # ライブURL検証
        try:
            res = self.session.get(source_url, timeout=10)
            if res.status_code == 404:
                return StockAlert(
                    item_id=item_id, title_jp=title_jp, action_required="UNPUBLISH",
                    reason="❌ 仕入れ元ページが削除・非公開になりました。無在庫リスクを防ぐため自動取り下げします。",
                    original_price=buy_price, new_price=buy_price, source_url=source_url
                )
            
            page_text = res.text
            sold_keywords = [
                "このオークションは終了しました", "落札された商品", "落札者あり",
                "オークションは終了", "この商品は売り切れました", "出品者により取り消し", "売り切れ", "SOLD OUT"
            ]
            for kw in sold_keywords:
                if kw in page_text:
                    return StockAlert(
                        item_id=item_id, title_jp=title_jp, action_required="UNPUBLISH",
                        reason=f"❌ 仕入れ元で商品が売り切れました ({kw})。評価悪化を防ぐため自動取り下げします。",
                        original_price=buy_price, new_price=buy_price, source_url=source_url
                    )

            # ライブ値上がり検知: ページの現在価格を取得し、値上がりで利益割れしていないか判定
            current_price = self._extract_current_price_jpy(page_text)
            if current_price is not None and current_price > buy_price:
                modified_item = dict(item_data)
                modified_item["buy_price_jpy"] = current_price
                analysis = self.checker.analyze_item(modified_item, usd_jpy_rate)

                if not analysis.is_profitable:
                    return StockAlert(
                        item_id=item_id, title_jp=title_jp, action_required="UNPUBLISH",
                        reason=f"⚠️ 仕入れ価格が ¥{buy_price:,.0f} ➔ ¥{current_price:,.0f} に値上がりし、純利益が目標(¥{self.checker.target_profit_jpy:,.0f})を下回りました (想定純利益: ¥{analysis.net_profit_jpy:,.0f})。出品を取り下げます。",
                        original_price=buy_price, new_price=current_price, source_url=source_url
                    )
        except Exception as e:
            logger.warning(f"Stock check timeout/error for {source_url}: {e}")

        # 手動ステータスチェック
        source_status = item_data.get("source_status", "in_stock")
        if source_status == "out_of_stock":
            return StockAlert(
                item_id=item_id, title_jp=title_jp, action_required="UNPUBLISH",
                reason="❌ 仕入れ元で商品が売り切れました。自動取り下げ(非公開)します。",
                original_price=buy_price, new_price=buy_price, source_url=source_url
            )

        if source_status == "price_increased":
            new_buy_price = float(item_data.get("current_buy_price_jpy", buy_price))
            modified_item = dict(item_data)
            modified_item["buy_price_jpy"] = new_buy_price
            analysis = self.checker.analyze_item(modified_item, usd_jpy_rate)
            
            if not analysis.is_profitable:
                return StockAlert(
                    item_id=item_id, title_jp=title_jp, action_required="UNPUBLISH",
                    reason=f"⚠️ 仕入れ価格が ¥{buy_price:,.0f} ➔ ¥{new_buy_price:,.0f} に高騰し純利益を割り込みました (想定純利益: ¥{analysis.net_profit_jpy:,.0f})。出品を取り下げます。",
                    original_price=buy_price, new_price=new_buy_price, source_url=source_url
                )

        return StockAlert(
            item_id=item_id, title_jp=title_jp, action_required="OK",
            reason="✅ 在庫あり・仕入れ価格正常", original_price=buy_price, new_price=buy_price, source_url=source_url
        )

    def monitor_all_listings(self, items: List[Dict[str, Any]], usd_jpy_rate: float) -> List[StockAlert]:
        alerts = []
        for item in items:
            alert = self.check_item_stock(item, usd_jpy_rate)
            alerts.append(alert)
        return alerts

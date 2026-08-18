import logging
from dataclasses import dataclass
from typing import Dict, Any, List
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
    """無在庫（ドロップシッピング）安全運用・在庫/価格自動監視モジュール"""

    def __init__(self, target_profit_jpy: float = 3000.0):
        self.checker = PriceChecker(target_profit_jpy=target_profit_jpy)

    def check_item_stock(self, item_data: Dict[str, Any], usd_jpy_rate: float) -> StockAlert:
        """
        出品中単一商品の仕入れ元ステータスを監視・検証
        """
        item_id = item_data.get("id", "UNKNOWN")
        title_jp = item_data.get("title_jp", "")
        source_url = item_data.get("source_url", "")
        source_status = item_data.get("source_status", "in_stock")
        buy_price = float(item_data.get("buy_price_jpy", 0))

        # 1. 仕入れ元で売り切れの場合 -> 即座に出品取り下げ
        if source_status == "out_of_stock":
            return StockAlert(
                item_id=item_id,
                title_jp=title_jp,
                action_required="UNPUBLISH",
                reason="❌ 仕入れ元で商品が売り切れました。在庫切れキャンセルのリスクを防ぐため、海外での出品を自動取り下げ(非公開)します。",
                original_price=buy_price,
                new_price=buy_price,
                source_url=source_url
            )

        # 2. 仕入れ元の価格が変更された場合
        if source_status == "price_increased":
            new_buy_price = float(item_data.get("current_buy_price_jpy", buy_price))
            # 再計算用に一時的に価格を更新
            modified_item = dict(item_data)
            modified_item["buy_price_jpy"] = new_buy_price
            
            analysis = self.checker.analyze_item(modified_item, usd_jpy_rate)
            
            if not analysis.is_profitable:
                return StockAlert(
                    item_id=item_id,
                    title_jp=title_jp,
                    action_required="UNPUBLISH",
                    reason=f"⚠️ 仕入れ価格が ¥{buy_price:,.0f} ➔ ¥{new_buy_price:,.0f} に値上がりし、純利益が目標(¥{self.checker.target_profit_jpy:,.0f})を割りました (現在の想定純利益: ¥{analysis.net_profit_jpy:,.0f})。出品を取り下げます。",
                    original_price=buy_price,
                    new_price=new_buy_price,
                    source_url=source_url
                )
            else:
                return StockAlert(
                    item_id=item_id,
                    title_jp=title_jp,
                    action_required="UPDATE_PRICE",
                    reason=f"📈 仕入れ価格が ¥{buy_price:,.0f} ➔ ¥{new_buy_price:,.0f} に値上がりしましたが、引き続き利益(¥{analysis.net_profit_jpy:,.0f})が出るため販売価格の調整を行ってください。",
                    original_price=buy_price,
                    new_price=new_buy_price,
                    source_url=source_url
                )

        # 3. 正常（在庫あり・価格変化なし）
        return StockAlert(
            item_id=item_id,
            title_jp=title_jp,
            action_required="OK",
            reason="✅ 在庫あり・仕入れ価格正常",
            original_price=buy_price,
            new_price=buy_price,
            source_url=source_url
        )

    def monitor_all_listings(self, items: List[Dict[str, Any]], usd_jpy_rate: float) -> List[StockAlert]:
        """出品中全商品の在庫・価格を巡回監視"""
        alerts = []
        for item in items:
            alert = self.check_item_stock(item, usd_jpy_rate)
            alerts.append(alert)
        return alerts

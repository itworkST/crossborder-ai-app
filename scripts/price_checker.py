from dataclasses import dataclass
from typing import Dict, Any, List

@dataclass
class ProfitAnalysis:
    item_id: str
    title_jp: str
    category: str
    buy_price_jpy: float
    domestic_shipping_jpy: float
    sale_price_usd: float
    international_shipping_usd: float
    usd_jpy_rate: float
    platform_fee_rate: float  # 例: 0.14 (14%)
    source_url: str = ""
    
    # 計算結果
    gross_revenue_jpy: float = 0.0
    platform_fee_jpy: float = 0.0
    total_cost_jpy: float = 0.0
    net_profit_jpy: float = 0.0
    profit_margin_percent: float = 0.0
    is_profitable: bool = False

class PriceChecker:
    """価格差・利益計算コアモジュール"""
    
    def __init__(self, target_profit_jpy: float = 3000.0, default_platform_fee_rate: float = 0.14):
        self.target_profit_jpy = target_profit_jpy
        self.default_platform_fee_rate = default_platform_fee_rate

    def analyze_item(self, item_data: Dict[str, Any], usd_jpy_rate: float) -> ProfitAnalysis:
        """単一商品の利益分析を実行"""
        buy_price = float(item_data.get("buy_price_jpy", 0))
        domestic_ship = float(item_data.get("domestic_shipping_jpy", 0))
        sale_usd = float(item_data.get("estimated_sale_usd", 0))
        intl_ship_usd = float(item_data.get("international_shipping_usd", 0))
        source_url = item_data.get("source_url", "")
        
        # 1. 売上（円換算）
        gross_revenue_jpy = sale_usd * usd_jpy_rate
        
        # 2. プラットフォーム手数料（売上の14%を想定）
        platform_fee_jpy = gross_revenue_jpy * self.default_platform_fee_rate
        
        # 3. 国際送料（円換算）
        intl_ship_jpy = intl_ship_usd * usd_jpy_rate
        
        # 4. 総費用（仕入れ値 + 国内送料 + 国際送料 + プラットフォーム手数料）
        total_cost_jpy = buy_price + domestic_ship + intl_ship_jpy + platform_fee_jpy
        
        # 5. 純利益
        net_profit_jpy = gross_revenue_jpy - total_cost_jpy
        
        # 6. 利益率 (%)
        profit_margin_percent = (net_profit_jpy / gross_revenue_jpy * 100) if gross_revenue_jpy > 0 else 0.0
        
        # 7. 判定 (目標純利益を超えているか)
        is_profitable = net_profit_jpy >= self.target_profit_jpy

        return ProfitAnalysis(
            item_id=item_data.get("id", "UNKNOWN"),
            title_jp=item_data.get("title_jp", ""),
            category=item_data.get("category", "General"),
            buy_price_jpy=buy_price,
            domestic_shipping_jpy=domestic_ship,
            sale_price_usd=sale_usd,
            international_shipping_usd=intl_ship_usd,
            usd_jpy_rate=usd_jpy_rate,
            platform_fee_rate=self.default_platform_fee_rate,
            source_url=source_url,
            gross_revenue_jpy=round(gross_revenue_jpy, 2),
            platform_fee_jpy=round(platform_fee_jpy, 2),
            total_cost_jpy=round(total_cost_jpy, 2),
            net_profit_jpy=round(net_profit_jpy, 2),
            profit_margin_percent=round(profit_margin_percent, 2),
            is_profitable=is_profitable
        )

    def filter_profitable_items(self, items: List[Dict[str, Any]], usd_jpy_rate: float) -> List[ProfitAnalysis]:
        """リストの中から高利益（目標以上）の商品のみを抽出"""
        results = []
        for item in items:
            analysis = self.analyze_item(item, usd_jpy_rate)
            if analysis.is_profitable:
                results.append(analysis)
        return results

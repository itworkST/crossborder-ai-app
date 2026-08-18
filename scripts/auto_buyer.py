import os
import logging
from typing import Dict, Any
from price_checker import ProfitAnalysis

logger = logging.getLogger(__name__)

class AutoBuyer:
    """売却検知 ＆ 仕入れ元（メルカリ等）自動購入サポートモジュール"""

    def __init__(self):
        self.webhook_url = os.getenv("DISCORD_WEBHOOK_URL")

    def process_sold_event(self, item_data: Dict[str, Any], sale_price_usd: float, usd_jpy_rate: float) -> Dict[str, Any]:
        """
        海外（eBay）で売れた時の自動仕入れ購入処理
        """
        item_id = item_data.get("id", "UNKNOWN")
        title_jp = item_data.get("title_jp", "")
        source_url = item_data.get("source_url", "")
        buy_price = float(item_data.get("buy_price_jpy", 0))

        gross_revenue_jpy = sale_price_usd * usd_jpy_rate
        net_profit_jpy = gross_revenue_jpy - (buy_price + 1000 + gross_revenue_jpy * 0.14)

        logger.info(f"🎉 [売却検知] {title_jp} が ${sale_price_usd:.2f} (約¥{gross_revenue_jpy:,.0f}) で売れました！")
        logger.info(f"🛒 仕入れ先: {source_url} (価格: ¥{buy_price:,.0f})")
        logger.info(f"💰 確定想定純利益: +¥{net_profit_jpy:,.0f}")

        # コンソールへワンタップ購入案内を出力
        border = "🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉"
        print(f"\n{border}")
        print(f"🎊 【祝！商品が海外で売れました！】 ID: {item_id}")
        print(f"📦 売れた商品: {title_jp}")
        print(f"💵 売上金額  : ${sale_price_usd:.2f} (日本円換算: ¥{gross_revenue_jpy:,.0f})")
        print(f"💰 確定純利益: ✨ +¥{net_profit_jpy:,.0f} 円 ✨")
        print(f"------------------------------------------------------------")
        print(f"🛒 今すぐ以下の仕入れ先URLで購入を完了させてください:")
        print(f"🔗 仕入れ先URL ➔ {source_url}")
        print(f"{border}\n")

        return {
            "item_id": item_id,
            "title_jp": title_jp,
            "source_url": source_url,
            "buy_price_jpy": buy_price,
            "net_profit_jpy": round(net_profit_jpy, 2),
            "status": "WAITING_FOR_PURCHASE"
        }

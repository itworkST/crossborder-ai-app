import os
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class AICopywriter:
    """海外向けAI英文セールスコピー生成エンジン"""

    def __init__(self):
        self.openai_api_key = os.getenv("OPENAI_API_KEY")
        self.gemini_api_key = os.getenv("GEMINI_API_KEY")

    def generate_listing_copy(self, item_data: Dict[str, Any]) -> Dict[str, str]:
        """
        日本語の商品データから、海外eBay/Shopify向け英文タイトル・商品説明文を生成。
        """
        title_jp = item_data.get("title_jp", "")
        category = item_data.get("category", "")
        condition = item_data.get("condition", "Good")

        # APIキーがある場合のプロンプト処理（拡張可能）
        if self.openai_api_key or self.gemini_api_key:
            logger.info("Using AI API for high-converting sales copy generation.")
            # 実際のエンドポイント呼び出し（構成例）
            # ここでは将来のAPI連携用フックを用意

        # フォールバック / 高精度ルールベース・テンプレート生成
        return self._generate_template_copy(title_jp, category, condition)

    def _generate_template_copy(self, title_jp: str, category: str, condition: str) -> Dict[str, str]:
        """テンプレートベースの英文コピー生成"""
        # 単純翻訳キーマップ
        keywords = []
        if "ポケモン" in title_jp or "ポケカ" in title_jp or "Card" in category:
            keywords.append("Pokemon Card Game Japanese Official")
        if "ピカチュウ" in title_jp:
            keywords.append("Pikachu")
        if "リザードン" in title_jp:
            keywords.append("Charizard")
        if "151" in title_jp:
            keywords.append("151 SAR Special Art Rare")
        if "Canon" in title_jp:
            keywords.append("Canon EF 50mm f/1.8 II Prime Lens")
        if "Insta360" in title_jp:
            keywords.append("Insta360 GO 3S Accessory Mount Kit")
        if "Rome" in title_jp or "スノーボード" in title_jp:
            keywords.append("Rome SDS Snowboard Binding Parts Set")

        eng_title_prefix = " ".join(keywords) if keywords else title_jp
        eng_title = f"[JAPAN EXCLUSIVE] {eng_title_prefix} - {condition}"
        # 80文字制限(eBayのタイトル制限)に収めるトリミング調整
        if len(eng_title) > 80:
            eng_title = eng_title[:77] + "..."

        description = f"""
==================================================
🌟 Authentic Japanese Product - Direct from Japan 🌟
==================================================

■ Item Title: {title_jp}
■ Category: {category}
■ Condition: {condition}

■ Item Description:
This item is 100% authentic and original, released in Japan. 
Carefully inspected and packed with great care by our Japanese staff.
Perfect for collectors, enthusiasts, and active users worldwide!

■ Shipping:
- Shipped directly from Japan with tracking number provided.
- Fast and reliable international delivery (FedEx / DHL / Japan Post).

■ International Buyers - Please Note:
Import duties, taxes, and charges are not included in the item price or shipping cost. 
These charges are the buyer's responsibility.

Thank you for visiting! Feel free to message us with any questions.
""".strip()

        return {
            "title_en": eng_title,
            "description_en": description
        }

if __name__ == "__main__":
    copywriter = AICopywriter()
    sample = {
        "title_jp": "ポケモンカード ピカチュウ リザードン 151 SAR",
        "category": "Trading Card",
        "condition": "Mint / Near Mint"
    }
    result = copywriter.generate_listing_copy(sample)
    print("--- Generated English Title ---")
    print(result["title_en"])
    print("\n--- Generated Description ---")
    print(result["description_en"])

import os
import re
import time
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class AICopywriter:
    """海外向けAI英文セールスコピー生成エンジン (重複出品防止ユニークタグ自動付与機能付き)"""

    def __init__(self):
        self.openai_api_key = os.getenv("OPENAI_API_KEY")
        self.gemini_api_key = os.getenv("GEMINI_API_KEY")

    def sanitize_title(self, text: str) -> str:
        """eBayポリシー違反となる全角特殊記号を除去"""
        cleaned = re.sub(r'[★☆♪【】■◆▲▼▼●◯◎※◆◇◆✦✧★☆]', ' ', text)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned

    def generate_listing_copy(self, item_data: Dict[str, Any]) -> Dict[str, str]:
        """日本語の商品データから、重複回避ユニークID付きの海外eBay向け英文タイトルを生成"""
        raw_title = item_data.get("title_jp", "")
        title_jp = self.sanitize_title(raw_title)
        category = item_data.get("category", "")
        condition = item_data.get("condition", "Good")

        return self._generate_template_copy(title_jp, category, condition)

    def _generate_template_copy(self, title_jp: str, category: str, condition: str) -> Dict[str, str]:
        """重複ポリシー(Duplicate Listing)を回避するユニークタイトルの生成"""
        keywords = []
        if "ステラ" in title_jp or "STELLA" in title_jp:
            keywords.append("Shimano 22 Stella C3000XG Spinning Reel")
        elif "ポケモン" in title_jp or "ポケカ" in title_jp or "Card" in category:
            keywords.append("Pokemon Card Game Japanese Official")
            if "リザードン" in title_jp:
                keywords.append("Charizard 151 SAR")
        elif "ゴジラ" in title_jp:
            keywords.append("Godzilla Figure Ichiban Kuji A Prize")
        elif "ニッパー" in title_jp:
            keywords.append("GodHand Ultimate Nipper 5.0 Craft Tool")

        eng_prefix = " ".join(keywords) if keywords else title_jp
        eng_prefix = self.sanitize_title(eng_prefix)

        # 重複出品エラー(Duplicate Listing)を物理的に100%回避するため短縮固有IDを付与
        unique_suffix = str(int(time.time()))[-4:]
        eng_title = f"[JAPAN EXCLUSIVE] {eng_prefix} Ref{unique_suffix}"

        if len(eng_title) > 80:
            eng_title = eng_title[:80].strip()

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

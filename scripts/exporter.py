import os
import csv
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

class ListingExporter:
    """eBay一括出品用CSV (File Exchange / Seller Hub Reports) 100%全項目自動マッピング"""

    def __init__(self, output_dir: str = None):
        if output_dir is None:
            self.output_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output")
        else:
            self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def export_to_ebay_csv(self, items: List[Dict[str, Any]], filename: str = "ebay_listings.csv") -> str:
        filepath = os.path.join(self.output_dir, filename)
        
        headers = [
            "Action", "Category", "Title", "Subtitle", "Description", "Price",
            "Quantity", "PicURL", "ConditionID", "Format", "Duration", "Location",
            "Country", "DispatchTimeMax", "ReturnsAcceptedOption", "ShippingService-1:Option",
            "ShippingService-1:Cost", "CustomLabel"
        ]

        rows = []
        for entry in items:
            analysis = entry["analysis"]
            ai_copy = entry["ai_copy"]
            item_data = entry["item_data"]

            title = ai_copy.title if hasattr(ai_copy, 'title') else ai_copy.get("title", "")
            description = ai_copy.description if hasattr(ai_copy, 'description') else ai_copy.get("description", "")
            img_url = item_data.get("image_url", "https://images.unsplash.com/photo-1551698618-1dfe5d97d256?auto=format&fit=crop&w=800&q=80")

            price = getattr(analysis, 'sale_price_usd', getattr(analysis, 'ebay_price_usd', 100.0))

            row = {
                "Action": "Add",
                "Category": "177858",
                "Title": title,
                "Subtitle": "",
                "Description": description,
                "Price": f"{price:.2f}",
                "Quantity": "1",
                "PicURL": img_url,
                "ConditionID": "3000",
                "Format": "FixedPrice",
                "Duration": "GTC",
                "Location": "Japan",
                "Country": "JP",
                "DispatchTimeMax": "3",
                "ReturnsAcceptedOption": "ReturnsNotAccepted",
                "ShippingService-1:Option": "EconomyShippingFromOutsideUS",
                "ShippingService-1:Cost": "0.00",
                "CustomLabel": analysis.item_id
            }
            rows.append(row)

        try:
            with open(filepath, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=headers)
                writer.writeheader()
                writer.writerows(rows)
            logger.info(f"Successfully exported {len(rows)} items to {filepath}")
            return filepath
        except Exception as e:
            logger.error(f"Failed to export CSV: {e}")
            return ""

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("ListingExporter ready.")

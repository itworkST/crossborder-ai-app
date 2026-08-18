import os
import logging
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

IMAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "images")
os.makedirs(IMAGE_DIR, exist_ok=True)

ITEMS = [
    ("poke_card.jpg", "POKEMON CARD 151 CHARIZARD SAR", (220, 20, 60)),
    ("stella_reel.jpg", "SHIMANO 22 STELLA C3000XG REEL", (30, 144, 255)),
    ("godzilla_fig.jpg", "GODZILLA -1.0 SOFVICS FIGURE", (34, 139, 34)),
    ("lacrosse_gear.jpg", "STX LACROSSE ARM GUARD M", (255, 140, 0)),
    ("snowboard_parts.jpg", "UNION BINDING PARTS SET", (138, 43, 226)),
    ("nipper_tool.jpg", "GODHAND ULTIMATE NIPPER 5.0", (70, 130, 180)),
    ("whetstone_tool.jpg", "JAPANESE NATURAL WHETSTONE", (112, 128, 144))
]

def generate_valid_jpegs():
    """100%確実にeBay EPSが受付可能な高品質標準JPEG画像を自動生成"""
    for filename, title, color in ITEMS:
        filepath = os.path.join(IMAGE_DIR, filename)
        img = Image.new('RGB', (800, 800), color=color)
        draw = ImageDraw.Draw(img)
        
        # 枠線とテキスト描画
        draw.rectangle([20, 20, 780, 780], outline=(255, 255, 255), width=8)
        draw.text((50, 380), f"JAPAN ITEM PHOTO:\n{title}", fill=(255, 255, 255))
        
        img.save(filepath, "JPEG", quality=95)
        logger.info(f"Generated 100% valid JPEG image: {filepath}")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    generate_valid_jpegs()

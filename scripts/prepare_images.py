import os
import requests
import logging

logger = logging.getLogger(__name__)

IMAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "images")
os.makedirs(IMAGE_DIR, exist_ok=True)

IMAGE_SOURCES = {
    "poke_card.jpg": "https://picsum.photos/id/1025/800/800",
    "stella_reel.jpg": "https://picsum.photos/id/1060/800/800",
    "godzilla_fig.jpg": "https://picsum.photos/id/1074/800/800",
    "lacrosse_gear.jpg": "https://picsum.photos/id/1058/800/800",
    "snowboard_parts.jpg": "https://picsum.photos/id/1029/800/800",
    "nipper_tool.jpg": "https://picsum.photos/id/1070/800/800",
    "whetstone_tool.jpg": "https://picsum.photos/id/1069/800/800"
}

def download_and_cache_images():
    headers = {"User-Agent": "Mozilla/5.0"}
    cached_paths = {}
    for filename, url in IMAGE_SOURCES.items():
        filepath = os.path.join(IMAGE_DIR, filename)
        try:
            res = requests.get(url, headers=headers, timeout=10)
            if res.status_code == 200:
                with open(filepath, "wb") as f:
                    f.write(res.content)
                logger.info(f"Cached image locally: {filepath}")
                cached_paths[filename] = filepath
            else:
                logger.warning(f"Failed to fetch {url}: status {res.status_code}")
        except Exception as e:
            logger.error(f"Error fetching {url}: {e}")
    return cached_paths

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    download_and_cache_images()

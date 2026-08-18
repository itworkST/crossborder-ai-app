import requests
import json
import logging
from typing import Dict

logger = logging.getLogger(__name__)

# フォールバック用デフォルトレート (1 USD = 155.0 JPY)
DEFAULT_USD_JPY_RATE = 155.0

class FXRateFetcher:
    """為替レート取得クラス"""
    
    def __init__(self, api_url: str = "https://open.er-api.com/v6/latest/USD"):
        self.api_url = api_url

    def get_usd_jpy_rate(self) -> float:
        """
        最新の USD -> JPY 為替レートを取得する。
        通信失敗時はデフォルト値を返却。
        """
        try:
            response = requests.get(self.api_url, timeout=5)
            if response.status_code == 200:
                data = response.json()
                rates = data.get("rates", {})
                jpy_rate = rates.get("JPY")
                if jpy_rate:
                    logger.info(f"Fetched live USD/JPY rate: {jpy_rate}")
                    return float(jpy_rate)
        except Exception as e:
            logger.warning(f"Failed to fetch live FX rates: {e}. Falling back to default rate ({DEFAULT_USD_JPY_RATE}).")
        
        return DEFAULT_USD_JPY_RATE

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    fetcher = FXRateFetcher()
    rate = fetcher.get_usd_jpy_rate()
    print(f"Current USD/JPY Rate: {rate}")

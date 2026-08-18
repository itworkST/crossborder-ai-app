import os
import sys
import json
import argparse
import logging
from typing import List, Dict, Any
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from fx_rates import FXRateFetcher
from price_checker import PriceChecker
from ai_copywriter import AICopywriter
from stock_monitor import StockMonitor
from notifier import Notifier
from exporter import ListingExporter
from real_scraper import RealMarketScraper
from ebay_uploader import EbayUploader
from auto_buyer import AutoBuyer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("CrossBorder-AI")

def load_products(data_path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(data_path):
        logger.error(f"Data file not found: {data_path}")
        return []
    with open(data_path, "r", encoding="utf-8") as f:
        return json.load(f)

def run_search_mode(products: List[Dict[str, Any]], usd_jpy_rate: float, target_profit_jpy: float, do_export: bool, auto_list: bool, max_items: int = 1):
    print(f"\n🔍 [1. 超ニッチお宝商品発掘スキャン] 全 {len(products)} 件を調査中... (目標純利益: ¥{target_profit_jpy:,.0f} 以上 / 上限: {max_items} 件)\n")

    checker = PriceChecker(target_profit_jpy=target_profit_jpy)
    copywriter = AICopywriter()
    notifier = Notifier()
    exporter = ListingExporter()
    uploader = EbayUploader()

    exported_items = []

    for item in products:
        if len(exported_items) >= max_items:
            print(f"🛑 [1日上限 {max_items} 件に達したため出品スキャンを正常完了しました]")
            break

        analysis = checker.analyze_item(item, usd_jpy_rate)
        if analysis.is_profitable:
            ai_copy = copywriter.generate_listing_copy(item)
            
            if auto_list:
                upload_res = uploader.auto_list_item(analysis, ai_copy, item)
                print(f"🤖 【全自動API出品】 ID: {analysis.item_id} ➔ eBayステータス: {upload_res['status']}")
                notifier.notify_profit_item(analysis, ai_copy)

            exported_items.append({
                "analysis": analysis,
                "ai_copy": ai_copy,
                "item_data": item
            })

    print(f"\n🏁 本日の出品完了: 高利益お宝商品 = {len(exported_items)} 件")

    if do_export and exported_items:
        csv_path = exporter.export_to_ebay_csv(exported_items)
        print(f"📄 【一括出品用ファイル出力完了】 CSV: {csv_path}\n")

def run_monitor_mode(products: List[Dict[str, Any]], usd_jpy_rate: float, target_profit_jpy: float):
    print(f"\n🛡️ [2. 無在庫リスク監視スキャン] 出品中 {len(products)} 件の仕入れ元を自動監視中...\n")

    monitor = StockMonitor(target_profit_jpy=target_profit_jpy)
    notifier = Notifier()

    alert_count = 0
    for item in products:
        alert = monitor.check_item_stock(item, usd_jpy_rate)
        if alert.action_required != "OK":
            alert_count += 1
            notifier.notify_stock_alert(alert)

    if alert_count == 0:
        print("✅ すべての出品中商品の仕入れ元在庫は正常です (危険な商品は検出されませんでした)。")
    else:
        print(f"⚠️ 【警告】仕入れ元の在庫切れ・価格変更が検出された商品 = {alert_count} 件 (無在庫リスク防止アクションが実行されました)")

def main():
    parser = argparse.ArgumentParser(description="Project CrossBorder-AI Engine & Niche Risk Guard")
    default_data = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "sample_products.json")
    
    parser.add_argument("--mode", type=str, choices=["search", "monitor", "all"], default="all", help="Execution mode: search, monitor, or all")
    parser.add_argument("--scrape", action="store_true", help="Scrape live target products from Japanese marketplaces")
    parser.add_argument("--auto-list", action="store_true", help="Automatically list profitable items directly to eBay")
    parser.add_argument("--sim-sale", action="store_true", help="Simulate an item sold event on eBay and trigger auto-purchase notification")
    parser.add_argument("--data", type=str, default=default_data, help="Path to products JSON data file")
    parser.add_argument("--target-profit", type=float, default=3000.0, help="Target net profit threshold in JPY (default: 3000)")
    parser.add_argument("--export", action="store_true", help="Export profitable items to eBay listing CSV format")
    parser.add_argument("--max-items", type=int, default=1, help="Max number of items to list per run (default: 1)")
    
    args = parser.parse_args()

    print("\n🚀 ============================================================")
    print("   Project CrossBorder-AI Engine (ノータッチ完全全自動システム)")
    print("   ============================================================\n")

    fx_fetcher = FXRateFetcher()
    usd_jpy_rate = fx_fetcher.get_usd_jpy_rate()
    print(f"💱 現在の市場適用為替レート: 1 USD = {usd_jpy_rate:.2f} JPY")

    if args.scrape:
        print("🌐 日本のフリマ（メルカリ・ヤフオク）から実在商品をリアルタイム自動スキャン中...")
        scraper = RealMarketScraper()
        products = scraper.search_and_scrape_real_products()
    else:
        products = load_products(args.data)

    if not products:
        print("❌ 対象商品データが存在しません。")
        return

    if args.sim_sale and products:
        buyer = AutoBuyer()
        target_item = products[0]
        buyer.process_sold_event(target_item, sale_price_usd=210.0, usd_jpy_rate=usd_jpy_rate)
        return

    if args.mode in ["search", "all"]:
        run_search_mode(products, usd_jpy_rate, args.target_profit, do_export=args.export, auto_list=args.auto_list, max_items=args.max_items)
    
    if args.mode in ["monitor", "all"]:
        run_monitor_mode(products, usd_jpy_rate, args.target_profit)

if __name__ == "__main__":
    main()

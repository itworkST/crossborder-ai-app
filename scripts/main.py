import os
import sys
import json
import argparse
import logging
from datetime import datetime, timezone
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
from clean_listings import end_item
from sale_checker import check_sold_items
import listings_store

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

def run_search_mode(products: List[Dict[str, Any]], usd_jpy_rate: float, target_profit_jpy: float, do_export: bool, auto_list: bool, max_items: int = 1, scraper_ref: RealMarketScraper = None):
    print(f"\n🔍 [1. 超ニッチお宝商品発掘スキャン] 未出品お宝商品を調査中... (目標純利益: ¥{target_profit_jpy:,.0f} 以上 / 上限: {max_items} 件)\n")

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
                
                # 出品が100%成功した場合のみ通知＆出品履歴(listed_history)への登録と件数加算
                if upload_res.get("status") == "LISTED_LIVE_ON_EBAY":
                    notifier.notify_profit_item(analysis, ai_copy)
                    if scraper_ref:
                        scraper_ref.save_history(item.get("source_url"))

                    ebay_item_id = upload_res.get("ebay_item_id")
                    if ebay_item_id:
                        listings_store.add_listing(
                            ebay_item_id, item, analysis,
                            datetime.now(timezone.utc).isoformat()
                        )
                    else:
                        logger.warning(f"[{analysis.item_id}] eBay ItemIDが取得できなかったため、売却検知・個別取り下げの対象に登録できません。")

                    exported_items.append({
                        "analysis": analysis,
                        "ai_copy": ai_copy,
                        "item_data": item
                    })
                else:
                    logger.warning(f"出品失敗のため次の未出品商品を試行します ({upload_res.get('message', '')})")

    print(f"\n🏁 本日の未出品お宝アイテム登録完了: 新規出品数 = {len(exported_items)} 件")

    if do_export and exported_items:
        csv_path = exporter.export_to_ebay_csv(exported_items)
        print(f"📄 【一括出品用ファイル出力完了】 CSV: {csv_path}\n")

def run_sold_check_mode(token: str):
    print("\n💰 [2. eBay売却検知スキャン] 出品中商品の売却状況を確認中...\n")

    if not token:
        print("⚠️ EBAY_USER_TOKENが未設定のため売却検知をスキップします。")
        return

    notifier = Notifier()
    active_listings = listings_store.load_active_listings()
    targets = {k: v for k, v in active_listings.items() if v.get("status") == "active"}

    if not targets:
        print("ℹ️ 売却検知の対象となるアクティブ出品がありません。")
        return

    sold_items = check_sold_items(targets, token)
    for ebay_item_id, meta in sold_items:
        notifier.notify_sale_event(ebay_item_id, meta)
        listings_store.mark_sold(ebay_item_id)

    if not sold_items:
        print("ℹ️ 新規に売却された商品はありませんでした。")
    else:
        print(f"🏁 売却検知完了: 新規売却 {len(sold_items)} 件 (Discordへ仕入れURLを通知しました)")


def run_monitor_mode(usd_jpy_rate: float, target_profit_jpy: float):
    token = os.getenv("EBAY_USER_TOKEN")
    active_listings = listings_store.load_active_listings()
    targets = {k: v for k, v in active_listings.items() if v.get("status") == "active"}

    print(f"\n🛡️ [3. 無在庫リスク監視スキャン] 出品中 {len(targets)} 件の仕入れ元を自動監視中...\n")

    if not targets:
        print("ℹ️ 監視対象のアクティブ出品がありません。")
        return

    monitor = StockMonitor(target_profit_jpy=target_profit_jpy)
    notifier = Notifier()

    alert_count = 0
    for ebay_item_id, meta in targets.items():
        item_data = {
            "id": meta.get("our_item_id", ebay_item_id),
            "title_jp": meta.get("title_jp", ""),
            "source_url": meta.get("source_url", ""),
            "buy_price_jpy": meta.get("buy_price_jpy", 0),
            "source_status": meta.get("source_status", "in_stock"),
        }
        alert = monitor.check_item_stock(item_data, usd_jpy_rate)
        if alert.action_required != "OK":
            alert_count += 1
            notifier.notify_stock_alert(alert)

            if alert.action_required == "UNPUBLISH" and token:
                logger.info(f"🛑 [実機自動取り下げ実行] 無在庫リスク検知 ➔ eBay Item ID: {ebay_item_id} を自動削除します")
                if end_item(ebay_item_id, token):
                    listings_store.remove_listing(ebay_item_id)

    if alert_count == 0:
        print("✅ すべての出品中商品の仕入れ元在庫は正常です (危険な商品は検出されませんでした)。")
    else:
        print(f"⚠️ 【警告】仕入れ元の在庫切れ・価格変更が検出された商品 = {alert_count} 件 (該当商品のみeBay上から自動取り下げしました)")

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

    # monitor単独実行時は候補商品スキャンが不要なため、必要な時だけスクレイプ/ロードする
    need_products = args.mode in ("search", "all") or args.sim_sale

    scraper = None
    products: List[Dict[str, Any]] = []

    if need_products:
        if args.scrape:
            print("🌐 日本のフリマ（メルカリ・ヤフオク）から『未出品の実在お宝商品』をスキャン中...")
            scraper = RealMarketScraper()
            products = scraper.search_and_scrape_real_products()
        else:
            products = load_products(args.data)

        if not products:
            print("❌ 対象商品データが存在しません。")
            if args.mode == "search" or args.sim_sale:
                return

    if args.sim_sale and products:
        buyer = AutoBuyer()
        target_item = products[0]
        buyer.process_sold_event(target_item, sale_price_usd=210.0, usd_jpy_rate=usd_jpy_rate)
        return

    token = os.getenv("EBAY_USER_TOKEN")

    if args.mode in ["search", "all"]:
        run_search_mode(products, usd_jpy_rate, args.target_profit, do_export=args.export, auto_list=args.auto_list, max_items=args.max_items, scraper_ref=scraper)

    if args.mode in ["monitor", "all"]:
        run_sold_check_mode(token)
        run_monitor_mode(usd_jpy_rate, args.target_profit)

if __name__ == "__main__":
    main()

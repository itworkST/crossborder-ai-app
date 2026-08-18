#!/usr/bin/env python3
"""
CrossBorder-AI メインエントリーポイント
使い方:
  python3 scripts/run.py --list   → お宝発掘 + eBay出品(本番)
  python3 scripts/run.py --watch  → 売却監視 + LINE通知 + 在庫切れ削除
  python3 scripts/run.py --all    → 出品 → そのまま監視ループ

前提条件:
  1. Google Chromeを以下のコマンドで起動しておく(1回だけ):
     /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222
  2. 起動したChromeでeBay(itsu37)にログインしておく
"""

import os
import sys
import logging
import argparse
import time
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scraper import ProductScraper
from fx_rates import FXRateFetcher
from price_checker import PriceChecker
from ai_copywriter import AICopywriter
from notifier import Notifier
from ebay_listing_bot import EbayListingBot, get_driver
from sale_monitor import SaleMonitor

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("CrossBorder-AI")


def run_listing(driver) -> list:
    """
    お宝発掘 → AI英文生成 → LINE通知 → eBay本番出品
    Returns: 出品に成功したアイテムリスト
    """
    print("\n🚀 ========================================")
    print("   CrossBorder-AI 全自動出品スタート")
    print("   ========================================\n")

    # 1. 為替レート取得
    fx = FXRateFetcher()
    usd_jpy = fx.get_usd_jpy_rate()
    print(f"💱 為替レート: 1 USD = {usd_jpy:.2f} JPY\n")

    # 2. お宝商品スキャン
    scraper = ProductScraper()
    products = scraper.fetch_all_target_categories()
    print(f"🔍 スキャン完了: {len(products)} 件の候補商品を検出\n")

    # 3. 利益判定
    checker = PriceChecker(target_profit_jpy=3000.0)
    profitable = [p for p in products if checker.analyze_item(p, usd_jpy).is_profitable]
    print(f"💰 利益条件クリア: {len(profitable)} / {len(products)} 件\n")

    # 4. AI英文コピー生成 + LINE通知
    copywriter = AICopywriter()
    notifier = Notifier()
    bot = EbayListingBot(driver)

    listed = []
    for item in profitable:
        analysis = checker.analyze_item(item, usd_jpy)
        ai_copy  = copywriter.generate_listing_copy(item)

        # LINE通知（お宝発掘アラート）
        notifier.notify_profit_item(analysis, ai_copy)

        # 5. eBay本番出品（Seleniumで実際にフォームを操作）
        print(f"\n🤖 eBay出品中: {ai_copy.get('title_en', '')[:60]}")
        result = bot.list_item(item, ai_copy)

        if result["success"]:
            item["listing_url"] = result.get("listing_url", "")
            listed.append(item)
            print(f"   ✅ 出品完了: {result.get('listing_url', '')}")
        else:
            print(f"   ❌ 出品失敗: {result.get('error', '')}")

        time.sleep(3)  # 連続操作の負荷を抑える

    print(f"\n🏁 出品完了: {len(listed)} 件が本番公開されました！")
    return listed


def run_watch(driver, listed_items: list):
    """
    売却監視 + LINE通知 + 在庫切れ自動削除ループ
    """
    print("\n🛡️ ========================================")
    print("   売却監視モード起動 (Ctrl+C で停止)")
    print("   ========================================\n")

    if not listed_items:
        print("⚠️ 監視対象の出品済み商品がありません。")
        return

    monitor = SaleMonitor(driver, listed_items)
    monitor.run_loop(interval_seconds=300)  # 5分ごとにチェック


def main():
    parser = argparse.ArgumentParser(description="CrossBorder-AI 全自動eBay物販システム")
    parser.add_argument("--list",  action="store_true", help="お宝発掘 + eBay本番出品を実行")
    parser.add_argument("--watch", action="store_true", help="売却監視 + LINE通知 + 在庫切れ削除を実行")
    parser.add_argument("--all",   action="store_true", help="出品 + そのまま監視ループを実行")
    args = parser.parse_args()

    # Chromeに接続
    print("🔌 ログイン済みChromeに接続中...")
    driver = get_driver(9222)
    if not driver:
        print("\n❌ エラー: Chromeに接続できませんでした。")
        print("   以下のコマンドでChromeを起動してからもう一度実行してください:")
        print("   /Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome --remote-debugging-port=9222\n")
        sys.exit(1)

    print("✅ Chrome接続成功！\n")

    try:
        if args.list or args.all:
            listed = run_listing(driver)
            if args.all:
                run_watch(driver, listed)
        elif args.watch:
            # 監視のみ実行（既に出品済みの商品リストが必要）
            run_watch(driver, [])
        else:
            parser.print_help()

    except KeyboardInterrupt:
        print("\n\n👋 システムを停止しました。お疲れ様でした！")
    finally:
        # Chromeは閉じない（ユーザーが引き続き使用するため）
        pass


if __name__ == "__main__":
    main()

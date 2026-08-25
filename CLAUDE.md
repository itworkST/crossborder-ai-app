# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 応答言語

Claude Codeはこのリポジトリで作業する際、ユーザーへの応答を日本語で行うこと。

## What this is

CrossBorder-AI: a "無在庫" (zero-inventory / dropshipping) automation system that scrapes Japanese marketplaces (Yahoo Auctions, Mercari) for profitable resale items, calculates cross-border profit margins (JPY buy price → USD eBay sale price), generates English listing copy, auto-lists on eBay, and monitors listed items so a source item selling out or spiking in price triggers an automatic eBay unpublish. All amounts flow through JPY buy-side / USD sell-side with a live USD/JPY rate.

Everything is real automation against live third-party services (eBay Trading API, Yahoo Auctions, Mercari, Discord) — there is no mock/sandbox mode baked in. Be careful with `--auto-list` / production eBay calls.

**Production runs on AWS Lambda, not the local Mac.** As of 2026-08-23 the local `launchd` job (`com.crossborder.autolist`) is deliberately unloaded (`launchctl unload`, plist left in place at `~/Library/LaunchAgents/`) to avoid double-listing — `scripts/main.py` runs are for manual/dev use only now. The two Lambdas (`crossborder-ai-autolist` daily 12:00 JST, `crossborder-ai-monitor` every 5 min via EventBridge rule `crossborder-monitor-5min` — shortened from an initial 30 min on 2026-08-24) are the live schedule; see the AWS Lambda pipeline section below. If you ever re-enable local scheduling, re-check for double-listing risk first (separate dedup state between the local JSON files and DynamoDB).

## Running

```bash
pip3 install -r requirements.txt   # requests, beautifulsoup4, python-dotenv, playwright
```

Secrets live in `.env` (see `.env.example`): `EBAY_USER_TOKEN`, `DISCORD_WEBHOOK_URL`, `MERCARI_EMAIL`/`PASSWORD`, `YAHOO_EMAIL`/`PASSWORD`. Also `EBAY_APP_ID`/`EBAY_DEV_ID`/`EBAY_CERT_ID` (from developer.ebay.com/my/keys, Production keyset) — added 2026-08-24 solely so `lambda/handler.py` can call `GetTokenStatus` (that call 400s without the App/Dev/Cert headers, unlike the other Trading API calls this project uses) to self-check `EBAY_USER_TOKEN`'s expiration once a day and Discord-alert if it's within `TOKEN_EXPIRY_WARNING_DAYS` (14) of expiring — the token itself has no other expiry-notification path from eBay.

There are **two parallel, independently-runnable pipelines** in `scripts/` — know which one you're touching:

### 1. API pipeline (`scripts/main.py`) — the current/primary one
Uses the eBay Trading API directly (`ebay_uploader.py`) instead of a browser. This is what's wired into cron/launchd for production runs.

```bash
python3 scripts/main.py                                   # search + sold-check + monitor, sample data
python3 scripts/main.py --mode search                     # scan for profitable items only
python3 scripts/main.py --mode monitor                    # sold-check + stock/price risk check on active eBay listings only (no scrape)
python3 scripts/main.py --scrape                           # scrape live products instead of data/sample_products.json
python3 scripts/main.py --scrape --auto-list --max-items 1 # full production run: scrape → list on eBay for real
python3 scripts/main.py --export                           # write eBay bulk-listing CSV to output/
python3 scripts/main.py --sim-sale                         # simulate a sold event → prints auto-purchase instructions
python3 scripts/main.py --target-profit 5000                # override min net profit threshold (JPY, default 3000)
```
`scripts/setup_launchd.sh` (macOS LaunchAgent) / `scripts/setup_cron.sh` exist but the LaunchAgent is currently **unloaded** — see the production note above. Re-loading it (`launchctl load ~/Library/LaunchAgents/com.crossborder.autolist.plist`) resumes local daily runs, but do that only if you're intentionally moving production off AWS again.

### 2. Browser/Selenium pipeline (`scripts/run.py` / `start.sh`) — older, drives real Chrome
Requires Chrome running with remote debugging first:
```bash
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome --remote-debugging-port=9222
# then log into eBay in that Chrome window
./start.sh list   # scan + fill out eBay's listing form via Selenium and publish
./start.sh watch  # poll listed items for sale/stock-out, 5 min interval
./start.sh all    # list then watch
./start.sh cron   # registers a crontab entry calling this script
```

### 3. AWS Lambda pipeline (`lambda/`) — the production pipeline (cloud-hosted, DynamoDB-backed)
Self-contained duplicate of the scrape→profit→list logic (`handler.py`, deployed as `crossborder-ai-autolist`) plus a stock/sale-monitor duplicate (`monitor.py`, deployed as `crossborder-ai-monitor`, despite both zips using the in-package filename `handler.py`/`handler.handler` — they're different code, just packaged under the same conventional filename). State (listing history, active listings) lives in DynamoDB tables `crossborder-listings` and `crossborder-history` (region `ap-northeast-1`, account `396608807878`) — not in `data/*.json`, which is local-only for the `scripts/` pipeline. Deploy with:
```bash
bash lambda/deploy.sh   # builds+deploys BOTH functions, their IAM role, and both EventBridge rules (idempotent)
```
`deploy.sh` runs `aws lambda wait function-updated` between the code-update and config-update API calls for each function — without it, `update-function-configuration` throws `ResourceConflictException` while the code update is still propagating (hit this in practice). At the end it interactively asks (y/n) whether to test-invoke each function — invoking `crossborder-ai-autolist` creates a **real live eBay listing**, so default to "n" unless you mean it; invoking `crossborder-ai-monitor` is safe to test (only acts on rows already in DynamoDB).

`lambda/monitor.py`'s per-listing loop, in order: ① `GetItem`/`QuantitySold` sale check (mirrors `scripts/sale_checker.py`; on a sale, Discord-notifies and sets DynamoDB `status` to `sold_notified`, then skips the rest) → ② 404 check → ③ sold-out keyword check → ④ live price re-scrape via the same `application/ld+json` JSON-LD parsing as `scripts/stock_monitor.py` (replaced an earlier, unverified BeautifulSoup CSS-selector approach). On any of ②–④, calls `EndFixedPriceItem` for that specific `ebay_item_id` and sets DynamoDB status to `ended`.

When changing shared logic (profit formula, category mapping, eBay XML payloads, sale/price-detection logic), remember it is **duplicated** between `scripts/` and `lambda/handler.py` / `lambda/monitor.py` — the Lambda code has no import dependency on `scripts/`, so a fix made in one place does not apply to the other until you port it by hand and redeploy.

**Always deploy after editing anything under `lambda/`.** Since production runs on AWS (not the local Mac — see the note above), an edit to `lambda/handler.py`, `lambda/monitor.py`, or `lambda/requirements.txt` that isn't followed by `bash lambda/deploy.sh` leaves AWS running stale code with no other signal that it's out of sync. Treat the deploy as part of finishing the edit, not a separate follow-up step to ask about — run it (piping `n` to both y/n test-invoke prompts, e.g. `printf "n\nn\n" | bash lambda/deploy.sh`, unless a real test-invoke is specifically wanted) before considering a `lambda/` change done.

There is no test suite or linter configured in this repo.

## Architecture (API pipeline — `scripts/main.py`)

Pipeline stages, one module each, wired together in `main.py`:

1. **`fx_rates.py`** (`FXRateFetcher`) — live USD/JPY rate from `open.er-api.com`, falls back to a hardcoded default on failure.
2. **`real_scraper.py`** (`RealMarketScraper`, used with `--scrape`) or `load_products()` reading `data/sample_products.json` — produces item dicts with `buy_price_jpy`, `estimated_sale_usd`, `source_url`, `source_status`, `local_image_paths`, etc. The scraper hits Yahoo Auctions then Mercari per keyword, skips URLs already in `data/listed_history.json`, downloads product photos to `data/images/<item_id>/`, and rejects images under 500x500px.
3. **`price_checker.py`** (`PriceChecker.analyze_item`) — the profit formula: `net_profit_jpy = gross_revenue_jpy - (buy_price + domestic_shipping + intl_shipping_jpy + platform_fee_jpy)`, platform fee defaults to 14%. Returns a `ProfitAnalysis` dataclass; `is_profitable` gates everything downstream against `--target-profit` (default ¥3,000).
4. **`ai_copywriter.py`** (`AICopywriter`) — template-based (not a live LLM call) English title/description generation with keyword rules per category, strips eBay-prohibited full-width symbols (★☆■ etc.), appends a uniqueness tag to dodge eBay's duplicate-listing policy.
5. **`ebay_uploader.py`** (`EbayUploader`) — uploads local images to eBay EPS (`UploadSiteHostedPictures`), then calls `AddFixedPriceItem` on the eBay Trading API (`https://api.ebay.com/ws/api.dll`) directly with raw XML, parsing the real eBay-assigned `<ItemID>` out of the response (`ebay_item_id` in the return dict — distinct from our own internal `item_id`). `CATEGORY_MAPPING` maps our internal category strings (e.g. `"Popular TCG / Pokemon Cards"`) to eBay category IDs, condition IDs, and required item specifics — this mapping is duplicated in `lambda/handler.py`, keep them in sync if you touch it.
   - **Trading card categories are special**: eBay's 2023-10-23 schema change requires `ConditionID` to be `4000` (Ungraded) or `2750` (Graded) for categories 183050/183454/261328, plus a separate `<ConditionDescriptors>` block (`Name=40001` "Card Condition", `Value` in the `400010`–`400013` range, e.g. `400010` = Near mint or better) — a plain `ItemSpecifics` entry is not enough and gets silently ignored/renamed. `CATEGORY_MAPPING` entries carry this as an optional `condition_descriptor: {name, value}` key, emitted into the XML only when present.
   - `GetCategoryFeatures` (legacy Trading API) returns **HTTP 410 Gone** — eBay has retired it. Don't use it to look up valid condition/category metadata; the replacement is the REST Sell Metadata API (`getItemConditionPolicies`), which needs OAuth2 credentials this project doesn't currently have configured (only the classic `EBAY_USER_TOKEN` auth token is set up). `AddFixedPriceItem`, `UploadSiteHostedPictures`, `EndFixedPriceItem`, `GetItem`, and `GetMyeBaySelling` are all confirmed still working as of 2026-08-23.
6. **`listings_store.py`** — JSON-backed store at `data/active_listings.json`, keyed by the real eBay `ItemID`. Written to on every successful listing (`add_listing`), read by both `run_sold_check_mode` and `run_monitor_mode` to know what's actually live on eBay right now — this is the source of truth those two stages monitor, not the day's scraped candidate batch.
7. **`notifier.py`** (`Notifier`) — Discord webhook push for three distinct events: `notify_profit_item` (at listing time, with the source purchase URL), `notify_sale_event` (at eBay-sale-detection time, resending the source URL so you can go buy it now), `notify_stock_alert` (when the source goes out of stock / price spikes and the eBay listing gets pulled). LINE Messaging API support was removed 2026-08-24 — Discord is now the only notification channel across `scripts/` and `lambda/`.
8. **`real_scraper.save_history()`** — after a *successful* listing, the source URL is appended to `data/listed_history.json` so it's never re-scraped/re-listed. (Separate from `listings_store.py` — this is scrape-dedup, not active-listing tracking.)
9. **`sale_checker.py`** (`check_sold_items`) — calls eBay's `GetItem` per active listing in `data/active_listings.json` and checks `QuantitySold`; used by `run_sold_check_mode` in `main.py` to detect a real eBay sale headlessly (no browser needed) and fire `notify_sale_event`. Sold items are marked `sold_notified` in the store so they aren't re-notified on the next run.
10. **`stock_monitor.py`** (`StockMonitor.check_item_stock`) — re-fetches each listed item's `source_url` live and checks, in order: 404 → sold-out Japanese keywords → **live price scrape** (`_extract_current_price_jpy`, parses the page's `application/ld+json` schema.org `Product`/`Offer.price` — confirmed present on Yahoo Auctions/PayPayフリマ item pages; if the current price is higher than the recorded `buy_price_jpy`, profit is recalculated via `PriceChecker` and `UNPUBLISH` fires if it now falls below `target_profit_jpy`) → a manual `source_status`/`current_buy_price_jpy` override in the item data (used by `data/sample_products.json` test fixtures, not by the live scrape path). Returns a `StockAlert` with `action_required` of `OK` or `UNPUBLISH`.
11. **`clean_listings.py`** (`end_item`) — `EndFixedPriceItem` call; `main.py`'s `run_monitor_mode` calls `end_item` on the *specific* eBay ItemID that triggered `UNPUBLISH` (looked up via `listings_store`), then removes just that entry from `data/active_listings.json`. (`get_active_item_ids`/`GetMyeBaySelling` is still used by `clean_listings.py`'s own standalone CLI — a manual "end everything" cleanup tool — but is no longer called from `main.py`.)
12. **`auto_buyer.py`** (`AutoBuyer.process_sold_event`, exercised via `--sim-sale`) — a manual/dev-only simulation of a sold event, unrelated to the real `sale_checker.py` detection path above.
13. **`exporter.py`** (`ListingExporter`, via `--export`) — writes `output/ebay_listings.csv` in eBay File Exchange format, as an alternative/backup to the direct API listing path.

`main.py --mode monitor` (or the `monitor` half of `--mode all`) runs `run_sold_check_mode` then `run_monitor_mode`, both driven off `data/active_listings.json` — not off the day's scraped/loaded product batch. `--mode search` alone doesn't touch active-listing monitoring at all.

### Config-driven variant
`data/search_config.json` defines a 70/30 "popular vs. ultra-niche" keyword portfolio strategy with per-category shipping/markup defaults and filter thresholds (see `docs/product_strategy.md` for the reasoning) — currently a data reference, not yet wired into `real_scraper.py`'s hardcoded `search_targets` list. Check before assuming it's live.

### Selenium pipeline (`scripts/run.py`) internals
Separate module set: `scraper.py` (`ProductScraper`, hardcoded item catalog, real image downloads), `ebay_listing_bot.py` (`EbayListingBot`, drives eBay's *web* listing form via Selenium against a Chrome instance you attach to over `--remote-debugging-port=9222`), `sale_monitor.py` (`SaleMonitor`, polls My eBay pages for sold items on a loop). `browser_automation.py` is a third, mostly-unused variant that uploads `output/ebay_listings.csv` through eBay's bulk-upload web UI.

## Key conventions

- All profit math is JPY-denominated on the cost side, USD on the revenue side; always convert via the current `usd_jpy_rate` param passed through the call chain rather than re-fetching.
- Category strings (e.g. `"Popular TCG / Pokemon Cards"`, `"Ultra-Niche Craft Tools"`) are the join key between item data and eBay category/condition/item-specifics mapping — introducing a new category means updating `CATEGORY_MAPPING` in both `ebay_uploader.py` and `lambda/handler.py`.
- Item IDs use prefixes to indicate origin/source, e.g. `REAL-POKE-YAHOO-<timestamp>-<n>` or `LAMBDA-<timestamp>` — useful for tracing an item back to which scraper/pipeline produced it.
- `data/listed_history.json` (scrape dedup), `data/active_listings.json` (live eBay listings for sold/stock monitoring), and `data/images/` are the local state for the API pipeline; the Lambda pipeline uses DynamoDB for the same purposes — none of this state is shared between pipelines.
- Console/log/Discord messages are in Japanese; eBay-facing content (titles, descriptions) is generated in English.

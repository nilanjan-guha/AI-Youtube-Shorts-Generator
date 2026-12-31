"""Unified Continuous Multi-Platform Promoter for Creator Shorts.

Runs continuously in a non-stop loop (until Ctrl+C):
  1. Scans your YouTube channel for Top Most-Viewed & Latest Shorts (0 API units)
  2. Publishes un-posted Shorts ONE BY ONE to Dev.to with Gemini viral hooks,
     emojis, high-traffic Dev.to community hashtags (#ai, #technology, #science, #web3),
     and embedded YouTube Shorts linking back to your configured YouTube channel
  3. Checks/pins to Pinterest (when write access is enabled on your app)
  4. Runs Telegram discovery & 24h anti-spam posting (joins open groups, leaves locked ones,
     respects FloodWait without stopping the loop)

Usage:
    python promote.py             # Continuous loop (recommended)
    python promote.py --once      # Single cycle test
"""
import time
import asyncio
import argparse
from pipeline.channel_scanner import get_channel_shorts_for_promotion
from pipeline.creator_config import get_creator_config
from pipeline.promoters.devto import run_devto_daily_promotion
from pipeline.promoters.pinterest import run_pinterest_daily_promotion
from pipeline.promoters.telegram import run_telegram_round
from pipeline.promoters.site_exporter import export_site_data


async def main():
    cfg = get_creator_config()
    parser = argparse.ArgumentParser(description=f"{cfg.brand_name} Continuous Multi-Platform Promoter")
    parser.add_argument("--once", action="store_true", help="Run only one cycle instead of looping continuously")
    parser.add_argument("--tg-joins", type=int, default=3, help="Max new Telegram joins per cycle (default: 3)")
    parser.add_argument("--tg-posts", type=int, default=5, help="Max Telegram posts per cycle (default: 5)")
    parser.add_argument("--devto-batch", type=int, default=1, help="Dev.to articles to publish per cycle (default: 1)")
    parser.add_argument("--pin-posts", type=int, default=2, help="Max Pinterest pins per day (default: 2)")
    parser.add_argument("--delay", type=int, default=120, help="Seconds between loop cycles (default: 120)")
    parser.add_argument("--skip-telegram", action="store_true", help="Skip Telegram promotion")
    args = parser.parse_args()

    print("\n" + "=" * 72)
    print(f"   {cfg.brand_name.upper()}: CONTINUOUS MULTI-PLATFORM VIRAL PROMOTER")
    if cfg.effective_channel_url:
        print(f"   Channel: {cfg.effective_channel_url}")
    print(f"   Mode: {'SINGLE RUN' if args.once else f'CONTINUOUS LOOP (every {args.delay}s, Ctrl+C to stop)'}")
    print("=" * 72)

    cycle = 1
    shorts_cache = []
    last_yt_scan = 0.0

    while True:
        print(f"\n🚀 [PROMOTE CYCLE #{cycle}] Starting...")

        # 1. Refresh YouTube Best + Latest Shorts every 2 hours (reused by site exporter to avoid duplicate API scans)
        if not shorts_cache or (time.time() - last_yt_scan > 7200):
            print("\n[1/4] Scanning YouTube Channel (Most Viewed + Latest Shorts)...")
            shorts_cache = get_channel_shorts_for_promotion(max_videos=200)
            last_yt_scan = time.time()
            try:
                export_site_data(limit=120, preloaded_shorts=shorts_cache)
            except Exception as e:
                print(f" -> [Site Exporter Note]: {e}")
            if shorts_cache:
                print(f" -> Loaded {len(shorts_cache)} Shorts! Top #5 Performers:")
                for i, s in enumerate(shorts_cache[:5], 1):
                    print(f"    #{i} [{s['views']} views | {s['likes']} likes] {s['title'][:55]} ({s['url']})")
            else:
                print(" -> Could not fetch channel videos; falling back to channel URL.")

        # 2. Dev.to One-by-One Continuous Viral SEO Publisher
        print("\n[2/4] Running Dev.to Continuous SEO Promoter...")
        try:
            run_devto_daily_promotion(shorts_cache, max_posts=args.devto_batch)
        except Exception as e:
            print(f" -> [Dev.to Error]: {e}")

        # 3. Pinterest Promoter (skips cleanly if Trial access is still denied)
        print("\n[3/4] Checking Pinterest Promoter...")
        try:
            run_pinterest_daily_promotion(shorts_cache, max_pins=args.pin_posts)
        except Exception as e:
            print(f" -> [Pinterest Error]: {e}")

        # 4. Telegram Niche Group Discovery + 24h Anti-Spam Posting
        if not args.skip_telegram:
            print("\n[4/4] Running Telegram Open-Group Discovery & 24h Anti-Spam Round...")
            try:
                await run_telegram_round(
                    max_new_joins=args.tg_joins,
                    max_posts=args.tg_posts,
                    shorts=shorts_cache,
                )
            except Exception as e:
                print(f" -> [Telegram Error]: {e}")

        if args.once:
            print("\n✅ [Single Cycle Complete]")
            break

        print(f"\n⏳ Cycle #{cycle} complete! Waiting {args.delay}s before next upload/promotion cycle... (Ctrl+C to stop)")
        await asyncio.sleep(args.delay)
        cycle += 1


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n🛑 [Stopped by User] Multi-platform promoter safely stopped.")

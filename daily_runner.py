"""Daily Automation Scheduler:
Loads from a massive viral_topics.json database (100+ viral queries) + Gemini AI dynamic queries.
Produces 4-5 viral shorts daily, uploads them to your channel, and cleans 100% of video storage.
"""
import os
import json
import random
import time
import argparse
from pipeline import run_pipeline, pick_channel_informed_topic
from pipeline.news_scanner import discover_news_informed_query
from dotenv import load_dotenv

load_dotenv()

TOPICS_FILE = os.path.join("data", "viral_topics.json") if os.path.exists("data") else "viral_topics.json"


def load_all_topics() -> list:
    """Load keywords exclusively from viral_topics.json (320+ creator-free keywords)."""
    if os.path.exists(TOPICS_FILE):
        try:
            with open(TOPICS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                kws = data.get("keywords") or data.get("topics") or []
                if kws:
                    return kws
        except Exception as e:
            print(f"[Warning] Could not read {TOPICS_FILE}: {e}")
            
    # Minimal fallback only if file is missing
    return [
        "bgmi 1v4 clutch", "bgmi new update", "bgmi shayari montage",
        "future tech 2026", "gta 6 gameplay leak", "ai revolution 2026",
        "humanoid robot demonstration", "james webb telescope mystery"
    ]


def fetch_live_trending_topic() -> str:
    """Fetch real-time live search queries directly from YouTube's auto-complete engine
    using random seed keywords chosen dynamically from viral_topics.json.
    """
    import urllib.request
    import urllib.parse
    
    all_kws = load_all_topics()
    sample_seeds = random.sample(all_kws, min(len(all_kws), 8))
    
    for seed in sample_seeds:
        try:
            url = f"https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q={urllib.parse.quote(seed + ' ')}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if len(data) > 1 and isinstance(data[1], list) and data[1]:
                    live_candidates = [q for q in data[1] if len(q) > 6]
                    if live_candidates:
                        chosen = random.choice(live_candidates[:5])
                        print(f" -> [Live Trend Scanner] Real-time YouTube search trend discovered: '{chosen}'")
                        return chosen
        except Exception:
            continue
    return ""


def pick_viral_topic() -> str:
    """Dynamically picks topics strictly focused on the channel's winning niche:
    AI, Robotics, Bionic Tech, Autonomous Drones, Defense Tech, and Game-Engine Physics.

    Priority order:
    1. Channel Intelligence Scanner (always scans recent top-viewed videos first)
    2. Live YouTube Search Autocomplete Trends seeded from curated tight-niche topics
    3. Gemini AI Trend Engine restricted to the winning niche
    4. Curated tight-niche viral_topics.json pool
    """
    # 1. 55% priority: ALWAYS learn from your recent most-viewed & liked videos
    if random.random() < 0.55:
        try:
            channel_topic = pick_channel_informed_topic()
            if channel_topic:
                return channel_topic
        except Exception as e:
            print(f" -> [Channel Scanner Note]: {e}")

    # 2. 20% chance: Live YouTube search trends from curated tight-niche seeds
    if random.random() < 0.45:
        live_query = fetch_live_trending_topic()
        if live_query:
            return live_query

    # 3. Dynamic AI Generation with Gemini (strictly AI / Robotics / Defense Tech / GPU Physics)
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key and random.random() < 0.60:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            angle = random.choice([
                "humanoid robots, tesla optimus, boston dynamics atlas, or agile robotic arms",
                "bionic prosthetic arms, brain-computer interfaces, neuralink, or exoskeleton suits",
                "autonomous drone swarms, electronic warfare jamming, or AI defense drones",
                "stealth fighter tech, hypersonic defense systems, or military robotics engineering",
                "autonomous AI agents, deepseek, multimodal vision AI, or edge AI chips",
                "unreal engine 5 physics, real-time GPU simulation, neural NPCs, or custom game engines",
            ])
            prompt = (
                f"Give 1 short 2 to 5 word YouTube search keyword to find high-view videos about: {angle}.\n"
                f"Do NOT output crypto, wallet, BGMI, motivational podcast, or general politics topics.\n"
                f"Output ONLY the short keyword phrase, nothing else."
            )
            for model_name in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", os.getenv("GEMINI_MODEL", "gemini-3.5-flash")):
                try:
                    resp = client.models.generate_content(model=model_name, contents=prompt)
                    query = (resp.text or "").strip().replace('"', '').replace("'", "")
                    if query and 3 < len(query) < 55:
                        print(f" -> [AI Trend Engine] Dynamically generated niche keyword: '{query}'")
                        return query
                except Exception:
                    continue
        except Exception:
            pass

    # 4. Pick directly from curated tight-niche viral_topics.json
    keywords = load_all_topics()
    return random.choice(keywords)


def run_continuous_autopilot(
    num_shorts: int = 5,
    privacy: str = "public",
    delay_seconds: int = 30,
    max_cycles: int = 0,
):
    """Runs continuous autopilot indefinitely:
    1. Picks viral topic guided by channel success intelligence & live search trends
    2. Downloads 720p HD video (5-30 mins)
    3. Generates 5 high-hook vertical 9:16 Shorts with animated subtitles & thumbnails
    4. Uploads all 5 Shorts to YouTube with dynamic tags & pinned engagement comments
    5. Cleans 100% of temporary disk storage
    6. Waits cooldown and immediately begins the next cycle continuously until stopped (Ctrl+C).
    """
    cycle = 1
    num_shorts = max(1, num_shorts)
    
    print("\n" + "=" * 70)
    print("      BYTEWAVE AI: CONTINUOUS 24/7 AUTOPILOT ACTIVATED")
    if max_cycles > 0:
        print(f"  Target Run Limit: {max_cycles} cycle(s) ({max_cycles * num_shorts} Shorts total)")
    else:
        print("  Runs indefinitely until stopped (Press Ctrl+C anytime to stop)")
    print(f"  Per Cycle: 1 Downloaded Video → {num_shorts} Shorts (at 720p HD)")
    print(f"  Cooldown between cycles: {delay_seconds} seconds")
    print(f"  Privacy: {privacy}")
    print("=" * 70)

    while True:
        try:
            query = pick_viral_topic()
            print(f"\n🚀 [Cycle #{cycle}{f' of {max_cycles}' if max_cycles > 0 else ''}] Starting Topic: '{query}'")
            print(f"🎯 Target: {num_shorts} Shorts (720p HD)")
            
            res = run_pipeline(
                search_topic=query,
                num_clips=num_shorts,
                mode="local",
                privacy_status=privacy,
                min_duration=300,   # 5 minutes
                max_duration=1800,  # 30 minutes
            ) or {}

            generated = int(res.get("generated", 0))
            uploaded = int(res.get("uploaded", 0))
            if not res.get("success") or generated == 0:
                reason = res.get("error") or "No Shorts generated"
                print(f"\n⚠️ [Cycle #{cycle} Failed] {reason}")
            elif uploaded == 0:
                print(f"\n✅ [Cycle #{cycle} Complete] Generated {generated} viral Short(s) saved in output/ (YouTube upload skipped — add client_secret.json to auto-upload).")
            else:
                print(f"\n✅ [Cycle #{cycle} Complete] Generated {generated} & uploaded {uploaded} Short(s)! Local storage cleaned.")

            if max_cycles > 0 and cycle >= max_cycles:
                print("\n" + "=" * 70)
                print(f"🎉 Completed all {cycle} cycle(s) ({cycle * num_shorts} Shorts total)!")
                print("=" * 70 + "\n")
                break

            print(f"⏳ Cooldown: Waiting {delay_seconds} seconds before starting the next video...")
            for remaining in range(delay_seconds, 0, -5):
                print(f" -> Next cycle starts in {remaining}s... (Press Ctrl+C to stop)")
                time.sleep(min(5, remaining))

            cycle += 1

        except KeyboardInterrupt:
            print("\n\n🛑 [Stopped by User] Autopilot safely paused. All local files cleaned.")
            break
        except Exception as e:
            err_msg = str(e)
            print(f"\n[Warning] Cycle encountered an issue: {err_msg}")
            if "upload quota exceeded" in err_msg.lower() or "uploadlimitexceeded" in err_msg.lower():
                print("\n💤 YouTube daily upload limit reached (rolling 24h channel cap or API quota).")
                print("Sleeping for 1 hour before checking if limit has reset. (Press Ctrl+C to stop)...")
                time.sleep(3600)
            else:
                print(f"Retrying next topic in {delay_seconds} seconds...")
                time.sleep(delay_seconds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Dynamic Continuous YouTube Shorts Automation")
    parser.add_argument(
        "--count",
        type=int,
        default=5,
        help="Number of shorts to make per video (default: 5)",
    )
    parser.add_argument(
        "--privacy",
        choices=["public", "unlisted", "private"],
        default="public",
        help="Upload privacy (default: public)",
    )
    parser.add_argument(
        "--cooldown",
        type=int,
        default=30,
        help="Cooldown seconds between cycles (default: 30)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional: stop after N cycles (default: 0 = continuous non-stop loop)",
    )
    args = parser.parse_args()

    run_continuous_autopilot(
        num_shorts=args.count,
        privacy=args.privacy,
        delay_seconds=args.cooldown,
        max_cycles=args.limit,
    )

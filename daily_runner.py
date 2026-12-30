"""Daily Automation Scheduler:
Loads from a massive viral_topics.json database (100+ viral queries) + Gemini AI dynamic queries.
Produces 4-5 viral shorts daily, uploads them to your channel, and cleans 100% of video storage.
"""
import os
import sys
import json
import random
import time
import argparse
from pipeline import run_pipeline, pick_channel_informed_topic
from pipeline.news_scanner import discover_news_informed_query
from pipeline.quota_manager import (
    YouTubeLimitError,
    classify_youtube_error,
    format_duration,
    format_local_wake_time,
    print_quota_status,
    seconds_until_pacific_midnight,
)
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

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


def _interruptible_sleep(total_seconds: float, reason: str):
    """Sleep in short slices so Ctrl+C exits immediately and log a periodic heartbeat."""
    remaining = max(0, int(round(total_seconds)))
    if remaining <= 0:
        return
    wake_str = format_local_wake_time(remaining)
    print(f"💤 {reason}")
    print(f" -> Sleeping {format_duration(remaining)} until ~{wake_str}. (Press Ctrl+C to stop)")
    next_heartbeat = time.time() + 1800  # Log remaining time every 30 min
    while remaining > 0:
        step = min(15, remaining)
        time.sleep(step)
        remaining -= step
        if remaining > 0 and time.time() >= next_heartbeat:
            print(f" -> Still paused ({format_duration(remaining)} remaining, resumes ~{wake_str})...")
            next_heartbeat = time.time() + 1800


def run_continuous_autopilot(
    num_shorts: int = 5,
    privacy: str = "public",
    delay_seconds: int = 300,
    max_cycles: int = 0,
    upload_delay_seconds: int = 120,
    max_daily_uploads: int = 0,
    schedule_spacing_hours: float = 0.0,
):
    """Runs continuous autopilot safely with anti-spam pacing and smart quota/24h-window sleep:
    1. Pre-checks YouTube rolling-24h upload window & API quota BEFORE downloading/rendering
    2. Picks viral topic guided by channel success intelligence & live search trends
    3. Downloads video (5-30 mins) and generates vertical 9:16 Shorts
    4. Uploads Shorts with anti-spam spacing (or native YouTube publishAt scheduling)
    5. Cleans each clip & source video immediately to avoid duplicate re-uploads & disk bloat
    6. Sleeps cleanly until the exact rolling-24h slot or Pacific-midnight quota reset
    """
    cycle = 1
    num_shorts = max(1, num_shorts)
    
    print("\n" + "=" * 70)
    print("      BYTEWAVE AI: CONTINUOUS 24/7 AUTOPILOT ACTIVATED")
    if max_cycles > 0:
        print(f"  Target Run Limit: {max_cycles} cycle(s) ({max_cycles * num_shorts} Shorts total)")
    else:
        print("  Runs indefinitely until stopped (Press Ctrl+C anytime to stop)")
    print(f"  Per Cycle: 1 Downloaded Video → up to {num_shorts} Shorts")
    print(f"  Anti-Spam Upload Spacing: {upload_delay_seconds}s between Shorts | {delay_seconds}s between cycles")
    if max_daily_uploads > 0:
        print(f"  Max Rolling-24h Uploads: {max_daily_uploads}")
    if schedule_spacing_hours > 0:
        print(f"  YouTube Native Scheduling: spaced {schedule_spacing_hours}h apart via publishAt")
    print(f"  Privacy: {privacy}")
    print("=" * 70)

    while True:
        try:
            query = pick_viral_topic()
            print(f"\n🚀 [Cycle #{cycle}{f' of {max_cycles}' if max_cycles > 0 else ''}] Starting Topic: '{query}'")
            print(f"🎯 Target: up to {num_shorts} Shorts")
            
            res = run_pipeline(
                search_topic=query,
                num_clips=num_shorts,
                mode="local",
                privacy_status=privacy,
                min_duration=300,   # 5 minutes
                max_duration=1800,  # 30 minutes
                upload_delay_seconds=upload_delay_seconds,
                max_daily_uploads=max_daily_uploads,
                schedule_spacing_hours=schedule_spacing_hours,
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
                print(f"🎉 Completed all {cycle} cycle(s)!")
                print("=" * 70 + "\n")
                break

            print(f"⏳ Cooldown: Waiting {format_duration(delay_seconds)} before starting the next video...")
            remaining = delay_seconds
            while remaining > 0:
                step = min(15, remaining)
                if remaining <= 30 or remaining % 60 == 0:
                    print(f" -> Next cycle starts in {format_duration(remaining)}... (Press Ctrl+C to stop)")
                time.sleep(step)
                remaining -= step

            cycle += 1

        except KeyboardInterrupt:
            print("\n\n🛑 [Stopped by User] Autopilot safely paused.")
            break
        except YouTubeLimitError as lim:
            print(f"\n⚠️  [YouTube Limit Pause] {lim}")
            if lim.kind == "upload_limit":
                _interruptible_sleep(
                    lim.wait_seconds,
                    "YouTube per-channel rolling 24h upload cap active (waiting until oldest upload rolls off instead of spamming retries).",
                )
            elif lim.kind == "api_quota":
                _interruptible_sleep(
                    lim.wait_seconds,
                    "Google Cloud YouTube Data API daily quota exhausted (waiting until midnight Pacific Time reset).",
                )
            else:
                _interruptible_sleep(
                    lim.wait_seconds,
                    "YouTube temporary rate limit active (cooling down).",
                )
        except Exception as e:
            err_msg = str(e)
            print(f"\n[Warning] Cycle encountered an issue: {err_msg}")
            kind = classify_youtube_error(err_msg)
            if kind == "api_quota" or "upload quota exceeded" in err_msg.lower():
                _interruptible_sleep(
                    seconds_until_pacific_midnight(),
                    "YouTube API daily quota reached (waiting until midnight Pacific Time reset).",
                )
            elif kind == "upload_limit":
                _interruptible_sleep(
                    7200,
                    "YouTube rolling 24h channel upload limit reached (pausing 2 hours).",
                )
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
        default=int(os.getenv("CYCLE_COOLDOWN_SECONDS", "300") or 300),
        help="Cooldown seconds between cycles (default: 300)",
    )
    parser.add_argument(
        "--upload-delay",
        type=int,
        default=int(os.getenv("UPLOAD_DELAY_SECONDS", "120") or 120),
        help="Seconds to pause between consecutive Short uploads (default: 120)",
    )
    parser.add_argument(
        "--max-daily",
        type=int,
        default=int(os.getenv("MAX_DAILY_UPLOADS", "0") or 0),
        help="Optional hard cap on uploads per rolling 24h (default: 0 = auto)",
    )
    parser.add_argument(
        "--schedule-hours",
        type=float,
        default=float(os.getenv("SCHEDULE_SPACING_HOURS", "0") or 0),
        help="Optional hours between YouTube native publishAt scheduled slots (default: 0 = publish immediately)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional: stop after N cycles (default: 0 = continuous non-stop loop)",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print current rolling-24h uploads, channel limit status, and API quota info (0 API units), then exit",
    )
    parser.add_argument(
        "--api-sync",
        action="store_true",
        help="With --status: also query YouTube Data API for live channel subscriber/video counts (uses 1-2 units)",
    )
    args = parser.parse_args()

    if args.status:
        print_quota_status(sync=True, api_sync=args.api_sync)
    else:
        run_continuous_autopilot(
            num_shorts=args.count,
            privacy=args.privacy,
            delay_seconds=args.cooldown,
            max_cycles=args.limit,
            upload_delay_seconds=args.upload_delay,
            max_daily_uploads=args.max_daily,
            schedule_spacing_hours=args.schedule_hours,
        )

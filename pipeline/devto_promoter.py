"""Dev.to SEO Article & Community Promoter for ByteWave AI Shorts.

Features:
  - Maps every Short to REAL high-traffic Dev.to community tags (filtering out
    useless YouTube/TikTok tags like #fyp, #explorepage, #shorts)
  - Uses Gemini AI to craft scroll-stopping viral hooks, emojis, key takeaways,
    and an embedded YouTube player linking back to @ByteWaveDaily
  - Publishes all channel Shorts (ranked Most Viewed / Viral first, then Latest)
    one by one continuously without hitting duplicates (data/devto_published.json)
  - Automatically respects Dev.to 429 rate-limit cooldowns without stopping
"""
import os
import json
import time
import random
import requests
from typing import Dict, List, Optional
from dotenv import load_dotenv

load_dotenv()

DEVTO_API_URL = "https://dev.to/api/articles"
PUBLISHED_LOG_FILE = os.path.join("data", "devto_published.json")
STATE_FILE = os.path.join("data", "devto_state.json")
CHANNEL_URL = "https://www.youtube.com/@ByteWaveDaily"

# Respect rate limits across continuous cycles
_rate_limited_until = 0.0

# High-traffic Dev.to community tags (millions of active readers)
NOISE_TAGS = {
    "fyp", "foryou", "explorepage", "explore", "shorts", "youtubeshorts",
    "viral", "viralshorts", "trending", "trendingshorts", "shortsfeed",
    "viralvideo", "breakingnews", "latestnews", "trendingnow", "news",
}


def _load_published() -> set:
    if os.path.exists(PUBLISHED_LOG_FILE):
        try:
            with open(PUBLISHED_LOG_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()


def _save_published(published: set):
    os.makedirs(os.path.dirname(PUBLISHED_LOG_FILE), exist_ok=True)
    with open(PUBLISHED_LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(list(published), f, indent=2)


def _load_state() -> Dict:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def _save_state(state: Dict):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def _select_devto_community_tags(title: str, description: str, raw_tags: Optional[List[str]]) -> List[str]:
    """Select up to 4 high-follower Dev.to community tags based on content."""
    text = f"{title} {description} {' '.join(raw_tags or [])}".lower()
    selected: List[str] = []

    topic_map = [
        (["ai", "agi", "gpt", "openai", "deepseek", "llm", "neural", "clone"], ["ai", "machinelearning", "future", "technology"]),
        (["robot", "humanoid", "drone", "optimus", "prosthetic", "bionic"], ["ai", "robotics", "technology", "hardware"]),
        (["ethereum", "crypto", "blockchain", "ledger", "wallet", "web3", "defi"], ["web3", "blockchain", "cybersecurity", "technology"]),
        (["quantum", "multiverse", "universe", "physics", "black hole", "space", "isro", "webb", "nasa"], ["science", "physics", "technology", "space"]),
        (["cyber", "hack", "security", "encryption"], ["cybersecurity", "programming", "technology", "security"]),
        (["unreal", "gta", "game", "graphics"], ["gamedev", "programming", "ai", "technology"]),
        (["india", "geopolitics", "economy", "gdp", "war", "chip", "semiconductor"], ["technology", "news", "future", "discuss"]),
    ]

    for keywords, dev_tags in topic_map:
        if any(kw in text for kw in keywords):
            for t in dev_tags:
                if t not in selected:
                    selected.append(t)
                    if len(selected) >= 4:
                        return selected

    # Add cleaned domain tags from video if room left
    if raw_tags:
        for t in raw_tags:
            alnum = "".join(ch for ch in t.lower() if ch.isalnum())
            if alnum and alnum not in NOISE_TAGS and alnum not in selected and 2 <= len(alnum) <= 20:
                selected.append(alnum)
                if len(selected) >= 4:
                    return selected

    for fallback in ("ai", "technology", "science", "programming"):
        if fallback not in selected:
            selected.append(fallback)
        if len(selected) >= 4:
            break
    return selected[:4]


def _generate_viral_devto_body(clean_title: str, video_id: str, description: str, hashtags_str: str) -> str:
    """Use Gemini AI to generate a punchy, high-retention Dev.to article with viral hook & emojis."""
    short_url = f"https://youtube.com/shorts/{video_id}"
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    ai_section = ""
    if api_key:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = (
                f"Write a short, ultra-engaging Dev.to community post (120-180 words) about this tech/science video:\n"
                f"Title: {clean_title}\n"
                f"Context: {description[:400]}\n\n"
                f"Format with:\n"
                f"1. A mind-blowing 2-sentence hook with relevant emojis (🤯, 🚀, ⚡) that creates massive curiosity.\n"
                f"2. 3 short punchy bullet points explaining why this matters in 2026.\n"
                f"3. A strong polarizing debate question at the end asking readers for their opinion.\n"
                f"Output Markdown body ONLY (no title header, no placeholders)."
            )
            for model_name in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"):
                try:
                    resp = client.models.generate_content(model=model_name, contents=prompt)
                    if resp and resp.text and len(resp.text.strip()) > 60:
                        ai_section = resp.text.strip()
                        break
                except Exception:
                    continue
        except Exception:
            pass

    if not ai_section:
        snippet = description.split("🔥")[0].strip()[:350] or clean_title
        ai_section = (
            f"🤯 **{clean_title}** — most people still don't realize how fast this is changing everything!\n\n"
            f"### ⚡ Key Highlights\n"
            f"- {snippet}\n"
            f"- Why engineers, researchers & futurists are watching this closely right now 🚀\n\n"
            f"💬 **What do you think — breakthrough or hype? Drop your thoughts below!** 👇"
        )

    return (
        f"{{% youtube {video_id} %}}\n\n"
        f"{ai_section}\n\n"
        f"▶️ **Watch the full 60s Short:** [{short_url}]({short_url})\n\n"
        f"---\n"
        f"### 🔔 Want Daily Viral AI, Quantum & Future Tech Breakdowns?\n"
        f"👉 **Subscribe to ByteWave AI:** [{CHANNEL_URL}]({CHANNEL_URL})\n\n"
        f"👍 *Hit Like on the video & let us know what topic we should cover next!*\n\n"
        f"{hashtags_str}\n"
    )


def publish_short_to_devto(
    video_id: str,
    title: str,
    description: str = "",
    tags: Optional[List[str]] = None,
) -> Optional[str]:
    """Publish a Dev.to article embedding the YouTube Short and return the article URL."""
    global _rate_limited_until
    api_key = os.getenv("DEVTO_API_KEY", "").strip()
    if not api_key:
        print("[Dev.to Promoter] DEVTO_API_KEY missing in .env, skipping.")
        return None

    if time.time() < _rate_limited_until:
        rem = int(_rate_limited_until - time.time())
        print(f"[Dev.to Promoter] Cooling down for {rem}s after Dev.to rate limit...")
        return "RATE_LIMITED"

    published = _load_published()
    if video_id in published:
        return None

    clean_title = title.replace("#Shorts", "").replace("#shorts", "").replace("#Viral", "").strip()
    # Strip trailing isolated emojis if needed, keep title punchy under 100 chars
    clean_title = clean_title[:100] or "AI & Future Tech Breakdown"

    community_tags = _select_devto_community_tags(clean_title, description, tags)
    hashtags_str = " ".join(f"#{t}" for t in community_tags) + " #Shorts #YouTubeShorts #ByteWaveAI #ViralTech"
    body_md = _generate_viral_devto_body(clean_title, video_id, description, hashtags_str)

    payload = {
        "article": {
            "title": clean_title,
            "published": True,
            "body_markdown": body_md,
            "tags": community_tags,
        }
    }

    try:
        resp = requests.post(
            DEVTO_API_URL,
            headers={"api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=15,
        )
        if resp.status_code in (200, 201):
            article_url = resp.json().get("url", "")
            published.add(video_id)
            _save_published(published)
            state = _load_state()
            state["last_post_at"] = time.time()
            state["total_posts"] = state.get("total_posts", 0) + 1
            _save_state(state)
            print(f" -> [Dev.to SEO] Published ({', '.join('#'+t for t in community_tags)}): {article_url}")
            return article_url
        elif resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", 120))
            wait_sec = max(retry_after, 90)
            _rate_limited_until = time.time() + wait_sec
            print(f" -> [Dev.to SEO] Rate limit hit (429). Waiting {wait_sec}s automatically without stopping.")
            return "RATE_LIMITED"
        else:
            print(f" -> [Dev.to SEO] Response ({resp.status_code}): {resp.text[:150]}")
            # Mark duplicate/invalid title errors so it doesn't stall forever on same ID
            if resp.status_code == 422 and "already been taken" in resp.text.lower():
                published.add(video_id)
                _save_published(published)
    except Exception as e:
        print(f" -> [Dev.to SEO] Error: {e}")

    return None


def run_devto_daily_promotion(videos: List[Dict], max_posts: int = 1) -> int:
    """Publish the next un-published best/latest Shorts one-by-one safely."""
    api_key = os.getenv("DEVTO_API_KEY", "").strip()
    if not api_key:
        print("[Dev.to Promoter] DEVTO_API_KEY missing in .env, skipping.")
        return 0

    if not videos:
        print("[Dev.to Promoter] No YouTube Shorts found to promote.")
        return 0

    published = _load_published()
    candidates = [s for s in videos if s["id"] not in published]
    if not candidates:
        print("[Dev.to Promoter] All scanned Shorts have already been published to Dev.to!")
        return 0

    print(f"[Dev.to Promoter] {len(candidates)} un-published Shorts queued (Most Viral/Viewed first -> Latest). Publishing {min(max_posts, len(candidates))}...")
    posted = 0
    for short in candidates[:max_posts]:
        res = publish_short_to_devto(
            video_id=short["id"],
            title=short["title"],
            description=short.get("description", ""),
            tags=short.get("tags", []),
        )
        if res == "RATE_LIMITED":
            break
        if res:
            posted += 1
            if posted < max_posts:
                time.sleep(10)

    return posted

"""Dev.to Continuous SEO Article & Viral Roundup Promoter for Creator Shorts.

Features:
  - Maps Shorts to REAL high-traffic Dev.to community tags (filtering out #fyp / #shorts noise)
  - Uses Gemini AI to craft scroll-stopping viral hooks, emojis, key takeaways & debate questions
  - Promotes your configured YouTube channel & optional Website Hub from `.env`
  - Publishes all scanned Shorts one by one; once all are published, continues non-stop
    by creating fresh shuffled Best-Of Viral Roundups of your highest-performing Shorts!
"""
import os
import json
import time
import random
import requests
from typing import Dict, List, Optional
from dotenv import load_dotenv
from pipeline.creator_config import get_creator_config

load_dotenv()

DEVTO_API_URL = "https://dev.to/api/articles"
PUBLISHED_LOG_FILE = os.path.join("data", "devto_published.json")
STATE_FILE = os.path.join("data", "devto_state.json")

_rate_limited_until = 0.0

NOISE_TAGS = {
    "fyp", "foryou", "explorepage", "explore", "shorts", "youtubeshorts",
    "viral", "viralshorts", "trending", "trendingshorts", "shortsfeed",
    "viralvideo", "breakingnews", "latestnews", "trendingnow", "news",
}

COMMUNITY_TAG_GROUPS = [
    ["ai", "machinelearning", "technology", "future"],
    ["science", "physics", "space", "technology"],
    ["robotics", "ai", "innovation", "programming"],
    ["web3", "blockchain", "cybersecurity", "technology"],
]

TOP_VIRAL_HASHTAG_POOLS = {
    "ai": "#AI #ArtificialIntelligence #MachineLearning #FutureTech #Robotics #DeepTech #TechNews #Shorts",
    "science": "#QuantumPhysics #Space #Science #Multiverse #Universe #ISRO #BlackHole #Shorts",
    "web3": "#Web3 #Blockchain #CyberSecurity #CryptoTech #FinTech #Encryption #Shorts",
    "geo": "#Geopolitics #DefenseTech #GlobalTech #Semiconductors #FutureTech #WorldNews #Shorts",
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


def _viral_hashtag_footer(title: str, community_tags: List[str]) -> str:
    t = title.lower()
    if any(k in t for k in ("quantum", "space", "universe", "webb", "black hole", "isro")):
        pool = TOP_VIRAL_HASHTAG_POOLS["science"]
    elif any(k in t for k in ("ethereum", "crypto", "ledger", "blockchain", "cyber")):
        pool = TOP_VIRAL_HASHTAG_POOLS["web3"]
    elif any(k in t for k in ("india", "war", "missile", "drone", "geopolitics", "chip")):
        pool = TOP_VIRAL_HASHTAG_POOLS["geo"]
    else:
        pool = TOP_VIRAL_HASHTAG_POOLS["ai"]
    dev_tags = " ".join(f"#{tag}" for tag in community_tags)
    brand_tag = get_creator_config().effective_hashtag
    extra = f" {brand_tag}" if brand_tag else ""
    return f"{pool} {dev_tags}{extra} #YouTubeShorts"


def _generate_viral_devto_body(clean_title: str, video_id: str, description: str, hashtags_str: str) -> str:
    """Generate a high-retention Dev.to article with viral hook, YT link, and Creator Website link."""
    short_url = f"https://youtube.com/shorts/{video_id}"
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    ai_section = ""
    if api_key:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = (
                f"Write a short, punchy Dev.to community post (120-180 words) for this viral tech/science Short:\n"
                f"Title: {clean_title}\n"
                f"Context: {description[:400]}\n\n"
                f"Include:\n"
                f"1. A mind-blowing 2-sentence curiosity hook with emojis (🤯, 🚀, ⚡).\n"
                f"2. 3 sharp bullet points on why this matters in 2026.\n"
                f"3. A strong debate question asking readers for their take.\n"
                f"Output Markdown body ONLY (no title header)."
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
            f"🤯 **{clean_title}** — most people still don't realize how fast this breakthrough is moving!\n\n"
            f"### ⚡ Key Takeaways\n"
            f"- {snippet}\n"
            f"- Why builders, researchers & futurists are closely tracking this shift 🚀\n\n"
            f"💬 **Is this the future or overhyped? Drop your thoughts below!** 👇"
        )

    cfg = get_creator_config()
    links_md = []
    if cfg.website_url:
        links_md.append(f"- 🔥 **Top Viral Shorts Leaderboard & Hub:** [{cfg.website_url}]({cfg.website_url})")
    if cfg.effective_channel_url:
        links_md.append(f"- 🔔 **Subscribe to {cfg.brand_name} on YouTube:** [{cfg.effective_channel_url}]({cfg.effective_channel_url})")
    links_block = ("\n---\n### 🌐 Explore More\n" + "\n".join(links_md) + "\n\n") if links_md else "\n"

    return (
        f"{{% youtube {video_id} %}}\n\n"
        f"{ai_section}\n\n"
        f"▶️ **Watch the Full 60s Short on YouTube:** [{short_url}]({short_url})\n"
        f"{links_block}"
        f"👍 *Hit Like & Subscribe if you enjoy 60-second breakdowns!*\n\n"
        f"{hashtags_str}\n"
    )


def publish_short_to_devto(
    video_id: str,
    title: str,
    description: str = "",
    tags: Optional[List[str]] = None,
) -> Optional[str]:
    """Publish a single YouTube Short as a Dev.to SEO article."""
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

    clean_title = title.replace("#Shorts", "").replace("#shorts", "").replace("#Viral", "").strip()[:100]
    clean_title = clean_title or "AI & Future Tech Breakdown"

    community_tags = _select_devto_community_tags(clean_title, description, tags)
    hashtags_str = _viral_hashtag_footer(clean_title, community_tags)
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
            if resp.status_code == 422 and "already been taken" in resp.text.lower():
                published.add(video_id)
                _save_published(published)
    except Exception as e:
        print(f" -> [Dev.to SEO] Error: {e}")

    return None


def _publish_shuffled_roundup_to_devto(videos: List[Dict]) -> Optional[str]:
    """When all single Shorts are published, keep promoting via shuffled Best-Of Viral Roundups."""
    global _rate_limited_until
    api_key = os.getenv("DEVTO_API_KEY", "").strip()
    if not api_key or len(videos) < 3 or time.time() < _rate_limited_until:
        return None

    pool = videos[:40]
    picks = random.sample(pool, min(3, len(pool)))
    lead = picks[0]
    lead_title = lead["title"].replace("#Shorts", "").replace("#shorts", "").replace("#Viral", "").strip()

    themes = [
        "Mind-Bending AI & Future Tech Shorts Spotlight",
        "Top Viral Science, Quantum & Tech Breakdowns",
        "Must-Watch Future Tech & Geopolitics Clips",
        "Trending Deep Tech & AI Innovations Roundup",
    ]
    stamp = time.strftime("%b %d %H:%M")
    article_title = f"{random.choice(themes)}: {lead_title[:48]} ({stamp})"[:100]

    community_tags = _select_devto_community_tags(lead_title, lead.get("description", ""), lead.get("tags", []))
    hashtags_str = _viral_hashtag_footer(lead_title, community_tags)

    bullets = "\n".join([
        f"- 🤯 **[{p['title'].replace('#Shorts', '').strip()}]({p.get('url') or 'https://youtube.com/shorts/' + p['id']})** ({p.get('views', 0)} views)"
        for p in picks
    ])

    cfg = get_creator_config()
    links_md = []
    if cfg.website_url:
        links_md.append(f"- 🎯 **Interactive Creator Showcase & Best Shorts:** [{cfg.website_url}]({cfg.website_url})")
    if cfg.effective_channel_url:
        links_md.append(f"- 🔔 **Subscribe to {cfg.display_handle} on YouTube:** [{cfg.effective_channel_url}]({cfg.effective_channel_url})")
    links_block = ("\n---\n### 🌐 Watch More & Subscribe\n" + "\n".join(links_md) + "\n\n") if links_md else "\n"

    body_md = (
        f"{{% youtube {lead['id']} %}}\n\n"
        f"🚀 Looking for the sharpest 60-second breakdowns across **{cfg.niche}**? "
        f"Here are 3 top-performing {cfg.brand_name} Shorts making waves right now:\n\n"
        f"### 🔥 Featured Top Shorts\n"
        f"{bullets}\n"
        f"{links_block}"
        f"💬 *Which topic should we cover next? Comment below!* 👇\n\n"
        f"{hashtags_str}\n"
    )

    try:
        resp = requests.post(
            DEVTO_API_URL,
            headers={"api-key": api_key, "Content-Type": "application/json"},
            json={"article": {"title": article_title, "published": True, "body_markdown": body_md, "tags": community_tags}},
            timeout=15,
        )
        if resp.status_code in (200, 201):
            url = resp.json().get("url", "")
            print(f" -> [Dev.to Roundup] Published shuffled Best-Of spotlight: {url}")
            return url
        elif resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", 120))
            _rate_limited_until = time.time() + max(retry_after, 90)
            print(f" -> [Dev.to Roundup] Rate limit hit (429). Waiting cleanly.")
    except Exception as e:
        print(f" -> [Dev.to Roundup] Error: {e}")

    return None


def run_devto_daily_promotion(videos: List[Dict], max_posts: int = 1) -> int:
    """Publish un-posted Shorts one-by-one; if all published, keep looping with shuffled Best-Of Roundups."""
    api_key = os.getenv("DEVTO_API_KEY", "").strip()
    if not api_key:
        print("[Dev.to Promoter] DEVTO_API_KEY missing in .env, skipping.")
        return 0

    if not videos:
        print("[Dev.to Promoter] No YouTube Shorts found to promote.")
        return 0

    published = _load_published()
    candidates = [s for s in videos if s["id"] not in published]

    posted = 0
    if candidates:
        print(f"[Dev.to Promoter] {len(candidates)} un-published Shorts queued (Most Viral + Latest). Publishing {min(max_posts, len(candidates))}...")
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
    else:
        print("[Dev.to Promoter] All scanned Shorts already published individually -> publishing shuffled Best-Of Spotlight!")
        res = _publish_shuffled_roundup_to_devto(videos)
        if res:
            posted += 1

    return posted

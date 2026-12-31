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
from pipeline.humanizer import detect_short_topic_bucket, next_shuffled, sanitize_public_text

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


def _generate_viral_devto_body(clean_title: str, video_id: str, description: str) -> str:
    """Generate a natural, developer-friendly Dev.to post (varied structure, no emoji/hashtag spam)."""
    short_url = f"https://youtube.com/shorts/{video_id}"
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    ai_section = ""
    if api_key:
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            angle = str(next_shuffled("devto_angles", [
                "Write a concise, conversational developer note (100-150 words) explaining what stood out and 2-3 practical takeaways.",
                "Write a short, candid reflection (90-140 words) breaking down why this engineering idea is interesting and where its limits are.",
                "Write a brief, plain-English technical breakdown (100-150 words) with one thoughtful open-ended question at the end.",
                "Write a crisp 'why engineers should care' note (100-140 words) highlighting the core trade-off or mechanism shown.",
            ]))
            prompt = (
                f"{angle}\n"
                f"Write like a real engineer posting on Dev.to — plain language, specific, zero clickbait, "
                f"avoid AI clichés ('delve', 'game-changer', 'mind-blowing', 'unleash'), and use at most 1 emoji (or none).\n\n"
                f"Title: {clean_title}\n"
                f"Context: {description[:400]}\n\n"
                f"Output Markdown body ONLY (no title header, no hashtag list at the end)."
            )
            for model_name in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"):
                try:
                    resp = client.models.generate_content(model=model_name, contents=prompt)
                    if resp and resp.text and len(resp.text.strip()) > 60:
                        ai_section = sanitize_public_text(resp.text.strip())
                        break
                except Exception:
                    continue
        except Exception:
            pass

    if not ai_section:
        snippet = sanitize_public_text(description.split("\n\n")[0].strip()[:320] or clean_title)
        bucket = detect_short_topic_bucket(f"{clean_title} {snippet}")
        fallbacks = [
            f"{snippet}\n\nWorth watching if you follow how {bucket if bucket != 'general' else 'this space'} is evolving. Curious how others here see it playing out.",
            f"Put together a quick 60-second breakdown on **{clean_title}**.\n\n{snippet}\n\nPractical milestone or mostly early hype?",
            f"Quick summary of **{clean_title}**:\n\n{snippet}\n\nWould love to hear thoughts from anyone working directly in this area.",
            f"Sharing a short note on **{clean_title}** — {snippet}",
        ]
        ai_section = str(next_shuffled("devto_fallbacks", fallbacks))

    cfg = get_creator_config()
    footer_parts: List[str] = []
    style = int(next_shuffled("devto_footers", [0, 1, 2, 3]))
    if style == 0:
        footer_parts.append(f"Watch directly on YouTube: [{short_url}]({short_url})")
        if cfg.effective_channel_url:
            footer_parts.append(f"More clips on [{cfg.brand_name}]({cfg.effective_channel_url}).")
    elif style == 1:
        footer_parts.append(f"Direct link: [{short_url}]({short_url})")
        if cfg.website_url:
            footer_parts.append(f"Full archive: [{cfg.website_url}]({cfg.website_url})")
    elif style == 2:
        if cfg.effective_channel_url:
            footer_parts.append(f"Originally shared on [{cfg.brand_name}]({cfg.effective_channel_url}) — direct clip: [{short_url}]({short_url}).")
        else:
            footer_parts.append(f"Direct clip: [{short_url}]({short_url})")
    else:
        footer_parts.append(f"Full 60s video: [{short_url}]({short_url})")

    footer = "\n\n".join(footer_parts)
    return sanitize_public_text(
        f"{{% youtube {video_id} %}}\n\n"
        f"{ai_section}\n\n"
        f"---\n"
        f"{footer}\n"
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
    body_md = _generate_viral_devto_body(clean_title, video_id, description)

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
        "3 quick engineering clips worth watching",
        "Short tech & science notes",
        "Weekend watch list",
        "Three 60-second breakdowns",
    ]
    date_label = time.strftime("%B %d")
    article_title = sanitize_public_text(f"{random.choice(themes)}: {lead_title[:52]} ({date_label})")[:100]

    community_tags = _select_devto_community_tags(lead_title, lead.get("description", ""), lead.get("tags", []))

    bullets = "\n".join([
        f"- **[{sanitize_public_text(p['title'].replace('#Shorts', '').strip())}]({p.get('url') or 'https://youtube.com/shorts/' + p['id']})**"
        for p in picks
    ])

    cfg = get_creator_config()
    links_md = []
    if cfg.website_url:
        links_md.append(f"- Browse the full archive: [{cfg.website_url}]({cfg.website_url})")
    if cfg.effective_channel_url:
        links_md.append(f"- Channel: [{cfg.brand_name}]({cfg.effective_channel_url})")
    links_block = ("\n---\n" + "\n".join(links_md) + "\n\n") if links_md else "\n"

    body_md = sanitize_public_text(
        f"{{% youtube {lead['id']} %}}\n\n"
        f"Sharing three short clips we put together recently covering **{cfg.niche}**:\n\n"
        f"{bullets}\n"
        f"{links_block}"
        f"Let me know in the comments which topic you'd like covered in more detail next.\n"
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

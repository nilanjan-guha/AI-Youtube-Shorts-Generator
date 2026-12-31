"""Export real YouTube channel stats, Top Best + Latest Shorts (up to 120), tags & AI insights to docs/data/shorts.json."""
import os
import json
import time
from typing import Dict, List, Optional
from pipeline.youtube_uploader import get_authenticated_service
from pipeline.channel_scanner import get_channel_shorts_for_promotion
from pipeline.creator_config import get_creator_config
from pipeline.quota_manager import is_uploads_only_api_mode, record_api_units

OUTPUT_JSON = os.path.join("docs", "data", "shorts.json")
INSIGHTS_JSON = os.path.join("data", "channel_insights.json")


def _infer_category(title: str, tags: List[str] = None) -> str:
    t = f"{title} {' '.join(tags or [])}".lower()
    if any(k in t for k in ("quantum", "multiverse", "universe", "space", "webb", "black hole", "isro", "moon", "physics", "mars", "nasa")):
        return "Space & Quantum"
    if any(k in t for k in ("india", "gdp", "forex", "war", "iran", "missile", "drone", "geopolitics", "china", "vietnam", "defence", "defense", "navy", "army")):
        return "Geopolitics & Defense"
    if any(k in t for k in ("gta", "bgmi", "unreal engine", "gaming", "game", "ray tracing", "3d", "fps", "nvidia")):
        return "Gaming & 3D Tech"
    if any(k in t for k in ("ethereum", "crypto", "blockchain", "ledger", "wallet", "web3", "defi", "bitcoin", "cybersecurity", "hack")):
        return "Web3 & Cyber"
    return "AI & Robotics"


def export_site_data(
    limit: int = 120,
    preloaded_shorts: Optional[List[Dict]] = None,
    use_api_stats: Optional[bool] = None,
) -> Dict:
    """Export channel stats, top Shorts, latest uploads & AI insights into docs/data/shorts.json.

    In default uploads-only API mode, uses 0 YouTube Data API units (preserves previous
    subscriber/view counters and uses preloaded or zero-API RSS/cache Shorts).
    """
    cfg = get_creator_config()
    stats_payload = {
        "channel_name": cfg.brand_name,
        "channel_handle": cfg.display_handle,
        "channel_url": cfg.effective_channel_url,
        "website_url": cfg.website_url,
        "subscribers": 0,
        "total_views": 0,
        "video_count": 0,
        "updated_at": time.strftime("%Y-%m-%d %H:%M IST"),
    }

    # Preserve existing channel stats when avoiding YouTube API read calls
    if os.path.exists(OUTPUT_JSON):
        try:
            with open(OUTPUT_JSON, "r", encoding="utf-8") as f:
                prev_ch = json.load(f).get("channel") or {}
            for k in ("channel_name", "subscribers", "total_views", "video_count"):
                if prev_ch.get(k):
                    stats_payload[k] = prev_ch[k]
        except Exception:
            pass

    should_call_api = (not is_uploads_only_api_mode()) if use_api_stats is None else bool(use_api_stats)
    if should_call_api:
        yt = get_authenticated_service()
        if yt:
            try:
                ch = yt.channels().list(part="snippet,statistics", mine=True).execute()
                record_api_units(1)
                if ch.get("items"):
                    item = ch["items"][0]
                    st = item.get("statistics", {})
                    stats_payload["channel_name"] = item["snippet"].get("title", cfg.brand_name)
                    stats_payload["subscribers"] = int(st.get("subscriberCount", 0))
                    stats_payload["total_views"] = int(st.get("viewCount", 0))
                    stats_payload["video_count"] = int(st.get("videoCount", 0))
            except Exception as e:
                print(f"[Site Exporter] Stats fetch note: {e}")

    raw_shorts: List[Dict] = (
        list(preloaded_shorts)
        if preloaded_shorts is not None
        else get_channel_shorts_for_promotion(max_videos=200)
    )
    top_half = raw_shorts[: limit // 2]
    latest_sorted = sorted(raw_shorts, key=lambda x: x.get("published_at", ""), reverse=True)

    seen_ids = set()
    combined: List[Dict] = []
    for s in top_half:
        seen_ids.add(s["id"])
        combined.append({**s, "is_latest": False})
    for s in latest_sorted:
        if len(combined) >= limit:
            break
        if s["id"] not in seen_ids:
            seen_ids.add(s["id"])
            combined.append({**s, "is_latest": True})

    curated_shorts: List[Dict] = []
    category_counts: Dict[str, int] = {}
    for s in combined:
        clean_title = s["title"].replace("#Shorts", "").replace("#shorts", "").replace("#Viral", "").strip()
        raw_tags = s.get("tags", [])[:8]
        cat = _infer_category(clean_title, raw_tags)
        category_counts[cat] = category_counts.get(cat, 0) + 1
        curated_shorts.append({
            "id": s["id"],
            "title": clean_title,
            "url": f"https://youtube.com/shorts/{s['id']}",
            "embed_url": f"https://www.youtube.com/embed/{s['id']}",
            "thumb_url": s.get("thumb_url") or f"https://i.ytimg.com/vi/{s['id']}/hqdefault.jpg",
            "views": s.get("views", 0),
            "likes": s.get("likes", 0),
            "comments": s.get("comments", 0),
            "published_at": s.get("published_at", ""),
            "is_latest": s.get("is_latest", False),
            "category": cat,
            "tags": raw_tags,
        })

    trending_topics: List[str] = []
    winning_patterns = ""
    proven_sub_niches: List[str] = []
    if os.path.exists(INSIGHTS_JSON):
        try:
            with open(INSIGHTS_JSON, "r", encoding="utf-8") as f:
                insights = json.load(f)
                trending_topics = insights.get("recommended_keywords", [])[:14]
                winning_patterns = insights.get("winning_patterns", "")
                proven_sub_niches = insights.get("proven_sub_niches", [])[:6]
        except Exception:
            pass

    payload = {
        "channel": stats_payload,
        "category_counts": category_counts,
        "trending_topics": trending_topics,
        "proven_sub_niches": proven_sub_niches,
        "winning_patterns": winning_patterns,
        "shorts": curated_shorts,
    }
    os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    print(f"[Site Exporter] Wrote {len(curated_shorts)} Shorts + stats + insights to {OUTPUT_JSON}")
    return payload


if __name__ == "__main__":
    export_site_data()

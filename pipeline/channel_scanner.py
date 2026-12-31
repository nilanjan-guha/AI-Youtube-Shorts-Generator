"""Channel Intelligence Scanner & Adaptive Viral Content Engine.

Scans your channel's most viewed and most liked videos, uses Gemini AI to analyze
why they succeeded (hook style, topic fascination, emotional triggers, framing),
and feeds those proven concepts directly into the topic picker for new Shorts.
"""
import os
import json
import time
from typing import Dict, List, Optional
from dotenv import load_dotenv

load_dotenv()

CACHE_FILE = os.path.join("data", "channel_insights.json") if os.path.exists("data") else "channel_insights.json"
DOCS_SHORTS_FILE = os.path.join("docs", "data", "shorts.json")
CACHE_TTL_SECONDS = 43200  # Refresh channel insights every 12 hours (zero-API RSS + local cache)


def _load_cached_channel_videos() -> Dict[str, Dict]:
    """Load previously known video stats from local caches (0 API units)."""
    merged: Dict[str, Dict] = {}
    for path, key in ((DOCS_SHORTS_FILE, "shorts"), (CACHE_FILE, "top_videos")):
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for v in data.get(key) or []:
                vid = v.get("id")
                if not vid:
                    continue
                prev = merged.get(vid)
                if not prev or int(v.get("views", 0)) >= int(prev.get("views", 0)):
                    merged[vid] = {
                        "id": vid,
                        "title": v.get("title", ""),
                        "description": v.get("description", ""),
                        "published_at": v.get("published_at", ""),
                        "url": v.get("url") or f"https://youtube.com/shorts/{vid}",
                        "thumb_url": v.get("thumb_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "views": int(v.get("views", 0)),
                        "likes": int(v.get("likes", 0)),
                        "comments": int(v.get("comments", 0)),
                        "tags": v.get("tags", []),
                    }
        except Exception:
            pass
    return merged


def _fetch_channel_videos_zero_api(max_videos: int = 100) -> List[Dict]:
    """Scan channel videos using 0 YouTube Data API units (public RSS + yt-dlp flat + local cache)."""
    from .quota_manager import get_cached_channel_id
    from .youtube_public import fetch_channel_rss_videos, fetch_channel_shorts_flat

    by_id = _load_cached_channel_videos()
    cid = get_cached_channel_id(youtube=None)

    if cid:
        # 1. Public Atom RSS: latest 15 videos with live views, likes, exact timestamps & descriptions
        for v in fetch_channel_rss_videos(cid):
            vid = v["id"]
            prev = by_id.get(vid, {})
            by_id[vid] = {
                "id": vid,
                "title": v.get("title") or prev.get("title", ""),
                "description": v.get("description") or prev.get("description", ""),
                "published_at": v.get("published_at") or prev.get("published_at", ""),
                "url": v.get("url") or f"https://youtube.com/shorts/{vid}",
                "thumb_url": v.get("thumb_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "views": max(int(v.get("views", 0)), int(prev.get("views", 0))),
                "likes": max(int(v.get("likes", 0)), int(prev.get("likes", 0))),
                "comments": int(prev.get("comments", 0)),
                "tags": prev.get("tags", []),
            }

        # 2. Public yt-dlp flat scan for additional recent Shorts if needed
        if len(by_id) < max_videos:
            for v in fetch_channel_shorts_flat(cid, max_videos=min(max_videos, 80)):
                vid = v["id"]
                if vid not in by_id:
                    by_id[vid] = v

    video_list = list(by_id.values())
    video_list.sort(
        key=lambda x: (x.get("views", 0), x.get("likes", 0), x.get("comments", 0), x.get("published_at", "")),
        reverse=True,
    )
    return video_list[:max_videos]


def fetch_channel_top_videos(max_videos: int = 100, use_api: Optional[bool] = None) -> List[Dict]:
    """Fetch recent uploads from the channel and sort by views and likes.

    By default in uploads-only API mode (`YOUTUBE_API_UPLOADS_ONLY=true`), uses
    ZERO YouTube Data API units (public RSS + yt-dlp flat + cached stats) so all
    API quota is reserved strictly for uploading Shorts.
    """
    from .quota_manager import is_uploads_only_api_mode

    should_use_api = (not is_uploads_only_api_mode()) if use_api is None else bool(use_api)
    if not should_use_api:
        zero_api_list = _fetch_channel_videos_zero_api(max_videos=max_videos)
        if zero_api_list:
            print(f"[Channel Intelligence] Loaded {len(zero_api_list)} channel video(s) via zero-API RSS/cache (0 API units).")
            return zero_api_list
        # If local cache & RSS are completely empty, stay zero-API rather than draining quota
        return []

    try:
        from .youtube_uploader import get_authenticated_service
        from .quota_manager import (
            classify_youtube_error,
            get_cached_uploads_playlist_id,
            record_api_quota_hit,
            record_api_units,
        )
        yt = get_authenticated_service()
        if not yt:
            print("[Channel Intelligence] YouTube API not authenticated, falling back to zero-API scan.")
            return _fetch_channel_videos_zero_api(max_videos=max_videos)

        uploads_playlist = get_cached_uploads_playlist_id(yt)
        if not uploads_playlist:
            return []

        # Paginate playlist items up to max_videos
        vid_ids: List[str] = []
        next_page_token = None
        while len(vid_ids) < max_videos:
            batch_limit = min(50, max_videos - len(vid_ids))
            pl_resp = yt.playlistItems().list(
                playlistId=uploads_playlist,
                part="contentDetails",
                maxResults=batch_limit,
                pageToken=next_page_token,
            ).execute()
            record_api_units(1)

            batch_ids = [
                item["contentDetails"]["videoId"]
                for item in pl_resp.get("items", [])
                if "contentDetails" in item
            ]
            vid_ids.extend(batch_ids)
            next_page_token = pl_resp.get("nextPageToken")
            if not next_page_token or not batch_ids:
                break

        if not vid_ids:
            return []

        video_list = []
        for i in range(0, len(vid_ids), 50):
            chunk_ids = vid_ids[i : i + 50]
            vids_resp = yt.videos().list(
                id=",".join(chunk_ids),
                part="snippet,statistics",
            ).execute()
            record_api_units(1)

            for v in vids_resp.get("items", []):
                st = v.get("statistics", {})
                vid = v["id"]
                thumbs = v.get("snippet", {}).get("thumbnails", {})
                thumb_url = (
                    thumbs.get("high", {}).get("url")
                    or thumbs.get("medium", {}).get("url")
                    or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
                )
                video_list.append({
                    "id": vid,
                    "title": v["snippet"]["title"],
                    "description": v["snippet"].get("description", ""),
                    "published_at": v["snippet"].get("publishedAt", ""),
                    "url": f"https://youtube.com/shorts/{vid}",
                    "thumb_url": thumb_url,
                    "views": int(st.get("viewCount", 0)),
                    "likes": int(st.get("likeCount", 0)),
                    "comments": int(st.get("commentCount", 0)),
                    "tags": v["snippet"].get("tags", []),
                })

        # Rank by views first, then likes, then comments, then newest
        video_list.sort(
            key=lambda x: (x["views"], x["likes"], x["comments"], x.get("published_at", "")),
            reverse=True,
        )
        return video_list

    except Exception as e:
        try:
            from .quota_manager import classify_youtube_error, record_api_quota_hit
            if classify_youtube_error(str(e)) == "api_quota":
                record_api_quota_hit()
        except Exception:
            pass
        print(f"[Channel Intelligence] Error fetching channel videos: {e}")
        return _fetch_channel_videos_zero_api(max_videos=max_videos)


def get_channel_shorts_for_promotion(max_videos: int = 250) -> List[Dict]:
    """Return channel Shorts ranked by (views, likes, comments, latest) for continuous promotion."""
    return fetch_channel_top_videos(max_videos=max_videos)


def get_best_shorts(limit: int = 10, force_refresh: bool = False) -> List[Dict]:
    """Return top-performing YouTube Shorts ranked by views & likes (uses insights cache or refreshes)."""
    if not force_refresh and os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                cached_vids = data.get("top_videos", [])
                if cached_vids and (time.time() - data.get("timestamp", 0) < CACHE_TTL_SECONDS):
                    # Ensure required fields exist even on older cache entries
                    for v in cached_vids:
                        v.setdefault("url", f"https://youtube.com/shorts/{v['id']}")
                        v.setdefault("thumb_url", f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg")
                    if len(cached_vids) >= min(limit, 5):
                        return cached_vids[:limit]
        except Exception:
            pass

    videos = fetch_channel_top_videos(max_videos=150)
    return videos[:limit]


def _is_generic_title(title: str) -> bool:
    tl = (title or "").lower()
    banned = (
        "mind blowing discoveries",
        "mind-blowing discovery",
        "what are they hiding from us",
        "untitled highlight",
    )
    return any(b in tl for b in banned)


def analyze_channel_success_factors(top_videos: List[Dict]) -> Dict:
    """Use Gemini AI to diagnose why top videos got the most views and derive reusable viral hooks & topics."""
    if not top_videos:
        return {}

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {}

    from .creator_config import get_creator_config
    cfg = get_creator_config()
    excluded = [k.lower() for k in cfg.excluded_topics]

    # Filter out generic duplicate fallback titles and creator-excluded topics
    clean_winners = [
        v for v in top_videos
        if not _is_generic_title(v.get("title", ""))
        and not any(k in v.get("title", "").lower() for k in excluded)
    ]
    top_performers = (clean_winners or top_videos)[:12]
    titles_summary = "\n".join([
        f"- '{v['title']}' ({v['views']} views, {v['likes']} likes)"
        for v in top_performers
    ])

    avoid_line = (
        f"Do NOT recommend these excluded topics: {', '.join(cfg.excluded_topics)}.\n"
        if cfg.excluded_topics
        else ""
    )

    prompt = f"""You are a YouTube Shorts growth strategist.
Analyze the highest-viewed recent videos from this channel:

{titles_summary}

Stay strictly inside this channel's configured core niche:
{cfg.niche}.
{avoid_line}
Determine:
1. Why these specific videos outperformed the rest.
2. Core winning sub-niches (strictly inside {cfg.niche}).
3. Generate 12 fresh 2-to-5 word YouTube search keywords modeled directly after the top-viewed videos above.

Respond ONLY in valid JSON format with this exact structure:
{{
  "winning_patterns": "Brief explanation of why these titles got the most views and likes",
  "proven_sub_niches": ["niche 1", "niche 2", "niche 3"],
  "recommended_keywords": [
    "keyword 1",
    "keyword 2",
    "keyword 3",
    "keyword 4",
    "keyword 5",
    "keyword 6",
    "keyword 7",
    "keyword 8",
    "keyword 9",
    "keyword 10",
    "keyword 11",
    "keyword 12"
  ]
}}
"""
    try:
        from google import genai
        client = genai.Client(api_key=api_key)
        candidate_models = [
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-3.5-flash",
            os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
        ]
        
        for model_name in candidate_models:
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={
                        "temperature": 0.3,
                        "response_mime_type": "application/json",
                    }
                )
                if resp and resp.text:
                    parsed = json.loads(resp.text)
                    if "recommended_keywords" in parsed:
                        return parsed
            except Exception:
                continue

    except Exception as e:
        print(f"[Channel Intelligence] Error analyzing channel patterns: {e}")

    return {}


def get_channel_viral_insights(force_refresh: bool = False) -> Dict:
    """Get cached or fresh channel intelligence insights."""
    # Check cache
    if not force_refresh and os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                cached_time = data.get("timestamp", 0)
                if time.time() - cached_time < CACHE_TTL_SECONDS:
                    return data
        except Exception:
            pass

    print("\n🔍 [Channel Intelligence Scanner] Scanning your recent 100 videos for top-viewed winners...")
    top_videos = fetch_channel_top_videos(max_videos=100)
    
    if not top_videos:
        return {}

    clean_winners = [v for v in top_videos if not _is_generic_title(v.get("title", ""))]
    top_display = (clean_winners or top_videos)[0]
    print(f" -> Found {len(top_videos)} videos. Top performer: '{top_display['title'][:45]}...' ({top_display['views']} views, {top_display['likes']} likes)")
    print(" -> Analyzing viral DNA & viewer psychological triggers with Gemini AI...")
    
    analysis = analyze_channel_success_factors(top_videos)
    
    insights = {
        "timestamp": time.time(),
        "top_videos": (clean_winners or top_videos)[:12],
        "winning_patterns": analysis.get("winning_patterns", "AI, robotics, bionic tech, autonomous drones, and GPU physics hooks"),
        "proven_sub_niches": analysis.get("proven_sub_niches", ["AI & Robotics", "Defense Tech & Drones", "Game-Engine Physics"]),
        "recommended_keywords": analysis.get("recommended_keywords", []),
    }

    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(insights, f, indent=2, ensure_ascii=False)
        print(" -> [Channel Intelligence] Successfully cached channel insights & winning keywords!")
    except Exception as e:
        print(f"[Channel Intelligence] Could not write cache: {e}")

    return insights


def pick_channel_informed_topic() -> Optional[str]:
    """Pick a topic specifically modeled after your channel's most viewed and most liked videos."""
    import random
    insights = get_channel_viral_insights(force_refresh=False)
    keywords = insights.get("recommended_keywords", [])
    
    if keywords:
        chosen = random.choice(keywords)
        print(f" -> [Channel Intelligence Scanner] Selected proven winning topic for your audience: '{chosen}'")
        return chosen
    return None

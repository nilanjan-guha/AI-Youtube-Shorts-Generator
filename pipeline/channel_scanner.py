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
CACHE_TTL_SECONDS = 3600  # Refresh channel insights every 1 hour


def fetch_channel_top_videos(max_videos: int = 150) -> List[Dict]:
    """Fetch recent uploads from the authenticated YouTube channel and sort by views and likes."""
    try:
        from .youtube_uploader import get_authenticated_service
        yt = get_authenticated_service()
        if not yt:
            print("[Channel Intelligence] YouTube API not authenticated, skipping channel scan.")
            return []

        ch_resp = yt.channels().list(part="snippet,contentDetails,statistics", mine=True).execute()
        if not ch_resp.get("items"):
            return []

        channel_item = ch_resp["items"][0]
        uploads_playlist = channel_item["contentDetails"]["relatedPlaylists"]["uploads"]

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
        print(f"[Channel Intelligence] Error fetching channel videos: {e}")
        return []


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

    # Filter out generic duplicate fallback titles and off-niche crypto wallet tutorials
    clean_winners = [
        v for v in top_videos
        if not _is_generic_title(v.get("title", ""))
        and not any(k in v.get("title", "").lower() for k in ("ethereum", "ledger wallet", "seed phrase", "crypto wallet", "bgmi", "pubg"))
    ]
    top_performers = (clean_winners or top_videos)[:12]
    titles_summary = "\n".join([
        f"- '{v['title']}' ({v['views']} views, {v['likes']} likes)"
        for v in top_performers
    ])

    prompt = f"""You are a YouTube Shorts growth strategist.
Analyze the highest-viewed recent videos from this channel:

{titles_summary}

Stay strictly inside this channel's winning core niche:
AI, Robotics, Bionic Tech, Autonomous Drones, Defense Tech, Electronic Warfare, and Real-Time Game-Engine/GPU Physics.
Do NOT recommend crypto wallet tutorials, BGMI, motivational podcasts, or unrelated news.

Determine:
1. Why these specific videos outperformed the rest.
2. Core winning sub-niches (strictly inside AI / Robotics / Defense Tech / Game-Engine Physics).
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

    print("\n🔍 [Channel Intelligence Scanner] Scanning your recent 200 videos for top-viewed winners...")
    top_videos = fetch_channel_top_videos(max_videos=200)
    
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

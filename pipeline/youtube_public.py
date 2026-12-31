"""Zero-Quota Public YouTube Search, RSS Feed & Channel Scanner.

Uses ZERO YouTube Data API v3 quota units so 100% of your Google Cloud API
quota is preserved exclusively for uploading Shorts (`videos.insert`).

Capabilities (all 0 API units):
  1. `fetch_channel_rss_videos(channel_id)`:
     Reads YouTube's official public Atom RSS feed (`feeds/videos.xml`) to get
     the latest 15 channel uploads with exact UTC timestamps, titles, views,
     likes, and descriptions in a single lightweight HTTP GET (~200ms).
  2. `fetch_channel_shorts_flat(channel_id, max_videos)`:
     Lists recent Shorts/videos via `yt-dlp` flat extraction (0 API units).
  3. `enhanced_search_youtube(...)`:
     Enhanced multi-stage zero-API search using YouTube's native duration &
     freshness URL filters (`4-20 min` + `This Month` / `This Year` / `Relevance`),
     spam/live/music filtering, viral engagement scoring, and a local 6-hour
     candidate cache (`data/search_cache.json`) to avoid redundant fetches.
"""
import os
import re
import json
import math
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Dict, List, Optional, Set

import yt_dlp


SEARCH_CACHE_FILE = (
    os.path.join("data", "search_cache.json")
    if os.path.exists("data")
    else "search_cache.json"
)
SEARCH_CACHE_TTL_SECONDS = 21600  # 6 hours

# Native YouTube search `sp` filter codes (properly single-URL-encoded):
#   EgYIBBABGAM%3D = Video + This Month + Medium (4-20 min)
#   EgYIBRABGAM%3D = Video + This Year  + Medium (4-20 min)
#   EgIYAw%3D%3D   = Video + Any Time   + Medium (4-20 min)
#   EgIYAg%3D%3D   = Video + Any Time   + Long (>20 min)
_SEARCH_FILTERS_MEDIUM = [
    ("this_month_4_20m", "EgYIBBABGAM%3D", 1.35),
    ("this_year_4_20m", "EgYIBRABGAM%3D", 1.15),
    ("relevance_4_20m", "EgIYAw%3D%3D", 1.00),
]

# Native YouTube Creative Commons filter (returns Creative Commons licensed videos only)
_SEARCH_FILTERS_CREATIVE_COMMONS = [
    ("creative_commons", "EgIwAQ%3D%3D", 1.25),
]

# Titles matching these patterns usually have poor speech/highlight yield for Shorts
_LOW_SPEECH_PATTERNS = (
    "#shorts",
    "#short",
    "asmr",
    "lofi",
    "lo-fi",
    "relaxing music",
    "sleep music",
    "white noise",
    "ambient sound",
    "no talking",
    "no commentary",
    "1 hour loop",
    "10 hours",
    "full soundtrack",
    "official music video",
    "lyric video",
    "karaoke",
)

_ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


def derive_channel_id_from_uploads_playlist(uploads_playlist_id: str) -> str:
    """Convert a YouTube uploads playlist ID ('UU...') into its channel ID ('UC...')."""
    up = (uploads_playlist_id or "").strip()
    if len(up) > 2 and up.startswith("UU"):
        return "UC" + up[2:]
    return ""


def _parse_iso_ts(iso_str: str) -> float:
    if not iso_str:
        return 0.0
    try:
        return datetime.fromisoformat(iso_str.strip().replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def fetch_channel_rss_videos(channel_id: str, timeout: int = 10) -> List[Dict]:
    """Fetch the latest 15 videos from YouTube's public Atom RSS feed (0 API quota units)."""
    cid = (channel_id or "").strip()
    if not cid:
        return []
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={urllib.parse.quote(cid)}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
    except Exception as e:
        print(f"[Zero-API RSS] Could not fetch channel RSS feed: {e}")
        return []

    videos: List[Dict] = []
    for entry in root.findall("atom:entry", _ATOM_NS):
        vid = (entry.findtext("yt:videoId", default="", namespaces=_ATOM_NS) or "").strip()
        if not vid:
            continue
        title = (entry.findtext("atom:title", default="", namespaces=_ATOM_NS) or "").strip()
        published_at = (entry.findtext("atom:published", default="", namespaces=_ATOM_NS) or "").strip()
        description = (
            entry.findtext("media:group/media:description", default="", namespaces=_ATOM_NS) or ""
        ).strip()

        stats_el = entry.find("media:group/media:community/media:statistics", _ATOM_NS)
        views = int(stats_el.attrib.get("views", "0") or 0) if stats_el is not None else 0

        star_el = entry.find("media:group/media:community/media:starRating", _ATOM_NS)
        likes = int(star_el.attrib.get("count", "0") or 0) if star_el is not None else 0

        videos.append({
            "id": vid,
            "title": title,
            "description": description,
            "published_at": published_at,
            "published_ts": _parse_iso_ts(published_at),
            "url": f"https://youtube.com/shorts/{vid}",
            "thumb_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "views": views,
            "likes": likes,
            "comments": 0,
            "tags": [],
        })
    return videos


def fetch_channel_shorts_flat(channel_id: str, max_videos: int = 80) -> List[Dict]:
    """List recent channel Shorts via yt-dlp flat extraction (0 API quota units)."""
    cid = (channel_id or "").strip()
    if not cid:
        return []
    url = f"https://www.youtube.com/channel/{cid}/shorts"
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "playlistend": max(1, int(max_videos)),
    }
    videos: List[Dict] = []
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            entries = info.get("entries", []) if info else []
            for entry in entries:
                if not entry:
                    continue
                vid = (entry.get("id") or "").strip()
                if not vid:
                    continue
                title = (entry.get("title") or "").strip()
                views = int(entry.get("view_count") or 0)
                videos.append({
                    "id": vid,
                    "title": title,
                    "description": "",
                    "published_at": "",
                    "url": f"https://youtube.com/shorts/{vid}",
                    "thumb_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    "views": views,
                    "likes": 0,
                    "comments": 0,
                    "tags": [],
                })
    except Exception as e:
        print(f"[Zero-API Channel Scan] Flat Shorts scan note: {e}")
    return videos


def _load_search_cache() -> Dict[str, Dict]:
    if not os.path.exists(SEARCH_CACHE_FILE):
        return {}
    try:
        with open(SEARCH_CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_search_cache(cache: Dict[str, Dict]):
    now = time.time()
    pruned = {
        k: v
        for k, v in cache.items()
        if isinstance(v, dict) and (now - float(v.get("ts", 0.0))) < SEARCH_CACHE_TTL_SECONDS
    }
    # Keep cache compact (latest 60 queries)
    if len(pruned) > 60:
        keep = sorted(pruned.items(), key=lambda kv: float(kv[1].get("ts", 0.0)), reverse=True)[:60]
        pruned = dict(keep)
    try:
        parent = os.path.dirname(SEARCH_CACHE_FILE)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = f"{SEARCH_CACHE_FILE}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(pruned, f, indent=2, ensure_ascii=False)
        os.replace(tmp, SEARCH_CACHE_FILE)
    except Exception:
        pass


def _is_low_speech_title(title: str) -> bool:
    low = (title or "").lower()
    return any(p in low for p in _LOW_SPEECH_PATTERNS)


def _score_video_candidate(
    view_count: int,
    duration: int,
    freshness_boost: float = 1.0,
    title: str = "",
) -> float:
    """Rank search candidates for Shorts extraction: strong views + freshness + speech-dense duration."""
    # Log-scaled view signal so 100k–5M view videos strongly outrank 20-view spam without letting one mega-video dominate forever
    view_score = math.log10(max(10, view_count) + 1) * 18.0

    # Sweet-spot duration: 6 to 18 minutes (360-1080s) yields rich highlights with fast Whisper transcription
    if 360 <= duration <= 1080:
        dur_bonus = 18.0
    elif 240 <= duration <= 1500:
        dur_bonus = 10.0
    else:
        dur_bonus = 3.0

    # Mild bonus for curiosity / explainer framing that produces strong spoken hooks
    tl = (title or "").lower()
    hook_bonus = 6.0 if any(w in tl for w in ("how ", "why ", "secret", "explained", "new ", "first ", "test", "inside ", "truth")) else 0.0

    # Penalize ultra-low-view noise
    low_view_penalty = -15.0 if view_count < 1000 else 0.0

    return round((view_score + dur_bonus + hook_bonus + low_view_penalty) * freshness_boost, 2)


def enhanced_search_youtube(
    query: str,
    used_ids: Optional[Set[str]] = None,
    max_results: int = 10,
    min_duration: int = 240,
    max_duration: int = 1800,
    use_cache: bool = True,
    creative_commons_only: bool = False,
) -> List[Dict]:
    """Enhanced zero-API YouTube video search using native duration/freshness filters & viral scoring.

    Uses 0 YouTube Data API v3 units:
      - Queries YouTube's native `4-20 min` + `This Month` / `This Year` / `Relevance` filters
        (or Creative Commons filter when `creative_commons_only=True`) via `yt-dlp` flat extraction
      - Filters out live streams, premieres, already-used videos, Shorts, and music/ASMR noise
      - Scores candidates by views, freshness, and sweet-spot duration (6-18 min)
      - Caches unused candidates locally for 6 hours to skip repeat network calls
    """
    used = used_ids or set()
    clean_query = re.sub(r"\s+", " ", (query or "").strip())
    if not clean_query:
        return []

    cc_flag = "cc" if creative_commons_only else "all"
    cache_key = f"{clean_query.lower()}|{min_duration}|{max_duration}|{cc_flag}"
    cache = _load_search_cache() if use_cache else {}

    # 1. Serve immediately from local 6h cache if unused high-scoring candidates remain
    cached_entry = cache.get(cache_key)
    if cached_entry and (time.time() - float(cached_entry.get("ts", 0.0))) < SEARCH_CACHE_TTL_SECONDS:
        fresh_from_cache = [
            v for v in (cached_entry.get("videos") or [])
            if v.get("id") and v["id"] not in used
            and min_duration <= int(v.get("duration") or 0) <= max_duration
        ]
        if len(fresh_from_cache) >= max_results:
            print(f" -> [Zero-API Search Cache] Serving {min(len(fresh_from_cache), max_results)} cached match(es) for '{clean_query}' (0 API units)")
            return fresh_from_cache[:max_results]

    encoded_q = urllib.parse.quote_plus(clean_query)
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "playlistend": 25 if creative_commons_only else 20,
    }

    candidates_by_id: Dict[str, Dict] = {}
    filter_stages = _SEARCH_FILTERS_CREATIVE_COMMONS if creative_commons_only else _SEARCH_FILTERS_MEDIUM

    # Query native filtered search pages until we have strong candidates
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        for stage_label, sp_code, freshness_boost in filter_stages:
            search_url = f"https://www.youtube.com/results?search_query={encoded_q}&sp={sp_code}"
            try:
                info = ydl.extract_info(search_url, download=False)
                entries = info.get("entries", []) if info else []
            except Exception as e:
                print(f" -> [Zero-API Search] Stage '{stage_label}' note: {e}")
                continue

            for entry in entries:
                if not entry:
                    continue
                vid = (entry.get("id") or "").strip()
                if not vid or vid in used or vid in candidates_by_id:
                    continue

                live_status = (entry.get("live_status") or "").lower()
                if live_status in ("is_live", "is_upcoming", "post_live"):
                    continue

                duration = entry.get("duration")
                if not isinstance(duration, (int, float)) or duration <= 0:
                    continue
                duration_int = int(duration)
                if not (min_duration <= duration_int <= max_duration):
                    continue

                title = (entry.get("title") or "").strip()
                if not title or _is_low_speech_title(title):
                    continue

                view_count = int(entry.get("view_count") or 0)
                score = _score_video_candidate(
                    view_count=view_count,
                    duration=duration_int,
                    freshness_boost=freshness_boost,
                    title=title,
                )

                candidates_by_id[vid] = {
                    "id": vid,
                    "title": title,
                    "duration": duration_int,
                    "view_count": view_count,
                    "upload_date": entry.get("upload_date") or "",
                    "search_stage": stage_label,
                    "quality_score": score,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }

            # Stop early as soon as we have enough strong candidates from fresh stages
            strong = [v for v in candidates_by_id.values() if v["view_count"] >= 2000]
            if len(strong) >= max(max_results, 5):
                break

        # Final fallback within enhanced search: ytsearch15 (skipped when strict Creative Commons mode is requested)
        if not candidates_by_id and not creative_commons_only:
            try:
                info = ydl.extract_info(f"ytsearch15:{clean_query}", download=False)
                for entry in (info.get("entries", []) if info else []):
                    if not entry:
                        continue
                    vid = (entry.get("id") or "").strip()
                    if not vid or vid in used or vid in candidates_by_id:
                        continue
                    if (entry.get("live_status") or "").lower() in ("is_live", "is_upcoming"):
                        continue
                    duration = entry.get("duration")
                    if not isinstance(duration, (int, float)):
                        continue
                    duration_int = int(duration)
                    if not (min_duration <= duration_int <= max_duration):
                        continue
                    title = (entry.get("title") or "").strip()
                    if not title or _is_low_speech_title(title):
                        continue
                    view_count = int(entry.get("view_count") or 0)
                    candidates_by_id[vid] = {
                        "id": vid,
                        "title": title,
                        "duration": duration_int,
                        "view_count": view_count,
                        "upload_date": entry.get("upload_date") or "",
                        "search_stage": "ytsearch15",
                        "quality_score": _score_video_candidate(view_count, duration_int, 1.0, title),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    }
            except Exception as e:
                print(f" -> [Zero-API Search] ytsearch fallback note: {e}")

    ranked = sorted(
        candidates_by_id.values(),
        key=lambda v: (v.get("quality_score", 0.0), v.get("view_count", 0)),
        reverse=True,
    )

    if ranked and use_cache:
        cache[cache_key] = {"ts": time.time(), "videos": ranked[:25]}
        _save_search_cache(cache)

    for v in ranked[:min(3, len(ranked))]:
        print(
            f" -> [Zero-API Match | {v['search_stage']}] "
            f"[{v['duration']//60}m {v['duration']%60}s | {v['view_count']:,} views | score={v['quality_score']}] "
            f"{v['title'][:55]}"
        )

    return ranked[:max_results]

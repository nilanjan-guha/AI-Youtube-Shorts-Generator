"""Export real YouTube channel stats and Top Shorts to docs/data/shorts.json for the GitHub Pages site."""
import os
import json
import time
from typing import Dict, List
from pipeline.youtube_uploader import get_authenticated_service
from pipeline.channel_scanner import get_channel_shorts_for_promotion

OUTPUT_JSON = os.path.join("docs", "data", "shorts.json")


def _infer_category(title: str) -> str:
    t = title.lower()
    if any(k in t for k in ("quantum", "multiverse", "universe", "space", "webb", "black hole", "isro", "moon", "physics")):
        return "Space & Quantum"
    if any(k in t for k in ("india", "gdp", "forex", "war", "iran", "missile", "drone", "geopolitics", "china", "vietnam")):
        return "Geopolitics & Defense"
    if any(k in t for k in ("ethereum", "crypto", "blockchain", "ledger", "wallet", "web3", "defi")):
        return "Web3 & Security"
    return "AI & Future Tech"


def export_site_data(limit: int = 48) -> Dict:
    """Fetch live YouTube channel stats, top-performing Shorts, and latest uploads into docs/data/shorts.json."""
    stats_payload = {
        "channel_name": "ByteWave AI",
        "channel_handle": "@ByteWaveDaily",
        "channel_url": "https://www.youtube.com/@ByteWaveDaily",
        "subscribers": 0,
        "total_views": 0,
        "video_count": 0,
        "updated_at": time.strftime("%Y-%m-%d %H:%M IST"),
    }

    yt = get_authenticated_service()
    if yt:
        try:
            ch = yt.channels().list(part="snippet,statistics", mine=True).execute()
            if ch.get("items"):
                item = ch["items"][0]
                st = item.get("statistics", {})
                stats_payload["channel_name"] = item["snippet"].get("title", "ByteWave AI")
                stats_payload["subscribers"] = int(st.get("subscriberCount", 0))
                stats_payload["total_views"] = int(st.get("viewCount", 0))
                stats_payload["video_count"] = int(st.get("videoCount", 0))
        except Exception as e:
            print(f"[Site Exporter] Stats fetch note: {e}")

    raw_shorts: List[Dict] = get_channel_shorts_for_promotion(max_videos=250)
    top_half = raw_shorts[: limit // 2]
    latest_sorted = sorted(raw_shorts, key=lambda x: x.get("published_at", ""), reverse=True)

    # Combine Top Best + Latest without duplicates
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
    for s in combined:
        clean_title = s["title"].replace("#Shorts", "").replace("#shorts", "").replace("#Viral", "").strip()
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
            "category": _infer_category(clean_title),
        })

    payload = {
        "channel": stats_payload,
        "shorts": curated_shorts,
    }
    os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    print(f"[Site Exporter] Wrote {len(curated_shorts)} top Shorts + live channel stats to {OUTPUT_JSON}")
    return payload


if __name__ == "__main__":
    export_site_data()

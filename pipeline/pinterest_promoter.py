"""Pinterest Daily Video/Pin Promoter for ByteWave AI Shorts.

Features:
  - Finds or creates a public Pinterest board ("ByteWave AI Viral Shorts")
  - Creates a Pin with your best Short's thumbnail, curiosity hook, hashtags,
    and direct link to your YouTube Short / @ByteWaveDaily
  - Enforces a strict 24-hour anti-spam cooldown per Short (data/pinterest_state.json)
  - Safely reports if Pinterest app access is still pending/denied for write scopes
"""
import os
import json
import time
import requests
from typing import Dict, List, Optional
from dotenv import load_dotenv

load_dotenv()

PINTEREST_API_BASE = "https://api.pinterest.com/v5"
STATE_FILE = os.path.join("data", "pinterest_state.json")
COOLDOWN_SECONDS = 86400  # 24 hours (1 day)
DEFAULT_BOARD_NAME = "ByteWave AI Viral Shorts"
CHANNEL_URL = "https://www.youtube.com/@ByteWaveDaily"
WEBSITE_URL = "https://nilanjan-guha.github.io/AI-Youtube-Shorts-Generator/"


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


def _get_or_create_board(headers: Dict) -> Optional[str]:
    """Return existing board_id or create DEFAULT_BOARD_NAME on Pinterest."""
    resp = requests.get(f"{PINTEREST_API_BASE}/boards", headers=headers, timeout=15)
    if resp.status_code in (401, 403):
        msg = resp.text[:200]
        print(f"[Pinterest Promoter] API access restricted ({resp.status_code}): {msg}")
        print(
            "[Pinterest Promoter] Note: App #1656421 currently has 'Trial access denied' "
            "(read-only scopes without pins:write/boards:write). "
            "Once Pinterest approves Standard/Trial write access, update PINTEREST_ACCESS_TOKEN in .env."
        )
        return None

    if resp.status_code == 200:
        items = resp.json().get("items", [])
        if items:
            for b in items:
                if DEFAULT_BOARD_NAME.lower() in b.get("name", "").lower():
                    return b["id"]
            return items[0]["id"]

        # Create board if none exists
        create_resp = requests.post(
            f"{PINTEREST_API_BASE}/boards",
            headers=headers,
            json={
                "name": DEFAULT_BOARD_NAME,
                "description": "Mind-bending AI, Quantum Physics & Geopolitics Shorts by @ByteWaveDaily",
                "privacy": "PUBLIC",
            },
            timeout=15,
        )
        if create_resp.status_code in (200, 201):
            return create_resp.json().get("id")
        print(f"[Pinterest Promoter] Could not create board ({create_resp.status_code}): {create_resp.text[:150]}")
    else:
        print(f"[Pinterest Promoter] Unexpected boards response ({resp.status_code}): {resp.text[:150]}")

    return None


def run_pinterest_daily_promotion(best_shorts: List[Dict], max_pins: int = 2) -> int:
    """Create Pinterest Pins for top un-posted YouTube Shorts with 24h anti-spam cooldown."""
    token = os.getenv("PINTEREST_ACCESS_TOKEN", "").strip()
    if not token:
        print("[Pinterest Promoter] PINTEREST_ACCESS_TOKEN not configured in .env, skipping.")
        return 0

    state = _load_state()
    now = time.time()
    last_run = state.get("last_daily_post_at", 0)
    if now - last_run < COOLDOWN_SECONDS:
        hrs_left = (COOLDOWN_SECONDS - (now - last_run)) / 3600
        print(f"[Pinterest Promoter] Skipping — already posted today (24h anti-spam cooldown: {hrs_left:.1f}h remaining).")
        return 0

    if not best_shorts:
        print("[Pinterest Promoter] No Shorts available to pin.")
        return 0

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    board_id = _get_or_create_board(headers)
    if not board_id:
        return 0

    pinned_ids = set(state.get("pinned_video_ids", []))
    candidates = [s for s in best_shorts if s["id"] not in pinned_ids]
    if not candidates:
        import random
        candidates = random.sample(best_shorts[:20], min(max_pins, len(best_shorts[:20])))

    pinned = 0
    for short in candidates[:max_pins]:
        clean_title = short["title"].replace("#Shorts", "").replace("#shorts", "").strip()[:100]
        short_url = short.get("url") or f"https://youtube.com/shorts/{short['id']}"
        thumb_url = short.get("thumb_url") or f"https://i.ytimg.com/vi/{short['id']}/hqdefault.jpg"
        description = (
            f"🤯 {clean_title}\n\n"
            f"▶️ Watch Short & Subscribe to ByteWave AI 👉 {CHANNEL_URL}\n"
            f"🌐 Full Viral Shorts Showcase 👉 {WEBSITE_URL}\n\n"
            f"#AI #ArtificialIntelligence #FutureTech #QuantumPhysics #Space #Robotics #TechNews #Shorts #ByteWaveAI"
        )[:500]

        payload = {
            "board_id": board_id,
            "title": clean_title,
            "description": description,
            "link": short_url,
            "media_source": {
                "source_type": "image_url",
                "url": thumb_url,
            },
        }

        try:
            resp = requests.post(f"{PINTEREST_API_BASE}/pins", headers=headers, json=payload, timeout=15)
            if resp.status_code in (200, 201):
                pinned += 1
                pinned_ids.add(short["id"])
                print(f" -> [Pinterest] Pinned '{clean_title}' (Pin ID: {resp.json().get('id')})")
                time.sleep(5)
            else:
                print(f" -> [Pinterest] Pin creation blocked ({resp.status_code}): {resp.text[:180]}")
                break
        except Exception as e:
            print(f" -> [Pinterest] Error: {e}")
            break

    if pinned > 0:
        state["last_daily_post_at"] = time.time()
        state["pinned_video_ids"] = list(pinned_ids)
        _save_state(state)

    print(f"[Pinterest Promoter Summary] Pinned {pinned} Short(s) today.")
    return pinned

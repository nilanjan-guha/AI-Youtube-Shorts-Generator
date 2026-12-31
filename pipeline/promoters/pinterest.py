"""Pinterest Daily Video/Pin Promoter for Creator Shorts.

Features:
  - Finds or creates a public Pinterest board configured via PINTEREST_BOARD_NAME
  - Creates a Pin with your best Short's thumbnail, curiosity hook, hashtags,
    and direct link to your YouTube Short / Channel
  - Enforces a strict 24-hour anti-spam cooldown per Short (data/pinterest_state.json)
  - Safely reports if Pinterest app access is still pending/denied for write scopes
"""
import os
import json
import time
import random
import requests
from typing import Dict, List, Optional
from dotenv import load_dotenv
from pipeline.creator_config import get_creator_config
from pipeline.humanizer import detect_short_topic_bucket, filter_organic_hashtags, next_shuffled, sanitize_public_text

load_dotenv()

PINTEREST_API_BASE = "https://api.pinterest.com/v5"
STATE_FILE = os.path.join("data", "pinterest_state.json")
COOLDOWN_SECONDS = 86400  # 24 hours (1 day)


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
    """Return existing board_id or create the configured Pinterest board."""
    cfg = get_creator_config()
    board_name = cfg.pinterest_board_name
    resp = requests.get(f"{PINTEREST_API_BASE}/boards", headers=headers, timeout=15)
    if resp.status_code in (401, 403):
        msg = resp.text[:200]
        print(f"[Pinterest Promoter] API access restricted ({resp.status_code}): {msg}")
        print(
            "[Pinterest Promoter] Note: Your Pinterest app currently lacks write scopes "
            "(pins:write / boards:write). Once approved in Pinterest Developer Portal, "
            "update PINTEREST_ACCESS_TOKEN in .env."
        )
        return None

    if resp.status_code == 200:
        items = resp.json().get("items", [])
        if items:
            for b in items:
                if board_name.lower() in b.get("name", "").lower():
                    return b["id"]
            return items[0]["id"]

        # Create board if none exists
        create_resp = requests.post(
            f"{PINTEREST_API_BASE}/boards",
            headers=headers,
            json={
                "name": board_name,
                "description": f"{cfg.niche_tagline} by {cfg.display_handle}",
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
        candidates = random.sample(best_shorts[:20], min(max_pins, len(best_shorts[:20])))

    cfg = get_creator_config()
    pinned = 0
    for short in candidates[:max_pins]:
        clean_title = sanitize_public_text(short["title"].replace("#Shorts", "").replace("#shorts", "").strip())[:100]
        short_url = short.get("url") or f"https://youtube.com/shorts/{short['id']}"
        thumb_url = short.get("thumb_url") or f"https://i.ytimg.com/vi/{short['id']}/hqdefault.jpg"

        raw_tags = ["#" + t.replace(" ", "") for t in (short.get("tags") or [])[:4] if t]
        raw_tags.extend(["#Tech", "#Science", "#Shorts"])
        if cfg.effective_hashtag:
            raw_tags.append(cfg.effective_hashtag)
        tags_str = " ".join(filter_organic_hashtags(raw_tags, min_count=3, max_count=5))

        bucket = detect_short_topic_bucket(clean_title)
        openers = [
            f"{clean_title} — quick 60-second visual breakdown.",
            f"Watch the full clip on {clean_title}.",
            f"Short {bucket if bucket != 'general' else 'tech'} explainer: {clean_title}",
            f"{clean_title}",
            f"Quick highlight on {clean_title}.",
        ]
        cta_parts = [str(next_shuffled(f"pin_opener_{bucket}", openers))]
        if cfg.effective_channel_url and next_shuffled("pin_ch_flag", [True, True, False]):
            cta_parts.append(f"More from {cfg.brand_name}: {cfg.effective_channel_url}")
        if cfg.website_url and next_shuffled("pin_web_flag", [True, False]):
            cta_parts.append(cfg.website_url)
        if tags_str:
            cta_parts.append(tags_str)
        description = sanitize_public_text("\n\n".join(cta_parts))[:500]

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

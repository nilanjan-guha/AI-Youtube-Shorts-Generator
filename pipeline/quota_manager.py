"""YouTube Upload Limit & Data API v3 Quota Manager.

Separately tracks:
  1. Per-channel rolling 24-hour upload limit (`uploadLimitExceeded`)
     - Syncs actual published timestamps from YouTube (rate-limited to every 6h)
     - Calculates the EXACT time when the oldest upload in the 24h window rolls off
       so autopilot never wastes downloads/renders or hammers YouTube every hour
  2. Google Cloud Project YouTube Data API v3 daily quota (`quotaExceeded`)
     - Resets at midnight Pacific Time (America/Los_Angeles)
     - Tracks estimated general quota units and caches `uploads_playlist_id`
       to eliminate redundant `channels.list` calls
"""
import os
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

try:
    from zoneinfo import ZoneInfo
    _PACIFIC_TZ = ZoneInfo("America/Los_Angeles")
except Exception:
    _PACIFIC_TZ = timezone(timedelta(hours=-8))


STATE_FILE = (
    os.path.join("data", "upload_quota_state.json")
    if os.path.exists("data")
    else "upload_quota_state.json"
)
ROLLING_WINDOW_SECONDS = 86400  # 24 hours
ROLLING_BUFFER_SECONDS = 300    # 5-minute safety buffer after rolling slot opens
CHANNEL_SYNC_TTL_SECONDS = 1800   # Free RSS sync every 30 min (0 YouTube API quota units)
TITLES_SYNC_TTL_SECONDS = 3600    # Free RSS title sync every 1 hour (0 YouTube API quota units)
DEFAULT_API_UPLOAD_BUCKET_LIMIT = 95  # Stay safely below 100 videos.insert/day bucket


def is_uploads_only_api_mode() -> bool:
    """When True (default), reserve 100% of YouTube Data API v3 quota strictly for video uploads.

    Search, channel scanning, title deduplication, and rolling-24h sync use zero-quota
    public YouTube RSS / yt-dlp / local caches instead of spending YouTube API units.
    Set `YOUTUBE_API_UPLOADS_ONLY=false` in .env to allow non-upload API read calls.
    """
    raw = os.getenv("YOUTUBE_API_UPLOADS_ONLY", "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


class YouTubeLimitError(RuntimeError):
    """Structured exception distinguishing channel 24h upload caps from API quota exhaustion."""

    def __init__(self, kind: str, message: str, wait_seconds: float, raw_error: str = ""):
        super().__init__(message)
        self.kind = kind  # "upload_limit" | "api_quota" | "rate_limit"
        self.wait_seconds = max(60.0, float(wait_seconds))
        self.raw_error = raw_error


def classify_youtube_error(err_str: str) -> Optional[str]:
    """Classify a YouTube API exception string into its true limit type.

    Checks `uploadLimitExceeded` BEFORE `quotaExceeded` so channel-level rolling
    24-hour limits are never misreported as Google Cloud API quota exhaustion.
    """
    low = (err_str or "").lower()
    if (
        "uploadlimitexceeded" in low
        or "exceeded the number of videos they may upload" in low
        or "daily upload limit" in low
    ):
        return "upload_limit"
    if (
        "quotaexceeded" in low
        or "dailylimitexceeded" in low
        or "exceeded your quota" in low
    ):
        return "api_quota"
    if "ratelimitexceeded" in low or "userratelimitexceeded" in low:
        return "rate_limit"
    return None


def _pacific_today_str(now_ts: Optional[float] = None) -> str:
    dt = datetime.fromtimestamp(now_ts or time.time(), tz=_PACIFIC_TZ)
    return dt.strftime("%Y-%m-%d")


def seconds_until_pacific_midnight(buffer_seconds: int = ROLLING_BUFFER_SECONDS) -> float:
    """Return seconds until next 00:00 America/Los_Angeles (+ safety buffer)."""
    now_pt = datetime.now(tz=_PACIFIC_TZ)
    next_midnight = (now_pt + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    delta = (next_midnight - now_pt).total_seconds()
    return max(float(buffer_seconds), delta + buffer_seconds)


def format_duration(seconds: float) -> str:
    """Format seconds into a human-readable string like '14h 22m' or '8m 15s'."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def format_local_wake_time(wait_seconds: float) -> str:
    """Format the local wall-clock time when waiting `wait_seconds` will finish."""
    wake_dt = datetime.now() + timedelta(seconds=wait_seconds)
    return wake_dt.strftime("%Y-%m-%d %I:%M %p")


def _parse_iso_utc(iso_str: str) -> Optional[float]:
    if not iso_str:
        return None
    try:
        cleaned = iso_str.strip().replace("Z", "+00:00")
        return datetime.fromisoformat(cleaned).timestamp()
    except Exception:
        return None


def load_quota_state() -> Dict:
    """Load persisted quota & upload-window state from disk."""
    default = {
        "upload_timestamps": [],
        "limit_hit_at": 0.0,
        "limit_hit_count_24h": 0,
        "api_quota_hit_date_pt": "",
        "api_units_by_date_pt": {},
        "last_channel_sync_at": 0.0,
        "last_titles_sync_at": 0.0,
        "uploads_playlist_id": "",
        "channel_id": "",
    }
    if not os.path.exists(STATE_FILE):
        return default
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            default.update(data)
    except Exception:
        pass
    return default


def save_quota_state(state: Dict):
    """Prune old timestamps (>48h) and old daily unit entries, then persist atomically."""
    now = time.time()
    cutoff = now - (ROLLING_WINDOW_SECONDS * 2)
    raw_ts = state.get("upload_timestamps") or []
    cleaned = sorted({float(t) for t in raw_ts if isinstance(t, (int, float)) and float(t) >= cutoff})
    state["upload_timestamps"] = cleaned

    # Keep only the most recent 7 Pacific dates in api_units_by_date_pt
    units_map = state.get("api_units_by_date_pt") or {}
    if isinstance(units_map, dict) and len(units_map) > 7:
        keep_keys = sorted(units_map.keys())[-7:]
        state["api_units_by_date_pt"] = {k: units_map[k] for k in keep_keys}

    parent = os.path.dirname(STATE_FILE)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{STATE_FILE}.tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp_path, STATE_FILE)
    except Exception:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)


def record_api_units(units: int):
    """Track estimated general YouTube Data API v3 quota units consumed today (Pacific Time)."""
    if units <= 0:
        return
    state = load_quota_state()
    today_pt = _pacific_today_str()
    units_map = state.setdefault("api_units_by_date_pt", {})
    units_map[today_pt] = int(units_map.get(today_pt, 0)) + int(units)
    save_quota_state(state)


def get_cached_channel_id(youtube=None) -> str:
    """Return YouTube channel ID (UC...) using 0 API units whenever possible."""
    from .youtube_public import derive_channel_id_from_uploads_playlist

    env_cid = os.getenv("YOUTUBE_CHANNEL_ID", "").strip()
    if env_cid:
        return env_cid

    state = load_quota_state()
    cached_cid = (state.get("channel_id") or "").strip()
    if cached_cid:
        return cached_cid

    # Derive directly from cached uploads playlist ID (UU... -> UC...) with 0 API calls!
    derived = derive_channel_id_from_uploads_playlist(state.get("uploads_playlist_id", ""))
    if derived:
        state["channel_id"] = derived
        save_quota_state(state)
        return derived

    # One-time bootstrap if neither channel_id nor uploads_playlist_id was ever cached
    if youtube:
        try:
            ch = youtube.channels().list(part="id,contentDetails", mine=True).execute()
            record_api_units(1)
            items = ch.get("items") or []
            if items:
                cid = items[0].get("id", "")
                up = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
                state = load_quota_state()
                state["channel_id"] = cid
                state["uploads_playlist_id"] = up
                save_quota_state(state)
                return cid
        except Exception as e:
            print(f"[Quota Manager] Could not bootstrap channel ID: {e}")
    return ""


def get_cached_uploads_playlist_id(youtube=None) -> Optional[str]:
    """Return cached channel uploads playlist ID, deriving from channel_id if available (0 API units)."""
    state = load_quota_state()
    cached = (state.get("uploads_playlist_id") or "").strip()
    if cached:
        return cached
    cid = (os.getenv("YOUTUBE_CHANNEL_ID", "") or state.get("channel_id") or "").strip()
    if len(cid) > 2 and cid.startswith("UC"):
        up = "UU" + cid[2:]
        state["uploads_playlist_id"] = up
        save_quota_state(state)
        return up
    if not youtube:
        return None
    try:
        ch = youtube.channels().list(part="id,contentDetails", mine=True).execute()
        record_api_units(1)
        items = ch.get("items") or []
        if items:
            cid = items[0].get("id", "")
            up = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
            state = load_quota_state()
            state["uploads_playlist_id"] = up
            if cid:
                state["channel_id"] = cid
            save_quota_state(state)
            return up
    except Exception as e:
        print(f"[Quota Manager] Could not fetch uploads playlist ID: {e}")
    return None


def should_sync_titles(force: bool = False) -> bool:
    """Return True if live YouTube titles should be synced (rate-limited to every 6 hours)."""
    if force:
        return True
    state = load_quota_state()
    return (time.time() - float(state.get("last_titles_sync_at", 0.0))) >= TITLES_SYNC_TTL_SECONDS


def mark_titles_synced():
    state = load_quota_state()
    state["last_titles_sync_at"] = time.time()
    save_quota_state(state)


def get_rolling_24h_uploads(state: Optional[Dict] = None, now_ts: Optional[float] = None) -> List[float]:
    """Return sorted upload timestamps from the last rolling 24 hours."""
    st = state if state is not None else load_quota_state()
    now = now_ts if now_ts is not None else time.time()
    cutoff = now - ROLLING_WINDOW_SECONDS
    return sorted(
        float(t)
        for t in (st.get("upload_timestamps") or [])
        if isinstance(t, (int, float)) and cutoff < float(t) <= now + 300
    )


def sync_recent_uploads_from_youtube(
    youtube=None,
    force: bool = False,
    allow_api_fallback: bool = False,
) -> Dict:
    """Sync recent channel upload timestamps using ZERO YouTube Data API units via public RSS.

    Only falls back to YouTube Data API `playlistItems.list` when RSS is unavailable
    AND `allow_api_fallback=True` (or `YOUTUBE_API_UPLOADS_ONLY=false`).
    """
    from .youtube_public import fetch_channel_rss_videos

    state = load_quota_state()
    now = time.time()
    if not force and (now - float(state.get("last_channel_sync_at", 0.0))) < CHANNEL_SYNC_TTL_SECONDS:
        return state

    cutoff = now - (ROLLING_WINDOW_SECONDS * 2)

    # 1. Primary path: FREE public YouTube Atom RSS feed (0 YouTube Data API quota units!)
    cid = get_cached_channel_id(youtube if not is_uploads_only_api_mode() else None)
    if cid:
        rss_videos = fetch_channel_rss_videos(cid)
        if rss_videos:
            state = load_quota_state()
            existing = list(state.get("upload_timestamps") or [])
            for v in rss_videos:
                ts = float(v.get("published_ts") or 0.0)
                if ts >= cutoff and not any(abs(ts - old) < 20 for old in existing):
                    existing.append(ts)
            state["upload_timestamps"] = existing
            state["last_channel_sync_at"] = now
            save_quota_state(state)
            return load_quota_state()

    # 2. Optional YouTube Data API fallback (disabled by default in uploads-only mode)
    if not youtube or (is_uploads_only_api_mode() and not allow_api_fallback):
        return load_quota_state()

    try:
        uploads_id = get_cached_uploads_playlist_id(youtube)
        if not uploads_id:
            return state
        pl = youtube.playlistItems().list(
            playlistId=uploads_id,
            part="snippet",
            maxResults=50,
        ).execute()
        record_api_units(1)

        state = load_quota_state()
        existing = list(state.get("upload_timestamps") or [])

        for item in pl.get("items", []):
            pub = item.get("snippet", {}).get("publishedAt", "")
            ts = _parse_iso_utc(pub)
            if ts and ts >= cutoff:
                if not any(abs(ts - old) < 20 for old in existing):
                    existing.append(ts)

        state["upload_timestamps"] = existing
        state["last_channel_sync_at"] = now
        save_quota_state(state)
    except Exception as e:
        kind = classify_youtube_error(str(e))
        if kind == "api_quota":
            record_api_quota_hit()
        print(f"[Quota Manager] Live upload sync note: {e}")
    return load_quota_state()


def record_upload_success(published_ts: Optional[float] = None):
    """Record a completed YouTube upload and auto-relax old detected caps if surpassed."""
    now = float(published_ts or time.time())
    state = load_quota_state()
    ts_list = list(state.get("upload_timestamps") or [])
    ts_list.append(now)
    state["upload_timestamps"] = ts_list

    recent = get_rolling_24h_uploads(state, now_ts=now)
    old_cap = int(state.get("limit_hit_count_24h") or 0)
    # If channel just uploaded MORE than a previously detected cap, YouTube lifted it!
    if old_cap > 0 and len(recent) > old_cap:
        state["limit_hit_count_24h"] = 0
        state["limit_hit_at"] = 0.0

    # Clear stale api_quota flag if an upload succeeded
    if state.get("api_quota_hit_date_pt") == _pacific_today_str(now):
        state["api_quota_hit_date_pt"] = ""

    save_quota_state(state)


def _wait_until_oldest_expires(recent_24h: List[float], now_ts: Optional[float] = None) -> float:
    """Compute seconds until the oldest upload in the rolling 24h window ages past 24 hours."""
    now = now_ts if now_ts is not None else time.time()
    if not recent_24h:
        return 3600.0
    oldest = min(recent_24h)
    remaining = (oldest + ROLLING_WINDOW_SECONDS) - now
    return max(float(ROLLING_BUFFER_SECONDS), remaining + ROLLING_BUFFER_SECONDS)


def record_upload_limit_hit(youtube=None) -> float:
    """Record `uploadLimitExceeded` and return exact seconds to wait until a rolling slot frees up."""
    now = time.time()
    # Sync recent uploads from YouTube once so we have exact timestamps even for manual uploads
    state = sync_recent_uploads_from_youtube(youtube, force=True) if youtube else load_quota_state()
    recent = get_rolling_24h_uploads(state, now_ts=now)

    state["limit_hit_at"] = now
    state["limit_hit_count_24h"] = max(len(recent), 1)
    save_quota_state(state)

    if recent:
        wait_s = _wait_until_oldest_expires(recent, now_ts=now)
    else:
        # Unknown upload timestamps (e.g. private/deleted uploads earlier today): wait 2h before retry
        wait_s = 7200.0
    return min(wait_s, float(ROLLING_WINDOW_SECONDS + ROLLING_BUFFER_SECONDS))


def record_api_quota_hit() -> float:
    """Record `quotaExceeded` for the current Pacific day and return seconds until midnight PT."""
    state = load_quota_state()
    state["api_quota_hit_date_pt"] = _pacific_today_str()
    save_quota_state(state)
    return seconds_until_pacific_midnight()


def check_can_upload_before_cycle(
    youtube=None,
    max_daily_uploads: int = 0,
    sync_if_stale: bool = True,
) -> Tuple[bool, str, float, Optional[int]]:
    """Pre-flight check BEFORE downloading & rendering a source video.

    Returns:
        (can_upload, status_message, wait_seconds, remaining_slots_or_None)
    """
    now = time.time()
    state = load_quota_state()

    # 1. Check Google Cloud API daily quota (resets at midnight Pacific Time)
    today_pt = _pacific_today_str(now)
    if state.get("api_quota_hit_date_pt") == today_pt:
        wait_s = seconds_until_pacific_midnight()
        msg = (
            f"YouTube Data API daily quota already exhausted for {today_pt} (PT). "
            f"Resets in {format_duration(wait_s)} (around {format_local_wake_time(wait_s)})."
        )
        return False, msg, wait_s, 0

    # 2. Sync live channel uploads via ZERO-API RSS if local state is stale
    if sync_if_stale:
        state = sync_recent_uploads_from_youtube(youtube, force=False)

    recent = get_rolling_24h_uploads(state, now_ts=now)
    count_24h = len(recent)

    # 3. Check dedicated API upload bucket cap (~100 videos.insert/day)
    api_bucket_cap = DEFAULT_API_UPLOAD_BUCKET_LIMIT
    if count_24h >= api_bucket_cap:
        wait_s = _wait_until_oldest_expires(recent, now_ts=now)
        msg = (
            f"Reached safe API upload limit ({count_24h}/{api_bucket_cap} uploads in rolling 24h). "
            f"Next slot opens in {format_duration(wait_s)} ({format_local_wake_time(wait_s)})."
        )
        return False, msg, wait_s, 0

    # 4. Check user-configured MAX_DAILY_UPLOADS
    if max_daily_uploads > 0 and count_24h >= max_daily_uploads:
        wait_s = _wait_until_oldest_expires(recent, now_ts=now)
        msg = (
            f"Reached configured MAX_DAILY_UPLOADS ({count_24h}/{max_daily_uploads} in rolling 24h). "
            f"Next slot opens in {format_duration(wait_s)} ({format_local_wake_time(wait_s)})."
        )
        return False, msg, wait_s, 0

    # 5. Check recently detected YouTube channel rolling 24h upload limit (`uploadLimitExceeded`)
    limit_hit_at = float(state.get("limit_hit_at") or 0.0)
    limit_cap = int(state.get("limit_hit_count_24h") or 0)
    if limit_cap > 0 and (now - limit_hit_at) < ROLLING_WINDOW_SECONDS:
        if count_24h >= limit_cap:
            wait_s = _wait_until_oldest_expires(recent, now_ts=now)
            msg = (
                f"YouTube channel rolling 24h cap still active ({count_24h}/{limit_cap} uploads in last 24h). "
                f"Oldest upload expires in {format_duration(wait_s)} ({format_local_wake_time(wait_s)})."
            )
            return False, msg, wait_s, 0
        # Slots have started rolling off, so limit this cycle to remaining available slots
        remaining = max(1, limit_cap - count_24h)
        if max_daily_uploads > 0:
            remaining = min(remaining, max_daily_uploads - count_24h)
        return True, f"{count_24h} upload(s) in last 24h (~{remaining} slot(s) currently free before detected {limit_cap}/24h cap).", 0.0, remaining

    remaining_slots: Optional[int] = None
    if max_daily_uploads > 0:
        remaining_slots = max(1, max_daily_uploads - count_24h)
    else:
        remaining_slots = max(1, api_bucket_cap - count_24h)

    return True, f"{count_24h} upload(s) in last 24h. Ready to upload.", 0.0, remaining_slots


def print_quota_status(sync: bool = True, api_sync: bool = False):
    """Print a clear diagnostic report of rolling 24h uploads, detected caps, and API quota.

    Uses 0 YouTube Data API units by default (syncs via public RSS feed).
    Pass `api_sync=True` only when you explicitly want live channel stats from the API.
    """
    from .creator_config import get_creator_config

    brand = get_creator_config().brand_name.upper()
    print("\n" + "=" * 72)
    print(f"   {brand}: YOUTUBE UPLOAD LIMIT & API QUOTA DIAGNOSTICS")
    print("=" * 72)

    yt = None
    if api_sync:
        from .youtube_uploader import get_authenticated_service
        yt = get_authenticated_service()

    if sync:
        state = sync_recent_uploads_from_youtube(yt, force=True, allow_api_fallback=api_sync)
    else:
        state = load_quota_state()

    now = time.time()
    recent = get_rolling_24h_uploads(state, now_ts=now)
    today_pt = _pacific_today_str(now)
    est_units = int((state.get("api_units_by_date_pt") or {}).get(today_pt, 0))
    limit_cap = int(state.get("limit_hit_count_24h") or 0)
    limit_hit_at = float(state.get("limit_hit_at") or 0.0)
    max_daily_env = int(os.getenv("MAX_DAILY_UPLOADS", "0") or 0)

    mode_str = (
        "UPLOADS-ONLY (0 API units for search, channel scan, titles & 24h sync)"
        if is_uploads_only_api_mode()
        else "STANDARD (API reads enabled)"
    )
    print(f"  YouTube API Mode:           {mode_str}")
    print(f"  Rolling 24h Uploads:        {len(recent)}")
    if recent:
        oldest_dt = datetime.fromtimestamp(min(recent)).strftime("%Y-%m-%d %I:%M %p")
        newest_dt = datetime.fromtimestamp(max(recent)).strftime("%Y-%m-%d %I:%M %p")
        next_free = _wait_until_oldest_expires(recent, now_ts=now)
        print(f"  Oldest in 24h Window:       {oldest_dt} (rolls off in {format_duration(next_free)})")
        print(f"  Newest in 24h Window:       {newest_dt}")

    if limit_cap > 0 and (now - limit_hit_at) < ROLLING_WINDOW_SECONDS:
        print(f"  Detected Channel 24h Cap:   {limit_cap} uploads/24h (hit at {datetime.fromtimestamp(limit_hit_at).strftime('%Y-%m-%d %I:%M %p')})")
    else:
        print("  Detected Channel 24h Cap:   None active right now")

    if max_daily_env > 0:
        print(f"  Configured MAX_DAILY_UPLOADS: {max_daily_env}")

    api_hit = state.get("api_quota_hit_date_pt") == today_pt
    pt_wait = seconds_until_pacific_midnight(buffer_seconds=0)
    print(f"  Estimated API Units ({today_pt} PT): ~{est_units} / 10,000")
    print(f"  API Quota Status:           {'EXHAUSTED (resets in ' + format_duration(pt_wait) + ')' if api_hit else 'OK (resets in ' + format_duration(pt_wait) + ')'}")

    can_up, msg, wait_s, rem = check_can_upload_before_cycle(
        youtube=None, max_daily_uploads=max_daily_env, sync_if_stale=False
    )
    print(f"  Upload Readiness:           {'READY' if can_up else 'PAUSED'} — {msg}")

    if yt:
        try:
            ch = yt.channels().list(part="snippet,statistics,status", mine=True).execute()
            record_api_units(1)
            if ch.get("items"):
                c = ch["items"][0]
                st = c.get("statistics", {})
                cs = c.get("status", {})
                print(
                    f"  Channel Standing:           {c['snippet'].get('title')} | "
                    f"{st.get('videoCount', '?')} videos | {st.get('subscriberCount', '?')} subs | "
                    f"longUploads={cs.get('longUploadsStatus', '?')}"
                )
        except Exception as e:
            print(f"  Channel Standing:           Could not query ({e})")

    print("=" * 72 + "\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Check YouTube rolling-24h upload limit & API quota status")
    parser.add_argument("--no-sync", action="store_true", help="Read local cache only without syncing RSS")
    parser.add_argument("--api-sync", action="store_true", help="Also query YouTube Data API for live channel stats (uses 1-2 units)")
    args = parser.parse_args()
    print_quota_status(sync=not args.no_sync, api_sync=args.api_sync)

"""Complete Autonomous YouTube Shorts Pipeline:
1. Search YouTube for videos matching a query/topic with 10-15 minute duration.
2. Download candidate video temporarily.
3. Generate top 3-4 vertical 9:16 Shorts (using Gemini/MuAPI + Whisper + FFmpeg).
4. Upload generated Shorts to your YouTube Channel.
5. Auto-delete all downloaded source videos and rendered clips to free up 100% memory/disk.
"""
import os
import sys
import json
import shutil
import glob
import time
import random
import argparse
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional

# Ensure UTF-8 on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import yt_dlp
from shorts_generator import generate_shorts
from .youtube_uploader import (
    get_authenticated_service,
    upload_video,
    set_thumbnail,
    post_pinned_comment,
    generate_engagement_comment,
)
from .quota_manager import (
    YouTubeLimitError,
    check_can_upload_before_cycle,
    classify_youtube_error,
    format_duration,
    format_local_wake_time,
    get_cached_channel_id,
    get_cached_uploads_playlist_id,
    is_uploads_only_api_mode,
    mark_titles_synced,
    record_api_quota_hit,
    record_api_units,
    record_upload_limit_hit,
    record_upload_success,
    should_sync_titles,
)
from .youtube_public import (
    enhanced_search_youtube,
    fetch_channel_rss_videos,
)
from .devto_promoter import publish_short_to_devto


HISTORY_FILE = os.path.join("data", "history.json") if os.path.exists("data") else "history.json"
UPLOADED_TITLES_FILE = os.path.join("data", "uploaded_titles.json") if os.path.exists("data") else "uploaded_titles.json"


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        raw = os.getenv(name)
        return int(raw.strip()) if raw and raw.strip() else default
    except Exception:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        raw = os.getenv(name)
        return float(raw.strip()) if raw and raw.strip() else default
    except Exception:
        return default


def _delete_file_quiet(path: Optional[str], label: str = "file"):
    if path and os.path.exists(path):
        try:
            os.remove(path)
            print(f" -> Cleaned {label}: {path}")
        except Exception as e:
            print(f" -> Could not delete {label} ({path}): {e}")


def _manifest_path(output_dir: str = "output") -> str:
    return os.path.join(output_dir, "pending_uploads.json")


def _load_pending_manifest(output_dir: str = "output") -> Dict[str, Dict]:
    mpath = _manifest_path(output_dir)
    if not os.path.exists(mpath):
        return {}
    try:
        with open(mpath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_pending_manifest(output_dir: str, manifest: Dict[str, Dict]):
    mpath = _manifest_path(output_dir)
    if not manifest:
        if os.path.exists(mpath):
            try:
                os.remove(mpath)
            except Exception:
                pass
        return
    try:
        os.makedirs(output_dir, exist_ok=True)
        tmp = f"{mpath}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)
        os.replace(tmp, mpath)
    except Exception as e:
        print(f"[Manifest] Could not save pending uploads manifest: {e}")


def _remove_from_manifest(output_dir: str, clip_path: str):
    manifest = _load_pending_manifest(output_dir)
    key = os.path.basename(clip_path)
    if key in manifest:
        del manifest[key]
        _save_pending_manifest(output_dir, manifest)


def _slice_srt_for_clip(full_srt_text: str, clip_idx: int, total_clips: int) -> str:
    """Extract a distinct dialogue chunk from an SRT file for each leftover clip."""
    import re
    lines = []
    for raw_line in (full_srt_text or "").splitlines():
        s = raw_line.strip()
        if not s or s.isdigit() or "-->" in s:
            continue
        lines.append(re.sub(r"<[^>]+>", "", s))
    joined = " ".join(lines).strip()
    if not joined:
        return ""
    total = max(1, total_clips)
    chunk_size = max(250, len(joined) // total)
    start = min(max(0, (clip_idx - 1) * chunk_size), max(0, len(joined) - 250))
    return joined[start : start + 700].strip()


def _pace_before_next_upload(upload_delay_seconds: int, uploaded_so_far: int, next_idx: int, total: int):
    """Add human-like pacing between consecutive Shorts uploads to prevent YouTube anti-spam throttling."""
    if uploaded_so_far <= 0 or upload_delay_seconds <= 0:
        return
    jitter = random.randint(-10, 15) if upload_delay_seconds >= 30 else 0
    wait_s = max(5, upload_delay_seconds + jitter)
    print(f"\n⏳ [Anti-Spam Pacing] Waiting {wait_s}s before uploading Short #{next_idx}/{total}...")
    remaining = wait_s
    while remaining > 0:
        step = min(15, remaining)
        time.sleep(step)
        remaining -= step


def _compute_publish_at(slot_offset: int, spacing_hours: float) -> Optional[str]:
    """Return an ISO-8601 UTC publishAt timestamp spaced `spacing_hours` apart, or None for immediate."""
    if spacing_hours <= 0:
        return None
    # Start first scheduled Short 15 minutes from now, then space each subsequent Short by spacing_hours
    target = datetime.now(timezone.utc) + timedelta(minutes=15) + timedelta(hours=spacing_hours * slot_offset)
    return target.strftime("%Y-%m-%dT%H:%M:%SZ")


def _raise_youtube_limit_error(youtube, err_str: str, context: str = "upload"):
    """Classify and raise a structured YouTubeLimitError with accurate wait time."""
    kind = classify_youtube_error(err_str)
    if kind == "upload_limit":
        wait_s = record_upload_limit_hit(youtube)
        wake_str = format_local_wake_time(wait_s)
        print(
            f"\n[Channel Upload Limit] YouTube returned `uploadLimitExceeded` during {context}.\n"
            f" -> This is a per-channel rolling 24-hour cap (NOT Google Cloud API quota).\n"
            f" -> Next upload slot is expected in ~{format_duration(wait_s)} (around {wake_str}).\n"
            f" -> Tip: Check YouTube Studio -> Settings -> Channel -> Feature eligibility -> Advanced features."
        )
        raise YouTubeLimitError(
            kind="upload_limit",
            message=f"YouTube uploadLimitExceeded (rolling 24h channel cap). Next slot in ~{format_duration(wait_s)} ({wake_str}).",
            wait_seconds=wait_s,
            raw_error=err_str,
        )
    if kind == "api_quota":
        wait_s = record_api_quota_hit()
        wake_str = format_local_wake_time(wait_s)
        print(
            f"\n[API Quota Alert] Google Cloud YouTube Data API daily quota exhausted (`quotaExceeded`) during {context}.\n"
            f" -> Resets at midnight Pacific Time in ~{format_duration(wait_s)} (around {wake_str})."
        )
        raise YouTubeLimitError(
            kind="api_quota",
            message=f"YouTube Data API quotaExceeded. Resets at midnight PT in ~{format_duration(wait_s)} ({wake_str}).",
            wait_seconds=wait_s,
            raw_error=err_str,
        )
    if kind == "rate_limit":
        wait_s = 1800.0  # 30-minute cool-down on burst rate limit
        wake_str = format_local_wake_time(wait_s)
        print(
            f"\n[Rate Limit Alert] YouTube temporary rate limit (`rateLimitExceeded`) during {context}.\n"
            f" -> Cooling down for {format_duration(wait_s)} (until {wake_str})."
        )
        raise YouTubeLimitError(
            kind="rate_limit",
            message=f"YouTube rateLimitExceeded. Cooling down for {format_duration(wait_s)}.",
            wait_seconds=wait_s,
            raw_error=err_str,
        )

_BANNED_GENERIC_TITLES = {
    "mind blowing discovery",
    "mind blowing discoveries",
    "are these mind blowing discoveries real",
    "are these mind blowing discoveries actually real",
    "what are they hiding from us",
    "untitled highlight",
    "viral bytewave short",
    "viral video",
}


def _normalize_title(title: str) -> str:
    """Normalize a YouTube title so emoji/hashtag variants of the same title match identically."""
    import re
    t = (title or "").lower()
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"#\w+", "", t)
    t = re.sub(r"[^a-z0-9\u0900-\u097f\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _is_generic_or_duplicate_title(title: str, seen_titles: set) -> bool:
    """Return True if title is empty, too short, generic boilerplate, or already uploaded."""
    import re
    norm = _normalize_title(title)
    if not norm or len(norm) < 12:
        return True
    if norm in _BANNED_GENERIC_TITLES or norm in seen_titles:
        return True
    if re.fullmatch(r"part \d+", norm) or re.fullmatch(r"viral bytewave short.*", norm):
        return True
    if any(b in norm for b in ("are these mind blowing discoveries", "mind blowing discovery", "untitled highlight")):
        return True
    return False


def _load_uploaded_titles(youtube=None, force_sync: bool = False) -> set:
    """Load persisted normalized titles and sync recent titles via ZERO-API public RSS.

    Uses 0 YouTube Data API units in default uploads-only mode, leaving all API quota
    strictly for uploading Shorts.
    """
    titles = set()
    file_exists = os.path.exists(UPLOADED_TITLES_FILE)
    if file_exists:
        try:
            with open(UPLOADED_TITLES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    titles.update(_normalize_title(x) for x in data if x)
        except Exception:
            pass

    if force_sync or not file_exists or should_sync_titles():
        synced_any = False

        # 1. Primary path: ZERO-API official YouTube public Atom RSS feed (0 quota units)
        cid = get_cached_channel_id(youtube if not is_uploads_only_api_mode() else None)
        if cid:
            rss_videos = fetch_channel_rss_videos(cid)
            if rss_videos:
                for v in rss_videos:
                    norm = _normalize_title(v.get("title", ""))
                    if norm:
                        titles.add(norm)
                synced_any = True

        # 2. Optional API fallback ONLY when uploads-only mode is explicitly disabled
        if not synced_any and youtube and not is_uploads_only_api_mode():
            try:
                up = get_cached_uploads_playlist_id(youtube)
                if up:
                    pl = youtube.playlistItems().list(playlistId=up, part="snippet", maxResults=50).execute()
                    record_api_units(1)
                    for item in pl.get("items", []):
                        norm = _normalize_title(item.get("snippet", {}).get("title", ""))
                        if norm:
                            titles.add(norm)
                    synced_any = True
            except Exception as e:
                if classify_youtube_error(str(e)) == "api_quota":
                    record_api_quota_hit()
                print(f"[Title Guard] Could not sync live channel titles: {e}")

        if synced_any:
            mark_titles_synced()
            try:
                parent = os.path.dirname(UPLOADED_TITLES_FILE)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(UPLOADED_TITLES_FILE, "w", encoding="utf-8") as f:
                    json.dump(sorted(titles), f, indent=2, ensure_ascii=False)
            except Exception:
                pass
    return titles


def _save_uploaded_title(title: str, seen_titles: set):
    """Persist a newly uploaded normalized title so it is never re-uploaded."""
    import json
    norm = _normalize_title(title)
    if not norm:
        return
    seen_titles.add(norm)
    try:
        os.makedirs(os.path.dirname(UPLOADED_TITLES_FILE), exist_ok=True)
        with open(UPLOADED_TITLES_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(seen_titles), f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[Title Guard] Could not persist uploaded title: {e}")


def _detect_clip_language(text: str, transcript_lang: str = "en") -> str:
    """Return 'hi' if Hindi/Devanagari is detected, else 'en' (or Whisper's ISO code if en/hi)."""
    if any("\u0900" <= ch <= "\u097f" for ch in (text or "")):
        return "hi"
    if str(transcript_lang or "").lower().startswith("hi"):
        return "hi"
    return "en"


def get_used_video_ids() -> set:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r") as f:
                import json
                return set(json.load(f))
        except Exception:
            return set()
    return set()


def save_used_video_id(video_id: str):
    used = get_used_video_ids()
    used.add(video_id)
    with open(HISTORY_FILE, "w") as f:
        import json
        json.dump(list(used), f, indent=2)


# Guaranteed tight-niche fallback queries (AI / Robotics / Defense Tech / Game-Engine Physics)
_FALLBACK_QUERIES = [
    "bionic prosthetic arm mind control robotics",
    "autonomous drone swarm electronic warfare",
    "boston dynamics atlas humanoid robot demo",
    "tesla optimus humanoid robot factory",
    "unreal engine 5 real time physics engine",
    "gpu physics simulation programming demo",
    "stealth fighter jet radar jamming defense",
    "counter drone laser defense technology",
    "quadruped robot dog military autonomous",
    "neuralink brain computer interface demo",
    "exoskeleton suit strength robotics test",
    "ai autonomous coding agent breakthrough",
]


def search_youtube_videos(query: str, max_results: int = 10, min_duration: int = 240, max_duration: int = 2100, _depth: int = 0) -> List[Dict]:
    """Enhanced ZERO-API YouTube search (0 YouTube Data API units).

    Uses YouTube's native duration & freshness search filters (`4-20 min` + `This Month` /
    `This Year` / `Relevance`) via `yt-dlp` flat extraction, filters live streams/music/noise,
    scores candidates by views + freshness + speech-dense duration, and caches results locally.

    3-tier fallback system:
      1. Enhanced zero-API search for the exact query
      2. Broadened niche-aligned search with 'explained' appended
      3. Guaranteed fallback from curated tight-niche queries
    """
    print(f"\n[Zero-API Search] Finding best unused videos for '{query}' ({min_duration//60}-{max_duration//60} mins, 0 API units)...")
    used_ids = get_used_video_ids()

    found_videos = enhanced_search_youtube(
        query=query,
        used_ids=used_ids,
        max_results=max_results,
        min_duration=min_duration,
        max_duration=max_duration,
    )

    # TIER 2: Broaden query cleanly within niche (avoids off-niche results)
    if not found_videos and _depth == 0 and "explained" not in query.lower():
        print(f" -> No unused matches for '{query}'. Tier 2: broadening with 'explained'...")
        return search_youtube_videos(
            f"{query} explained",
            max_results=max_results,
            min_duration=min_duration,
            max_duration=max_duration,
            _depth=1,
        )

    # TIER 3: Guaranteed fallback from curated tight-niche queries
    if not found_videos and _depth <= 1:
        fallback_q = random.choice(_FALLBACK_QUERIES)
        print(f" -> Tier 3 guaranteed fallback: '{fallback_q}'")
        return search_youtube_videos(
            fallback_q,
            max_results=max_results,
            min_duration=min_duration,
            max_duration=max_duration,
            _depth=2,
        )

    return found_videos[:max_results]


def generate_video_thumbnail(video_path: str, title: str, out_thumb_path: str) -> Optional[str]:
    """Capture a high-energy frame from the video and format it as a high-CTR thumbnail."""
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return None
        
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        # Pick a frame around 20-30% in (past intro, into high-energy content)
        target_frame = max(1, int(total_frames * 0.25))
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
        ret, frame = cap.read()
        cap.release()

        if ret and frame is not None:
            cv2.imwrite(out_thumb_path, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
            return out_thumb_path
    except Exception as e:
        print(f" -> Thumbnail generation error: {e}")
    return None


def cleanup_storage(source_paths: List[str], clips: List[Dict], thumbnails: Optional[List[str]] = None, output_dir: str = "output"):
    """Delete all downloaded long source videos, generated short clips, and temporary thumbnails."""
    print("\n[Cleanup] Deleting temporary video & thumbnail data to free disk and memory...")
    
    # Delete thumbnail files
    thumbnails = thumbnails or []
    for th in thumbnails:
        if th and os.path.exists(th):
            try:
                os.remove(th)
                print(f" -> Deleted thumbnail: {th}")
            except Exception:
                pass
    
    # Delete source files
    for sp in source_paths:
        if sp and os.path.exists(sp):
            try:
                os.remove(sp)
                print(f" -> Deleted source video: {sp}")
            except Exception as e:
                print(f" -> Could not delete {sp}: {e}")

    # Delete clip files
    for clip in clips:
        clip_path = clip.get("clip_url")
        if clip_path and os.path.exists(clip_path):
            try:
                os.remove(clip_path)
                print(f" -> Deleted generated short: {clip_path}")
            except Exception as e:
                print(f" -> Could not delete {clip_path}: {e}")

    # Also clean any leftover temporary subclips/artifacts in output folder
    if os.path.exists(output_dir):
        for pattern in ["subclip_*.mp4", "source_*.*", "clip_*.mp4", "short_*.mp4", "thumb_short_*.jpg", "pending_uploads.json"]:
            for f in glob.glob(os.path.join(output_dir, pattern)):
                try:
                    os.remove(f)
                    print(f" -> Cleaned temporary artifact: {f}")
                except Exception:
                    pass
    print("[Cleanup] Done. All video storage reclaimed.")


def upload_and_clean_leftover_shorts(
    output_dir: str = "output",
    privacy_status: str = "public",
    youtube=None,
    upload_delay_seconds: Optional[int] = None,
    max_daily_uploads: Optional[int] = None,
    schedule_spacing_hours: Optional[float] = None,
):
    """Upload any un-uploaded leftover short_*.mp4 files from a prior paused cycle safely.

    Improvements:
      - Checks rolling-24h limit & API quota BEFORE attempting uploads (no wasted calls)
      - Reuses exact saved metadata from `output/pending_uploads.json` when available
        (never re-uploads clips that were already uploaded & deleted!)
      - Deletes stale large `source_*.mp4` immediately to reclaim disk space
      - Deletes each short & updates the manifest immediately after successful upload
      - Spaces uploads cleanly to avoid YouTube anti-spam throttling
    """
    if not os.path.exists(output_dir):
        return

    # Always reclaim any stale 300MB+ source video left over from an interrupted cycle
    for stale_src in glob.glob(os.path.join(output_dir, "source_*.mp4")) + glob.glob(os.path.join(output_dir, "source_*.webm")) + glob.glob(os.path.join(output_dir, "source_*.mkv")):
        _delete_file_quiet(stale_src, "stale source video")

    leftover_shorts = sorted(glob.glob(os.path.join(output_dir, "short_*.mp4")))
    # Exclude any intermediate ffmpeg temporary files
    leftover_shorts = [f for f in leftover_shorts if not f.endswith(".silent.mp4") and not f.endswith(".cut.mp4")]

    if not leftover_shorts:
        # Clean empty/stale manifest if no clips remain
        _save_pending_manifest(output_dir, {})
        return

    print("\n" + "=" * 70)
    print(f"📦 [Leftover Shorts Detected] Found {len(leftover_shorts)} queued short(s) in '{output_dir}/'")
    print("Uploading queued leftover shorts to YouTube first before generating new ones...")
    print("=" * 70)

    if youtube is None:
        youtube = get_authenticated_service()
    if not youtube:
        print("[Saved Locally] YouTube OAuth not available — keeping existing leftover Short(s) in 'output/'.")
        return

    eff_delay = _env_int("UPLOAD_DELAY_SECONDS", 120) if upload_delay_seconds is None else max(0, int(upload_delay_seconds))
    eff_max_daily = _env_int("MAX_DAILY_UPLOADS", 0) if max_daily_uploads is None else max(0, int(max_daily_uploads))
    eff_schedule_hrs = _env_float("SCHEDULE_SPACING_HOURS", 0.0) if schedule_spacing_hours is None else max(0.0, float(schedule_spacing_hours))
    enable_thumb = _env_bool("ENABLE_SHORTS_THUMBNAIL", False)
    enable_comment = _env_bool("ENABLE_AUTO_COMMENT", False)

    # Pre-flight quota & rolling-24h gate BEFORE attempting any upload
    can_upload, status_msg, wait_s, _ = check_can_upload_before_cycle(
        youtube=youtube, max_daily_uploads=eff_max_daily
    )
    print(f"[Quota Check] {status_msg}")
    if not can_upload:
        kind = "api_quota" if "api daily quota" in status_msg.lower() else "upload_limit"
        raise YouTubeLimitError(kind=kind, message=status_msg, wait_seconds=wait_s)

    seen_titles = _load_uploaded_titles(youtube)
    manifest = _load_pending_manifest(output_dir)
    srt_files = sorted(glob.glob(os.path.join(output_dir, "source_*.srt")))
    full_srt_text = ""
    if srt_files:
        try:
            with open(srt_files[0], "r", encoding="utf-8", errors="ignore") as f:
                full_srt_text = f.read()
        except Exception:
            full_srt_text = ""

    uploaded_count = 0
    for idx, clip_path in enumerate(leftover_shorts, 1):
        if not os.path.exists(clip_path) or os.path.getsize(clip_path) == 0:
            _delete_file_quiet(clip_path, "empty clip")
            _remove_from_manifest(output_dir, clip_path)
            continue

        filename = os.path.basename(clip_path)
        num_str = "".join([c for c in filename if c.isdigit()]) or f"{idx:02d}"
        thumb_candidate = os.path.join(output_dir, f"thumb_short_{num_str}.jpg")

        saved_entry = manifest.get(filename)
        if saved_entry and saved_entry.get("title") and saved_entry.get("description"):
            meta = {
                "title": saved_entry["title"],
                "description": saved_entry["description"],
                "tags": saved_entry.get("tags") or ["Shorts"],
                "debate_question": saved_entry.get("debate_question", ""),
            }
            clip_lang = saved_entry.get("language") or _detect_clip_language(meta["title"])
            if saved_entry.get("thumb_path"):
                thumb_candidate = saved_entry["thumb_path"]
            print(f" -> [Manifest] Loaded saved metadata for '{filename}': '{meta['title']}'")
        else:
            # Slice a DISTINCT SRT dialogue segment for this clip so leftovers don't all get the same title
            leftover_ctx = _slice_srt_for_clip(full_srt_text, idx, len(leftover_shorts))
            if not leftover_ctx:
                print(f" -> [Leftover Skip] '{filename}' has no manifest or transcript metadata; removing to avoid generic duplicate title.")
                _delete_file_quiet(clip_path, "unlabeled leftover clip")
                continue

            meta = generate_dynamic_metadata(
                content_text=f"Clip {num_str} excerpt: {leftover_ctx[:600]}",
                original_title=leftover_ctx[:65],
                is_short=True,
                clip_index=idx,
                seen_titles=seen_titles,
            )
            clip_lang = _detect_clip_language(leftover_ctx + " " + meta["title"])

        if _is_generic_or_duplicate_title(meta["title"], seen_titles):
            print(f" -> [Title Guard] Rejected generic/duplicate leftover title: '{meta['title']}'. Removing '{filename}'.")
            _delete_file_quiet(clip_path, "duplicate leftover clip")
            _delete_file_quiet(thumb_candidate, "thumbnail")
            manifest.pop(filename, None)
            _remove_from_manifest(output_dir, clip_path)
            continue

        # Re-check daily/rolling cap before each upload in the batch
        can_next, next_msg, next_wait, _ = check_can_upload_before_cycle(
            youtube=None, max_daily_uploads=eff_max_daily, sync_if_stale=False
        )
        if not can_next:
            kind = "api_quota" if "api daily quota" in next_msg.lower() else "upload_limit"
            raise YouTubeLimitError(kind=kind, message=next_msg, wait_seconds=next_wait)

        _pace_before_next_upload(eff_delay, uploaded_count, idx, len(leftover_shorts))
        publish_at = _compute_publish_at(uploaded_count, eff_schedule_hrs)
        sched_note = f", scheduled={publish_at}" if publish_at else ""
        print(f"\n[Upload Leftover] Uploading {filename} (#{idx}/{len(leftover_shorts)}, lang={clip_lang}{sched_note}) to YouTube: '{meta['title']}'...")
        try:
            video_id = upload_video(
                youtube,
                file_path=clip_path,
                title=meta["title"],
                description=meta["description"],
                tags=meta["tags"],
                privacy_status=privacy_status,
                language=clip_lang,
                publish_at=publish_at,
            )
            uploaded_count += 1
            record_upload_success()
            _save_uploaded_title(meta["title"], seen_titles)
            print(f" -> Upload complete! Video URL: https://youtube.com/shorts/{video_id}")

            # Delete uploaded clip immediately & remove from manifest BEFORE post-upload extras
            # so a post-upload error can NEVER cause a duplicate re-upload!
            _delete_file_quiet(clip_path, "uploaded short")
            manifest.pop(filename, None)
            _remove_from_manifest(output_dir, clip_path)

            if enable_thumb and os.path.exists(thumb_candidate):
                set_thumbnail(youtube, video_id, thumb_candidate)
            _delete_file_quiet(thumb_candidate, "thumbnail")

            if enable_comment:
                comment_text = generate_engagement_comment(
                    meta["title"], is_short=True, debate_question=meta.get("debate_question")
                )
                post_pinned_comment(youtube, video_id, comment_text, is_short=True)
        except YouTubeLimitError:
            raise
        except Exception as e:
            err_str = str(e)
            print(f" -> Leftover upload error: {err_str}")
            if classify_youtube_error(err_str):
                # Reload current manifest from disk so already-uploaded clips are never re-added
                fresh_manifest = _load_pending_manifest(output_dir)
                fresh_manifest[filename] = {
                    "title": meta["title"],
                    "description": meta["description"],
                    "tags": meta["tags"],
                    "language": clip_lang,
                    "debate_question": meta.get("debate_question", ""),
                    "thumb_path": thumb_candidate if os.path.exists(thumb_candidate) else "",
                }
                _save_pending_manifest(output_dir, fresh_manifest)
                _raise_youtube_limit_error(youtube, err_str, context="leftover upload")
            # Non-quota/corrupted clip: remove to unblock pipeline
            _delete_file_quiet(clip_path, "un-uploadable clip")
            manifest.pop(filename, None)
            _remove_from_manifest(output_dir, clip_path)

    # Clean any remaining stale junk artifacts after all leftovers succeeded
    for pattern in ["subclip_*.mp4", "source_*.*", "clip_*.mp4", "short_*.mp4", "thumb_short_*.jpg", "pending_uploads.json"]:
        for f in glob.glob(os.path.join(output_dir, pattern)):
            _delete_file_quiet(f, "stale artifact")

    print("[Leftover Cleanup] All queued shorts uploaded and cleared. Ready for fresh generation!\n")


def fetch_trending_search_queries(seed_text: str, max_results: int = 8) -> List[str]:
    """Fetch live real-time YouTube search suggestions directly from YouTube's auto-complete engine.
    
    Returns high-traffic search phrases that real users are actively typing into YouTube right now.
    """
    import urllib.request
    import urllib.parse
    import json as json_lib

    clean = " ".join([w for w in seed_text.replace("#", "").split() if len(w) > 2][:4])
    if not clean:
        return []

    suggestions: List[str] = []
    try:
        url = f"https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q={urllib.parse.quote(clean)}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json_lib.loads(resp.read().decode("utf-8"))
            if len(data) > 1 and isinstance(data[1], list):
                suggestions = [str(s) for s in data[1][:max_results]]
    except Exception:
        pass
    return suggestions


def generate_dynamic_metadata(
    content_text: str,
    original_title: str,
    is_short: bool = True,
    clip_index: int = 1,
    seen_titles: Optional[set] = None,
) -> Dict:
    """Dynamically generate unique high-CTR viral title, tags, and description using Gemini AI,
    real-time YouTube Search Auto-Complete Trends, and strict duplicate/generic title rejection.
    """
    seen_titles = seen_titles or set()
    is_hindi = any('\u0900' <= char <= '\u097f' for char in (content_text + original_title))
    
    # 1. Fetch live YouTube search suggestions for this topic
    live_trending_searches = fetch_trending_search_queries(original_title or content_text)
    if not live_trending_searches:
        live_trending_searches = fetch_trending_search_queries(content_text[:60])
    
    trending_context = ", ".join(f"'{s}'" for s in live_trending_searches[:5]) if live_trending_searches else "None"
    print(f" -> [SEO Engine] Live YouTube search trends detected: {trending_context}")

    # Try querying Gemini AI for tailored viral metadata
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        try:
            from google import genai
            import json as json_lib
            client = genai.Client(api_key=api_key)
            prompt = (
                f"You are a top YouTube Shorts SEO growth strategist.\n"
                f"Goal: Generate a high-CTR, algorithm-favored viral title and SEO metadata.\n\n"
                f"CRITICAL REQUIREMENT:\n"
                f"- This is Clip #{clip_index} from this video session.\n"
                f"- You MUST make this title completely unique and name the SPECIFIC technology, machine, number, or claim from the clip hook.\n"
                f"- Never use vague filler or clickbait templates lacking concrete nouns from the clip.\n\n"
                f"Video Context / Hook: {content_text[:600]}\n"
                f"Original Title: {original_title}\n"
                f"Is Short format: {is_short}\n"
                f"Language: {'Hindi/Hinglish' if is_hindi else 'English'}\n"
                f"Real-Time YouTube Search Suggestions (Active high-traffic queries): {trending_context}\n\n"
                f"INSTRUCTIONS FOR TITLE & KEYWORDS:\n"
                f"1. Use a high-curiosity QUESTION or shocking search-friendly phrasing that people actively search for (e.g. 'Can AI Do This?', 'Why Neuralink Shocked Everyone?', 'Sach Me Aisa Hua?').\n"
                f"2. Incorporate the strongest live search suggestion into the title or tags naturally.\n"
                f"3. Keep title under 70 characters so it fits on mobile Shorts screens without being cut off.\n\n"
                f"Return ONLY valid JSON matching this schema:\n"
                f"{{\n"
                f'  "title": "High-CTR search-optimized question or hook under 70 chars",\n'
                f'  "tags": ["8-12 high-search-volume keywords including live trends"],\n'
                f'  "hashtags": ["#5-8 relevant hashtags"],\n'
                f'  "description": "Engaging 2-sentence summary answering the title curiosity",\n'
                f'  "debate_question": "Controversial question prompting viewers to comment Yes or No"\n'
                f"}}"
            )
            models_to_try = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest", os.getenv("GEMINI_MODEL", "gemini-3.5-flash")]
            resp = None
            for m in list(dict.fromkeys(models_to_try)):
                try:
                    resp = client.models.generate_content(
                        model=m,
                        contents=prompt,
                        config={"response_mime_type": "application/json"}
                    )
                    if resp and resp.text:
                        break
                except Exception:
                    continue
            if not resp or not resp.text:
                raise RuntimeError("All flash-lite models busy")
            data = json_lib.loads(resp.text)
            
            title = data.get("title", original_title)
            if _is_generic_or_duplicate_title(title, seen_titles):
                title = original_title
            tags = data.get("tags", [])
            ai_hashtags = data.get("hashtags", [])
            desc_text = data.get("description", original_title)
            debate_q = data.get("debate_question") or "What do you think about this? Drop your thoughts below! 👇"
            
            # Focused high-signal viral hashtags (YouTube ignores >15 hashtags; 6-10 focused tags perform best)
            core_viral_hashtags = ["#Shorts", "#YouTubeShorts"]
            
            # Niche-specific viral hashtags based on content (prioritized FIRST for Shorts Feed classification)
            content_lower = (content_text + " " + original_title).lower()
            niche_hashtags = []
            if any(k in content_lower for k in ["india", "modi", "bharat", "geopolitics", "defence", "border", "navy", "iaf", "army", "deal", "iran", "war", "missile"]):
                niche_hashtags.extend(["#India", "#Geopolitics", "#DefenceNews", "#WorldAffairs", "#IndiaNews"])
            if any(k in content_lower for k in ["crypto", "blockchain", "bitcoin", "btc", "web3", "defi", "cbdc", "ethereum", "ledger"]):
                niche_hashtags.extend(["#Crypto", "#Blockchain", "#Web3", "#CyberSecurity", "#FinTech"])
            if any(k in content_lower for k in ["bgmi", "pubg", "jonathan", "mortal", "scout", "dynamo", "clutch", "shayari"]):
                niche_hashtags.extend(["#BGMI", "#BGMIShorts", "#GamingShorts"])
            if any(k in content_lower for k in ["gta", "gta 6", "rockstar", "game", "gaming", "vice city", "unreal"]):
                niche_hashtags.extend(["#GTA6", "#UnrealEngine5", "#GamingShorts", "#NextGenGaming"])
            if any(k in content_lower for k in ["ai", "artificial intelligence", "robot", "robotics", "tech", "coding", "neuralink", "agi", "deepseek", "drone", "prosthetic"]):
                niche_hashtags.extend(["#AI", "#ArtificialIntelligence", "#FutureTech", "#Robotics", "#TechNews"])
            if any(k in content_lower for k in ["isro", "space", "nasa", "black hole", "universe", "moon", "quantum", "multiverse", "physics", "webb"]):
                niche_hashtags.extend(["#Space", "#ISRO", "#QuantumPhysics", "#ScienceFacts", "#Universe"])
            if is_hindi:
                niche_hashtags.extend(["#Hindi", "#ShortsHindi", "#HindiFacts"])

            # Clean and combine niche hashtags first + AI hashtags + core Shorts tags (cap at 10)
            all_raw = niche_hashtags + [h if h.startswith("#") else f"#{h}" for h in ai_hashtags] + core_viral_hashtags
            clean_hashtags = []
            seen = set()
            for h in all_raw:
                formatted = "#" + h.lstrip("#").replace(" ", "")
                if formatted.lower() not in seen and len(formatted) > 2:
                    seen.add(formatted.lower())
                    clean_hashtags.append(formatted)

            # Blend niche tags + live YouTube trending searches first
            combined_tags = list(dict.fromkeys(
                [h.lstrip("#") for h in niche_hashtags]
                + tags
                + live_trending_searches
                + ["Shorts", "YouTube Shorts"]
            ))[:20]
            
            # High-CTR curiosity title without repetitive cookie-cutter emoji spam
            if is_short:
                title_base = title.replace("#Shorts", "").replace("#shorts", "").replace("#Viral", "").strip()
                if len(title_base) > 68:
                    title_base = title_base[:65] + "..."
                hook_emojis = ["🤯", "🚨", "⚡", "🚀", "👀"]
                has_emoji = any(e in title_base for e in hook_emojis + ["😱", "🔥"])
                chosen_emoji = "" if has_emoji else f" {hook_emojis[clip_index % len(hook_emojis)]}"
                final_title = f"{title_base}{chosen_emoji} #Shorts"
            else:
                final_title = f"{title[:78]} | Full Episode"

            full_desc = (
                f"{desc_text}\n\n"
                f"🔥 QUESTION FOR YOU:\n"
                f"{debate_q}\n"
                f"Drop your answer in the comments below! 👇\n\n"
                f"🔍 Topics Covered: {', '.join(live_trending_searches[:4])}\n\n"
                f"🚨 Subscribe to @ByteWaveDaily for daily AI, Quantum, Space & Geopolitics Shorts! 🚀\n"
                f"📺 Channel: https://www.youtube.com/@ByteWaveDaily\n"
                f"🌐 Website Hub & Top Shorts: https://nilanjan-guha.github.io/AI-Youtube-Shorts-Generator/\n\n"
                f"{' '.join(clean_hashtags[:10])}"
            )
            return {
                "title": final_title[:95],
                "tags": combined_tags,
                "description": full_desc,
                "debate_question": debate_q,
            }
        except Exception as e:
            print(f" -> [SEO Engine] AI metadata note: {e}")

    # Dynamic fallback: Extract meaningful keywords directly from content
    words = [w.strip(" ,.-!?|()[]{}#\"':;") for w in content_text.split() if len(w) > 3]
    stopwords = {"this", "that", "with", "from", "have", "what", "when", "where", "your", "they", "will", "about", "there", "their", "video", "shorts"}
    meaningful = [w for w in words if w.lower() not in stopwords]
    unique_words = list(dict.fromkeys(meaningful))

    content_lower = (content_text + " " + original_title).lower()
    
    # Core viral hashtags for Shorts algorithm
    core_viral_hashtags = [
        "#Shorts", "#YouTubeShorts", "#Viral", "#ViralShorts",
        "#Trending", "#TrendingShorts", "#FYP", "#ForYou"
    ]
    
    # Niche hashtags
    niche_hashtags = []
    if any(k in content_lower for k in ["bgmi", "pubg", "jonathan", "mortal", "scout", "dynamo", "clutch", "shayari"]):
        niche_hashtags.extend(["#BGMI", "#BGMIShorts", "#BGMIShayari", "#JonathanGaming", "#Mortal", "#Scout", "#DynamoGaming", "#BGMIClutch", "#PUBGIndia"])
    if any(k in content_lower for k in ["gta", "gta 6", "rockstar", "game", "gaming", "vice city"]):
        niche_hashtags.extend(["#GTA6", "#GTA6Trailer", "#GTA6Gameplay", "#GamingShorts", "#RockstarGames", "#ViceCity"])
    if any(k in content_lower for k in ["ai", "artificial intelligence", "robot", "robotics", "tech", "coding"]):
        niche_hashtags.extend(["#AI", "#ArtificialIntelligence", "#TechShorts", "#FutureTech", "#HumanoidRobot", "#TechNews"])
    if any(k in content_lower for k in ["isro", "space", "nasa", "black hole", "universe", "moon"]):
        niche_hashtags.extend(["#Space", "#ISRO", "#NASA", "#BlackHole", "#Astronomy", "#ScienceFacts"])
    if is_hindi:
        niche_hashtags.extend(["#Hindi", "#ShortsHindi", "#HindiFacts", "#DesiTech"])

    # Fallback keyword hashtags
    keyword_hashtags = [f"#{w.capitalize()}" for w in unique_words[:8]]
    all_raw = core_viral_hashtags + niche_hashtags + keyword_hashtags
    clean_hashtags = []
    seen = set()
    for h in all_raw:
        formatted = "#" + h.lstrip("#").replace(" ", "")
        if formatted.lower() not in seen and len(formatted) > 2:
            seen.add(formatted.lower())
            clean_hashtags.append(formatted)

    dynamic_tags = list(dict.fromkeys(["Shorts", "Viral", "Trending", "YouTube Shorts"] + [w.capitalize() for w in unique_words[:10]] + live_trending_searches))[:18]

    clean_title = original_title.strip(" .?!-")
    if is_short:
        final_title = f"{clean_title[:70]} 🤯 #Shorts" if "#shorts" not in clean_title.lower() else clean_title[:85]
    else:
        final_title = f"{clean_title[:78]} | Full Episode"

    full_desc = (
        f"{original_title}\n\n"
        f"🚨 Subscribe to @ByteWaveDaily for daily AI, Quantum & Future Tech Shorts! 🚀\n"
        f"📺 Channel: https://www.youtube.com/@ByteWaveDaily\n"
        f"🌐 Website Hub & Top Shorts: https://nilanjan-guha.github.io/AI-Youtube-Shorts-Generator/\n"
        f"Drop your comments and perspective below 👇\n\n"
        f"{' '.join(clean_hashtags[:18])}"
    )

    return {
        "title": final_title,
        "tags": dynamic_tags[:18],
        "description": full_desc,
        "debate_question": "",
    }


def run_pipeline(
    search_topic: str,
    num_clips: int = 5,
    mode: str = "local",
    privacy_status: str = "private",
    min_duration: int = 300,
    max_duration: int = 1800,
    upload_delay_seconds: Optional[int] = None,
    max_daily_uploads: Optional[int] = None,
    schedule_spacing_hours: Optional[float] = None,
) -> Dict:
    print("=" * 70)
    print("      AUTONOMOUS YOUTUBE SHORTS GENERATOR & UPLOADER")
    print("=" * 70)

    eff_delay = _env_int("UPLOAD_DELAY_SECONDS", 120) if upload_delay_seconds is None else max(0, int(upload_delay_seconds))
    eff_max_daily = _env_int("MAX_DAILY_UPLOADS", 0) if max_daily_uploads is None else max(0, int(max_daily_uploads))
    eff_schedule_hrs = _env_float("SCHEDULE_SPACING_HOURS", 0.0) if schedule_spacing_hours is None else max(0.0, float(schedule_spacing_hours))
    enable_thumb = _env_bool("ENABLE_SHORTS_THUMBNAIL", False)
    enable_comment = _env_bool("ENABLE_AUTO_COMMENT", False)

    # Authenticate once up front so pre-flight checks & leftover uploads share the same client
    youtube = get_authenticated_service()

    # 0. Check and upload any pre-existing leftover shorts first, then delete them
    upload_and_clean_leftover_shorts(
        output_dir="output",
        privacy_status=privacy_status,
        youtube=youtube,
        upload_delay_seconds=eff_delay,
        max_daily_uploads=eff_max_daily,
        schedule_spacing_hours=eff_schedule_hrs,
    )

    # 0.5 Pre-flight quota & rolling-24h cap check BEFORE downloading/transcribing/rendering!
    effective_num_clips = num_clips
    if youtube:
        can_upload, status_msg, wait_s, remaining_slots = check_can_upload_before_cycle(
            youtube=youtube, max_daily_uploads=eff_max_daily
        )
        print(f"\n[Pre-Flight Quota Check] {status_msg}")
        if not can_upload:
            kind = "api_quota" if "api daily quota" in status_msg.lower() else "upload_limit"
            raise YouTubeLimitError(kind=kind, message=status_msg, wait_seconds=wait_s)
        if remaining_slots is not None and remaining_slots < effective_num_clips:
            print(
                f" -> Adjusting batch size from {effective_num_clips} to {remaining_slots} Short(s) "
                f"to match currently open rolling-24h slots (avoids wasted renders)."
            )
            effective_num_clips = max(1, remaining_slots)

    # 1. Search for up to 5 candidate videos so we can fallback cleanly if one fails
    videos = search_youtube_videos(search_topic, max_results=5, min_duration=min_duration, max_duration=max_duration)
    if not videos:
        msg = "No videos found in the requested duration range for this topic."
        print(f"[Error] {msg} Try broader search terms.")
        return {"success": False, "generated": 0, "uploaded": 0, "shorts": [], "error": msg}

    result = None
    chosen_video = None
    last_err = ""
    candidates = videos[:3]
    for cand_idx, cand in enumerate(candidates, 1):
        print(f"\n[Selected Video {cand_idx}/{len(candidates)}]: {cand['title']}")
        print(f"URL: {cand['url']} (Length: {cand['duration']//60}m {cand['duration']%60}s)")

        # 2. Generate Shorts
        print(f"\n[Processing] Extracting top {effective_num_clips} Shorts using mode='{mode}' at 1080p Full HD...")
        try:
            result = generate_shorts(
                youtube_url=cand["url"],
                num_clips=effective_num_clips,
                aspect_ratio="9:16",
                download_format="1080",
                mode=mode,
            )
            chosen_video = cand
            save_used_video_id(cand["id"])
            break
        except Exception as e:
            last_err = str(e)
            print(f"[Error] Candidate #{cand_idx} failed: {last_err}")
            if cand_idx < len(candidates):
                print(" -> Trying next candidate video...")

    if not result or not chosen_video:
        return {"success": False, "generated": 0, "uploaded": 0, "shorts": [], "error": last_err or "All candidates failed"}

    shorts = result.get("shorts", [])
    rendered_shorts = [s for s in shorts if s.get("clip_url") and os.path.exists(s.get("clip_url"))]
    source_video_path = result.get("source_video_url", "")
    transcript_lang = (result.get("transcript") or {}).get("language", "en")
    print(f"\n[Success] Generated {len(rendered_shorts)}/{len(shorts)} shorts! (detected language={transcript_lang})")

    if not rendered_shorts:
        cleanup_storage([source_video_path], shorts, thumbnails=[])
        return {"success": False, "generated": 0, "uploaded": 0, "shorts": shorts, "error": "Zero clips rendered successfully"}

    # Reclaim the 300MB+ source video immediately now that clips are rendered
    _delete_file_quiet(source_video_path, "source video")

    # 3. Prepare metadata & manifest BEFORE uploading so partial-cycle pauses never re-upload or lose metadata
    created_thumbnails: List[str] = []
    uploaded_count = 0

    if not youtube:
        print("\n[Saved Locally] YouTube OAuth ('client_secret.json') not configured — keeping rendered Shorts in 'output/'!")
        for idx, s in enumerate(rendered_shorts, 1):
            print(f" -> Short #{idx}: {s['clip_url']} | {s.get('title', '')}")
        # Only remove the bulky source video; keep the rendered Shorts for manual review/upload.
        if source_video_path and os.path.exists(source_video_path):
            try:
                os.remove(source_video_path)
                print(f" -> Removed source video to save disk space: {source_video_path}")
            except Exception:
                pass
        return {
            "success": True,
            "generated": len(rendered_shorts),
            "uploaded": 0,
            "shorts": rendered_shorts,
            "error": None,
        }

    else:
        seen_titles = _load_uploaded_titles(youtube)
        batch_seen_titles = set(seen_titles)
        output_dir = "output"
        prepared_queue: List[Dict] = []
        manifest: Dict[str, Dict] = {}

        for idx, short in enumerate(shorts, 1):
            clip_path = short.get("clip_url")
            if not clip_path or not os.path.exists(clip_path):
                print(f" -> Short #{idx} file not found on disk, skipping.")
                continue

            hook = (short.get("hook_sentence") or "").strip()
            clip_label = (short.get("title") or "").strip()
            raw_fallback_title = clip_label or hook or chosen_video["title"]
            base_title = f"{clip_label} - {hook}" if (clip_label and hook and clip_label != hook) else raw_fallback_title
            clip_lang = _detect_clip_language(f"{clip_label} {hook}", transcript_lang=transcript_lang)

            short_meta = generate_dynamic_metadata(
                content_text=f"Clip #{idx}: {hook}. Context: {base_title}. Source: {chosen_video['title']}",
                original_title=raw_fallback_title,
                is_short=True,
                clip_index=idx,
                seen_titles=batch_seen_titles,
            )

            # Hard duplicate/generic title guard: never waste an upload slot on a duplicate!
            if _is_generic_or_duplicate_title(short_meta["title"], batch_seen_titles):
                if hook and not _is_generic_or_duplicate_title(hook, batch_seen_titles):
                    emoji_pool = ["🤯", "🚨", "⚡", "🚀", "👀"]
                    short_meta["title"] = f"{hook[:68].strip()} {emoji_pool[idx % len(emoji_pool)]} #Shorts"
                else:
                    print(f"\n[Title Guard] REJECTED Short #{idx} — generic or duplicate title: '{short_meta['title']}'. Deleting clip.")
                    _delete_file_quiet(clip_path, "rejected duplicate clip")
                    continue
            batch_seen_titles.add(_normalize_title(short_meta["title"]))

            short_thumb_path = ""
            if enable_thumb:
                short_thumb_path = os.path.join(output_dir, f"thumb_short_{idx:02d}.jpg")
                generate_video_thumbnail(clip_path, short_meta["title"], short_thumb_path)
                if os.path.exists(short_thumb_path):
                    created_thumbnails.append(short_thumb_path)
                else:
                    short_thumb_path = ""

            entry = {
                "idx": idx,
                "clip_path": clip_path,
                "thumb_path": short_thumb_path,
                "title": short_meta["title"],
                "description": short_meta["description"],
                "tags": short_meta["tags"],
                "debate_question": short_meta.get("debate_question", ""),
                "language": clip_lang,
            }
            prepared_queue.append(entry)
            manifest[os.path.basename(clip_path)] = {
                "title": entry["title"],
                "description": entry["description"],
                "tags": entry["tags"],
                "debate_question": entry["debate_question"],
                "language": entry["language"],
                "thumb_path": entry["thumb_path"],
            }

        _save_pending_manifest(output_dir, manifest)

        # Upload prepared Shorts with anti-spam pacing & immediate per-clip deletion
        uploaded_count = 0
        for pos, item in enumerate(prepared_queue, 1):
            clip_path = item["clip_path"]
            short_thumb_path = item["thumb_path"]
            clip_lang = item["language"]

            # Re-check local daily/rolling cap before each upload
            can_next, next_msg, next_wait, _ = check_can_upload_before_cycle(
                youtube=None, max_daily_uploads=eff_max_daily, sync_if_stale=False
            )
            if not can_next:
                kind = "api_quota" if "api daily quota" in next_msg.lower() else "upload_limit"
                raise YouTubeLimitError(kind=kind, message=next_msg, wait_seconds=next_wait)

            _pace_before_next_upload(eff_delay, uploaded_count, pos, len(prepared_queue))
            publish_at = _compute_publish_at(uploaded_count, eff_schedule_hrs)
            sched_note = f", scheduled={publish_at}" if publish_at else ""

            print(f"\n[Upload] Uploading Short #{pos}/{len(prepared_queue)} (lang={clip_lang}{sched_note}) to YouTube: '{item['title']}'...")
            try:
                video_id = upload_video(
                    youtube,
                    file_path=clip_path,
                    title=item["title"],
                    description=item["description"],
                    tags=item["tags"],
                    privacy_status=privacy_status,
                    language=clip_lang,
                    publish_at=publish_at,
                )
                uploaded_count += 1
                record_upload_success()
                _save_uploaded_title(item["title"], seen_titles)
                print(f" -> Upload complete! Video URL: https://youtube.com/shorts/{video_id}")

                # IMMEDIATELY delete uploaded clip & remove from pending manifest BEFORE post-upload extras
                # so if a subsequent clip hits uploadLimitExceeded, this clip is NEVER re-uploaded!
                _delete_file_quiet(clip_path, "uploaded short")
                _remove_from_manifest(output_dir, clip_path)

                # Auto-publish SEO article on Dev.to with embedded Short
                try:
                    publish_short_to_devto(
                        video_id=video_id,
                        title=item["title"],
                        description=item["description"],
                        tags=item["tags"],
                    )
                except Exception:
                    pass

                # Optional custom thumbnail (disabled by default for Shorts to save 50 quota units/video)
                if enable_thumb and short_thumb_path and os.path.exists(short_thumb_path):
                    set_thumbnail(youtube, video_id, short_thumb_path)
                _delete_file_quiet(short_thumb_path, "thumbnail")

                # Optional unique engagement comment (disabled by default to save 50 units & avoid spam signals)
                if enable_comment:
                    comment_text = generate_engagement_comment(
                        item["title"], is_short=True, debate_question=item.get("debate_question")
                    )
                    post_pinned_comment(youtube, video_id, comment_text, is_short=True)
            except YouTubeLimitError:
                raise
            except Exception as e:
                err_str = str(e)
                print(f" -> Upload failed: {err_str}")
                if classify_youtube_error(err_str):
                    _raise_youtube_limit_error(youtube, err_str, context=f"Short #{pos}")

    # 4. Cleanup all remaining temporary files from disk
    cleanup_storage([source_video_path], shorts, thumbnails=created_thumbnails)
    print("\n[All Done] Pipeline cycle successfully finished!")
    return {
        "success": True,
        "generated": len(rendered_shorts),
        "uploaded": uploaded_count,
        "shorts": rendered_shorts,
        "error": None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Autonomous YouTube Shorts Bot")
    parser.add_argument("--query", type=str, default="productivity podcast", help="Search topic to find videos")
    parser.add_argument("--num-clips", type=int, default=3, help="Number of shorts to make per video (3-4)")
    parser.add_argument("--mode", choices=["local", "api"], default="local", help="local (Gemini/Whisper) or api (MuAPI)")
    parser.add_argument("--privacy", choices=["public", "unlisted", "private"], default="private", help="Upload visibility")
    parser.add_argument("--min-min", type=int, default=10, help="Min source video length in minutes (default: 10)")
    parser.add_argument("--max-min", type=int, default=15, help="Max source video length in minutes (default: 15)")
    parser.add_argument("--upload-delay", type=int, default=None, help="Seconds to wait between Shorts uploads (default: 120)")
    parser.add_argument("--max-daily", type=int, default=None, help="Optional max uploads per rolling 24h (default: 0 = auto)")
    parser.add_argument("--schedule-hours", type=float, default=None, help="Optional hours between YouTube publishAt slots (default: 0 = immediate)")

    args = parser.parse_args()

    run_pipeline(
        search_topic=args.query,
        num_clips=args.num_clips,
        mode=args.mode,
        privacy_status=args.privacy,
        min_duration=args.min_min * 60,
        max_duration=args.max_min * 60,
        upload_delay_seconds=args.upload_delay,
        max_daily_uploads=args.max_daily,
        schedule_spacing_hours=args.schedule_hours,
    )

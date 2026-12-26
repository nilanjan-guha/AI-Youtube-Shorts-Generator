"""Complete Autonomous YouTube Shorts Pipeline:
1. Search YouTube for videos matching a query/topic with 10-15 minute duration.
2. Download candidate video temporarily.
3. Generate top 3-4 vertical 9:16 Shorts (using Gemini/MuAPI + Whisper + FFmpeg).
4. Upload generated Shorts to your YouTube Channel.
5. Auto-delete all downloaded source videos and rendered clips to free up 100% memory/disk.
"""
import os
import sys
import shutil
import glob
import time
import argparse
from typing import List, Dict, Optional

# Ensure UTF-8 on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import yt_dlp
from shorts_generator import generate_shorts
from .youtube_uploader import get_authenticated_service, upload_video, set_thumbnail, post_pinned_comment, generate_engagement_comment
from .devto_promoter import publish_short_to_devto


HISTORY_FILE = os.path.join("data", "history.json") if os.path.exists("data") else "history.json"
UPLOADED_TITLES_FILE = os.path.join("data", "uploaded_titles.json") if os.path.exists("data") else "uploaded_titles.json"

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


def _load_uploaded_titles(youtube=None) -> set:
    """Load persisted normalized titles and merge recent titles from the live YouTube channel."""
    import json
    titles = set()
    if os.path.exists(UPLOADED_TITLES_FILE):
        try:
            with open(UPLOADED_TITLES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    titles.update(_normalize_title(x) for x in data if x)
        except Exception:
            pass
    if youtube:
        try:
            ch = youtube.channels().list(part="contentDetails", mine=True).execute()
            if ch.get("items"):
                up = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
                pl = youtube.playlistItems().list(playlistId=up, part="snippet", maxResults=50).execute()
                for item in pl.get("items", []):
                    norm = _normalize_title(item.get("snippet", {}).get("title", ""))
                    if norm:
                        titles.add(norm)
        except Exception as e:
            print(f"[Title Guard] Could not sync live channel titles: {e}")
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
    """Search YouTube and discover related recommended videos (4 to 35 mins) that haven't been used before.
    
    3-tier fallback system:
      1. Primary search for the exact query
      2. Broadened search with 'podcast hindi' appended
      3. Guaranteed fallback from a curated list of always-available channels
    """
    print(f"\n[Search] Searching YouTube & related recommendations for '{query}' ({min_duration//60}-{max_duration//60} mins)...")
    used_ids = get_used_video_ids()
    
    js_runtimes = {}
    for rt in ("node", "deno", "bun", "quickjs"):
        if shutil.which(rt):
            js_runtimes[rt] = {}

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "js_runtimes": js_runtimes,
    }
    
    found_videos = []
    try:
        import urllib.parse
        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp=CAI%253D"
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            # Use YouTube's 'Sort by: Upload date' (sp=CAI%3D) to fetch the LATEST uploaded videos first
            result = ydl.extract_info(search_url, download=False)
            entries = result.get("entries", []) if result else []
            
            for entry in entries:
                vid = entry.get("id")
                if not vid or vid in used_ids:
                    continue
                
                # In extract_flat mode, duration and view_count are already extracted instantly!
                duration = entry.get("duration")
                view_count = int(entry.get("view_count") or 0)
                title = entry.get("title") or "Viral Video"
                upload_date = entry.get("upload_date") or ""
                
                # If flat extract didn't get duration, fetch with flat detail
                if not duration:
                    try:
                        detail = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
                        duration = detail.get("duration")
                        view_count = int(detail.get("view_count") or view_count)
                        title = detail.get("title") or title
                        upload_date = detail.get("upload_date") or upload_date
                    except Exception:
                        continue
                
                if duration and min_duration <= duration <= max_duration:
                    date_label = f" | {upload_date}" if upload_date else ""
                    print(f" -> Found latest match: [{duration//60}m {duration%60}s | {view_count:,} views{date_label}] {title[:55]}...")
                    found_videos.append({
                        "id": vid,
                        "title": title,
                        "duration": duration,
                        "view_count": view_count,
                        "upload_date": upload_date,
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    })
                    if len(found_videos) >= max_results * 2:
                        break
    except Exception as e:
        print(f" -> Search error: {e}")

    # TIER 2: Broaden the query with 'podcast hindi'
    if not found_videos and _depth == 0 and "podcast" not in query.lower():
        print(f" -> No results for '{query}'. Tier 2: broadening search...")
        return search_youtube_videos(f"{query} podcast hindi", max_results=max_results,
                                      min_duration=min_duration, max_duration=max_duration, _depth=1)

    # TIER 3: Guaranteed fallback — pick a random query from curated always-popular channels
    if not found_videos and _depth <= 1:
        import random
        fallback_q = random.choice(_FALLBACK_QUERIES)
        print(f" -> Tier 3 guaranteed fallback: '{fallback_q}'")
        return search_youtube_videos(fallback_q, max_results=max_results,
                                      min_duration=min_duration, max_duration=max_duration, _depth=2)
                    
    # Keep the latest videos first (ytsearchdate order), using upload_date and view_count as tiebreakers
    found_videos.sort(key=lambda x: (x.get("upload_date", ""), x.get("view_count", 0)), reverse=True)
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
        for pattern in ["subclip_*.mp4", "source_*.*", "clip_*.mp4", "short_*.mp4", "thumb_short_*.jpg"]:
            for f in glob.glob(os.path.join(output_dir, pattern)):
                try:
                    os.remove(f)
                    print(f" -> Cleaned temporary artifact: {f}")
                except Exception:
                    pass
    print("[Cleanup] Done. All video storage reclaimed.")


def upload_and_clean_leftover_shorts(output_dir: str = "output", privacy_status: str = "public"):
    """Check if any pre-existing short_*.mp4 files are inside output_dir before starting a new run.
    If found:
      1. Authenticate with YouTube
      2. Upload each leftover Short
      3. Set custom thumbnail and post pinned comment if present
      4. Delete the uploaded shorts and thumbnails immediately from disk
    """
    if not os.path.exists(output_dir):
        return

    leftover_shorts = sorted(glob.glob(os.path.join(output_dir, "short_*.mp4")))
    # Exclude any intermediate ffmpeg temporary files
    leftover_shorts = [f for f in leftover_shorts if not f.endswith(".silent.mp4") and not f.endswith(".cut.mp4")]

    if not leftover_shorts:
        return

    print("\n" + "=" * 70)
    print(f"📦 [Leftover Shorts Detected] Found {len(leftover_shorts)} existing short(s) in '{output_dir}/'")
    print("Uploading leftover shorts to YouTube first before generating new ones...")
    print("=" * 70)

    youtube = get_authenticated_service()
    if not youtube:
        print("[Saved Locally] YouTube OAuth not available — keeping existing leftover Short(s) in 'output/'.")
        return

    seen_titles = _load_uploaded_titles(youtube)
    srt_files = sorted(glob.glob(os.path.join(output_dir, "source_*.srt")))
    srt_context = ""
    if srt_files:
        try:
            with open(srt_files[0], "r", encoding="utf-8", errors="ignore") as f:
                srt_context = f.read(1200)
        except Exception:
            srt_context = ""

    for idx, clip_path in enumerate(leftover_shorts, 1):
        if not os.path.exists(clip_path) or os.path.getsize(clip_path) == 0:
            try:
                if os.path.exists(clip_path):
                    os.remove(clip_path)
            except Exception:
                pass
            continue

        filename = os.path.basename(clip_path)
        num_str = "".join([c for c in filename if c.isdigit()]) or f"{idx:02d}"
        thumb_candidate = os.path.join(output_dir, f"thumb_short_{num_str}.jpg")

        # Require real context from SRT if available; never invent a generic hardcoded title
        leftover_ctx = srt_context.strip() if srt_context.strip() else ""
        if not leftover_ctx:
            print(f" -> [Leftover Skip] '{filename}' has no transcript metadata; skipping to avoid generic duplicate title.")
            try:
                os.remove(clip_path)
            except Exception:
                pass
            continue

        meta = generate_dynamic_metadata(
            content_text=f"Clip {num_str} excerpt: {leftover_ctx[:500]}",
            original_title=leftover_ctx[:65],
            is_short=True,
            clip_index=idx,
            seen_titles=seen_titles,
        )

        if _is_generic_or_duplicate_title(meta["title"], seen_titles):
            print(f" -> [Title Guard] Rejected generic/duplicate leftover title: '{meta['title']}'. Removing '{filename}'.")
            try:
                os.remove(clip_path)
            except Exception:
                pass
            continue

        clip_lang = _detect_clip_language(leftover_ctx + " " + meta["title"])
        print(f"\n[Upload Leftover] Uploading {filename} (#{idx}/{len(leftover_shorts)}, lang={clip_lang}) to YouTube: '{meta['title']}'...")
        try:
            video_id = upload_video(
                youtube,
                file_path=clip_path,
                title=meta["title"],
                description=meta["description"],
                tags=meta["tags"],
                privacy_status=privacy_status,
                language=clip_lang,
            )
            _save_uploaded_title(meta["title"], seen_titles)
            print(f" -> Upload complete! Video URL: https://youtube.com/shorts/{video_id}")

            if os.path.exists(thumb_candidate):
                set_thumbnail(youtube, video_id, thumb_candidate)
                try:
                    os.remove(thumb_candidate)
                    print(f" -> Cleaned thumbnail: {thumb_candidate}")
                except Exception:
                    pass

            comment_text = generate_engagement_comment(meta["title"], is_short=True)
            post_pinned_comment(youtube, video_id, comment_text, is_short=True)

            # Delete the short immediately after successful upload
            os.remove(clip_path)
            print(f" -> Cleaned uploaded short: {clip_path}")
        except Exception as e:
            err_str = str(e)
            print(f" -> Leftover upload error: {err_str}")
            if "quotaExceeded" in err_str or "rateLimitExceeded" in err_str or "uploadLimitExceeded" in err_str:
                print("\n[Quota Alert] Daily YouTube upload quota reached during leftover upload.")
                raise RuntimeError("YouTube upload quota exceeded for today.")
            # If corrupted or failed non-quota, remove to unblock pipeline
            try:
                os.remove(clip_path)
                print(f" -> Removed un-uploadable clip: {clip_path}")
            except Exception:
                pass

    # Clean any remaining leftover junk artifacts before starting fresh
    for pattern in ["subclip_*.mp4", "source_*.*", "clip_*.mp4", "short_*.mp4", "thumb_short_*.jpg"]:
        for f in glob.glob(os.path.join(output_dir, pattern)):
            try:
                os.remove(f)
                print(f" -> Purged stale artifact: {f}")
            except Exception:
                pass

    print("[Leftover Cleanup] All existing shorts uploaded and cleared. Ready for fresh generation!\n")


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
    }


def run_pipeline(
    search_topic: str,
    num_clips: int = 5,
    mode: str = "local",
    privacy_status: str = "private",
    min_duration: int = 300,
    max_duration: int = 1800
) -> Dict:
    print("=" * 70)
    print("      AUTONOMOUS YOUTUBE SHORTS GENERATOR & UPLOADER")
    print("=" * 70)

    # 0. Check and upload any pre-existing leftover shorts first, then delete them
    upload_and_clean_leftover_shorts(output_dir="output", privacy_status=privacy_status)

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
        print(f"\n[Processing] Extracting top {num_clips} Shorts using mode='{mode}' at 1080p Full HD...")
        try:
            result = generate_shorts(
                youtube_url=cand["url"],
                num_clips=num_clips,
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

    # 3. Authenticate & Upload
    print("\n[Upload] Connecting to YouTube Channel...")
    youtube = get_authenticated_service()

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
        # Full long video upload DISABLED to prevent copyright strikes!
        # ONLY 100% transformational 9:16 vertical Shorts are uploaded.

        # Upload all Vertical Shorts only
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
            
            # Generate 100% dynamic viral title, tags, hashtags tailored to this exact short's content
            short_meta = generate_dynamic_metadata(
                content_text=f"Clip #{idx}: {hook}. Context: {base_title}. Source: {chosen_video['title']}",
                original_title=raw_fallback_title,
                is_short=True,
                clip_index=idx,
                seen_titles=seen_titles,
            )

            # Hard duplicate/generic title guard: never waste an upload slot on a duplicate!
            if _is_generic_or_duplicate_title(short_meta["title"], seen_titles):
                # One safe retry using hook_sentence directly before rejecting
                if hook and not _is_generic_or_duplicate_title(hook, seen_titles):
                    emoji_pool = ["🤯", "🚨", "⚡", "🚀", "👀"]
                    short_meta["title"] = f"{hook[:68].strip()} {emoji_pool[idx % len(emoji_pool)]} #Shorts"
                else:
                    print(f"\n[Title Guard] REJECTED Short #{idx} — generic or duplicate title: '{short_meta['title']}'. Skipping upload.")
                    continue

            # Generate individual thumbnail for this short
            short_thumb_path = os.path.join("output", f"thumb_short_{idx:02d}.jpg")
            generate_video_thumbnail(clip_path, short_meta["title"], short_thumb_path)
            if os.path.exists(short_thumb_path):
                created_thumbnails.append(short_thumb_path)

            print(f"\n[Upload] Uploading Short #{idx} (lang={clip_lang}) to YouTube: '{short_meta['title']}'...")
            try:
                video_id = upload_video(
                    youtube,
                    file_path=clip_path,
                    title=short_meta["title"],
                    description=short_meta["description"],
                    tags=short_meta["tags"],
                    privacy_status=privacy_status,
                    language=clip_lang,
                )
                _save_uploaded_title(short_meta["title"], seen_titles)
                uploaded_count += 1
                print(f" -> Upload complete! Video URL: https://youtube.com/shorts/{video_id}")
                
                # Auto-publish SEO article on Dev.to with embedded Short
                try:
                    publish_short_to_devto(
                        video_id=video_id,
                        title=short_meta["title"],
                        description=short_meta["description"],
                        tags=short_meta["tags"],
                    )
                except Exception:
                    pass
                
                # Apply custom thumbnail
                if os.path.exists(short_thumb_path):
                    set_thumbnail(youtube, video_id, short_thumb_path)
                
                # Post auto-pinned engagement comment for subscriber conversion
                comment_text = generate_engagement_comment(short_meta["title"], is_short=True)
                post_pinned_comment(youtube, video_id, comment_text, is_short=True)
            except Exception as e:
                err_str = str(e)
                print(f" -> Upload failed: {err_str}")
                if "uploadLimitExceeded" in err_str:
                    print("\n[Upload Limit Alert] YouTube rolling 24h channel upload limit reached. Stopping further uploads until window resets.")
                    raise RuntimeError("YouTube uploadLimitExceeded (rolling 24h channel cap) reached.")
                if "quotaExceeded" in err_str or "rateLimitExceeded" in err_str:
                    print("\n[Quota Alert] YouTube Data API daily quota reached. Further uploads paused until daily quota reset.")
                    raise RuntimeError("YouTube upload quota exceeded for today.")

    # 4. Cleanup all files from disk (videos, clips, and generated thumbnails)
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

    args = parser.parse_args()

    run_pipeline(
        search_topic=args.query,
        num_clips=args.num_clips,
        mode=args.mode,
        privacy_status=args.privacy,
        min_duration=args.min_min * 60,
        max_duration=args.max_min * 60,
    )

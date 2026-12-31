---
name: youtube-shorts-generator
description: Generate viral 9:16 YouTube Shorts, TikTok, and Instagram Reels from any YouTube URL, local video, or automated topic search — with optional YouTube auto-upload, zero-API search, and rolling-24h quota protection. Supports free local mode (yt-dlp + faster-whisper + Gemini/OpenAI + OpenCV/FFmpeg animated captions) and fast cloud API mode (MuAPI).
---

# AI YouTube Shorts Generator (Creator Edition)

End-to-end AI clipping & autonomous Shorts publishing pipeline. Turns any long-form YouTube video or local MP4 into ranked, viral-ready 9:16 vertical Shorts — complete with virality scores (0–100), opening hooks, face-tracked cropping, animated captions, and optional quota-safe YouTube publishing.

## When to use this skill

- "Make YouTube Shorts / TikTok / Reels from this video or URL"
- "Find the best viral moments in this podcast and crop to 9:16"
- "Run the autonomous Shorts generator on a topic or schedule"
- "Check my YouTube upload quota or set up a new creator channel profile"

If the user only wants plain text transcription or static thumbnails — use a simpler tool.

## Two Execution Modes (Bring Your Own Keys)

| Mode | Stack | Keys Needed | Cost |
|---|---|---|---|
| **Local (default)** | `yt-dlp` + `faster-whisper` + Gemini or OpenAI + `ffmpeg` + OpenCV | `GEMINI_API_KEY` (or `OPENAI_API_KEY`) + `ffmpeg` | Free / pennies per video |
| **Cloud API (`--mode api`)** | MuAPI (`/youtube-download`, `/openai-whisper`, `gpt-5-mini`, `/autocrop`) | `MUAPI_API_KEY` | Pay-per-call |

## First-Time Creator Setup (BYOK — 100% Local & Private)

Every creator brings their own `.env` keys and optional YouTube OAuth file (`config/client_secret.json`). No credentials or channel data are shared with third parties.

```bash
pip install -r requirements-local.txt
python setup_wizard.py          # Configure brand, channel handle, niche & API keys
python setup_wizard.py --doctor # Verify Python, FFmpeg, packages & keys
```

## Core Commands

### 1. Clip a specific YouTube URL or local MP4
```bash
python main.py "https://www.youtube.com/watch?v=VIDEO_ID" \
    --mode local \
    --num-clips 5 \
    --aspect-ratio 9:16 \
    --output-json result.json
```
Also accepts local paths (`/path/to/video.mp4` or `file:///...`) and `--mode api`.

### 2. Autonomous Viral Topic Mode (single run)
Omit the URL to automatically discover a trending 5–30 min video via the **zero-API search engine** (0 YouTube Data API units), render Shorts, and upload them to the creator's configured channel (or save locally in `output/` if OAuth is not configured):
```bash
python main.py --num-clips 5 --privacy public --upload-delay 180
```

### 3. Continuous 24/7 Autopilot with Rolling-24h Quota & Anti-Spam Pacing
```bash
# Check live 24h upload window & quota status (0 YouTube API units)
python daily_runner.py --status

# Run paced continuous autopilot (recommended)
python daily_runner.py --count 5 --upload-delay 180 --cooldown 600

# Or schedule Shorts 2 hours apart via YouTube Studio native publishAt
python daily_runner.py --count 5 --upload-delay 180 --schedule-hours 2
```

## Built-In Creator Safeguards

- **Uploads-Only YouTube API Mode (`YOUTUBE_API_UPLOADS_ONLY=true`)**: Search, channel scanning, title deduplication, and 24-hour upload tracking use zero-quota public YouTube RSS + `yt-dlp` + local caches so **100% of YouTube Data API quota is reserved for `videos.insert`**.
- **Rolling-24h & Pacific-Midnight Smart Sleep**: Separates `uploadLimitExceeded` (per-channel rolling 24h cap) from `quotaExceeded` (Google Cloud midnight PT reset), runs pre-flight checks before downloading/rendering, and sleeps until the exact next slot instead of spamming retries.
- **Manifest-Backed Partial Cleanup**: Deletes each clip immediately upon successful upload so paused cycles never re-upload duplicates.
- **White-Label Branding**: Channel name, handle, CTA links, niche, and category are configured in `.env` via `pipeline/creator_config.py`.

## Python Library API

```python
from shorts_generator import generate_shorts

result = generate_shorts(
    "https://www.youtube.com/watch?v=VIDEO_ID",
    num_clips=5,
    aspect_ratio="9:16",
    mode="local",
)
for short in result["shorts"]:
    print(short["score"], short["title"], short["clip_url"])
```

## Output Schema

```json
{
  "mode": "local",
  "source_video_url": "output/source_VIDEO_ID.mp4",
  "transcript": { "duration": 1873.4, "segments": [] },
  "highlights": [],
  "shorts": [
    {
      "title": "Specific, hook-driven clip title",
      "start_time": 124.3,
      "end_time": 164.8,
      "score": 92,
      "hook_sentence": "Opening hook line",
      "virality_reason": "Why viewers stop scrolling",
      "clip_url": "output/short_01.mp4"
    }
  ]
}
```

## Safety, Copyright & Transparency

- **Responsible Use:** Use this skill on your own long-form videos, local MP4s, or Creative Commons / properly licensed content (set `SEARCH_CREATIVE_COMMONS_ONLY=true` in `.env` for Creative Commons topic search). Does not perform deepfakes or voice/face cloning.
- **Local-Only Privacy:** Sends data only to the services the user explicitly configures keys for (Gemini/OpenAI/MuAPI, optional YouTube Data API). Never transmits user data to third-party trackers.
- **Sandboxed Cleanup:** Temporary media cleanup is strictly restricted to `output/` and can be disabled with `AUTO_CLEANUP_AFTER_UPLOAD=false`.
- **Open-Source Attribution:** Licensed under MIT; all open-source components and licenses are listed in `LICENSE` and `THIRD_PARTY_LICENSES.md`.

## Failure Modes to Surface Clearly

- **Missing keys or FFmpeg**: Run `python setup_wizard.py --doctor` and ask the user to configure the missing dependency or key; never fabricate keys.
- **Whisper produced no segments**: Retry with `--language <code>` (e.g., `en`, `hi`).
- **`uploadLimitExceeded` (10/day channel cap)**: Explain that this is YouTube's per-channel Feature Eligibility limit (unlock **Advanced features** in YouTube Studio → Settings → Channel → Feature eligibility).

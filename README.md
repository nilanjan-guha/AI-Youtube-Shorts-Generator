# AI YouTube Shorts Generator (Creator & Autopilot Edition)

**Turn any long-form YouTube video or local MP4 into ranked, viral-ready 9:16 Shorts, Reels, and TikTok clips — with zero monthly subscriptions, zero watermarks, white-label creator branding, and quota-safe YouTube publishing.**

Works as:
1. **Single-Video AI Clipper** (`main.py`) — drop in a YouTube URL or local MP4 and get ranked vertical clips with animated captions, scores, and hooks.
2. **24/7 Autonomous Shorts Autopilot** (`daily_runner.py`) — discovers trending niche videos using **0 YouTube Data API units**, clips the best moments, generates high-CTR titles/tags/descriptions, and uploads with anti-spam pacing or native YouTube Studio scheduling (`publishAt`).
3. **Agent Skill** (`SKILL.md`) — plug directly into AI agent workflows (Claude Code, Antigravity, Codex, TubeMarket).
4. **Multi-Platform Promoter & Growth Studio** (`promote.py`, `tools/channel_dashboard_gui.py`) — cross-post to Dev.to, Telegram, and Pinterest and track YPP monetization progress.

---

## Key Features

- **Two Engines — Free Local (`--mode local`) or Fast Cloud API (`--mode api`):**
  - **Local Mode (default):** `yt-dlp` + `faster-whisper` (CPU/CUDA) + Gemini or OpenAI highlight ranking + OpenCV face-tracking & FFmpeg 9:16 vertical render with animated subtitles.
  - **API Mode:** MuAPI handles download, Whisper transcription, highlight ranking, and vertical auto-crop.
- **Virality-Aware Highlight Ranking:** Evaluates clips on 8 signals (hooks, emotional peaks, opinion bombs, revelations, conflict, quotable lines, story peaks, practical value), chunks long videos (>30 min), and collapses overlapping candidates.
- **100% White-Label & Bring-Your-Own-Keys (BYOK):** Every creator configures their own channel name, handle, website, niche, and API keys via `python setup_wizard.py` (saved locally in `.env` — never hardcoded).
- **Uploads-Only YouTube API Protection (`YOUTUBE_API_UPLOADS_ONLY=true`):**
  - Search, channel scanning, title deduplication, and 24-hour upload tracking run on **0 YouTube Data API units** (YouTube public Atom RSS + filtered `yt-dlp` + local caches).
  - **100% of your YouTube Data API quota is preserved for `videos.insert` uploads.**
- **Rolling-24h Cap & Anti-Spam Pacing:**
  - Distinguishes YouTube's per-channel rolling 24h limit (`uploadLimitExceeded`) from Google Cloud daily quota (`quotaExceeded`, midnight Pacific Time).
  - Pre-flight check prevents wasted downloads/renders when capped, deletes each Short immediately after upload (zero duplicate re-uploads), and supports native YouTube Studio scheduling (`--schedule-hours`).

---

## Quick Start (2 Minutes)

> New here? See the step-by-step **[QUICKSTART.md](QUICKSTART.md)** (Windows, macOS & Linux install, niche presets, YouTube OAuth walkthrough, and troubleshooting).

### 1. Prerequisites
- **Python 3.10+**
- **FFmpeg** on your system `PATH` (for `--mode local`)
- At least one API key: **Gemini** (free tier available at [Google AI Studio](https://aistudio.google.com/apikey)), **OpenAI**, or **MuAPI**

### 2. Install
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements-local.txt
```

### 3. Run the Interactive Creator Setup Wizard
```bash
python setup_wizard.py
python setup_wizard.py --doctor
```
*(Or copy `.env.example` to `.env` and fill in your values manually.)*

---

## Usage

### Clip a Specific YouTube Video or Local File
```bash
# Local mode (offline transcription + FFmpeg/OpenCV + Gemini/OpenAI)
python main.py "https://www.youtube.com/watch?v=VIDEO_ID" --mode local --num-clips 5 --aspect-ratio 9:16

# Local MP4 file
python main.py "/path/to/podcast.mp4" --mode local --num-clips 5 --output-json result.json

# Cloud API mode (MuAPI)
python main.py "https://www.youtube.com/watch?v=VIDEO_ID" --mode api --num-clips 3
```

### Autonomous Topic Mode & 24/7 Autopilot
```bash
# Check rolling-24h uploads & quota status (0 YouTube API units)
python daily_runner.py --status

# Run paced 24/7 autopilot (1 Short every 3 min, 10 min between cycles)
python daily_runner.py --count 5 --upload-delay 180 --cooldown 600

# Schedule Shorts 2 hours apart via YouTube Studio native publishAt
python daily_runner.py --count 5 --upload-delay 180 --cooldown 600 --schedule-hours 2
```

### Optional: Enable YouTube Auto-Upload (Your Own OAuth App)
1. Go to [Google Cloud Console](https://console.cloud.google.com/) → create a project → enable **YouTube Data API v3**.
2. Create an **OAuth 2.0 Client ID (Desktop app)** and download the JSON file.
3. Save it locally as `config/client_secret.json` (never commit this file).
4. On your first upload, a browser window opens once to authorize **your** YouTube channel and saves `config/token.json` locally.

> **Tip:** To upload more than 10 Shorts/day, ensure **Advanced features** is enabled in [YouTube Studio](https://studio.youtube.com) → **Settings → Channel → Feature eligibility**.

### Optional: Multi-Platform Promoter & Analytics Dashboard
```bash
# Cross-promote Shorts to Dev.to / Telegram / Pinterest (0 YouTube API units)
python promote.py

# Launch Desktop Analytics & YPP Monetization Studio
python tools/channel_dashboard_gui.py
```

---

## Packaging a Clean Buyer / Marketplace Release

To export a security-audited, zero-secret release ZIP (both a Full Creator Release and a TubeMarket Skill Bundle) with zero personal credentials or runtime history:

```bash
python tools/package_release.py
```

Outputs in `dist/`:
- `dist/AI-Youtube-Shorts-Generator-creator-release.zip`
- `dist/youtube-shorts-generator-skill.zip`

Every file in both archives is automatically scanned for leaked API keys, OAuth tokens, sessions, and personal data before the archive is finalized.

---

## Project Structure

```
AI-Youtube-Shorts-Generator/
├── setup_wizard.py               Interactive creator onboarding wizard & --doctor check
├── main.py                       CLI entry point (single video or autonomous topic)
├── daily_runner.py               24/7 paced autopilot with rolling-24h smart sleep
├── promote.py                    Multi-platform promoter (Dev.to, Telegram, Pinterest)
├── .env.example                  Full white-label configuration template
├── requirements.txt              Core API-mode dependencies
├── requirements-local.txt        Full local-mode, YouTube OAuth & promoter dependencies
├── shorts_generator/             Core clipping engine (API & local backends)
├── pipeline/
│   ├── creator_config.py         Centralized white-label branding & niche loader
│   ├── humanizer.py              Natural style variation, organic pacing & outbound redaction
│   ├── quota_manager.py          Rolling-24h cap & Pacific-midnight quota manager
│   ├── youtube_public.py         Zero-API enhanced search + public YouTube RSS scanner
│   ├── youtube_uploader.py       YouTube Data API v3 uploader with publishAt scheduling
│   ├── auto_pilot.py             End-to-end search, metadata, manifest & upload pipeline
│   ├── channel_scanner.py        Zero-API channel winner & viral pattern analyzer
│   └── promoters/                Optional Dev.to, Telegram, Pinterest & site exporter
│       ├── devto.py
│       ├── telegram.py
│       ├── telegram_client.py
│       ├── pinterest.py
│       └── site_exporter.py
├── tools/
│   ├── package_release.py        Security-scanned release & TubeMarket skill packager
│   ├── channel_dashboard_gui.py  Desktop YPP & video analytics dashboard
│   ├── monetization_tool.py      CLI monetization tracker
│   └── delete_duplicate_shorts.py Duplicate title cleaner
└── .agents/skills/youtube-shorts-generator/SKILL.md
```

## Responsible Use, Privacy & Data Disclosure

- **Original & Licensed Content Only:** This tool is designed to clip **your own long-form YouTube videos, podcasts, livestreams, local MP4s, or Creative Commons / properly licensed content** you have permission to repurpose. You can enable `SEARCH_CREATIVE_COMMONS_ONLY=true` in `.env` to restrict autonomous search strictly to Creative Commons videos.
- **No Deepfakes or Voice Cloning:** This tool only cuts, vertically crops, and adds captions to existing source video audio—it does not generate deepfakes or clone voices/faces.
- **Transparent Network & File Behavior:**
  - Runs 100% locally on your machine with **your own** API keys (`.env`) and optional YouTube OAuth (`config/client_secret.json`). No data is sent to the author or any hidden server.
  - External requests go strictly to the services you explicitly enable (YouTube/yt-dlp, Gemini or OpenAI or MuAPI, and optional Dev.to / Telegram / Pinterest only when their API keys are configured).
  - Temporary source videos and uploaded clips inside `output/` are cleaned after successful upload (strictly sandboxed inside `output/`); set `AUTO_CLEANUP_AFTER_UPLOAD=false` in `.env` if you prefer to keep all local files.

## License & Third-Party Attribution

Licensed under the **MIT License** — see [LICENSE](LICENSE) and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) for full authorship details and all open-source component licenses.

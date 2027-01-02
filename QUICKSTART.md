# Quick Start Guide — Install & Run in 3 Minutes

Welcome! Follow these 3 steps after unzipping this package to start generating 9:16 vertical Shorts immediately on your own machine with **your own API keys** (zero watermarks, zero monthly subscriptions).

---

## Step 1: Install Prerequisites (One Time)

You need **Python 3.10+** and **FFmpeg** (for local offline rendering).

### Install FFmpeg
- **Windows (PowerShell):**
  ```powershell
  winget install Gyan.FFmpeg
  ```
  *(Close and reopen your terminal after installing FFmpeg.)*
- **macOS (Homebrew):**
  ```bash
  brew install ffmpeg
  ```
- **Ubuntu / Debian Linux:**
  ```bash
  sudo apt update && sudo apt install -y ffmpeg
  ```

### Create Virtual Environment & Install Python Packages
Open a terminal inside the unzipped folder and run:

- **Windows (PowerShell):**
  ```powershell
  python -m venv venv
  .\venv\Scripts\activate
  pip install -r requirements-local.txt
  ```
- **macOS / Linux:**
  ```bash
  python3 -m venv venv
  source venv/bin/activate
  pip install -r requirements-local.txt
  ```

*(Using `--mode api` with MuAPI only? You only need `pip install -r requirements.txt`.)*

---

## Step 2: Run the Interactive Setup Wizard (1 Minute)

```bash
python setup_wizard.py
```

The wizard will ask you for:
1. **Your Niche Preset** (AI/Tech, Business/Finance, Gaming, Space/Science, Fitness, Podcasts, or Custom) — automatically configures your topic pool and video category.
2. **Your Brand Name & Channel Handle** (saved privately in your local `.env`).
3. **Your AI API Key** — get a free Gemini key at https://aistudio.google.com/apikey (or use your OpenAI / MuAPI key).

At the end, the wizard runs `python setup_wizard.py --doctor` automatically to confirm Python, FFmpeg, packages, and keys are green.

---

## Step 3: Generate Your First Shorts!

### Option A — Clip Any YouTube URL or Local MP4 (No YouTube OAuth Needed)
```bash
# From a YouTube video (your own long-form video, podcast, or licensed video):
python main.py "https://www.youtube.com/watch?v=VIDEO_ID" --mode local --num-clips 5 --aspect-ratio 9:16

# From a local MP4 file on your computer:
python main.py "/path/to/my-podcast.mp4" --mode local --num-clips 5 --output-json result.json
```
Your rendered 1080×1920 vertical Shorts with animated captions & varied visual palettes are saved in `output/short_01.mp4`, `output/short_02.mp4`, …

### Option B — Autonomous 24/7 Autopilot (Zero-API Search + Quota Protection)
```bash
# Check rolling-24h uploads & quota status (uses 0 YouTube Data API units)
python daily_runner.py --status

# Run paced autopilot (1 Short every ~3 min, ~10 min cooldown between videos)
python daily_runner.py --count 5 --upload-delay 180 --cooldown 600

# Schedule Shorts 2 hours apart via YouTube Studio native publishAt
python daily_runner.py --count 5 --upload-delay 180 --cooldown 600 --schedule-hours 2
```
*(If you haven't set up YouTube OAuth yet, Shorts still render and stay saved locally in `output/`.)*

---

## Optional Step 4: Enable YouTube Auto-Upload (Your Own Channel)

1. Go to https://console.cloud.google.com/ and create a free project.
2. Enable **YouTube Data API v3** under *APIs & Services → Library*.
3. Under *APIs & Services → Credentials*, create an **OAuth 2.0 Client ID** (Application type: **Desktop app**) and download the JSON.
4. Save the downloaded JSON file as:
   ```
   config/client_secret.json
   ```
5. On your first upload, a browser window opens once to authorize **your** YouTube channel and saves `config/token.json` locally.

> **Uploading more than 10 Shorts/day?**
> YouTube limits basic accounts to ~10 uploads per rolling 24 hours. Open **YouTube Studio → Settings → Channel → Feature eligibility → Advanced features** and complete Video or ID verification to lift your channel cap.

---

## External Domains Called (Full Transparency)

This package runs **100% locally** and never sends data to the author or any hidden server. Network requests go strictly to the official services you enable:

| Domain / Service | Purpose | When Called |
|---|---|---|
| `youtube.com` / `www.youtube.com` / `i.ytimg.com` | Public YouTube RSS sync, video search/download (`yt-dlp`), Shorts URLs | Always (for YouTube URLs / autopilot) |
| `suggestqueries.google.com` | Live YouTube search autocomplete for SEO keywords | During metadata/topic generation |
| `generativelanguage.googleapis.com` / `api.openai.com` | LLM highlight ranking & metadata (via official `google-genai` / `openai` SDK) | `--mode local` with your own key |
| `www.googleapis.com` | YouTube Data API v3 upload (`videos.insert` only in default mode) | Only if you add your own `config/client_secret.json` |
| `api.muapi.ai` | Cloud download, Whisper & auto-crop | Only if you pass `--mode api` with your own `MUAPI_API_KEY` |
| `dev.to` / `api.pinterest.com` / Telegram MTProto | Optional cross-promotion | Only if you add your own API keys for those platforms |

*(XML namespace URIs `www.w3.org/2005/Atom` and `search.yahoo.com/mrss/` in `youtube_public.py` are standard Atom/Media-RSS parsing constants, not HTTP requests.)*

---

## Troubleshooting

| Issue | Fix |
|---|---|
| `ffmpeg` not found | Install FFmpeg (Step 1) and restart your terminal, then run `python setup_wizard.py --doctor`. |
| Whisper returns no speech | Pass `--language en` (or your ISO code like `es`, `hi`, `fr`) to `main.py`. |
| Want to keep local clips after uploading | Set `AUTO_CLEANUP_AFTER_UPLOAD=false` in `.env`. |
| Want Creative Commons videos only in autopilot | Set `SEARCH_CREATIVE_COMMONS_ONLY=true` in `.env`. |
| `uploadLimitExceeded` after 10 uploads | Per-channel 24h cap (not API quota); `daily_runner.py` sleeps automatically until the next slot opens. Enable **Advanced features** in YouTube Studio to raise the cap. |
| Want to switch between Gemini, OpenAI, and MuAPI | Edit `LLM_PROVIDER` in `.env` (`gemini` or `openai`) or pass `--mode api` with `MUAPI_API_KEY`. |

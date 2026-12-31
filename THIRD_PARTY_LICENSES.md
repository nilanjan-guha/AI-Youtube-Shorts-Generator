# Third-Party Open-Source Components & Licenses

This package is licensed under the **MIT License** (see `LICENSE`).

## Authorship & Attribution

- **Original Creator Automation & Enhancements — Copyright (c) 2026 Nilanjan Guha (MIT License):**
  - `setup_wizard.py` (interactive creator onboarding wizard & `--doctor` system health check)
  - `daily_runner.py` (continuous paced autopilot with smart rolling-24h & Pacific-midnight sleep)
  - `promote.py` and `pipeline/promoters/` (optional multi-platform Dev.to, Telegram, Pinterest promoters & static site exporter)
  - `pipeline/creator_config.py` (centralized white-label creator profile loader)
  - `pipeline/quota_manager.py` (rolling-24h upload-window & YouTube Data API quota manager)
  - `pipeline/youtube_public.py` (zero-API filtered search engine & official public YouTube Atom RSS scanner)
  - `pipeline/youtube_uploader.py` (YouTube Data API v3 uploader with native `publishAt` scheduling)
  - `pipeline/auto_pilot.py` and `pipeline/channel_scanner.py` (autonomous pipeline, manifest-backed cleanup, and zero-API channel analytics)
  - `tools/channel_dashboard_gui.py`, `tools/monetization_tool.py`, `tools/delete_duplicate_shorts.py`
  - Local rendering enhancements in `shorts_generator/local/clipper.py`, `shorts_generator/local/llm.py`, and `shorts_generator/local/transcriber.py` (animated captions, opening hook banner, progress bar, FFmpeg loudness polish, multi-model Gemini fallback)

- **Upstream Open-Source Core — Copyright (c) 2026 Anil Chandra Naidu Matcha (MIT License):**
  - Base architecture of `shorts_generator/` (`pipeline.py`, `highlights.py`, `muapi.py`, `downloader.py`, `transcriber.py`, `clipper.py`, `config.py`, and initial local scaffolding), originally published under the MIT License (`SamurAIGPT/AI-Youtube-Shorts-Generator`). All original MIT copyright notices and license terms remain preserved in `LICENSE`.

---

## Third-Party Libraries & Tools Installed by User

The following open-source libraries are installed from PyPI or the user's OS package manager and remain under their respective licenses:

| Component | Purpose | License |
|---|---|---|
| `requests` | HTTP client for API calls | Apache-2.0 |
| `python-dotenv` | Local `.env` configuration loading | BSD-3-Clause |
| `yt-dlp` | Local media & public metadata extraction (`--mode local`) | The Unlicense |
| `faster-whisper` | Local offline speech-to-text transcription | MIT |
| `opencv-python` | Face detection & vertical crop framing | Apache-2.0 |
| `Pillow` | Caption & overlay image rendering | MIT-CMU |
| `google-genai` | Optional Gemini API client (user's own key) | Apache-2.0 |
| `openai` | Optional OpenAI API client (user's own key) | Apache-2.0 |
| `google-api-python-client` | Optional YouTube Data API v3 client (user's own OAuth) | Apache-2.0 |
| `google-auth-oauthlib` | Optional Google OAuth 2.0 desktop login flow | Apache-2.0 |
| `google-auth-httplib2` | HTTP transport for Google OAuth credentials | Apache-2.0 |
| `telethon` | Optional Telegram promoter client (`promote.py`) | MIT |
| `FFmpeg` (system binary) | Local video cutting, encoding & audio normalization | LGPL-2.1+ / GPL-2.0+ |

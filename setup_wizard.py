"""Interactive Creator Setup Wizard & Environment Health Doctor.

Helps any new creator configure their own channel profile, LLM/API keys,
and YouTube upload settings into `.env` without editing Python code.

Usage:
    python setup_wizard.py           # Interactive setup wizard
    python setup_wizard.py --doctor  # Verify dependencies, ffmpeg, keys & OAuth
"""
import os
import sys
import json
import shutil
import argparse
import importlib.util
from typing import Dict, List, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import dotenv_values, load_dotenv

ENV_FILE = ".env"
TOPICS_FILE = os.path.join("data", "viral_topics.json")

# Ready-to-go Creator Niche Presets (auto-populate .env & starter viral_topics.json)
NICHE_PRESETS: Dict[str, Dict] = {
    "1": {
        "label": "AI, Robotics & Future Tech",
        "niche": "AI, Robotics, Future Tech, and Engineering",
        "tagline": "daily AI & future tech Shorts",
        "category_id": "28",
        "angles": "humanoid robots and automation|breakthrough AI agents and tools|futuristic engineering demos|chips, GPUs, and computing breakthroughs",
        "topics": [
            "artificial intelligence breakthrough explained",
            "humanoid robot demonstration",
            "autonomous drone technology demo",
            "ai coding agents workflow",
            "future technology documentary",
            "next generation battery technology",
            "brain computer interface demo",
            "how modern microchips are made",
        ],
    },
    "2": {
        "label": "Business, Finance & Startups",
        "niche": "Business Strategy, Personal Finance, and Startups",
        "tagline": "daily business & finance Shorts",
        "category_id": "27",
        "angles": "startup case studies and founder lessons|investing principles and market breakdowns|personal finance habits|economics and company turnarounds",
        "topics": [
            "startup founder lessons interview",
            "business case study explained",
            "personal finance mistakes explained",
            "how billionaire companies started",
            "economics crisis explained simply",
            "investing strategy for beginners explained",
            "marketing psychology case study",
            "side hustle business breakdown",
        ],
    },
    "3": {
        "label": "Gaming, Esports & 3D Tech",
        "niche": "Gaming, Esports Highlights, and Game-Engine Tech",
        "tagline": "daily gaming & 3D tech Shorts",
        "category_id": "20",
        "angles": "unreal engine 5 physics and real-time graphics|esports strategy and pro breakdowns|game development behind the scenes|next-gen GPU benchmarks",
        "topics": [
            "unreal engine 5 real time physics demo",
            "how video game graphics actually work",
            "game design secrets explained",
            "pro esports strategy breakdown",
            "next gen gpu ray tracing showcase",
            "indie game devlog breakthrough",
            "ai npc behavior in games",
            "open world game physics comparison",
        ],
    },
    "4": {
        "label": "Space, Physics & Science",
        "niche": "Space Exploration, Astronomy, and Modern Physics",
        "tagline": "daily space & science Shorts",
        "category_id": "28",
        "angles": "james webb telescope and cosmic mysteries|space missions and rocket engineering|quantum physics explained simply|earth and ocean science discoveries",
        "topics": [
            "james webb telescope new discovery",
            "quantum physics explained simply",
            "black hole physics documentary",
            "rocket engine engineering explained",
            "mars mission technology update",
            "deep ocean discovery documentary",
            "space station life explained",
            "universe scale science breakdown",
        ],
    },
    "5": {
        "label": "Fitness, Health & Productivity",
        "niche": "Science-Backed Fitness, Health, and Productivity",
        "tagline": "daily health & productivity Shorts",
        "category_id": "26",
        "angles": "science-backed workout and recovery tips|sleep, nutrition, and longevity science|focus habits and deep work workflows|habit building psychology",
        "topics": [
            "science backed fitness habits explained",
            "sleep optimization neuroscience podcast",
            "muscle hypertrophy science explained",
            "nutrition myths debunked doctor",
            "deep work productivity habits science",
            "dopamine and focus neuroscience",
            "longevity habits study breakdown",
            "morning routine science backed",
        ],
    },
    "6": {
        "label": "Podcasts & Creator Growth",
        "niche": "Creator Economy, Storytelling, and Podcast Highlights",
        "tagline": "daily creator & podcast Shorts",
        "category_id": "22",
        "angles": "youtube growth and retention breakdowns|creator monetization strategies|storytelling and editing craft|high-impact podcast conversations",
        "topics": [
            "youtube growth strategy creator interview",
            "storytelling techniques filmmaking explained",
            "video editing retention secrets",
            "creator economy business model",
            "podcast highlight high retention tips",
            "how viral hooks work psychology",
            "content creation workflow tips",
            "audience building case study",
        ],
    },
}


def _check_module(module_name: str) -> bool:
    """Fast non-executing package check (avoids slow C++ DLL imports like faster-whisper/cv2)."""
    try:
        return importlib.util.find_spec(module_name) is not None
    except Exception:
        return False


def run_doctor() -> int:
    """Inspect Python version, ffmpeg, packages, .env keys, and YouTube OAuth readiness."""
    load_dotenv()
    print("\n" + "=" * 72)
    print("   AI YOUTUBE SHORTS GENERATOR — SYSTEM & CREATOR HEALTH CHECK")
    print("=" * 72)

    issues: List[str] = []
    warnings: List[str] = []

    # 1. Python version
    py_ok = sys.version_info >= (3, 10)
    print(f"  [{'OK' if py_ok else 'FAIL'}] Python version: {sys.version.split()[0]} (3.10+ required)")
    if not py_ok:
        issues.append("Upgrade Python to 3.10 or newer.")

    # 2. FFmpeg
    ffmpeg_path = shutil.which("ffmpeg")
    print(f"  [{'OK' if ffmpeg_path else 'WARN'}] FFmpeg: {ffmpeg_path or 'NOT FOUND on PATH (needed for --mode local)'}")
    if not ffmpeg_path:
        if sys.platform == "win32":
            warnings.append("Install FFmpeg: winget install Gyan.FFmpeg  (then restart your terminal)")
        elif sys.platform == "darwin":
            warnings.append("Install FFmpeg: brew install ffmpeg")
        else:
            warnings.append("Install FFmpeg: sudo apt install ffmpeg")

    # 3. Core Python packages
    pkg_checks: List[Tuple[str, str, bool]] = [
        ("requests", "requests", True),
        ("dotenv", "python-dotenv", True),
        ("yt_dlp", "yt-dlp", False),
        ("faster_whisper", "faster-whisper", False),
        ("cv2", "opencv-python", False),
        ("PIL", "Pillow", False),
        ("google.genai", "google-genai", False),
        ("openai", "openai", False),
        ("googleapiclient", "google-api-python-client", False),
        ("google_auth_oauthlib", "google-auth-oauthlib", False),
        ("telethon", "telethon (optional Telegram promoter)", False),
    ]
    print("\n  Python Packages:")
    for mod, label, required in pkg_checks:
        ok = _check_module(mod)
        tag = "OK" if ok else ("FAIL" if required else "OPT ")
        print(f"    [{tag}] {label}")
        if not ok and required:
            issues.append(f"Install required package: pip install {label}")

    # 4. Configuration & API keys (never prints secret values!)
    print("\n  Configuration (.env):")
    env_exists = os.path.exists(ENV_FILE)
    print(f"    [{'OK' if env_exists else 'WARN'}] .env file present: {env_exists}")
    if not env_exists:
        warnings.append("Run `python setup_wizard.py` or copy `.env.example` to `.env`.")

    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())
    has_openai = bool(os.getenv("OPENAI_API_KEY", "").strip())
    has_muapi = bool(os.getenv("MUAPI_API_KEY", "").strip())
    brand = os.getenv("BRAND_NAME", "").strip() or "AI Shorts Studio (default)"
    handle = os.getenv("CHANNEL_HANDLE", "").strip() or "(not set)"
    uploads_only = os.getenv("YOUTUBE_API_UPLOADS_ONLY", "true").strip().lower() not in ("0", "false", "no")

    print(f"    [INFO] Brand / Channel:  {brand} | {handle}")
    print(f"    [INFO] LLM Provider:     {provider}")
    print(f"    [{'OK' if has_gemini else 'OPT '}] GEMINI_API_KEY:   {'configured' if has_gemini else 'not set'}")
    print(f"    [{'OK' if has_openai else 'OPT '}] OPENAI_API_KEY:   {'configured' if has_openai else 'not set'}")
    print(f"    [{'OK' if has_muapi else 'OPT '}] MUAPI_API_KEY:    {'configured' if has_muapi else 'not set'}")
    print(f"    [INFO] YouTube API Mode: {'UPLOADS-ONLY (0 API units for search/scan)' if uploads_only else 'STANDARD'}")

    if not (has_gemini or has_openai or has_muapi):
        issues.append("Configure at least one key: GEMINI_API_KEY, OPENAI_API_KEY, or MUAPI_API_KEY.")

    # 5. YouTube OAuth readiness
    client_secret = os.path.join("config", "client_secret.json")
    token_file = os.path.join("config", "token.json")
    has_secret = os.path.exists(client_secret) or os.path.exists("client_secret.json")
    has_token = os.path.exists(token_file) or os.path.exists("token.json")
    print("\n  YouTube Auto-Upload OAuth (Optional — clips still save locally without it):")
    print(f"    [{'OK' if has_secret else 'OPT '}] config/client_secret.json: {'present' if has_secret else 'not configured'}")
    print(f"    [{'OK' if has_token else 'OPT '}] config/token.json:         {'present' if has_token else 'will be created on first upload'}")

    print("\n" + "-" * 72)
    if issues:
        print("  Action Required:")
        for i in issues:
            print(f"   - {i}")
    if warnings:
        print("  Recommendations:")
        for w in warnings:
            print(f"   - {w}")
    if not issues:
        print("  READY! Try a quick test clip:")
        print('    python main.py "https://www.youtube.com/watch?v=VIDEO_ID" --mode local --num-clips 3')
    print("=" * 72 + "\n")
    return 1 if issues else 0


def _prompt(label: str, default: str = "", secret: bool = False) -> str:
    hint = "(already set — press Enter to keep)" if (secret and default) else (f"[{default}]" if default else "(optional)")
    raw = input(f"  {label} {hint}: ").strip()
    return raw if raw else default


def _write_env_preserving(updates: Dict[str, str]):
    """Update or append keys in `.env` while preserving existing untouched keys/comments."""
    existing_lines: List[str] = []
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, "r", encoding="utf-8") as f:
            existing_lines = f.read().splitlines()

    remaining = dict(updates)
    new_lines: List[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                new_lines.append(f"{key}={remaining.pop(key)}")
                continue
        new_lines.append(line)

    if remaining:
        if new_lines and new_lines[-1].strip():
            new_lines.append("")
        new_lines.append("# Added by setup_wizard.py")
        for k, v in remaining.items():
            new_lines.append(f"{k}={v}")

    with open(ENV_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(new_lines) + "\n")


def run_wizard() -> int:
    """Interactive setup wizard for new creators."""
    current = dotenv_values(ENV_FILE) if os.path.exists(ENV_FILE) else {}

    print("\n" + "=" * 72)
    print("   AI YOUTUBE SHORTS GENERATOR — CREATOR SETUP WIZARD")
    print("=" * 72)
    print("  Configure your own channel branding, niche, and API keys.")
    print("  All settings are saved ONLY to your local `.env` file (never shared).\n")

    print("[1/3] Creator Brand & Niche Preset")
    print("  Choose a niche preset (or press 7 for Custom):")
    for key, p in NICHE_PRESETS.items():
        print(f"    {key}) {p['label']}")
    print("    7) Custom niche")
    preset_choice = _prompt("Select niche preset (1-7)", "1")
    preset = NICHE_PRESETS.get(preset_choice)

    brand_name = _prompt("Channel / Brand Name", current.get("BRAND_NAME") or "My Shorts Studio")
    handle = _prompt("YouTube Handle (e.g. @YourChannel)", current.get("CHANNEL_HANDLE") or "")
    default_ch_url = current.get("CHANNEL_URL") or (f"https://www.youtube.com/{handle if handle.startswith('@') else '@' + handle}" if handle else "")
    channel_url = _prompt("YouTube Channel URL", default_ch_url)
    website_url = _prompt("Creator Website URL", current.get("WEBSITE_URL") or "")

    default_niche = preset["niche"] if preset else (current.get("CREATOR_NICHE") or "AI, Robotics, Future Tech, and Science")
    default_tagline = preset["tagline"] if preset else (current.get("CREATOR_TAGLINE") or f"daily {default_niche} Shorts")
    default_angles = preset["angles"] if preset else (current.get("CREATOR_NICHE_ANGLES") or "")
    default_cat = preset["category_id"] if preset else (current.get("YOUTUBE_CATEGORY_ID") or "28")

    niche = _prompt("Channel Niche", default_niche)
    tagline = _prompt("Short Subscribe CTA Tagline", default_tagline)
    brand_tag = _prompt(
        "Brand Hashtag (e.g. #MyStudio)",
        current.get("BRAND_HASHTAG") or ("#" + "".join(c for c in brand_name if c.isalnum())),
    )

    print("\n[2/3] AI & Transcription Engine")
    llm_provider = _prompt("LLM Provider (gemini or openai)", current.get("LLM_PROVIDER") or "gemini").lower()
    if llm_provider not in ("gemini", "openai"):
        llm_provider = "gemini"
    gemini_key = _prompt("GEMINI_API_KEY (from aistudio.google.com)", current.get("GEMINI_API_KEY") or "", secret=True)
    openai_key = _prompt("OPENAI_API_KEY (if using openai)", current.get("OPENAI_API_KEY") or "", secret=True)
    muapi_key = _prompt("MUAPI_API_KEY (only if using --mode api)", current.get("MUAPI_API_KEY") or "", secret=True)
    whisper_model = _prompt("Local Whisper Model (tiny/base/small/medium)", current.get("LOCAL_WHISPER_MODEL") or "base")

    print("\n[3/3] YouTube Quota & Safe Upload Pacing")
    upload_delay = _prompt("Seconds between uploads (recommended 120-180)", current.get("UPLOAD_DELAY_SECONDS") or "180")
    cooldown = _prompt("Seconds between autopilot cycles (recommended 300-600)", current.get("CYCLE_COOLDOWN_SECONDS") or "600")
    schedule_hrs = _prompt("Hours between YouTube scheduled slots (0 = publish now)", current.get("SCHEDULE_SPACING_HOURS") or "0")
    cc_only = _prompt("Restrict autopilot topic search to Creative Commons only? (true/false)", current.get("SEARCH_CREATIVE_COMMONS_ONLY") or "false").lower()
    if cc_only not in ("true", "false"):
        cc_only = "false"

    updates = {
        "BRAND_NAME": brand_name,
        "CHANNEL_HANDLE": handle,
        "CHANNEL_URL": channel_url,
        "WEBSITE_URL": website_url,
        "BRAND_HASHTAG": brand_tag,
        "CREATOR_NICHE": niche,
        "CREATOR_TAGLINE": tagline,
        "CREATOR_NICHE_ANGLES": default_angles,
        "YOUTUBE_CATEGORY_ID": default_cat,
        "LLM_PROVIDER": llm_provider,
        "GEMINI_API_KEY": gemini_key,
        "OPENAI_API_KEY": openai_key,
        "MUAPI_API_KEY": muapi_key,
        "LOCAL_WHISPER_MODEL": whisper_model,
        "YOUTUBE_API_UPLOADS_ONLY": current.get("YOUTUBE_API_UPLOADS_ONLY") or "true",
        "UPLOAD_DELAY_SECONDS": upload_delay,
        "CYCLE_COOLDOWN_SECONDS": cooldown,
        "SCHEDULE_SPACING_HOURS": schedule_hrs,
        "SEARCH_CREATIVE_COMMONS_ONLY": cc_only,
        "AUTO_CLEANUP_AFTER_UPLOAD": current.get("AUTO_CLEANUP_AFTER_UPLOAD") or "true",
        "ENABLE_SHORTS_THUMBNAIL": current.get("ENABLE_SHORTS_THUMBNAIL") or "false",
        "ENABLE_AUTO_COMMENT": current.get("ENABLE_AUTO_COMMENT") or "false",
    }
    _write_env_preserving(updates)
    os.makedirs("config", exist_ok=True)
    os.makedirs("data", exist_ok=True)
    os.makedirs("output", exist_ok=True)

    # Seed starter topic pool for the chosen preset if user selected one and wants fresh niche topics
    if preset:
        write_topics = True
        if os.path.exists(TOPICS_FILE):
            ans = _prompt(f"Seed starter topics for '{preset['label']}' into {TOPICS_FILE}? (y/n)", "y").lower()
            write_topics = ans.startswith("y")
        if write_topics:
            with open(TOPICS_FILE, "w", encoding="utf-8") as tf:
                json.dump({"keywords": preset["topics"]}, tf, indent=2, ensure_ascii=False)
            print(f" -> Wrote {len(preset['topics'])} starter niche topics to '{TOPICS_FILE}'")

    print(f"\n✅ Saved your creator profile to '{ENV_FILE}'!")
    print("\nRunning automatic health check...")
    run_doctor()
    print("Ready-to-run commands:")
    print('  1) Clip any video/MP4:  python main.py "https://www.youtube.com/watch?v=VIDEO_ID" --mode local --num-clips 5')
    print("  2) 24/7 Autopilot:      python daily_runner.py --count 5 --upload-delay 180 --cooldown 600")
    print("  3) Check Quota (0 API): python daily_runner.py --status")
    print("  4) Optional YouTube auto-upload: save YOUR Google OAuth Desktop JSON as config/client_secret.json\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AI YouTube Shorts Generator — Setup Wizard & Health Doctor")
    parser.add_argument("--doctor", action="store_true", help="Check Python, FFmpeg, packages, keys & OAuth readiness")
    args = parser.parse_args()
    if args.doctor:
        return run_doctor()
    return run_wizard()


if __name__ == "__main__":
    sys.exit(main())

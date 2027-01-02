"""Security-Audited Marketplace Release Packager (TubeMarket / Direct Buyer Delivery).

Builds clean, zero-secret, zero-PII distribution archives inside `dist/`:
  1. `dist/AI-Youtube-Shorts-Generator-creator-release.zip`
     Full standalone white-label creator package (CLI + Local/API Engine + Autopilot +
     Zero-API Search + Rolling-24h Quota Manager + Promoters + Setup Wizard + Desktop GUI).
  2. `dist/youtube-shorts-generator-skill.zip`
     Clean Agent Skill bundle (SKILL.md + shorts_generator + core autopilot + setup_wizard +
     .env.example + LICENSE + THIRD_PARTY_LICENSES.md) tailored for TubeMarket review.

TubeMarket Section 1 & Section 9 Security Guarantees:
  - Includes LICENSE and THIRD_PARTY_LICENSES.md in every bundle.
  - NEVER includes `.env`, `config/`, personal `data/` logs, `output/`, `.git/`,
    executables, or this internal release packager script itself.
  - Dynamically reads your private local `.env` values at build time and ABORTS
    (deleting the ZIP) if ANY personal key, token, brand, handle, or link leaks
    into any packaged file, OR if any unsafe ZIP path (`../`) is found.

Usage:
    python tools/package_release.py
"""
import re
import sys
import json
import zipfile
from pathlib import Path
from typing import List, Tuple
from dotenv import dotenv_values

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = PROJECT_ROOT / "dist"

# Explicit allow-list of clean distributable files for the full creator release
FULL_RELEASE_FILES = [
    "LICENSE",
    "THIRD_PARTY_LICENSES.md",
    "QUICKSTART.md",
    "README.md",
    ".gitignore",
    ".env.example",
    "requirements.txt",
    "requirements-local.txt",
    "setup_wizard.py",
    "main.py",
    "daily_runner.py",
    "promote.py",
    ".agents/skills/youtube-shorts-generator/SKILL.md",
    ".claude/skills/youtube-shorts-generator/SKILL.md",
    "shorts_generator/__init__.py",
    "shorts_generator/config.py",
    "shorts_generator/muapi.py",
    "shorts_generator/downloader.py",
    "shorts_generator/transcriber.py",
    "shorts_generator/highlights.py",
    "shorts_generator/clipper.py",
    "shorts_generator/pipeline.py",
    "shorts_generator/local/__init__.py",
    "shorts_generator/local/downloader.py",
    "shorts_generator/local/transcriber.py",
    "shorts_generator/local/llm.py",
    "shorts_generator/local/clipper.py",
    "pipeline/__init__.py",
    "pipeline/creator_config.py",
    "pipeline/humanizer.py",
    "pipeline/quota_manager.py",
    "pipeline/youtube_public.py",
    "pipeline/youtube_uploader.py",
    "pipeline/auto_pilot.py",
    "pipeline/channel_scanner.py",
    "pipeline/promoters/__init__.py",
    "pipeline/promoters/devto.py",
    "pipeline/promoters/pinterest.py",
    "pipeline/promoters/site_exporter.py",
    "pipeline/promoters/telegram_client.py",
    "pipeline/promoters/telegram.py",
    "tools/channel_dashboard_gui.py",
    "tools/monetization_tool.py",
    "tools/delete_duplicate_shorts.py",
]

# Focused Agent Skill Bundle for TubeMarket / Claude / Antigravity / Codex
# Excludes optional Telegram/Pinterest bots & duplicate-deletion utilities for clean review.
SKILL_BUNDLE_FILES = [
    "LICENSE",
    "THIRD_PARTY_LICENSES.md",
    "QUICKSTART.md",
    "README.md",
    ".env.example",
    "requirements.txt",
    "requirements-local.txt",
    "setup_wizard.py",
    "main.py",
    "daily_runner.py",
    "shorts_generator/__init__.py",
    "shorts_generator/config.py",
    "shorts_generator/muapi.py",
    "shorts_generator/downloader.py",
    "shorts_generator/transcriber.py",
    "shorts_generator/highlights.py",
    "shorts_generator/clipper.py",
    "shorts_generator/pipeline.py",
    "shorts_generator/local/__init__.py",
    "shorts_generator/local/downloader.py",
    "shorts_generator/local/transcriber.py",
    "shorts_generator/local/llm.py",
    "shorts_generator/local/clipper.py",
    "pipeline/__init__.py",
    "pipeline/creator_config.py",
    "pipeline/humanizer.py",
    "pipeline/quota_manager.py",
    "pipeline/youtube_public.py",
    "pipeline/youtube_uploader.py",
    "pipeline/auto_pilot.py",
    "pipeline/channel_scanner.py",
    "pipeline/promoters/__init__.py",
    "pipeline/promoters/devto.py",
]

# Clean starter topic keywords shipped in `data/viral_topics.json`
STARTER_TOPICS = {
    "keywords": [
        "artificial intelligence breakthrough explained",
        "humanoid robot demonstration",
        "future technology documentary",
        "amazing engineering feats explained",
        "space telescope new discovery",
        "quantum computing explained simply",
        "autonomous drone technology demo",
        "brain computer interface breakthrough",
        "unreal engine 5 physics showcase",
        "next generation battery technology",
        "productivity science backed habits",
        "how modern microchips are made",
    ]
}

# Generic secret regexes (no personal strings hardcoded in source)
GENERIC_SECRET_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("Google/Gemini API key", re.compile(r"AIza[0-9A-Za-z\-_]{30,}")),
    ("OpenAI/Anthropic secret key", re.compile(r"\bsk-[A-Za-z0-9\-_]{20,}")),
    ("GitHub personal access token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("OAuth client_secret value", re.compile(r'"client_secret"\s*:\s*"[^"]{10,}"')),
    ("OAuth refresh_token value", re.compile(r'"refresh_token"\s*:\s*"[^"]{10,}"')),
]

FORBIDDEN_FILENAMES = (
    ".env",
    "client_secret.json",
    "token.json",
    "cookies.txt",
    ".session",
    "upload_quota_state.json",
    "search_cache.json",
    "telegram_groups.json",
    "channel_insights.json",
    "uploaded_titles.json",
    "devto_published.json",
    "devto_state.json",
    "history.json",
    "package_release.py",
)

FORBIDDEN_EXTENSIONS = (".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".msi", ".apk")

# Keys from local `.env` whose non-empty values must NEVER appear anywhere inside a release ZIP
PRIVATE_ENV_KEYS_TO_GUARD = (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "MUAPI_API_KEY",
    "DEVTO_API_KEY",
    "TELEGRAM_API_ID",
    "TELEGRAM_API_HASH",
    "PINTEREST_APP_ID",
    "PINTEREST_ACCESS_TOKEN",
    "YOUTUBE_CHANNEL_ID",
    "BRAND_NAME",
    "CHANNEL_HANDLE",
    "CHANNEL_URL",
    "WEBSITE_URL",
    "BRAND_HASHTAG",
)


def _load_dynamic_private_literals() -> List[Tuple[str, str]]:
    """Read private values from the local gitignored `.env` so none can ever leak into a ZIP."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return []
    vals = dotenv_values(env_path)
    guards: List[Tuple[str, str]] = []
    for key in PRIVATE_ENV_KEYS_TO_GUARD:
        raw = (vals.get(key) or "").strip()
        if len(raw) >= 5:
            guards.append((f"Local .env value ({key})", raw))
    return guards


def _scan_content(arc_name: str, text: str, dynamic_guards: List[Tuple[str, str]]) -> List[str]:
    hits: List[str] = []
    for label, pattern in GENERIC_SECRET_PATTERNS:
        if pattern.search(text):
            hits.append(f"{arc_name}: matched '{label}'")
    text_low = text.lower()
    for label, secret_val in dynamic_guards:
        if secret_val.lower() in text_low:
            hits.append(f"{arc_name}: leaked {label}")
    return hits


def _verify_safe_arcname(arc_name: str):
    low = arc_name.lower().replace("\\", "/")
    if ".." in low.split("/") or low.startswith("/"):
        raise RuntimeError(f"SECURITY BLOCK: Unsafe ZIP path '{arc_name}'")
    base = low.rsplit("/", 1)[-1]
    if base == ".env" or low.startswith("config/") or "/config/" in low:
        raise RuntimeError(f"SECURITY BLOCK: Refusing to package sensitive path '{arc_name}'")
    for bad in FORBIDDEN_FILENAMES:
        if base == bad or base.endswith(bad):
            raise RuntimeError(f"SECURITY BLOCK: Refusing to package personal/internal file '{arc_name}'")
    for ext in FORBIDDEN_EXTENSIONS:
        if base.endswith(ext):
            raise RuntimeError(f"SECURITY BLOCK: Refusing to package executable file '{arc_name}'")


def _build_zip(
    zip_path: Path,
    rel_files: List[str],
    dynamic_guards: List[Tuple[str, str]],
    root_prefix: str = "",
    include_root_skill_md: bool = False,
) -> Tuple[int, int]:
    """Create a verified clean ZIP archive; deletes it and raises if any security check fails."""
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    violations: List[str] = []
    file_count = 0

    try:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel in rel_files:
                src = PROJECT_ROOT / rel
                if not src.exists():
                    print(f"  [Skip] Optional file missing: {rel}")
                    continue
                arc = f"{root_prefix}{rel}".replace("\\", "/")
                _verify_safe_arcname(arc)

                raw_bytes = src.read_bytes()
                try:
                    text = raw_bytes.decode("utf-8")
                    violations.extend(_scan_content(arc, text, dynamic_guards))
                except UnicodeDecodeError:
                    pass

                zf.writestr(arc, raw_bytes)
                file_count += 1

            # Place SKILL.md at the root of the TubeMarket skill bundle
            if include_root_skill_md:
                skill_src = PROJECT_ROOT / ".agents/skills/youtube-shorts-generator/SKILL.md"
                if skill_src.exists():
                    skill_text = skill_src.read_text(encoding="utf-8")
                    violations.extend(_scan_content("SKILL.md", skill_text, dynamic_guards))
                    zf.writestr(f"{root_prefix}SKILL.md", skill_text.encode("utf-8"))
                    file_count += 1

            starter_json = json.dumps(STARTER_TOPICS, indent=2) + "\n"
            zf.writestr(f"{root_prefix}data/viral_topics.json", starter_json.encode("utf-8"))
            file_count += 1

            config_readme = (
                "# Config Directory (Local Only — Never Commit!)\n\n"
                "Place YOUR OWN Google Cloud OAuth Desktop credentials JSON here as:\n"
                "  config/client_secret.json\n\n"
                "On first upload, `config/token.json` will be generated locally for your YouTube channel.\n"
            )
            zf.writestr(f"{root_prefix}config_template_README.txt", config_readme.encode("utf-8"))
            file_count += 1

        if violations:
            raise RuntimeError(
                "SECURITY AUDIT FAILED! Potential secret or personal data leak detected:\n  - "
                + "\n  - ".join(violations)
            )
    except Exception:
        if zip_path.exists():
            zip_path.unlink()
        raise

    return file_count, zip_path.stat().st_size


def main() -> int:
    print("\n" + "=" * 72)
    print("   SECURE MARKETPLACE RELEASE PACKAGER (TUBEMARKET READY)")
    print("=" * 72)

    dynamic_guards = _load_dynamic_private_literals()
    print(f"  Active secret/PII guards: {len(GENERIC_SECRET_PATTERNS)} generic + {len(dynamic_guards)} local .env values")

    full_zip = DIST_DIR / "AI-Youtube-Shorts-Generator-creator-release.zip"
    skill_zip = DIST_DIR / "youtube-shorts-generator-skill.zip"

    n1, s1 = _build_zip(
        full_zip,
        FULL_RELEASE_FILES,
        dynamic_guards=dynamic_guards,
        root_prefix="AI-Youtube-Shorts-Generator/",
        include_root_skill_md=False,
    )
    print(f"  [PASS] Full Creator Release: {full_zip}")
    print(f"         Files: {n1} | Size: {s1 / 1024:.1f} KB | Security scan: 0 leaks")

    n2, s2 = _build_zip(
        skill_zip,
        SKILL_BUNDLE_FILES,
        dynamic_guards=dynamic_guards,
        root_prefix="youtube-shorts-generator/",
        include_root_skill_md=True,
    )
    print(f"  [PASS] TubeMarket Skill Bundle: {skill_zip}")
    print(f"         Files: {n2} | Size: {s2 / 1024:.1f} KB | Security scan: 0 leaks")

    print("\n  Included: QUICKSTART.md + LICENSE + THIRD_PARTY_LICENSES.md + .env.example + setup_wizard.py")
    print("  Excluded: .env, config/*, output/*, personal data/*, executables, package_release.py")
    print("=" * 72 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

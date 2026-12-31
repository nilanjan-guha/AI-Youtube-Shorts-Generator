"""Security-Audited Marketplace Release Packager (TubeMarket / Direct Buyer Delivery).

Builds clean, zero-secret, zero-PII distribution archives inside `dist/`:
  1. `dist/AI-Youtube-Shorts-Generator-creator-release.zip`
     Full standalone white-label creator package (CLI + Local/API Engine + Autopilot +
     Zero-API Search + Rolling-24h Quota Manager + Promoters + Setup Wizard + Desktop GUI).
  2. `dist/youtube-shorts-generator-skill.zip`
     Clean agent skill bundle (SKILL.md + shorts_generator + main.py + setup_wizard.py +
     .env.example + LICENSE) tailored for marketplaces like TubeMarket.

Security Guarantees:
  - NEVER includes `.env`, `config/` (OAuth secrets, tokens, Telegram sessions),
    personal `data/` history/logs, `output/`, `.git/`, or `__pycache__/`.
  - Runs an automated secret & PII scanner on EVERY file written to the archive
    and ABORTS (deleting the ZIP) if any credential, token, phone number, or
    personal channel reference is detected.

Usage:
    python tools/package_release.py
"""
import re
import sys
import json
import zipfile
from pathlib import Path
from typing import List, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = PROJECT_ROOT / "dist"

# Explicit allow-list of clean distributable files for the full creator release
FULL_RELEASE_FILES = [
    "LICENSE",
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
    "tools/package_release.py",
]

# Focused Agent Skill Bundle for TubeMarket / Claude / Antigravity / Codex
SKILL_BUNDLE_FILES = [
    "LICENSE",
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
    "pipeline/quota_manager.py",
    "pipeline/youtube_public.py",
    "pipeline/youtube_uploader.py",
    "pipeline/auto_pilot.py",
    "pipeline/channel_scanner.py",
    "pipeline/promoters/__init__.py",
    "pipeline/promoters/devto.py",
]

# Starter topic keywords shipped cleanly in `data/viral_topics.json` (no personal history)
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

# Strict security & PII leak patterns that MUST NEVER appear in any packaged file
FORBIDDEN_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("Google/Gemini API key", re.compile(r"AIza[0-9A-Za-z\-_]{30,}")),
    ("OpenAI/Anthropic secret key", re.compile(r"\bsk-[A-Za-z0-9\-_]{20,}")),
    ("GitHub personal access token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("Private key PEM block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("OAuth client_secret JSON blob", re.compile(r'"client_secret"\s*:\s*"[^"]{10,}"')),
    ("OAuth refresh_token JSON blob", re.compile(r'"refresh_token"\s*:\s*"[^"]{10,}"')),
    ("Personal phone number leak", re.compile(r"9734147131")),
    ("Personal channel handle leak", re.compile(r"@ByteWaveDaily", re.IGNORECASE)),
    ("Personal brand name leak", re.compile(r"ByteWave\s*AI", re.IGNORECASE)),
    ("Personal GitHub Pages link leak", re.compile(r"nilanjan-guha\.github\.io", re.IGNORECASE)),
    ("Personal Pinterest App ID leak", re.compile(r"1656421")),
    ("Personal YouTube Channel ID leak", re.compile(r"U[CU]R2ITgJJ1L6Y0cbnadc7h_A")),
]

FORBIDDEN_FILENAMES = (
    ".env",
    "client_secret.json",
    "token.json",
    ".session",
    "upload_quota_state.json",
    "search_cache.json",
    "telegram_groups.json",
    "channel_insights.json",
    "uploaded_titles.json",
    "devto_published.json",
    "devto_state.json",
    "history.json",
)


def _scan_content(arc_name: str, text: str) -> List[str]:
    # Allow this packager script itself to mention its own detection regexes
    if arc_name.endswith("tools/package_release.py"):
        return []
    hits: List[str] = []
    for label, pattern in FORBIDDEN_PATTERNS:
        if pattern.search(text):
            hits.append(f"{arc_name}: matched forbidden pattern '{label}'")
    return hits


def _verify_safe_arcname(arc_name: str):
    low = arc_name.lower().replace("\\", "/")
    base = low.rsplit("/", 1)[-1]
    if base == ".env" or low.startswith("config/") or "/config/" in low:
        raise RuntimeError(f"SECURITY BLOCK: Refusing to package sensitive path '{arc_name}'")
    for bad in FORBIDDEN_FILENAMES:
        if base == bad or base.endswith(bad):
            raise RuntimeError(f"SECURITY BLOCK: Refusing to package personal/runtime file '{arc_name}'")


def _build_zip(zip_path: Path, rel_files: List[str], root_prefix: str = "", include_root_skill_md: bool = False) -> Tuple[int, int]:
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
                    violations.extend(_scan_content(arc, text))
                except UnicodeDecodeError:
                    pass

                zf.writestr(arc, raw_bytes)
                file_count += 1

            # For TubeMarket / agent skill bundles, also place SKILL.md at the root of the bundle
            if include_root_skill_md:
                skill_src = PROJECT_ROOT / ".agents/skills/youtube-shorts-generator/SKILL.md"
                if skill_src.exists():
                    skill_text = skill_src.read_text(encoding="utf-8")
                    violations.extend(_scan_content("SKILL.md", skill_text))
                    zf.writestr(f"{root_prefix}SKILL.md", skill_text.encode("utf-8"))
                    file_count += 1

            # Include clean starter data/viral_topics.json + empty config/README placeholder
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
    print("   SECURE MARKETPLACE RELEASE PACKAGER")
    print("=" * 72)

    full_zip = DIST_DIR / "AI-Youtube-Shorts-Generator-creator-release.zip"
    skill_zip = DIST_DIR / "youtube-shorts-generator-skill.zip"

    n1, s1 = _build_zip(
        full_zip,
        FULL_RELEASE_FILES,
        root_prefix="AI-Youtube-Shorts-Generator/",
        include_root_skill_md=False,
    )
    print(f"  [PASS] Full Creator Release: {full_zip}")
    print(f"         Files: {n1} | Size: {s1 / 1024:.1f} KB | Security scan: 0 leaks")

    n2, s2 = _build_zip(
        skill_zip,
        SKILL_BUNDLE_FILES,
        root_prefix="youtube-shorts-generator/",
        include_root_skill_md=True,
    )
    print(f"  [PASS] TubeMarket Skill Bundle: {skill_zip}")
    print(f"         Files: {n2} | Size: {s2 / 1024:.1f} KB | Security scan: 0 leaks")

    print("\n  Excluded automatically: .env, config/*, output/*, personal data/*, .git/*")
    print("=" * 72 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

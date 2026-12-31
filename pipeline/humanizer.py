"""Natural Human-Style Output Variation, Organic Timing & Outbound Security Sanitizer.

Ensures every public-facing title, description, comment, and social post reads like
it was written naturally by a human creator (varied structure, restrained emojis,
clean topic-specific hashtags, organic timing offsets) while also redacting any
accidental LLM meta-text or private `.env` credential before anything is published.
"""
import os
import re
import random
from datetime import datetime, timedelta, timezone
from typing import List, Optional

# Common robotic LLM preamble/meta-text patterns that must never reach public posts
_LLM_META_PATTERNS = (
    re.compile(r"^(?:here(?:'s| is)\s+(?:a|the|your)\s+.*?:)\s*", re.IGNORECASE),
    re.compile(r"^(?:sure[!,.]?\s+|certainly[!,.]?\s+|of course[!,.]?\s+)", re.IGNORECASE),
    re.compile(r"\bas an ai(?:\s+language\s+model)?\b[^.!?\n]*[.!?]?", re.IGNORECASE),
)

# Private env keys whose values must NEVER leak into any public title, description, or post
_SENSITIVE_ENV_KEYS = (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "MUAPI_API_KEY",
    "DEVTO_API_KEY",
    "TELEGRAM_API_HASH",
    "PINTEREST_ACCESS_TOKEN",
)

# Generic spam hashtags that hurt organic appearance
_SPAM_HASHTAGS = {
    "#fyp", "#foryou", "#foryoupage", "#explore", "#explorepage",
    "#viral", "#viralshorts", "#viralvideo", "#trending", "#trendingshorts",
    "#trendingnow", "#shortsfeed", "#breakingnews", "#latestnews",
}


def sanitize_public_text(text: str) -> str:
    """Strip control characters, LLM meta-preambles, and redact any local API secret."""
    if not text:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text))
    for rx in _LLM_META_PATTERNS:
        cleaned = rx.sub("", cleaned)

    # Defense-in-depth: ensure no configured API secret from `.env` can ever appear in public output
    for key in _SENSITIVE_ENV_KEYS:
        secret = (os.getenv(key) or "").strip()
        if len(secret) >= 8 and secret in cleaned:
            cleaned = cleaned.replace(secret, "[redacted]")

    # Also redact common raw API key formats defensively
    cleaned = re.sub(r"AIza[0-9A-Za-z\-_]{30,}", "[redacted]", cleaned)
    cleaned = re.sub(r"\bsk-[A-Za-z0-9\-_]{20,}", "[redacted]", cleaned)
    cleaned = re.sub(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}", "[redacted]", cleaned)

    # Normalize excessive blank lines
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def filter_organic_hashtags(raw_hashtags: List[str], min_count: int = 3, max_count: int = 6) -> List[str]:
    """Keep a natural, varied count (3-6) of relevant topic hashtags without spam tags."""
    clean: List[str] = []
    seen = set()
    for h in raw_hashtags:
        formatted = "#" + "".join(ch for ch in str(h).lstrip("#") if ch.isalnum() or ch == "_")
        low = formatted.lower()
        if len(formatted) <= 2 or low in seen or low in _SPAM_HASHTAGS:
            continue
        seen.add(low)
        clean.append(formatted)

    target = random.randint(min_count, max(min_count, max_count))
    return clean[:target]


def format_natural_short_title(raw_title: str, is_short: bool = True) -> str:
    """Format a crisp, human-looking title without repeating the same emoji + #Shorts stamp."""
    base = sanitize_public_text(raw_title)
    base = re.sub(r"\s*#(?:shorts?|viral|fyp|trending)\b", "", base, flags=re.IGNORECASE).strip()
    base = re.sub(r"\s{2,}", " ", base).strip(" -|:")
    if not base:
        base = "Quick Breakdown"

    if not is_short:
        return base[:90]

    # Trim cleanly on word boundary
    if len(base) > 74:
        base = base[:71].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."

    # Natural creators only append #Shorts occasionally (~30% of uploads); YouTube detects Shorts automatically
    add_shorts_tag = random.random() < 0.30
    # Restrained emoji use (~25% of titles, only if no emoji is already present)
    has_emoji = any(ord(ch) > 0x1F000 for ch in base)
    subtle_emojis = ["⚡", "🔥", "👀", "🤯", "🚀"]
    add_emoji = (not has_emoji) and (random.random() < 0.25)

    parts = [base]
    if add_emoji:
        parts.append(random.choice(subtle_emojis))
    if add_shorts_tag:
        parts.append("#Shorts")

    final = " ".join(parts).strip()
    return final[:95]


def compose_natural_description(
    summary: str,
    debate_question: str,
    cta_block: str,
    hashtags: List[str],
    topics: Optional[List[str]] = None,
) -> str:
    """Compose a natural, varied YouTube description using 6 distinct human creator styles."""
    summary_clean = sanitize_public_text(summary)
    question_clean = sanitize_public_text(debate_question)
    cta_clean = sanitize_public_text(cta_block)
    tags_line = " ".join(filter_organic_hashtags(hashtags, min_count=3, max_count=6))
    clean_topics = [t.strip() for t in (topics or []) if t and t.strip()][:3]

    style = random.randint(0, 5)
    sections: List[str] = []

    if style == 0:
        # Minimal editorial note + CTA + tags
        if summary_clean:
            sections.append(summary_clean)
        if cta_clean:
            sections.append(cta_clean)
        if tags_line:
            sections.append(tags_line)
    elif style == 1:
        # Conversational summary + natural question inline
        body = f"{summary_clean} {question_clean}".strip() if question_clean else summary_clean
        if body:
            sections.append(body)
        if cta_clean:
            sections.append(cta_clean)
        if tags_line:
            sections.append(tags_line)
    elif style == 2:
        # Question-first hook + brief context
        if question_clean:
            sections.append(question_clean)
        if summary_clean:
            sections.append(summary_clean)
        if cta_clean:
            sections.append(cta_clean)
        if tags_line:
            sections.append(tags_line)
    elif style == 3:
        # Clean note + optional related topics (ONLY when topics actually exist!)
        if summary_clean:
            sections.append(summary_clean)
        if clean_topics:
            sections.append("Related: " + " · ".join(clean_topics))
        if cta_clean:
            sections.append(cta_clean)
        if tags_line:
            sections.append(tags_line)
    elif style == 4:
        # Ultra-clean creator Shorts style (just summary + question + tags, light CTA)
        if summary_clean:
            sections.append(summary_clean)
        if question_clean:
            sections.append(f"Curious what you think — {question_clean[0].lower() + question_clean[1:] if len(question_clean) > 1 else question_clean}")
        if tags_line:
            sections.append(tags_line)
    else:
        # Summary + CTA + clean tags
        if summary_clean:
            sections.append(summary_clean)
        if question_clean:
            sections.append(question_clean)
        if cta_clean:
            sections.append(cta_clean)
        if tags_line:
            sections.append(tags_line)

    return sanitize_public_text("\n\n".join(s for s in sections if s))[:4900]


def human_jitter_seconds(base_seconds: float, spread_ratio: float = 0.30, minimum: int = 5) -> int:
    """Apply natural human-like variance (+/- spread_ratio) to wait intervals."""
    base = float(base_seconds)
    if base <= 0:
        return 0
    low = max(float(minimum), base * (1.0 - spread_ratio))
    high = max(low + 1.0, base * (1.0 + spread_ratio))
    return int(round(random.uniform(low, high)))


def human_publish_at(slot_offset: int, spacing_hours: float) -> Optional[str]:
    """Compute an organic ISO-8601 UTC publishAt time with non-uniform minute offsets."""
    if spacing_hours <= 0:
        return None
    # Organic base offset (18 to 37 minutes from now) + per-slot human minute variance
    initial_min = random.randint(18, 37)
    slot_jitter_min = random.randint(-14, 19) if slot_offset > 0 else 0
    total_minutes = initial_min + int(round(spacing_hours * 60 * slot_offset)) + slot_jitter_min
    total_minutes = max(16, total_minutes)
    target = datetime.now(timezone.utc) + timedelta(minutes=total_minutes)
    # Zero out seconds cleanly or pick natural second offset
    target = target.replace(second=0, microsecond=0)
    return target.strftime("%Y-%m-%dT%H:%M:%SZ")

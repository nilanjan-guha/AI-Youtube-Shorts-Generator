"""Natural Human-Style Output Variation, Topic-Aware Shuffled Decks & Outbound Security Sanitizer.

Ensures every public-facing title, description, comment, and social post adapts
to each Short's actual topic and draws from non-repeating shuffled decks (never
repeating the same stale template back-to-back), while redacting any accidental
LLM meta-text or private `.env` credential before anything is published.
"""
import os
import re
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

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

# In-memory non-repeating shuffled decks keyed by deck name
_SHUFFLE_DECKS: Dict[str, List[Any]] = {}
_LAST_PICK: Dict[str, Any] = {}


def next_shuffled(deck_name: str, items: Sequence[Any]) -> Any:
    """Return the next item from a shuffled deck without back-to-back repeats."""
    pool = list(items)
    if not pool:
        return ""
    if len(pool) == 1:
        return pool[0]

    deck = _SHUFFLE_DECKS.get(deck_name)
    if not deck:
        deck = list(pool)
        random.shuffle(deck)
        # Avoid immediate boundary repeat across reshuffles
        last = _LAST_PICK.get(deck_name)
        if last is not None and deck[-1] == last and len(deck) > 1:
            deck[0], deck[-1] = deck[-1], deck[0]
        _SHUFFLE_DECKS[deck_name] = deck

    choice = deck.pop()
    _LAST_PICK[deck_name] = choice
    return choice


def detect_short_topic_bucket(text: str) -> str:
    """Classify a Short's actual content into a topic bucket so text matches the video."""
    t = (text or "").lower()
    if any(k in t for k in ("robot", "humanoid", "optimus", "atlas", "exoskeleton", "prosthetic", "bionic", "actuator")):
        return "robotics"
    if any(k in t for k in ("drone", "stealth", "fighter", "radar", "missile", "navy", "military", "defense", "defence", "warfare", "geopolitic")):
        return "defense"
    if any(k in t for k in ("unreal", "gta", "game", "gaming", "gpu", "nvidia", "fluid", "render", "3d", "fps", "shader")):
        return "gaming"
    if any(k in t for k in ("quantum", "space", "isro", "nasa", "moon", "mars", "black hole", "universe", "webb", "physics", "chandrayaan")):
        return "space"
    if any(k in t for k in ("crispr", "dna", "biotech", "brain", "neuralink", "medical", "pacemaker", "stroke", "cancer")):
        return "biotech"
    if any(k in t for k in ("ai", "agent", "llm", "coding", "deepseek", "openai", "gpt", "chip", "model", "neural", "software")):
        return "ai"
    if any(k in t for k in ("battery", "heat pump", "energy", "solar", "material", "glass", "metal", "smartphone", "hardware")):
        return "hardware"
    return "general"


_TOPIC_CTA_TEMPLATES: Dict[str, List[str]] = {
    "robotics": [
        "Covering more real-world robotics & hardware builds on {handle}.",
        "Follow {handle} for more humanoid robotics and bionic engineering clips.",
        "More robotics demos and engineering breakdowns coming on {handle}.",
        "If robotics & bionics are your thing, subscribe to {handle}.",
    ],
    "defense": [
        "More defense tech and autonomous systems breakdowns on {handle}.",
        "Follow {handle} for concise aerospace & defense engineering clips.",
        "Tracking next-gen defense & drone tech over on {handle}.",
        "Subscribe to {handle} for more defense & aerospace explainers.",
    ],
    "space": [
        "More space missions and physics deep-dives on {handle}.",
        "Follow {handle} for short space, astronomy & physics breakdowns.",
        "Exploring more space science and cosmic discoveries on {handle}.",
        "Subscribe to {handle} if you enjoy quick space & physics clips.",
    ],
    "gaming": [
        "More real-time physics & GPU graphics showcases on {handle}.",
        "Follow {handle} for game-engine tech and simulation breakdowns.",
        "Digging into more 3D graphics & simulation demos on {handle}.",
        "Subscribe to {handle} for more GPU & game-tech clips.",
    ],
    "biotech": [
        "More biotech and medical engineering breakthroughs on {handle}.",
        "Follow {handle} for short clips on brain-tech, genetics & science.",
        "Covering more real-world medical & bio-engineering stories on {handle}.",
        "Subscribe to {handle} for concise science & biotech explainers.",
    ],
    "ai": [
        "Sharing more practical AI engineering & model breakdowns on {handle}.",
        "Follow {handle} for short AI, coding & future-tech clips.",
        "Tracking what actually works in AI over on {handle}.",
        "Subscribe to {handle} for more crisp AI & software breakdowns.",
    ],
    "hardware": [
        "More deep-tech hardware & clean-energy explainers on {handle}.",
        "Follow {handle} for how real-world engineering & gadgets actually work.",
        "Breaking down more clever hardware & materials engineering on {handle}.",
        "Subscribe to {handle} for concise engineering & hardware clips.",
    ],
    "general": [
        "More clips on {handle} ({tagline}).",
        "Follow {handle} for {tagline}.",
        "Subscribe to {handle} if you enjoy {tagline}.",
        "New breakdowns every week on {handle}.",
        "Thanks for watching — more coming soon on {handle}.",
    ],
}

_TOPIC_QUESTION_LEADINS: Dict[str, List[str]] = {
    "robotics": ["Would you trust this hardware yet?", "How close do you think real home robots are?", "Curious how builders here see this —"],
    "defense": ["Does autonomous tech change the whole equation?", "Where do you think this defense tech heads next?", "Curious what you make of this —"],
    "space": ["Wild to see how far space tech has come —", "What part of this mission surprised you most?", "Curious what you think —"],
    "gaming": ["Would you want this running in real games?", "Pretty impressive for real-time rendering —", "What do you think of this sim?"],
    "biotech": ["Huge potential if this scales safely —", "Would you want to see more clinical updates on this?", "Curious on your take —"],
    "ai": ["Useful in real workflows or still early?", "How are you seeing this play out in practice?", "Curious what builders here think —"],
    "hardware": ["Smart engineering or tricky to scale?", "Would you actually use this at home?", "Curious what you think —"],
    "general": ["Curious what you think —", "What's your take?", "Would love to hear your view —"],
}

_TITLE_PROMPT_ANGLES = [
    "Write a punchy, direct statement naming the exact fact, number, or tech in the clip.",
    "Write a concise, natural curiosity question a real person would type into search.",
    "Write a sharp contrast or 'how it actually works' title in plain conversational language.",
    "Write a tight headline highlighting the surprising engineering detail or outcome.",
    "Lead with the concrete number, speed, scale, or cost mentioned in the clip.",
    "Frame it as a candid observation or lesson learned from what happens in the clip.",
    "Highlight the unexpected catch, bottleneck, or hidden trade-off revealed in the clip.",
    "Write a short, newsroom-style headline naming the exact lab, company, or system shown.",
]


def get_next_title_angle() -> str:
    """Return a non-repeating shuffled title-writing angle for the LLM prompt."""
    return str(next_shuffled("title_angles", _TITLE_PROMPT_ANGLES))


def get_topic_cta_signoff(display_handle: str, niche_tagline: str, topic_hint: str = "") -> str:
    """Pick a topic-matched, non-repeating creator CTA sign-off based on the Short's content."""
    bucket = detect_short_topic_bucket(topic_hint)
    templates = _TOPIC_CTA_TEMPLATES.get(bucket) or _TOPIC_CTA_TEMPLATES["general"]
    chosen = str(next_shuffled(f"cta_{bucket}", templates))
    return chosen.format(handle=display_handle, tagline=niche_tagline)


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

    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def filter_organic_hashtags(raw_hashtags: List[str], min_count: int = 3, max_count: int = 6) -> List[str]:
    """Keep a natural, shuffled subset (3-6) of relevant topic hashtags without spam tags."""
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
    picked = clean[:target]
    random.shuffle(picked)
    return picked


def format_natural_short_title(raw_title: str, is_short: bool = True) -> str:
    """Format a crisp, human-looking title without repeating the same emoji + #Shorts stamp."""
    base = sanitize_public_text(raw_title)
    base = re.sub(r"\s*#(?:shorts?|viral|fyp|trending)\b", "", base, flags=re.IGNORECASE).strip()
    base = re.sub(r"\s{2,}", " ", base).strip(" -|:")
    if not base:
        base = "Quick Breakdown"

    if not is_short:
        return base[:90]

    if len(base) > 74:
        base = base[:71].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."

    # Shuffled boolean decks so #Shorts & subtle emojis vary naturally without streaks
    add_shorts_tag = bool(next_shuffled("title_shorts_tag", [True, False, False, False]))
    has_emoji = any(ord(ch) > 0x1F000 for ch in base)
    add_emoji = (not has_emoji) and bool(next_shuffled("title_emoji_flag", [True, False, False, False]))

    parts = [base]
    if add_emoji:
        parts.append(str(next_shuffled("title_emojis", ["⚡", "🔥", "👀", "🤯", "🚀"])))
    if add_shorts_tag:
        parts.append("#Shorts")

    return " ".join(parts).strip()[:95]


def compose_natural_description(
    summary: str,
    debate_question: str,
    cta_block: str,
    hashtags: List[str],
    topics: Optional[List[str]] = None,
    topic_hint: str = "",
) -> str:
    """Compose a topic-aware, non-repeating YouTube description across 8 shuffled human layouts."""
    summary_clean = sanitize_public_text(summary)
    question_clean = sanitize_public_text(debate_question)
    cta_clean = sanitize_public_text(cta_block)
    tags_line = " ".join(filter_organic_hashtags(hashtags, min_count=3, max_count=6))
    clean_topics = [t.strip() for t in (topics or []) if t and t.strip()][:3]
    bucket = detect_short_topic_bucket(topic_hint or summary_clean)
    leadin = str(next_shuffled(f"leadin_{bucket}", _TOPIC_QUESTION_LEADINS.get(bucket, _TOPIC_QUESTION_LEADINS["general"])))

    style = int(next_shuffled("yt_desc_layouts", list(range(8))))
    sections: List[str] = []

    if style == 0:
        # Minimal editorial note + CTA + shuffled tags
        sections = [summary_clean, cta_clean, tags_line]
    elif style == 1:
        # Conversational single paragraph + CTA + tags
        body = f"{summary_clean} {question_clean}".strip() if question_clean else summary_clean
        sections = [body, cta_clean, tags_line]
    elif style == 2:
        # Question-first hook + brief context + CTA + tags
        sections = [question_clean, summary_clean, cta_clean, tags_line]
    elif style == 3:
        # Clean note + optional related topics (only when populated)
        rel = ("Topics: " + " · ".join(clean_topics)) if clean_topics else ""
        sections = [summary_clean, rel, cta_clean, tags_line]
    elif style == 4:
        # Ultra-minimal Shorts caption (summary + topic lead-in + tags)
        q_line = f"{leadin} {question_clean}".strip() if question_clean else leadin
        sections = [summary_clean, q_line, tags_line]
    elif style == 5:
        # Context + tags first, subtle CTA at the bottom
        sections = [summary_clean, question_clean, tags_line, cta_clean]
    elif style == 6:
        # Compact two-line editorial style (summary + inline CTA + tags)
        sections = [summary_clean, cta_clean, question_clean, tags_line]
    else:
        # Topic-matched lead-in + summary + CTA + tags
        q_line = question_clean or leadin
        sections = [summary_clean, q_line, cta_clean, tags_line]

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
    initial_min = random.randint(18, 37)
    slot_jitter_min = random.randint(-14, 19) if slot_offset > 0 else 0
    total_minutes = initial_min + int(round(spacing_hours * 60 * slot_offset)) + slot_jitter_min
    total_minutes = max(16, total_minutes)
    target = datetime.now(timezone.utc) + timedelta(minutes=total_minutes)
    target = target.replace(second=0, microsecond=0)
    return target.strftime("%Y-%m-%dT%H:%M:%SZ")

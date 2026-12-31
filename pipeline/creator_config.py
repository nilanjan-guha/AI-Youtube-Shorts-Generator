"""Centralized Creator Profile & White-Label Configuration.

Allows ANY creator (or marketplace buyer) to customize channel branding,
niche topics, CTAs, and promotion links via `.env` or `config/creator_profile.json`
without editing a single line of Python code.
"""
import os
import json
import random
from dataclasses import dataclass, field
from typing import Dict, List
from dotenv import load_dotenv

load_dotenv()

PROFILE_FILE = os.path.join("config", "creator_profile.json")

_DEFAULT_NICHE_ANGLES = [
    "emerging AI breakthroughs, practical tools, or tech demos",
    "fascinating science discoveries, engineering feats, or deep explanations",
    "robotics, automation, or futuristic hardware demonstrations",
    "high-impact creator tips, productivity workflows, or case studies",
]

_DEFAULT_FALLBACK_QUERIES = [
    "artificial intelligence breakthrough explained",
    "humanoid robot demonstration",
    "future technology documentary",
    "amazing engineering feats explained",
    "space telescope new discovery",
    "productivity habits science backed",
    "how modern technology actually works",
    "ai coding tools workflow demo",
]


def _load_profile_json() -> Dict:
    if not os.path.exists(PROFILE_FILE):
        return {}
    try:
        with open(PROFILE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _split_csv(raw: str) -> List[str]:
    return [item.strip() for item in (raw or "").split(",") if item.strip()]


def _split_pipe(raw: str) -> List[str]:
    return [item.strip() for item in (raw or "").split("|") if item.strip()]


def _sanitize_hashtag(tag: str) -> str:
    clean = "".join(ch for ch in (tag or "").lstrip("#") if ch.isalnum() or ch == "_")
    return f"#{clean}" if clean else ""


@dataclass
class CreatorConfig:
    brand_name: str = "AI Shorts Studio"
    channel_handle: str = ""
    channel_url: str = ""
    website_url: str = ""
    brand_hashtag: str = ""
    niche: str = "AI, Technology, Science, and Future Innovation"
    niche_tagline: str = "daily high-impact Shorts"
    niche_angles: List[str] = field(default_factory=lambda: list(_DEFAULT_NICHE_ANGLES))
    excluded_topics: List[str] = field(default_factory=list)
    fallback_queries: List[str] = field(default_factory=lambda: list(_DEFAULT_FALLBACK_QUERIES))
    pinterest_board_name: str = "Viral AI Shorts"
    youtube_category_id: str = "28"
    default_country_code: str = ""

    @property
    def display_handle(self) -> str:
        if self.channel_handle:
            return self.channel_handle if self.channel_handle.startswith("@") else f"@{self.channel_handle}"
        return self.brand_name

    @property
    def effective_channel_url(self) -> str:
        if self.channel_url:
            return self.channel_url
        if self.channel_handle:
            h = self.channel_handle if self.channel_handle.startswith("@") else f"@{self.channel_handle}"
            return f"https://www.youtube.com/{h}"
        return ""

    @property
    def effective_hashtag(self) -> str:
        if self.brand_hashtag:
            return _sanitize_hashtag(self.brand_hashtag)
        return _sanitize_hashtag(self.brand_name)

    def build_cta_lines(self) -> str:
        """Build a natural, varied creator sign-off using only links configured by this creator."""
        signoffs = [
            f"More clips on {self.display_handle} ({self.niche_tagline}).",
            f"Follow {self.display_handle} for {self.niche_tagline}.",
            f"Subscribe to {self.display_handle} if you want {self.niche_tagline}.",
            f"New videos every week on {self.display_handle}.",
            f"Thanks for watching — more coming on {self.display_handle}.",
        ]
        lines = [random.choice(signoffs)]
        if self.effective_channel_url and random.random() < 0.70:
            lines.append(f"Channel: {self.effective_channel_url}")
        if self.website_url and random.random() < 0.75:
            lines.append(f"More: {self.website_url}")
        return "\n".join(lines)


def get_creator_config() -> CreatorConfig:
    """Load CreatorConfig from environment variables (.env) with optional JSON profile fallback."""
    load_dotenv(override=False)
    prof = _load_profile_json()

    def _get(env_key: str, json_key: str, default: str = "") -> str:
        val = os.getenv(env_key)
        if val is not None and val.strip() != "":
            return val.strip()
        jval = prof.get(json_key)
        if isinstance(jval, str) and jval.strip():
            return jval.strip()
        return default

    brand_name = _get("BRAND_NAME", "brand_name", "AI Shorts Studio")
    channel_handle = _get("CHANNEL_HANDLE", "channel_handle", "")
    channel_url = _get("CHANNEL_URL", "channel_url", "")
    website_url = _get("WEBSITE_URL", "website_url", "")
    brand_hashtag = _get("BRAND_HASHTAG", "brand_hashtag", "")
    niche = _get("CREATOR_NICHE", "niche", "AI, Technology, Science, and Future Innovation")
    niche_tagline = _get("CREATOR_TAGLINE", "niche_tagline", f"daily {niche} Shorts")
    pinterest_board = _get("PINTEREST_BOARD_NAME", "pinterest_board_name", f"{brand_name} Viral Shorts")
    category_id = _get("YOUTUBE_CATEGORY_ID", "youtube_category_id", "28")
    country_code = _get("DEFAULT_COUNTRY_CODE", "default_country_code", "")

    angles_env = _get("CREATOR_NICHE_ANGLES", "", "")
    if angles_env:
        niche_angles = _split_pipe(angles_env)
    elif isinstance(prof.get("niche_angles"), list) and prof["niche_angles"]:
        niche_angles = [str(x).strip() for x in prof["niche_angles"] if str(x).strip()]
    else:
        niche_angles = list(_DEFAULT_NICHE_ANGLES)

    excluded_env = _get("EXCLUDED_TOPICS", "", "")
    if excluded_env:
        excluded_topics = _split_csv(excluded_env)
    elif isinstance(prof.get("excluded_topics"), list):
        excluded_topics = [str(x).strip() for x in prof["excluded_topics"] if str(x).strip()]
    else:
        excluded_topics = []

    fallback_env = _get("FALLBACK_QUERIES", "", "")
    if fallback_env:
        fallback_queries = _split_csv(fallback_env)
    elif isinstance(prof.get("fallback_queries"), list) and prof["fallback_queries"]:
        fallback_queries = [str(x).strip() for x in prof["fallback_queries"] if str(x).strip()]
    else:
        fallback_queries = list(_DEFAULT_FALLBACK_QUERIES)

    return CreatorConfig(
        brand_name=brand_name,
        channel_handle=channel_handle,
        channel_url=channel_url,
        website_url=website_url,
        brand_hashtag=brand_hashtag,
        niche=niche,
        niche_tagline=niche_tagline,
        niche_angles=niche_angles,
        excluded_topics=excluded_topics,
        fallback_queries=fallback_queries,
        pinterest_board_name=pinterest_board,
        youtube_category_id=category_id,
        default_country_code=country_code,
    )

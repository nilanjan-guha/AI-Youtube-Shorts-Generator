"""Telegram Niche Group Discovery & 24-Hour Anti-Spam Promoter.

Features:
  - Searches Telegram for active open-posting public groups (AI, Tech, Science,
    Geopolitics, YouTube Creators, Promotion chats) AND scans safe existing joined tech/promo groups
  - Pre-filters read-only groups before joining & automatically leaves any restricted group
  - Tracks every group in data/telegram_groups.json with strict 24-hour per-group cooldown
  - Handles FloodWait gracefully without crashing continuous loops
  - Promotes your BEST-performing & latest Shorts with hooks, emojis, hashtags & configured channel CTA
"""
import os
import sys
import json
import time
import random
import asyncio
from typing import Dict, List

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from telethon import functions
from telethon.errors import (
    FloodWaitError,
    ChatWriteForbiddenError,
    UserBannedInChannelError,
    ChannelPrivateError,
    ChatAdminRequiredError,
    ChatSendPlainForbiddenError,
    ChatSendMediaForbiddenError,
)
from pipeline.promoters.telegram_client import create_telegram_client
from pipeline.channel_scanner import get_channel_shorts_for_promotion
from pipeline.creator_config import get_creator_config
from pipeline.humanizer import detect_short_topic_bucket, filter_organic_hashtags, next_shuffled, sanitize_public_text

GROUPS_DB_FILE = os.path.join("data", "telegram_groups.json")
COOLDOWN_SECONDS = 86400  # 24 hours (1 day) per group

_next_join_allowed_at = 0.0

# Expanded high-activity community & promotion keywords
SEARCH_KEYWORDS = [
    "promote your youtube",
    "youtube promotion group",
    "grow youtube channel",
    "youtube creators community",
    "ai discussion chat",
    "artificial intelligence group",
    "tech discussion group",
    "future tech chat",
    "science facts discussion",
    "quantum physics chat",
    "space astronomy chat",
    "cybersecurity chat",
    "programming chat",
    "robotics ai chat",
    "indians in tech",
    "startup tech india",
    "web3 crypto chat",
    "geopolitics discussion",
]

SAFE_DIALOG_MATCH_WORDS = {
    "youtube", "creator", "promo", "promote", "ai", "tech", "science",
    "quantum", "space", "coding", "python", "cyber", "robot", "geopolitic", "startup",
}

HOOK_MESSAGES = [
    "{hook_title}\n\n{short_url}\n{extra_line}{tags_line}",
    "Just posted a quick 60s breakdown: {hook_title}\n\n{short_url}\n{extra_line}{tags_line}",
    "Thought folks here might find this interesting — {hook_title}\n\n{short_url}\n{tags_line}",
    "Short clip on this topic: {hook_title}\n{short_url}\n{extra_line}",
    "Curious what everyone here thinks about this one: {hook_title}\n\n{short_url}\n{tags_line}",
    "{hook_title} — full 60s clip here: {short_url}\n{extra_line}{tags_line}",
]


def _build_hashtags(title: str) -> str:
    cfg = get_creator_config()
    t = title.lower()
    tags = []
    if any(k in t for k in ("ai", "agi", "robot", "gpt", "deepseek", "prosthetic")):
        tags.extend(["#AI", "#Robotics", "#Tech"])
    if any(k in t for k in ("quantum", "multiverse", "universe", "space", "webb", "black hole")):
        tags.extend(["#Space", "#Physics", "#Science"])
    if any(k in t for k in ("india", "war", "iran", "missile", "drone", "geopolitics", "chip")):
        tags.extend(["#Geopolitics", "#DefenseTech", "#TechNews"])
    if any(k in t for k in ("crypto", "ethereum", "ledger", "wallet", "blockchain")):
        tags.extend(["#Web3", "#Blockchain", "#CyberSecurity"])
    if cfg.effective_hashtag:
        tags.append(cfg.effective_hashtag)
    tags.append("#Shorts")
    return " ".join(filter_organic_hashtags(tags, min_count=2, max_count=4))


def _build_promo_message(shorts: List[Dict]) -> str:
    """Build a topic-matched, non-repeating shuffled community message."""
    cfg = get_creator_config()
    if shorts:
        pool = shorts[:25]
        pick = next_shuffled("tg_short_pick", pool)
        hook_title = sanitize_public_text(
            pick["title"]
            .replace("#Shorts", "")
            .replace("#shorts", "")
            .replace("#Viral", "")
            .strip()
        )
        short_url = pick.get("url") or f"https://youtube.com/shorts/{pick['id']}"
    else:
        hook_title = f"Quick 60-second clips on {cfg.niche}"
        short_url = cfg.effective_channel_url or "https://www.youtube.com"

    bucket = detect_short_topic_bucket(hook_title)
    topic_templates = {
        "robotics": [
            "Cool robotics clip: {hook_title}\n\n{short_url}\n{extra_line}{tags_line}",
            "Quick 60s look at this robotics build — {hook_title}\n{short_url}\n{tags_line}",
        ],
        "space": [
            "Neat space/physics breakdown: {hook_title}\n\n{short_url}\n{extra_line}{tags_line}",
            "60-second space clip worth watching: {hook_title}\n{short_url}\n{tags_line}",
        ],
        "ai": [
            "Quick AI breakdown I just uploaded: {hook_title}\n\n{short_url}\n{extra_line}{tags_line}",
            "Interesting AI engineering point here — {hook_title}\n{short_url}\n{tags_line}",
        ],
    }
    all_templates = HOOK_MESSAGES + topic_templates.get(bucket, [])
    template = str(next_shuffled(f"tg_tpl_{bucket}", all_templates))

    hashtags = _build_hashtags(hook_title)
    tags_line = f"\n{hashtags}" if (hashtags and next_shuffled("tg_tags_flag", [True, True, False])) else ""
    extra_line = ""
    if cfg.effective_channel_url and next_shuffled("tg_ch_flag", [True, False, False]):
        extra_line = f"More on {cfg.brand_name}: {cfg.effective_channel_url}\n"
    elif cfg.website_url and next_shuffled("tg_web_flag", [True, False, False]):
        extra_line = f"Archive: {cfg.website_url}\n"

    return sanitize_public_text(
        template.format(
            hook_title=hook_title,
            short_url=short_url,
            extra_line=extra_line,
            tags_line=tags_line,
        )
    )


def load_groups_db() -> Dict[str, Dict]:
    if os.path.exists(GROUPS_DB_FILE):
        try:
            with open(GROUPS_DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_groups_db(db: Dict[str, Dict]):
    os.makedirs(os.path.dirname(GROUPS_DB_FILE), exist_ok=True)
    with open(GROUPS_DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)


async def sync_existing_niche_dialogs(client, db: Dict[str, Dict]) -> int:
    """Detect any writable public niche/promo groups already joined on this account."""
    added = 0
    try:
        async for dialog in client.iter_dialogs(limit=100):
            entity = dialog.entity
            if not getattr(entity, "megagroup", False):
                continue
            username = getattr(entity, "username", None)
            if not username:
                continue
            title = getattr(entity, "title", "") or ""
            combined = f"{title} {username}".lower()
            if not any(word in combined for word in SAFE_DIALOG_MATCH_WORDS):
                continue

            cid = str(entity.id)
            if cid in db:
                continue

            banned = getattr(entity, "default_banned_rights", None)
            if banned and getattr(banned, "send_messages", False):
                continue

            db[cid] = {
                "id": entity.id,
                "username": username,
                "title": title or username,
                "joined_at": time.time(),
                "last_posted_at": 0,
                "post_count": 0,
                "disabled": False,
            }
            added += 1
        if added > 0:
            save_groups_db(db)
            print(f"[Telegram Sync] Added {added} existing writable niche group(s) from your account.")
    except Exception as e:
        print(f"[Telegram Sync] Note: {e}")
    return added


async def discover_and_join_groups(client, db: Dict[str, Dict], max_new_joins: int = 3) -> int:
    """Search for open-posting niche groups and join safely with anti-FloodWait pacing."""
    global _next_join_allowed_at
    if time.time() < _next_join_allowed_at:
        wait_rem = int(_next_join_allowed_at - time.time())
        print(f"[Telegram Discovery] Respecting Telegram FloodWait ({wait_rem}s remaining before next join).")
        return 0

    joined_count = 0
    keywords = random.sample(SEARCH_KEYWORDS, min(len(SEARCH_KEYWORDS), 5))

    for kw in keywords:
        if joined_count >= max_new_joins:
            break
        print(f"[Telegram Discovery] Searching open groups for: '{kw}'...")
        try:
            res = await client(functions.contacts.SearchRequest(q=kw, limit=20))
            for chat in res.chats:
                if joined_count >= max_new_joins:
                    break
                if not getattr(chat, "megagroup", False):
                    continue
                username = getattr(chat, "username", None)
                if not username:
                    continue

                chat_id_str = str(chat.id)
                if chat_id_str in db:
                    continue

                # Pre-filter obvious read-only groups or tiny empty groups
                banned_rights = getattr(chat, "default_banned_rights", None)
                if banned_rights and getattr(banned_rights, "send_messages", False):
                    continue
                participants = getattr(chat, "participants_count", None)
                if participants is not None and participants < 25:
                    continue

                try:
                    await client(functions.channels.JoinChannelRequest(chat))
                    # Verify write rights right after joining before counting it as usable
                    perms = await client.get_permissions(chat, "me")
                    if getattr(perms, "is_banned", False) or not getattr(perms, "send_messages", True):
                        print(f" -> Joined '{chat.title}' (@{username}) but posting is locked. Leaving...")
                        await client(functions.channels.LeaveChannelRequest(chat))
                        db[chat_id_str] = {
                            "id": chat.id,
                            "username": username,
                            "title": getattr(chat, "title", username),
                            "joined_at": time.time(),
                            "last_posted_at": 0,
                            "post_count": 0,
                            "disabled": True,
                            "left": True,
                        }
                        save_groups_db(db)
                        await asyncio.sleep(random.uniform(20, 35))
                        continue

                    db[chat_id_str] = {
                        "id": chat.id,
                        "username": username,
                        "title": getattr(chat, "title", username),
                        "joined_at": time.time(),
                        "last_posted_at": 0,
                        "post_count": 0,
                        "disabled": False,
                    }
                    save_groups_db(db)
                    joined_count += 1
                    print(f" -> Joined OPEN group: {chat.title} (@{username})!")
                    await asyncio.sleep(random.uniform(45, 65))
                except FloodWaitError as fw:
                    _next_join_allowed_at = time.time() + fw.seconds + 10
                    print(f" -> [FloodWait] Telegram asked to wait {fw.seconds}s. Pausing joins until cleared.")
                    return joined_count
                except Exception as e:
                    print(f" -> Could not join @{username}: {e}")
                    await asyncio.sleep(5)
        except FloodWaitError as fw:
            _next_join_allowed_at = time.time() + fw.seconds + 10
            print(f" -> [FloodWait] Search pause {fw.seconds}s.")
            return joined_count
        except Exception as e:
            print(f" -> Search error for '{kw}': {e}")
        await asyncio.sleep(3)

    return joined_count


async def post_to_eligible_groups(client, db: Dict[str, Dict], max_posts: int = 10, shorts: List[Dict] = None) -> int:
    """Post Short link + viral hook + hashtags to groups whose 24-hour cooldown has expired."""
    now = time.time()
    posted_count = 0
    if shorts is None:
        shorts = get_channel_shorts_for_promotion(max_videos=20)

    eligible: List[Dict] = [
        g for g in db.values()
        if not g.get("disabled", False) and (now - g.get("last_posted_at", 0) >= COOLDOWN_SECONDS)
    ]

    if not eligible:
        print("[Telegram Promoter] No open groups due right now (all active groups posted within 24h).")
        return 0

    print(f"[Telegram Promoter] {len(eligible)} open group(s) eligible (24h+ cooldown). Posting up to {max_posts}...")

    for group in eligible[:max_posts]:
        target = group.get("username") or group.get("id")
        msg = _build_promo_message(shorts)

        try:
            try:
                await client.send_message(target, msg, link_preview=True)
            except ChatSendMediaForbiddenError:
                # Some groups block rich link previews but allow plain text URLs
                await client.send_message(target, msg, link_preview=False)

            group["last_posted_at"] = time.time()
            group["post_count"] = group.get("post_count", 0) + 1
            save_groups_db(db)
            posted_count += 1
            print(f" -> Posted to '{group['title']}' (@{group.get('username')}) [Total: {group['post_count']}]")
            await asyncio.sleep(random.uniform(25, 40))
        except FloodWaitError as fw:
            print(f" -> [FloodWait] Send pause {fw.seconds}s.")
            break
        except (ChatWriteForbiddenError, ChatSendPlainForbiddenError, UserBannedInChannelError, ChannelPrivateError, ChatAdminRequiredError) as e:
            print(f" -> Group '{group['title']}' blocked posting ({type(e).__name__}). Leaving group...")
            try:
                await client(functions.channels.LeaveChannelRequest(target))
                print(f" -> Left '{group['title']}' successfully.")
            except Exception:
                pass
            group["disabled"] = True
            group["left"] = True
            save_groups_db(db)
        except Exception as e:
            print(f" -> Failed to post to '{group['title']}': {e}")

    return posted_count


async def run_telegram_round(max_new_joins: int = 3, max_posts: int = 5, shorts: List[Dict] = None) -> Dict:
    """Execute one non-blocking Telegram discovery + 24h posting round (safe for continuous loops)."""
    client = create_telegram_client()
    await client.connect()

    if not await client.is_user_authorized():
        print("\n[Telegram] Not logged in yet! Run: python pipeline/promoters/telegram_client.py\n")
        await client.disconnect()
        return {"joined": 0, "posted": 0, "flood_wait": 0}

    me = await client.get_me()
    print(f"[Telegram Promoter] Connected as {me.first_name} (@{me.username})")

    if shorts is None:
        shorts = get_channel_shorts_for_promotion(max_videos=20)

    db = load_groups_db()
    await sync_existing_niche_dialogs(client, db)
    new_joined = await discover_and_join_groups(client, db, max_new_joins=max_new_joins)
    posted = await post_to_eligible_groups(client, db, max_posts=max_posts, shorts=shorts)

    active_open = sum(1 for g in db.values() if not g.get("disabled", False))
    rem_wait = max(0, int(_next_join_allowed_at - time.time()))
    print(
        f"[Telegram Round Summary] Joined: {new_joined} | Posted: {posted} | "
        f"Active Open Groups: {active_open} | Tracked Total: {len(db)}"
    )
    await client.disconnect()
    return {"joined": new_joined, "posted": posted, "flood_wait": rem_wait}


async def run_telegram_promotion(max_new_joins: int = 3, max_posts: int = 10, best_shorts: List[Dict] = None):
    """Standalone continuous Telegram promoter loop."""
    round_num = 1
    while True:
        print(f"\n--- [Telegram Promoter Cycle #{round_num}] ---")
        res = await run_telegram_round(max_new_joins=max_new_joins, max_posts=max_posts, shorts=best_shorts)
        wait_s = max(60, min(res.get("flood_wait", 0) or 60, 300))
        print(f"[Telegram Promoter] Waiting {wait_s}s before next cycle... (Ctrl+C to stop)")
        await asyncio.sleep(wait_s)
        round_num += 1


if __name__ == "__main__":
    try:
        asyncio.run(run_telegram_promotion())
    except KeyboardInterrupt:
        print("\n[Telegram Promoter] Stopped by user.")

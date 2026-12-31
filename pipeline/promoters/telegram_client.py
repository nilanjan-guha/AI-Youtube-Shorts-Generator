"""Telegram MTProto Client using Telethon.

Connects using TELEGRAM_API_ID and TELEGRAM_API_HASH from .env
and stores the session in config/telegram_session.session.
"""
import os
import sys
import asyncio
from dotenv import load_dotenv
from telethon import TelegramClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
load_dotenv()

SESSION_PATH = os.path.join("config", "telegram_session")


def get_telegram_credentials():
    """Return (api_id, api_hash) from environment variables."""
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    if not api_id or not api_hash:
        raise RuntimeError(
            "TELEGRAM_API_ID and TELEGRAM_API_HASH must be set in .env"
        )
    return int(api_id), api_hash.strip()


def create_telegram_client() -> TelegramClient:
    """Create and return a Telethon TelegramClient instance."""
    os.makedirs("config", exist_ok=True)
    api_id, api_hash = get_telegram_credentials()
    return TelegramClient(SESSION_PATH, api_id, api_hash)


async def verify_connection() -> bool:
    """Connect to Telegram MTProto servers and check authorization status."""
    client = create_telegram_client()
    await client.connect()
    connected = client.is_connected()
    authorized = await client.is_user_authorized()
    print(f"[Telegram] Connected to MTProto: {connected}")
    print(f"[Telegram] User Authorized: {authorized}")
    if authorized:
        me = await client.get_me()
        print(f"[Telegram] Logged in as: {me.first_name} (@{me.username})")
    await client.disconnect()
    return connected


if __name__ == "__main__":
    async def _interactive_login():
        from pipeline.creator_config import get_creator_config

        client = create_telegram_client()
        default_cc = get_creator_config().default_country_code

        def _phone_prompt():
            num = input("Please enter your phone number with country code (e.g. +15551234567): ").strip()
            if num.isdigit() and len(num) == 10 and default_cc:
                prefix = default_cc if default_cc.startswith("+") else f"+{default_cc}"
                num = prefix + num
            return num

        await client.start(phone=_phone_prompt)
        me = await client.get_me()
        print(f"[Telegram] Successfully logged in as: {me.first_name} (@{me.username})")
        await client.disconnect()

    asyncio.run(_interactive_login())
